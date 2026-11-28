<div align="center">

# 🗂️ DocuFlow AI

### AI-Powered Document Intake, Extraction & Workflow Automation Platform

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.162-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?style=flat-square&logo=postgresql&logoColor=white)](https://postgresql.org)
[![Ollama](https://img.shields.io/badge/Ollama-Local%20AI-black?style=flat-square)](https://ollama.com)
[![Celery](https://img.shields.io/badge/Celery-5.6-37814A?style=flat-square&logo=celery&logoColor=white)](https://docs.celeryq.dev)
[![Redis](https://img.shields.io/badge/Redis-7-DC382D?style=flat-square&logo=redis&logoColor=white)](https://redis.io)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)](https://docker.com)
[![License](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)](LICENSE)

**Self-hosted · Privacy-first · No per-page cloud cost · Runs entirely on your infrastructure**

[Features](#-features) · [Architecture](#-architecture) · [Quick Start](#-quick-start) · [API Reference](#-api-reference) · [Roadmap](#-roadmap)

</div>

---

## 🧠 What is DocuFlow AI?

Most businesses drown in paperwork. Invoices, purchase orders, contracts, resumes, and forms arrive every day — and employees spend hours manually opening, reading, extracting, validating, and routing information into internal systems.

**DocuFlow AI eliminates that.**

Upload a document. The system reads it, identifies its type, extracts structured data using a local AI model, validates the result, and routes it through the appropriate workflow — automatically.

When the AI is uncertain or data is missing, the document enters a **human review queue** instead of silently failing.

> **The key difference from cloud OCR tools (AWS Textract, Google Document AI):**  
> DocuFlow AI runs entirely on your own infrastructure. No document ever leaves your servers. No per-page pricing. Full control.

---

## 🔥 Why Build This?

| Problem | DocuFlow AI Solution |
|---|---|
| Manual document processing wastes hundreds of hours/month | Automated extraction pipeline processes documents in seconds |
| Cloud AI tools send sensitive documents to third-party servers | Local-first AI with Ollama — data never leaves your infrastructure |
| AWS Textract / Google Document AI cost \$0.01–\$0.05 per page | Self-hosted flat cost — process millions of pages for free |
| Extraction tools have no built-in workflow routing | Automatic document routing based on type and content |
| No human fallback when AI is uncertain | Human-in-the-loop review queue for low-confidence extractions |
| Black-box cloud tools are not customisable | User-defined extraction schemas per document type |

---

## ✨ Features

### 📥 Document Intake
- Upload PDF, DOCX, and image documents (JPG, PNG)
- Server-side MIME type validation (not just extension checking)
- Configurable file size limits
- Duplicate detection via content hashing
- Unique document ID generation

### 🔍 OCR & Text Extraction Pipeline
- **Digital PDFs** → `pdfplumber` (preserves tables and layout)
- **Scanned PDFs / image PDFs** → `pytesseract` + Tesseract OCR
- **Word documents** → `python-docx`
- **Images** → `pytesseract` / `easyocr`
- Automatic detection of document type (text-based vs. scanned)

### 🤖 AI-Powered Field Extraction
- Local LLM via **Ollama** (no cloud, no API keys, no data leakage)
- Schema-constrained JSON output mode — structured extraction every time
- Document type identification (invoice, resume, contract, purchase order, etc.)
- Per-field confidence scoring (0.0 – 1.0)
- Automatic fallback to human review queue on low confidence

### ✅ Data Validation
- Pydantic v2 schema validation for all extracted data
- Mandatory field checking per document type
- Type coercion and format validation (dates, amounts, emails)
- Detailed validation error reporting

### 👤 Human-in-the-Loop Review
- Review queue for uncertain or invalid extractions
- Side-by-side original document and extracted data view
- Field-level correction by reviewers
- Approve / reject workflow with comments
- Full audit trail of all human changes

### ⚙️ Async Background Processing
- **Celery** task queue for non-blocking document processing
- **Redis** as message broker and result backend
- Automatic retry on failure (up to 3 attempts with exponential backoff)
- Idempotent task design — safe to retry without double-processing
- Real-time status tracking (pending → processing → done / review)

### 🔁 Workflow Automation
- Automatic document routing based on type (invoices → finance, resumes → HR)
- Webhook outbound integration — POST extraction results to any endpoint
- Processing event hooks for external system integration

### 🛡️ Security
- JWT authentication with role-based access control
- Rate limiting on upload endpoints
- Path traversal protection on file storage
- Secure filename sanitisation

### 🗄️ Database & Storage
- **PostgreSQL** for all persistent data (SQLAlchemy async ORM)
- **Alembic** database migrations with full history
- Structured audit log table for all state changes
- File storage abstraction (local disk → MinIO / S3-compatible in production)

---

## 🏗️ Architecture

```
                          ┌─────────────────────────────────────────┐
                          │              CLIENT / USER               │
                          │   (Browser, API, Postman, Integration)  │
                          └──────────────────┬──────────────────────┘
                                             │ HTTPS
                          ┌──────────────────▼──────────────────────┐
                          │           FastAPI Application            │
                          │                                          │
                          │  ┌──────────┐  ┌──────────┐  ┌───────┐ │
                          │  │ /upload  │  │/documents│  │/review│ │
                          │  └────┬─────┘  └──────────┘  └───────┘ │
                          └───────┼─────────────────────────────────┘
                                  │ enqueue task
              ┌───────────────────▼──────────────────────┐
              │                  Redis                    │
              │           (Message Broker)                │
              └───────────────────┬──────────────────────┘
                                  │ consume
              ┌───────────────────▼──────────────────────┐
              │              Celery Worker               │
              │                                          │
              │  1. Receive document                     │
              │  2. Detect type (PDF/DOCX/image)         │
              │  3. OCR / text extraction                │
              │  4. Send text to Ollama                  │
              │  5. Validate JSON output (Pydantic)      │
              │  6. Score confidence                     │
              │  7. Route: store OR human review         │
              └──────┬───────────────────┬───────────────┘
                     │                   │
         ┌───────────▼──────┐   ┌────────▼────────────┐
         │     Ollama        │   │     PostgreSQL       │
         │  (Local LLM)      │   │  (Persistent Store) │
         │  llama3.2/mistral │   │  Documents, Results │
         │  JSON mode        │   │  Review Queue       │
         └───────────────────┘   │  Audit Logs         │
                                 └─────────────────────┘
```

### Document Processing Pipeline

```
Upload
  │
  ▼
File Validation ──[invalid]──► 400 Error
  │
  ▼
Duplicate Check ──[exists]───► Return existing document ID
  │
  ▼
Store File + Create DB Record (status: pending)
  │
  ▼
Enqueue Celery Task
  │
  ▼
OCR / Text Extraction
  ├── Digital PDF   → pdfplumber
  ├── Scanned PDF   → pytesseract
  ├── DOCX          → python-docx
  └── Image         → pytesseract / easyocr
  │
  ▼
Identify Document Type (Ollama)
  │
  ▼
Extract Structured Fields (Ollama — JSON mode)
  │
  ▼
Pydantic Schema Validation
  ├── Valid + High Confidence  → status: completed ──► Webhook / Routing
  ├── Valid + Low Confidence   → status: review ────► Human Review Queue
  └── Invalid / Failed        → status: review ────► Human Review Queue
```

---

## 🛠️ Technology Stack

| Layer | Technology | Version | Purpose |
|---|---|---|---|
| **Web Framework** | FastAPI | 0.162 | Async REST API, OpenAPI docs |
| **Language** | Python | 3.12 | Core runtime |
| **Database** | PostgreSQL | 16 | Persistent storage |
| **ORM** | SQLAlchemy | 2.1 | Async database access |
| **Migrations** | Alembic | 1.20 | Schema version control |
| **Validation** | Pydantic v2 | 2.14 | Data validation and settings |
| **AI / LLM** | Ollama | Latest | Local LLM inference |
| **OCR** | Tesseract + pytesseract | — | Scanned document extraction |
| **PDF Parsing** | pdfplumber / pypdf | — | Digital PDF text extraction |
| **Task Queue** | Celery | 5.6 | Async background processing |
| **Message Broker** | Redis | 7 | Task broker + result backend |
| **Auth** | PyJWT + pwdlib | — | JWT + password hashing |
| **HTTP Client** | httpx | 0.28 | Async Ollama API calls |
| **File Uploads** | python-multipart | — | Multipart form data |
| **Async File I/O** | aiofiles | 25.1 | Non-blocking file operations |
| **Config** | pydantic-settings | 2.16 | Environment-based config |
| **Containerisation** | Docker + Compose | — | Full stack deployment |
| **Testing** | Pytest + httpx | — | Unit and integration tests |

---

## 🚀 Quick Start

### Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) installed and running
- [Ollama](https://ollama.com) installed (for local development without Docker)
- Git

### 1. Clone the Repository

```bash
git clone https://github.com/yourusername/docuflow-ai.git
cd docuflow-ai
```

### 2. Configure Environment

```bash
cp .env.example .env
```

Edit `.env` and set a strong `SECRET_KEY`:

```env
SECRET_KEY=your-very-long-random-secret-key-here
DEBUG=true
```

### 3. Start the Full Stack

```bash
docker compose up --build
```

This starts:
- **FastAPI app** on `http://localhost:8000`
- **PostgreSQL** on `localhost:5432`
- **Redis** on `localhost:6379`
- **Ollama** on `http://localhost:11434`

### 4. Pull an AI Model

```bash
# Pull the recommended extraction model
docker exec -it docuflow_ollama ollama pull llama3.2

# Or a lighter model for faster processing
docker exec -it docuflow_ollama ollama pull phi3:mini
```

### 5. Verify Everything is Running

```bash
curl http://localhost:8000/health
# → {"status": "healthy", "version": "1.0.0"}
```

### 6. Open the API Docs

```
http://localhost:8000/docs      ← Swagger UI (interactive)
http://localhost:8000/redoc     ← ReDoc (clean reference)
```

---

## 💻 Local Development (Without Docker)

```bash
# Create virtual environment
python -m venv venv
.\venv\Scripts\activate        # Windows
source venv/bin/activate       # Linux / macOS

# Install dependencies
pip install -r requirement.txt

# Start the app (with auto-reload)
uvicorn app.main:app --reload --port 8000

# Start Celery worker (separate terminal)
celery -A app.worker worker --loglevel=info
```

---

## 📁 Project Structure

```
docuflow-ai/
│
├── app/
│   ├── main.py                  # FastAPI application entry point
│   ├── config.py                # Pydantic Settings (env-based config)
│   ├── database.py              # SQLAlchemy async engine + session
│   ├── worker.py                # Celery app + task definitions
│   │
│   ├── models/                  # SQLAlchemy ORM models
│   │   ├── document.py          # Document, ExtractionResult, AuditLog
│   │   └── user.py              # User, Role
│   │
│   ├── schemas/                 # Pydantic request/response schemas
│   │   ├── document.py          # DocumentUpload, DocumentResponse
│   │   ├── extraction.py        # InvoiceSchema, ResumeSchema, etc.
│   │   └── review.py            # ReviewSubmission, ReviewResponse
│   │
│   ├── routers/                 # FastAPI route handlers
│   │   ├── documents.py         # Upload, status, list endpoints
│   │   ├── review.py            # Human review queue endpoints
│   │   └── auth.py              # Login, register, token refresh
│   │
│   ├── services/                # Business logic layer
│   │   ├── ocr.py               # OCR + text extraction pipeline
│   │   ├── ollama.py            # Ollama API client + extraction
│   │   ├── validator.py         # Pydantic extraction validation
│   │   └── storage.py           # File storage abstraction
│   │
│   └── core/                    # Cross-cutting concerns
│       ├── security.py          # JWT creation + verification
│       ├── exceptions.py        # Custom exception handlers
│       └── logging.py           # Structured logging config
│
├── alembic/                     # Database migration scripts
│   ├── versions/
│   └── env.py
│
├── tests/
│   ├── unit/
│   └── integration/
│
├── samples/                     # Sample documents for testing
│   ├── invoice_sample.pdf
│   ├── resume_sample.docx
│   └── purchase_order_sample.pdf
│
├── docker-compose.yml           # Full stack definition
├── Dockerfile                   # Application image
├── requirement.txt              # Python dependencies
├── .env.example                 # Environment variable template
├── alembic.ini                  # Alembic configuration
└── README.md
```

---

## 🔌 API Reference

### Document Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/documents/upload` | Upload a document for processing |
| `GET` | `/documents` | List all documents (paginated) |
| `GET` | `/documents/{id}` | Get document + extraction status |
| `GET` | `/documents/{id}/extraction` | Get full extracted data |
| `DELETE` | `/documents/{id}` | Delete a document |

### Review Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/review/queue` | List documents awaiting human review |
| `GET` | `/review/{id}` | Get document review details |
| `PATCH` | `/review/{id}` | Submit corrected extraction data |
| `POST` | `/review/{id}/approve` | Approve extraction result |
| `POST` | `/review/{id}/reject` | Reject document |

### Auth Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/auth/register` | Create a new user account |
| `POST` | `/auth/login` | Obtain JWT access token |
| `POST` | `/auth/refresh` | Refresh access token |

### System Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Application health check |
| `GET` | `/health/db` | Database connectivity check |
| `GET` | `/health/ollama` | Ollama model availability check |
| `GET` | `/docs` | Swagger UI (interactive API docs) |

### Example: Upload a Document

```bash
curl -X POST http://localhost:8000/documents/upload \
  -H "Authorization: Bearer <your-jwt-token>" \
  -F "file=@invoice.pdf" \
  -F "document_type=invoice"
```

```json
{
  "document_id": "d3f8a1b2-...",
  "filename": "invoice.pdf",
  "status": "pending",
  "created_at": "2026-11-03T17:30:00Z",
  "message": "Document queued for processing"
}
```

### Example: Get Extraction Result

```bash
curl http://localhost:8000/documents/d3f8a1b2-.../extraction \
  -H "Authorization: Bearer <your-jwt-token>"
```

```json
{
  "document_id": "d3f8a1b2-...",
  "status": "completed",
  "document_type": "invoice",
  "confidence": 0.94,
  "extracted_data": {
    "vendor_name": "Acme Corp",
    "invoice_number": "INV-2026-00842",
    "invoice_date": "2026-10-28",
    "due_date": "2026-11-28",
    "total_amount": 4250.00,
    "currency": "USD",
    "line_items": [
      { "description": "Software License", "quantity": 5, "unit_price": 850.00 }
    ]
  },
  "validation_errors": [],
  "requires_review": false
}
```

---

## ⚙️ Configuration

All configuration is environment-variable driven. Copy `.env.example` to `.env` and set:

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://...` | PostgreSQL connection string |
| `REDIS_URL` | `redis://redis:6379/0` | Redis connection URL |
| `OLLAMA_BASE_URL` | `http://ollama:11434` | Ollama API base URL |
| `OLLAMA_MODEL` | `llama3.2` | Model to use for extraction |
| `SECRET_KEY` | *(required)* | JWT signing secret — use a long random string |
| `DEBUG` | `false` | Enable debug mode and auto-reload |
| `MAX_UPLOAD_SIZE_MB` | `20` | Maximum file upload size in MB |
| `ALLOWED_EXTENSIONS` | `pdf,docx,jpg,png` | Accepted file types |
| `CONFIDENCE_THRESHOLD` | `0.80` | Below this score → human review queue |
| `CELERY_MAX_RETRIES` | `3` | Max task retry attempts |

---

## 🤖 Supported Document Types

| Document Type | Extracted Fields |
|---|---|
| **Invoice** | Vendor, invoice number, date, due date, line items, total, tax, currency |
| **Resume / CV** | Name, contact info, skills, experience, education, certifications |
| **Purchase Order** | PO number, buyer, seller, items, quantities, prices, delivery date |
| **Contract** | Parties, effective date, terms, obligations, signatures |
| **Receipt** | Merchant, date, items, total, payment method |

> Custom document types and extraction schemas can be configured per deployment.

---

## 🧪 Running Tests

```bash
# Run all tests
pytest

# Run with coverage report
pytest --cov=app --cov-report=html

# Run integration tests only
pytest tests/integration/ -v

# Run a specific test
pytest tests/integration/test_upload.py::test_upload_invoice -v
```

---

## 🐳 Docker Services

| Service | Container Name | Port | Description |
|---|---|---|---|
| FastAPI App | `docuflow_app` | `8000` | Main application |
| PostgreSQL | `docuflow_postgres` | `5432` | Database |
| Redis | `docuflow_redis` | `6379` | Message broker |
| Ollama | `docuflow_ollama` | `11434` | Local AI model server |

### Useful Docker Commands

```bash
# Start all services
docker compose up --build

# Start in background
docker compose up -d

# View logs
docker compose logs -f app

# Run database migrations
docker compose exec app alembic upgrade head

# Open a database shell
docker compose exec postgres psql -U docuflow -d docuflow_db

# Pull a different Ollama model
docker exec -it docuflow_ollama ollama pull mistral

# Stop and remove everything
docker compose down -v
```

---

## 🗺️ Roadmap

### ✅ Phase 1 — Foundation
- [x] Project scaffolding and Docker Compose setup
- [x] FastAPI application entry point
- [x] Dependency management (requirement.txt)
- [ ] Pydantic Settings config module
- [ ] SQLAlchemy async database setup
- [ ] Alembic migrations
- [ ] Database models (Document, ExtractionResult, AuditLog)

### 🔄 Phase 2 — Core Pipeline *(in progress)*
- [ ] Document upload API with file validation
- [ ] OCR text extraction (pdfplumber, pytesseract, python-docx)
- [ ] Ollama integration with JSON mode
- [ ] Pydantic extraction schema validation
- [ ] Confidence scoring
- [ ] End-to-end pipeline test with real documents

### 🔜 Phase 3 — Async Processing
- [ ] Celery worker configuration
- [ ] Redis broker integration
- [ ] Retry logic with exponential backoff
- [ ] Processing status tracking and polling endpoint

### 🔜 Phase 4 — Human Review
- [ ] Review queue API
- [ ] Human correction endpoints
- [ ] Audit logging
- [ ] JWT authentication and role-based access

### 🔜 Phase 5 — Production Hardening
- [ ] Rate limiting
- [ ] Structured logging with request tracing
- [ ] Webhook outbound integration
- [ ] Integration tests with sample documents
- [ ] Performance benchmarking
- [ ] Deployment guide

---

## 🔐 Security Considerations

- **File validation**: MIME type is checked server-side, not just file extension
- **Path traversal**: User-supplied filenames are never used directly on disk
- **JWT auth**: Tokens are short-lived; refresh tokens are stored securely
- **SQL injection**: All database queries go through SQLAlchemy ORM — no raw string queries
- **Rate limiting**: Upload endpoints are rate-limited per IP and per user
- **Secret management**: All secrets are loaded from environment — never hardcoded

---

## 📊 Scalability Notes

| Concern | Current Design | Scale-Up Path |
|---|---|---|
| **Ollama throughput** | Single instance, sequential | Multiple Ollama containers behind load balancer |
| **Celery workers** | Single worker | Horizontal scaling — add more worker containers |
| **File storage** | Local disk volume | Swap to MinIO (self-hosted S3) or AWS S3 |
| **Database connections** | asyncpg connection pool | PgBouncer for connection pooling at scale |
| **API throughput** | Single FastAPI instance | Multiple app containers behind Nginx |

---

## 🤝 Contributing

Contributions are welcome! Please read the contributing guidelines before opening a pull request.

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/your-feature`)
3. Make your changes with tests
4. Ensure all tests pass (`pytest`)
5. Submit a pull request

---

## 📄 License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.

---

## 👤 Author

Built by **[Your Name]** as a portfolio project demonstrating:
- Production-grade FastAPI backend architecture
- Local AI integration with Ollama
- Asynchronous document processing pipelines
- Human-in-the-loop AI validation workflows
- Docker-native deployment

> 📫 [your.email@example.com](mailto:your.email@example.com) · [LinkedIn](https://linkedin.com/in/yourprofile) · [Portfolio](https://yoursite.com)

---

<div align="center">

**⭐ If this project helped you, please give it a star!**

*DocuFlow AI — Eliminate manual document processing. Run everything locally.*

</div>
