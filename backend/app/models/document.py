from datetime import datetime, timezone
from enum import Enum
from typing import List, Optional
from uuid import uuid4
from pydantic import BaseModel, Field


def generate_uuid() -> str:
    """Generates a unique string identifier for documents."""
    return str(uuid4())


def get_current_utc() -> datetime:
    """Returns the current UTC datetime."""
    return datetime.now(timezone.utc)


class ExtractionStatus(str, Enum):
    """Status states for document parsing."""
    SUCCESS = "success"
    EMPTY = "empty"
    SCANNED_NEEDS_OCR = "scanned_needs_ocr"
    FAILED = "failed"


class ExtractedPage(BaseModel):
    """Structured text content for an individual page."""
    page_number: int = Field(..., ge=1, description="1-indexed page number")
    text: str = Field(..., description="Extracted plain text for the page")
    character_count: int = Field(..., ge=0, description="Number of characters on this page")
    has_text: bool = Field(..., description="True if printable text was found")


class DocumentSection(BaseModel):
    """Manageable chunk/segment of extracted text suitable for downstream analysis."""
    section_index: int = Field(..., ge=0, description="0-indexed section sequence number")
    start_page: int = Field(..., ge=1, description="Starting page of this section")
    end_page: int = Field(..., ge=1, description="Ending page of this section")
    title: Optional[str] = Field(default=None, description="Inferred or extracted section heading")
    content: str = Field(..., description="Text content within this segment")
    character_count: int = Field(..., ge=0, description="Total characters in section")


class DocumentMetadata(BaseModel):
    """Core metadata describing an uploaded and parsed engineering document."""
    document_id: str = Field(default_factory=generate_uuid)
    project_id: str = Field(..., description="ID of the parent engineering project")
    filename: str = Field(..., description="Original sanitized filename")
    stored_filename: str = Field(..., description="Safe unique storage filename on disk")
    file_type: str = Field(..., description="MIME type or extension (e.g., pdf, txt)")
    file_size: int = Field(..., ge=0, description="File size in bytes")
    upload_timestamp: datetime = Field(default_factory=get_current_utc)
    extraction_status: ExtractionStatus = Field(
        default=ExtractionStatus.SUCCESS,
        description="Outcome of text parsing (success, empty, scanned_needs_ocr, failed)"
    )
    page_count: int = Field(default=0, ge=0, description="Total number of pages processed")
    extracted_text_length: int = Field(default=0, ge=0, description="Total characters extracted")
    extraction_error: Optional[str] = Field(default=None, description="Details if parsing failed or encountered issues")
    requires_ocr: bool = Field(default=False, description="True if scanned PDF detected requiring external OCR")


class DocumentResponse(BaseModel):
    """Public API response returned when uploading or fetching document metadata."""
    document_id: str
    project_id: str
    filename: str
    file_type: str
    file_size: int
    upload_timestamp: datetime
    extraction_status: ExtractionStatus
    page_count: int
    extracted_text_length: int
    extraction_error: Optional[str] = None
    requires_ocr: bool = False
    sections_count: int = 0


class DocumentDetailResponse(DocumentResponse):
    """Full document payload including pages and segmented sections."""
    pages: List[ExtractedPage] = Field(default_factory=list)
    sections: List[DocumentSection] = Field(default_factory=list)
