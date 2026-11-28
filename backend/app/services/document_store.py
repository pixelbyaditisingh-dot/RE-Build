import json
import logging
import re
from pathlib import Path
from typing import Dict, List, Optional
from uuid import uuid4

from app.config import settings
from app.models.document import (
    DocumentDetailResponse,
    DocumentMetadata,
    DocumentResponse,
    DocumentSection,
    ExtractedPage,
    ExtractionStatus,
)

logger = logging.getLogger(__name__)


def sanitize_filename(filename: str) -> str:
    """Sanitizes user-provided filename to prevent path traversal and shell injection."""
    # Strip any directory path components
    base = Path(filename).name
    # Keep only alphanumeric, hyphen, underscore, and dot
    clean = re.sub(r"[^a-zA-Z0-9_\-\.]", "_", base)
    # Remove leading dots to avoid hidden files
    clean = clean.lstrip(".")
    return clean or "document"


class DocumentStore:
    """Manages file storage and JSON metadata persistence for uploaded engineering documents."""

    def __init__(
        self,
        uploads_dir: Optional[Path] = None,
        metadata_file: Optional[Path] = None,
        extracted_dir: Optional[Path] = None,
    ):
        self.uploads_dir = uploads_dir or (settings.DATA_DIR / "uploads")
        self.metadata_file = metadata_file or (settings.DATA_DIR / "documents.json")
        self.extracted_dir = extracted_dir or (settings.DATA_DIR / "extracted")
        self._ensure_storage_ready()

    def _ensure_storage_ready(self) -> None:
        """Ensures that all storage directories and the documents.json file exist."""
        try:
            self.uploads_dir.mkdir(parents=True, exist_ok=True)
            self.extracted_dir.mkdir(parents=True, exist_ok=True)
            self.metadata_file.parent.mkdir(parents=True, exist_ok=True)

            if not self.metadata_file.exists():
                self._save_raw({})
            else:
                with open(self.metadata_file, "r", encoding="utf-8") as f:
                    content = f.read().strip()
                    if not content:
                        self._save_raw({})
                    else:
                        data = json.loads(content)
                        if not isinstance(data, dict):
                            logger.warning("Corrupted documents.json detected; resetting.")
                            self._save_raw({})
        except Exception as e:
            logger.error(f"Error initializing DocumentStore: {e}")
            self._save_raw({})

    def _load_raw(self) -> Dict[str, dict]:
        """Reads raw document metadata dictionaries from JSON."""
        try:
            with open(self.metadata_file, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if not content:
                    return {}
                return json.loads(content)
        except Exception as e:
            logger.error(f"Failed to read documents store: {e}")
            return {}

    def _save_raw(self, data: Dict[str, dict]) -> None:
        """Writes dictionary to documents.json atomically."""
        temp_path = self.metadata_file.with_suffix(".tmp")
        try:
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, default=str)
            temp_path.replace(self.metadata_file)
        except Exception as e:
            logger.error(f"Failed to persist documents metadata: {e}")
            if temp_path.exists():
                temp_path.unlink()
            raise e

    def save_upload_file(self, raw_bytes: bytes, original_filename: str) -> Tuple_Path_StoredFilename:
        """Saves binary file safely to uploads directory, avoiding collisions."""
        clean_name = sanitize_filename(original_filename)
        unique_prefix = uuid4().hex[:8]
        stored_filename = f"{unique_prefix}_{clean_name}"
        destination = self.uploads_dir / stored_filename

        with open(destination, "wb") as f:
            f.write(raw_bytes)

        return destination, stored_filename

    def save_extracted_content(
        self,
        document_id: str,
        pages: List[ExtractedPage],
        sections: List[DocumentSection],
    ) -> None:
        """Saves detailed extracted pages and sections in an individual JSON file."""
        extracted_file = self.extracted_dir / f"{document_id}.json"
        payload = {
            "document_id": document_id,
            "pages": [p.model_dump(mode="json") for p in pages],
            "sections": [s.model_dump(mode="json") for s in sections],
        }
        temp_path = extracted_file.with_suffix(".tmp")
        try:
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            temp_path.replace(extracted_file)
        except Exception as e:
            logger.error(f"Failed to save extracted text for document {document_id}: {e}")
            if temp_path.exists():
                temp_path.unlink()

    def load_extracted_content(
        self, document_id: str
    ) -> Tuple_Pages_Sections:
        """Loads detailed extracted pages and sections from disk."""
        extracted_file = self.extracted_dir / f"{document_id}.json"
        if not extracted_file.exists():
            return [], []

        try:
            with open(extracted_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                pages = [ExtractedPage(**p) for p in data.get("pages", [])]
                sections = [DocumentSection(**s) for s in data.get("sections", [])]
                return pages, sections
        except Exception as e:
            logger.error(f"Error loading extracted content for {document_id}: {e}")
            return [], []

    def record_document(
        self,
        metadata: DocumentMetadata,
        sections_count: int = 0,
    ) -> DocumentResponse:
        """Stores document metadata in the central registry."""
        raw_data = self._load_raw()
        doc_dict = metadata.model_dump(mode="json")
        doc_dict["sections_count"] = sections_count
        raw_data[metadata.document_id] = doc_dict
        self._save_raw(raw_data)

        return DocumentResponse(
            document_id=metadata.document_id,
            project_id=metadata.project_id,
            filename=metadata.filename,
            file_type=metadata.file_type,
            file_size=metadata.file_size,
            upload_timestamp=metadata.upload_timestamp,
            extraction_status=metadata.extraction_status,
            page_count=metadata.page_count,
            extracted_text_length=metadata.extracted_text_length,
            extraction_error=metadata.extraction_error,
            requires_ocr=metadata.requires_ocr,
            sections_count=sections_count,
        )

    def get_document_metadata(self, document_id: str) -> Optional[DocumentResponse]:
        """Retrieves summary metadata for a document."""
        raw_data = self._load_raw()
        item = raw_data.get(document_id)
        if not item:
            return None
        return DocumentResponse(**item)

    def get_document_detail(self, document_id: str) -> Optional[DocumentDetailResponse]:
        """Retrieves full document record including pages and sections."""
        meta = self.get_document_metadata(document_id)
        if not meta:
            return None

        pages, sections = self.load_extracted_content(document_id)
        return DocumentDetailResponse(
            **meta.model_dump(),
            pages=pages,
            sections=sections,
        )

    def list_by_project(self, project_id: str) -> List[DocumentResponse]:
        """Returns all documents associated with a specific project."""
        raw_data = self._load_raw()
        docs = []
        for item in raw_data.values():
            if item.get("project_id") == project_id:
                docs.append(DocumentResponse(**item))
        docs.sort(key=lambda d: d.upload_timestamp, reverse=True)
        return docs

    def delete_document(self, document_id: str) -> bool:
        """Deletes document record, binary file, and extracted JSON."""
        raw_data = self._load_raw()
        item = raw_data.pop(document_id, None)
        if not item:
            return False

        self._save_raw(raw_data)

        # Remove raw binary file
        stored_filename = item.get("stored_filename")
        if stored_filename:
            bin_path = self.uploads_dir / stored_filename
            if bin_path.exists():
                try:
                    bin_path.unlink()
                except Exception as e:
                    logger.warning(f"Failed to delete binary upload {bin_path}: {e}")

        # Remove extracted JSON file
        extracted_path = self.extracted_dir / f"{document_id}.json"
        if extracted_path.exists():
            try:
                extracted_path.unlink()
            except Exception as e:
                logger.warning(f"Failed to delete extracted file {extracted_path}: {e}")

        return True


# Helper typing aliases
from typing import Tuple
Tuple_Path_StoredFilename = Tuple[Path, str]
Tuple_Pages_Sections = Tuple[List[ExtractedPage], List[DocumentSection]]

document_store = DocumentStore()
