# System Architecture & Database Schema

## High-Level Architecture

```mermaid
flowchart TD
    U[React + Vite Dashboard] -->|REST / HTTP| API[FastAPI Backend v2.0]
    API -->|Stream + Magic-Byte Check| FS[(Local File Storage)]
    API -->|WAL Mode| DB[(SQLite + FTS5)]
    API -->|Bounded ThreadPoolExecutor max_workers=2| PROC[Document Processor Pipeline]

    subgraph PROC [Processing & AI Pipeline]
        direction TB
        P1["PDF (PyMuPDF page-by-page)"] --> OCR_CHK{Text length < 25?}
        OCR_CHK -->|Yes - Scanned| PRE[PIL Preprocessing: Upscale, Denoise, Contrast, Threshold]
        PRE --> TESS[Tesseract OCR]
        OCR_CHK -->|No - Digital| TXT[Extracted Text]
        TESS --> TXT
        P2["Images (PNG/JPG/TIFF multi-frame)"] --> PRE
        P3["Spreadsheets (XLSX/XLS/CSV all columns)"] --> TAB[Structured Table Parser]
        TAB --> TXT
        TXT --> EXT["Extractor (Tabular + Heuristic Regex / Optional Ollama or LLM API)"]
        EXT --> VAL["Decimal Financial Validator & Duplicate Detector"]
    end

    VAL -->|Persist + Audit| DB
    VAL -->|Sync Line Items| DB
    DB -->|FTS5 Keyword Index| API
    DB -->|L2-Normalized TF-IDF Vectors| FAISS[(FAISS IndexFlatIP)]
    FAISS -->|Semantic Search| API
    DB -->|PDF↔PDF & PDF↔Excel Reconciliation| CV[Cross-Verification Engine]
    CV --> API
```

## Database Schema (SQLite Default, PostgreSQL-Compatible)

```mermaid
erDiagram
    DOCUMENTS ||--o{ INVOICE_LINE_ITEMS : contains
    DOCUMENTS ||--o{ PROCESSING_HISTORY : logs

    DOCUMENTS {
        TEXT id PK "UUID"
        TEXT filename "Sanitized basename"
        TEXT file_type "pdf | image | excel | csv"
        INTEGER file_size_bytes
        TEXT sha256 "Indexed content hash"
        TEXT status "queued | processing | completed | review | failed"
        REAL progress "0.0 - 100.0"
        INTEGER page_count
        INTEGER pages_processed
        INTEGER sheet_count
        INTEGER is_scanned "0 or 1"
        INTEGER ocr_pages
        TEXT extraction_method "tabular | heuristic | ollama | llm_api"
        TEXT duplicate_of "Nullable reference"
        TEXT created_at "UTC ISO-8601"
        TEXT updated_at "UTC ISO-8601"
        TEXT extracted_text
        TEXT data_json "Structured invoice JSON"
        TEXT issues_json "Validation findings JSON"
        TEXT confidence_json "Per-field confidence"
        TEXT error
        REAL duration_ms
        INTEGER attempts
    }

    INVOICE_LINE_ITEMS {
        INTEGER id PK "Auto-increment"
        TEXT document_id FK "ON DELETE CASCADE"
        INTEGER line_index
        TEXT description
        REAL quantity
        REAL unit_price
        REAL amount
        TEXT currency
    }

    PROCESSING_HISTORY {
        INTEGER id PK "Auto-increment"
        TEXT document_id FK "ON DELETE CASCADE"
        TEXT timestamp "UTC ISO-8601"
        TEXT event "queued | processing | completed | review | failed | manual_correction | requeued"
        TEXT detail "JSON metadata or field diff"
    }
```

In addition, when running on SQLite with FTS5 enabled:
- **`documents_fts`** (virtual FTS5 table) indexes `filename`, `extracted_text`, and `data_json` for fast prefix/keyword filtering.
- **`storage/faiss.index`** persists the `faiss.IndexFlatIP` vector index built from normalized TF-IDF bigram vectors (or optional `sentence-transformers` embeddings when `EMBEDDING_PROVIDER=sentence_transformers`).

## Engineering Decisions & Tradeoffs (8 GB RAM, Open-Source First)

| Decision | Choice | Rationale & Production Alternative |
|---|---|---|
| **Database** | SQLite (WAL mode + FTS5) | Zero-setup, single-file, low RAM; PostgreSQL + pgvector recommended for multi-node production. |
| **Vector Search** | `faiss-cpu` (`IndexFlatIP`) + `scikit-learn` TF-IDF | Real FAISS vector similarity with ~20 MB RAM and zero paid APIs or 2 GB PyTorch model download. Optional `sentence-transformers` supported via env flag. |
| **Background Workers** | Bounded `ThreadPoolExecutor(max_workers=2)` | Prevents concurrent OCR spikes from exhausting 8 GB RAM while keeping API responsive. Use Celery/BullMQ + Redis for durable distributed queues. |
| **Large PDFs (1000+ pages)** | Page-by-page iteration, immediate pixmap cleanup, `gc.collect()` every 25 pages, throttled DB progress updates | Keeps memory flat instead of rendering all pages simultaneously. Production should split large PDFs into durable page-batch checkpoints. |
| **Financial Arithmetic** | Python `Decimal` (`±0.02` tolerance) | Eliminates binary floating-point rounding bugs in invoice totals and line-item checks. |
| **AI Extraction** | Deterministic tabular + regex by default; optional free local **Ollama** or OpenAI-compatible API | Guarantees zero required API costs and strict `null` handling without hallucination. |
| **Security** | Extension allow-list, magic-byte validation, SHA-256 hashing, sanitized filenames, `X-Content-Type-Options: nosniff`, optional constant-time `X-API-Key`, prompt-injection system guard | Production deployments must add malware scanning, RBAC/auth, TLS, rate limiting, and tenant isolation. |

## REST API Surface

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | System status (Tesseract, FAISS, FTS5, extraction engine) |
| `GET` | `/stats` | Aggregated counts, success rate, avg duration, currency totals, cross-verify summary |
| `POST` | `/documents` | Multi-file upload (max 20 files, 25 MB each, magic-byte verified) |
| `GET` | `/documents` | List & filter (`q`, `status`, `file_type`, `has_issues`, `limit`, `offset`) |
| `GET` | `/documents/{id}` | Full document record, confidence metadata, text preview, and audit history |
| `GET` | `/documents/{id}/file` | Safe inline preview / download of original uploaded file |
| `GET` | `/documents/{id}/history` | Chronological processing & correction audit log |
| `PATCH` | `/documents/{id}` | Manual correction (re-validates, syncs line items/FTS5/FAISS, logs JSON diff) |
| `DELETE` | `/documents/{id}` | Delete document, stored file, line items, history, and FTS5 entry |
| `POST` | `/documents/{id}/retry` | Retry failed job (`?force=true` reprocesses any document) |
| `POST` | `/documents/retry-failed` | Bulk retry all failed jobs |
| `GET` | `/search/semantic` | FAISS cosine-similarity search with scores and text snippets |
| `GET` | `/cross-verify` | PDF↔PDF and PDF↔Excel/CSV discrepancy matrix |
| `GET` | `/export/csv` | Download all extracted invoices as CSV |
| `GET` | `/export/json` | Download all extracted invoices as JSON |
