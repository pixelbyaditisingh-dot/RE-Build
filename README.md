# RE:BUILD - AI-Assisted Industrial Engineering R&D Platform

Backend API built with Python, FastAPI, and Pydantic for accelerating engineering R&D.

---

## Getting Started

### 1. Prerequisites
- Python 3.10+ (Current runtime: Python 3.14+)

### 2. Activate Virtual Environment (Windows)
```powershell
# In the RE-Build root directory:
.\backend\.venv\Scripts\Activate.ps1
```

### 3. Start the FastAPI Server
```powershell
# From the backend directory:
cd backend
python -m uvicorn app.main:app --reload --port 8000
```

### 4. Interactive API Documentation (Swagger)
Open your browser to:
- Swagger UI: [http://localhost:8000/docs](http://localhost:8000/docs)
- OpenAPI JSON: [http://localhost:8000/openapi.json](http://localhost:8000/openapi.json)
- Health Check: [http://localhost:8000/api/health](http://localhost:8000/api/health)

---

## Document Ingestion System (Phase 2)

### Supported File Types
- **PDF Documents** (`.pdf`): Digital PDFs with native extractable text.
- **Text Documents** (`.txt`): Plain text files with UTF-8, Latin-1, or CP1252 encodings.

### Upload Limits
- **Maximum File Size**: 10 MB per file.
- **Enforcement**: Strictly validated on file size, file extension, and binary signature headers (`%PDF-` magic bytes for PDF, null-byte checks for TXT).

### Known Limitations
- **Scanned PDFs / Bitmaps**: Scanned image PDFs without an embedded OCR text layer will be successfully ingested and flagged with `extraction_status: "scanned_needs_ocr"` and `requires_ocr: true`. The backend does not currently execute OCR (such as Tesseract) to avoid heavyweight native C++ binaries. Digital text extraction requires digital text streams.

---

## API Endpoints

### System & Health
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Service health status, Gemini config check, storage type |

### Projects
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/projects` | Create a new engineering project draft |
| `GET` | `/api/projects` | List all engineering projects (newest first) |
| `GET` | `/api/projects/{project_id}` | Retrieve project details by ID |

### Documents
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/documents/upload/{project_id}` | Upload and extract PDF or TXT engineering document |
| `GET` | `/api/documents/{document_id}` | Get document summary metadata by ID |
| `GET` | `/api/documents/{document_id}/text` | Get full text, per-page extraction, and sections |
| `GET` | `/api/projects/{project_id}/documents` | List all documents belonging to a project |
| `DELETE` | `/api/documents/{document_id}` | Delete a document, upload binary, and extracted JSON |

---

## Example Document Requests & JSON Responses

### 1. Upload Document (`POST /api/documents/upload/{project_id}`)
**Request (cURL / multipart-form):**
```bash
curl -X POST "http://localhost:8000/api/documents/upload/your-project-id" \
  -F "file=@specifications.pdf"
```

**Response (`201 Created`):**
```json
{
  "document_id": "a3f5f612-4a89-4d64-9694-5c91f0a2024b",
  "project_id": "your-project-id",
  "filename": "specifications.pdf",
  "file_type": "pdf",
  "file_size": 24580,
  "upload_timestamp": "2026-11-28T18:55:00.000000Z",
  "extraction_status": "success",
  "page_count": 3,
  "extracted_text_length": 4200,
  "extraction_error": null,
  "requires_ocr": false,
  "sections_count": 2
}
```

### 2. Fetch Full Extracted Text & Sections (`GET /api/documents/{document_id}/text`)
**Response (`200 OK`):**
```json
{
  "document_id": "a3f5f612-4a89-4d64-9694-5c91f0a2024b",
  "project_id": "your-project-id",
  "filename": "specifications.pdf",
  "file_type": "pdf",
  "file_size": 24580,
  "upload_timestamp": "2026-11-28T18:55:00.000000Z",
  "extraction_status": "success",
  "page_count": 3,
  "extracted_text_length": 4200,
  "extraction_error": null,
  "requires_ocr": false,
  "sections_count": 2,
  "pages": [
    {
      "page_number": 1,
      "text": "1.0 Hydraulic System Overview...",
      "character_count": 1850,
      "has_text": true
    }
  ],
  "sections": [
    {
      "section_index": 0,
      "start_page": 1,
      "end_page": 2,
      "title": "Section 1 (pp. 1-2)",
      "content": "--- [Page 1] ---\n1.0 Hydraulic System Overview...",
      "character_count": 3200
    }
  ]
}
```
