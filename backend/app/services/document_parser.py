import io
import logging
from typing import List, Tuple
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.models.document import (
    DocumentSection,
    ExtractedPage,
    ExtractionStatus,
)

logger = logging.getLogger(__name__)

# Constants for text segmenting
DEFAULT_SECTION_MAX_CHARS = 2500


class DocumentParserResult:
    """Container holding parser output."""
    def __init__(
        self,
        status: ExtractionStatus,
        pages: List[ExtractedPage],
        sections: List[DocumentSection],
        total_text_length: int,
        requires_ocr: bool = False,
        error_message: str | None = None,
    ):
        self.status = status
        self.pages = pages
        self.sections = sections
        self.total_text_length = total_text_length
        self.requires_ocr = requires_ocr
        self.error_message = error_message


class DocumentParser:
    """Service to parse PDF and TXT files with page preservation and safe encoding."""

    @staticmethod
    def parse_txt(file_bytes: bytes) -> DocumentParserResult:
        """Parses plain text files with fallback encoding detection."""
        if not file_bytes or not file_bytes.strip():
            return DocumentParserResult(
                status=ExtractionStatus.EMPTY,
                pages=[],
                sections=[],
                total_text_length=0,
                error_message="Uploaded TXT file is completely empty.",
            )

        # Attempt decoding with robust fallbacks
        text = None
        for enc in ("utf-8", "utf-8-sig", "latin-1", "cp1252"):
            try:
                text = file_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue

        if text is None:
            text = file_bytes.decode("utf-8", errors="replace")

        stripped_text = text.strip()
        if not stripped_text:
            return DocumentParserResult(
                status=ExtractionStatus.EMPTY,
                pages=[],
                sections=[],
                total_text_length=0,
                error_message="Uploaded TXT file contains only whitespace.",
            )

        # TXT is treated as a single page
        page = ExtractedPage(
            page_number=1,
            text=text,
            character_count=len(text),
            has_text=True,
        )
        sections = DocumentParser._segment_text([page])

        return DocumentParserResult(
            status=ExtractionStatus.SUCCESS,
            pages=[page],
            sections=sections,
            total_text_length=len(text),
            requires_ocr=False,
        )

    @staticmethod
    def parse_pdf(file_bytes: bytes) -> DocumentParserResult:
        """Parses PDF files using pypdf, extracting text per page and detecting scanned PDFs."""
        if not file_bytes or len(file_bytes) == 0:
            return DocumentParserResult(
                status=ExtractionStatus.EMPTY,
                pages=[],
                sections=[],
                total_text_length=0,
                error_message="Uploaded PDF file is completely empty.",
            )

        try:
            reader = PdfReader(io.BytesIO(file_bytes))
        except PdfReadError as e:
            logger.warning(f"Malformed or encrypted PDF: {e}")
            return DocumentParserResult(
                status=ExtractionStatus.FAILED,
                pages=[],
                sections=[],
                total_text_length=0,
                error_message=f"PDF is corrupted or invalid: {str(e)}",
            )
        except Exception as e:
            logger.error(f"Unexpected error initializing PDF reader: {e}")
            return DocumentParserResult(
                status=ExtractionStatus.FAILED,
                pages=[],
                sections=[],
                total_text_length=0,
                error_message=f"Failed to read PDF document: {str(e)}",
            )

        num_pages = len(reader.pages)
        if num_pages == 0:
            return DocumentParserResult(
                status=ExtractionStatus.EMPTY,
                pages=[],
                sections=[],
                total_text_length=0,
                error_message="PDF contains zero pages.",
            )

        pages: List[ExtractedPage] = []
        total_text_length = 0

        for idx, page in enumerate(reader.pages):
            page_num = idx + 1
            try:
                page_text = page.extract_text() or ""
            except Exception as page_err:
                logger.warning(f"Error extracting text from page {page_num}: {page_err}")
                page_text = ""

            cleaned_text = page_text.strip()
            char_count = len(page_text)
            total_text_length += char_count

            pages.append(ExtractedPage(
                page_number=page_num,
                text=page_text,
                character_count=char_count,
                has_text=bool(cleaned_text),
            ))

        # Check for scanned PDF condition:
        # If the PDF has pages but total extracted text is zero or negligible (< 20 chars across multiple pages)
        if total_text_length < 20:
            return DocumentParserResult(
                status=ExtractionStatus.SCANNED_NEEDS_OCR,
                pages=pages,
                sections=[],
                total_text_length=total_text_length,
                requires_ocr=True,
                error_message=(
                    "No extractable text was found in this PDF. The document appears to be a scanned image "
                    "or bitmap. RE:BUILD requires native digital text; OCR extraction is not currently configured."
                ),
            )

        sections = DocumentParser._segment_text(pages)

        return DocumentParserResult(
            status=ExtractionStatus.SUCCESS,
            pages=pages,
            sections=sections,
            total_text_length=total_text_length,
            requires_ocr=False,
        )

    @staticmethod
    def _segment_text(
        pages: List[ExtractedPage], max_chars: int = DEFAULT_SECTION_MAX_CHARS
    ) -> List[DocumentSection]:
        """Segments extracted pages into bounded sections with preserved page citations."""
        sections: List[DocumentSection] = []
        current_chunks: List[str] = []
        current_start_page: int = 1
        current_end_page: int = 1
        current_length: int = 0
        section_idx = 0

        for page in pages:
            if not page.has_text:
                continue

            # If current buffer + new page exceeds limit, flush existing buffer
            if current_length > 0 and (current_length + page.character_count > max_chars):
                combined_content = "\n\n".join(current_chunks)
                sections.append(DocumentSection(
                    section_index=section_idx,
                    start_page=current_start_page,
                    end_page=current_end_page,
                    title=f"Section {section_idx + 1} (pp. {current_start_page}-{current_end_page})",
                    content=combined_content,
                    character_count=len(combined_content),
                ))
                section_idx += 1
                current_chunks = []
                current_length = 0
                current_start_page = page.page_number

            if not current_chunks:
                current_start_page = page.page_number

            current_chunks.append(f"--- [Page {page.page_number}] ---\n{page.text}")
            current_end_page = page.page_number
            current_length += page.character_count

        # Flush remaining buffer
        if current_chunks:
            combined_content = "\n\n".join(current_chunks)
            sections.append(DocumentSection(
                section_index=section_idx,
                start_page=current_start_page,
                end_page=current_end_page,
                title=f"Section {section_idx + 1} (pp. {current_start_page}-{current_end_page})",
                content=combined_content,
                character_count=len(combined_content),
            ))

        return sections


document_parser = DocumentParser()
