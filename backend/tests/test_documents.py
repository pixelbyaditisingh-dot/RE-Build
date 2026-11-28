import io
import shutil
import tempfile
import unittest
from pathlib import Path
from fastapi import HTTPException
from app.models.document import ExtractionStatus
from app.models.project import ProjectCreate
from app.services.document_parser import DocumentParser
from app.services.document_store import DocumentStore, sanitize_filename
from app.services.project_store import ProjectStore
from app.api.documents import validate_file_content


def create_test_pdf(pages_text: list[str]) -> bytes:
    """Utility to generate in-memory digital PDF with text content."""
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    for text in pages_text:
        c.drawString(100, 700, text)
        c.showPage()
    c.save()
    return buf.getvalue()


def create_empty_pdf_no_text() -> bytes:
    """Creates a PDF with blank pages (simulating scanned/empty PDF)."""
    from pypdf import PageObject, PdfWriter
    writer = PdfWriter()
    page = PageObject.create_blank_page(width=612, height=792)
    writer.add_page(page)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


class TestDocumentProcessing(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.uploads_dir = Path(self.test_dir) / "uploads"
        self.metadata_file = Path(self.test_dir) / "documents.json"
        self.extracted_dir = Path(self.test_dir) / "extracted"
        self.projects_file = Path(self.test_dir) / "projects.json"

        self.doc_store = DocumentStore(
            uploads_dir=self.uploads_dir,
            metadata_file=self.metadata_file,
            extracted_dir=self.extracted_dir,
        )
        self.proj_store = ProjectStore(file_path=self.projects_file)

        # Create a test project to attach documents to
        self.project = self.proj_store.create(ProjectCreate(
            project_name="Aerospace Heat Exchanger",
            engineering_domain="Thermal Dynamics",
        ))

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_sanitize_filename(self):
        """Verify filename sanitization prevents path traversal and shell characters."""
        self.assertEqual(sanitize_filename("../../etc/passwd"), "passwd")
        self.assertEqual(sanitize_filename("test;rm -rf *.pdf"), "test_rm_-rf__.pdf")
        self.assertEqual(sanitize_filename("specs (v2.1).txt"), "specs__v2.1_.txt")
        self.assertEqual(sanitize_filename("...hidden.txt"), "hidden.txt")

    def test_validate_file_content_valid(self):
        """Test file signature and extension validation."""
        pdf_bytes = create_test_pdf(["Valid PDF header test"])
        self.assertEqual(validate_file_content("test.pdf", pdf_bytes), "pdf")

        txt_bytes = b"Operating brief for valve design."
        self.assertEqual(validate_file_content("specs.txt", txt_bytes), "txt")

    def test_validate_file_content_rejections(self):
        """Test unsupported extensions, fake PDFs, and binary in text files."""
        # Unsupported extension
        with self.assertRaises(HTTPException) as cm:
            validate_file_content("report.docx", b"word doc content")
        self.assertEqual(cm.exception.status_code, 400)
        self.assertIn("Unsupported file extension", cm.exception.detail)

        # Fake PDF without %PDF- header
        with self.assertRaises(HTTPException) as cm:
            validate_file_content("fake.pdf", b"Not a real pdf")
        self.assertEqual(cm.exception.status_code, 400)
        self.assertIn("PDF signature", cm.exception.detail)

        # Binary null bytes in TXT
        with self.assertRaises(HTTPException) as cm:
            validate_file_content("binary.txt", b"Binary\x00data\x00")
        self.assertEqual(cm.exception.status_code, 400)
        self.assertIn("binary", cm.exception.detail)

    def test_parse_valid_txt(self):
        """Verify plain text extraction and sectioning."""
        content = "Engineering Brief:\nOperating temperature: -40C to 125C.\nPeak pressure: 300 bar."
        res = DocumentParser.parse_txt(content.encode("utf-8"))
        self.assertEqual(res.status, ExtractionStatus.SUCCESS)
        self.assertEqual(len(res.pages), 1)
        self.assertEqual(res.pages[0].page_number, 1)
        self.assertIn("300 bar", res.pages[0].text)
        self.assertGreater(len(res.sections), 0)
        self.assertFalse(res.requires_ocr)

    def test_parse_empty_txt(self):
        """Verify empty and whitespace-only text files are flagged correctly."""
        res_empty = DocumentParser.parse_txt(b"")
        self.assertEqual(res_empty.status, ExtractionStatus.EMPTY)

        res_spaces = DocumentParser.parse_txt(b"   \n  \t  ")
        self.assertEqual(res_spaces.status, ExtractionStatus.EMPTY)

    def test_parse_valid_pdf_multi_page(self):
        """Verify PDF page-by-page extraction and page number preservation."""
        pdf_bytes = create_test_pdf([
            "Page 1: Subsystem requirements for cryogenic cooling module.",
            "Page 2: Ingress protection rating IP67 required for housing.",
        ])
        res = DocumentParser.parse_pdf(pdf_bytes)
        self.assertEqual(res.status, ExtractionStatus.SUCCESS)
        self.assertEqual(len(res.pages), 2)
        self.assertEqual(res.pages[0].page_number, 1)
        self.assertIn("cryogenic cooling", res.pages[0].text)
        self.assertEqual(res.pages[1].page_number, 2)
        self.assertIn("IP67", res.pages[1].text)
        self.assertFalse(res.requires_ocr)

    def test_detect_scanned_pdf(self):
        """Verify scanned or blank PDFs are correctly flagged as requiring OCR."""
        blank_pdf_bytes = create_empty_pdf_no_text()
        res = DocumentParser.parse_pdf(blank_pdf_bytes)
        self.assertEqual(res.status, ExtractionStatus.SCANNED_NEEDS_OCR)
        self.assertTrue(res.requires_ocr)
        self.assertIn("OCR", res.error_message)

    def test_corrupted_pdf_handling(self):
        """Verify malformed/corrupted PDF bytes are handled gracefully without crashing."""
        corrupted = b"%PDF-1.4\nCorrupted content without xref table\x00\xff"
        res = DocumentParser.parse_pdf(corrupted)
        self.assertEqual(res.status, ExtractionStatus.FAILED)
        self.assertIsNotNone(res.error_message)

    def test_document_store_lifecycle(self):
        """Verify full document upload, extraction saving, retrieval, and deletion in store."""
        txt_content = b"Component specification: Grade 5 Titanium alloy (Ti-6Al-4V)."
        dest, stored_filename = self.doc_store.save_upload_file(txt_content, "spec.txt")
        self.assertTrue(dest.exists())

        from app.models.document import DocumentMetadata
        meta = DocumentMetadata(
            project_id=self.project.project_id,
            filename="spec.txt",
            stored_filename=stored_filename,
            file_type="txt",
            file_size=len(txt_content),
            extraction_status=ExtractionStatus.SUCCESS,
            page_count=1,
            extracted_text_length=len(txt_content),
        )

        parse_res = DocumentParser.parse_txt(txt_content)
        self.doc_store.save_extracted_content(meta.document_id, parse_res.pages, parse_res.sections)
        record = self.doc_store.record_document(meta, sections_count=len(parse_res.sections))

        # Retrieve metadata
        retrieved_meta = self.doc_store.get_document_metadata(record.document_id)
        self.assertIsNotNone(retrieved_meta)
        self.assertEqual(retrieved_meta.filename, "spec.txt")

        # Retrieve detail
        detail = self.doc_store.get_document_detail(record.document_id)
        self.assertIsNotNone(detail)
        self.assertEqual(len(detail.pages), 1)
        self.assertIn("Titanium alloy", detail.pages[0].text)

        # List by project
        project_docs = self.doc_store.list_by_project(self.project.project_id)
        self.assertEqual(len(project_docs), 1)
        self.assertEqual(project_docs[0].document_id, record.document_id)

        # Delete document
        deleted = self.doc_store.delete_document(record.document_id)
        self.assertTrue(deleted)
        self.assertIsNone(self.doc_store.get_document_metadata(record.document_id))
        self.assertFalse(dest.exists())


if __name__ == "__main__":
    unittest.main()
