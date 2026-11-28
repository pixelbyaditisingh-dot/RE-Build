import io
from pathlib import Path
from typing import List

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from pypdf import PdfReader

from app.models.document import (
    DocumentDetailResponse,
    DocumentMetadata,
    DocumentResponse,
    ExtractionStatus,
)
from app.services.document_parser import document_parser
from app.services.document_store import document_store
from app.services.project_store import project_store

router = APIRouter(tags=["Documents"])

# 10 MB maximum upload limit in bytes
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".txt"}


def validate_file_content(filename: str, file_bytes: bytes) -> str:
    """Validates file extension and content signatures.
    
    Returns normalized extension ('pdf' or 'txt').
    """
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file extension '{ext}'. Only .pdf and .txt files are allowed.",
        )

    if ext == ".pdf":
        # Check standard PDF magic header (%PDF-)
        if not file_bytes.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File content does not match a valid PDF signature.",
            )
        # Attempt basic structural integrity check
        try:
            reader = PdfReader(io.BytesIO(file_bytes))
            _ = len(reader.pages)
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Uploaded PDF file is malformed or unreadable: {str(e)}",
            )
        return "pdf"

    if ext == ".txt":
        # Check that it is decodable as text without binary null bytes
        if b"\x00" in file_bytes[:1024]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File content appears to be binary, not valid plain text.",
            )
        return "txt"

    return "unknown"


@router.post(
    "/api/documents/upload/{project_id}",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and extract an engineering PDF or TXT document",
)
async def upload_document(
    project_id: str,
    file: UploadFile = File(...),
) -> DocumentResponse:
    """Ingests an engineering specification document (PDF/TXT) up to 10 MB.
    
    Validates project existence, extracts text page-by-page, detects scanned PDFs,
    and returns document metadata with extraction status.
    """
    # 1. Validate project existence
    project = project_store.get_by_id(project_id)
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID '{project_id}' does not exist.",
        )

    # 2. Check for empty filename
    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Filename must not be empty.",
        )

    # 3. Read uploaded bytes and check size
    file_bytes = await file.read()
    file_size = len(file_bytes)

    if file_size == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty (0 bytes).",
        )

    if file_size > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of 10 MB ({file_size} bytes received).",
        )

    # 4. Validate extension and actual file content
    normalized_type = validate_file_content(file.filename, file_bytes)

    # 5. Save binary upload to disk safely
    _, stored_filename = document_store.save_upload_file(file_bytes, file.filename)

    # 6. Parse and extract text
    if normalized_type == "pdf":
        parse_result = document_parser.parse_pdf(file_bytes)
    else:
        parse_result = document_parser.parse_txt(file_bytes)

    # 7. Create metadata record
    metadata = DocumentMetadata(
        project_id=project_id,
        filename=file.filename,
        stored_filename=stored_filename,
        file_type=normalized_type,
        file_size=file_size,
        extraction_status=parse_result.status,
        page_count=len(parse_result.pages),
        extracted_text_length=parse_result.total_text_length,
        extraction_error=parse_result.error_message,
        requires_ocr=parse_result.requires_ocr,
    )

    # 8. Save extracted sections and detailed pages to disk
    document_store.save_extracted_content(
        document_id=metadata.document_id,
        pages=parse_result.pages,
        sections=parse_result.sections,
    )

    # 9. Register in central document store
    response = document_store.record_document(
        metadata=metadata,
        sections_count=len(parse_result.sections),
    )

    return response


@router.get(
    "/api/documents/{document_id}",
    response_model=DocumentResponse,
    summary="Get document summary metadata by ID",
)
def get_document_metadata(document_id: str) -> DocumentResponse:
    """Retrieves metadata and extraction summary for an individual document."""
    doc = document_store.get_document_metadata(document_id)
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document with ID '{document_id}' not found.",
        )
    return doc


@router.get(
    "/api/documents/{document_id}/text",
    response_model=DocumentDetailResponse,
    summary="Get full extracted text, pages, and sections for a document",
)
def get_document_full_text(document_id: str) -> DocumentDetailResponse:
    """Retrieves full extracted text, individual pages, and segmented sections."""
    detail = document_store.get_document_detail(document_id)
    if not detail:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document with ID '{document_id}' not found.",
        )
    return detail


@router.get(
    "/api/projects/{project_id}/documents",
    response_model=List[DocumentResponse],
    summary="List all documents associated with a project",
)
def list_project_documents(project_id: str) -> List[DocumentResponse]:
    """Returns a list of all documents uploaded for the specified project."""
    project = project_store.get_by_id(project_id)
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID '{project_id}' not found.",
        )
    return document_store.list_by_project(project_id)


@router.delete(
    "/api/documents/{document_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete a document and its stored files",
)
def delete_document(document_id: str):
    """Permanently deletes a document, its raw upload, and its extracted text."""
    deleted = document_store.delete_document(document_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document with ID '{document_id}' not found.",
        )
    return {
        "status": "success",
        "message": f"Document '{document_id}' deleted successfully.",
        "document_id": document_id,
    }
