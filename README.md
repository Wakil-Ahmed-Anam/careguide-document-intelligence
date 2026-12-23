# AI-Powered Document Intelligence System

**Care Guide AI Engineer Assessment — Full-Stack Implementation**

An open-source, 8 GB RAM-friendly document intelligence platform that ingests **PDF (digital & scanned), JPG, PNG, TIFF (multi-frame), XLS, XLSX (multi-sheet), and CSV** invoices, extracts structured JSON and line items, validates financial arithmetic using `Decimal`, cross-verifies **PDF ↔ PDF** and **PDF ↔ Excel/CSV** records, and provides **SQLite FTS5 keyword search**, **FAISS semantic search**, and a **React + Vite** review dashboard.

> **Zero Paid API Keys Required:** Runs 100% locally out of the box using PyMuPDF, Tesseract OCR, pandas/openpyxl, deterministic regex/tabular extraction, SQLite FTS5, and `faiss-cpu` + TF-IDF embeddings. Optional local **Ollama** or OpenAI-compatible LLM extraction is supported via `.env`.

---

## Key Features

- **Multi-Format Ingestion:** PDF (digital + scanned OCR fallback), PNG, JPG, multi-frame TIFF, multi-sheet XLSX/XLS, and CSV.
- **OCR Quality Preprocessing:** EXIF auto-orientation, upscaling for small scans, median denoising, contrast/sharpness enhancement, and adaptive threshold retry for faint scans.
- **AI & Structured Extraction:** Extracts `invoice_number`, `invoice_date`, `supplier_name`, `customer_name`, `subtotal`, `tax`, `total`, `currency`, and `line_items` without inventing missing (`null`) fields.
- **Decimal Financial Validation & Duplicate Detection:** Flags `MISSING_FIELD`, `INVALID_NUMBER`, `NEGATIVE_VALUE`, `TOTAL_MISMATCH`, `LINE_MISMATCH`, `SUBTOTAL_MISMATCH`, `DUPLICATE_INVOICE`, and `DUPLICATE_FILE` (SHA-256).
- **PDF ↔ PDF & PDF ↔ Excel/CSV Cross-Verification (`/cross-verify`):** Automatically reconciles matching invoice numbers across formats and highlights exact field discrepancies.
- **Dual Search Engine:** SQLite **FTS5** keyword filtering + **FAISS (`IndexFlatIP`)** semantic similarity search with relevance scores and text snippets.
- **Audit Trail, Corrections & Retry:** Normalized `invoice_line_items` table, full `processing_history` timeline with JSON diffs, single/bulk retry for failed jobs, and CSV/JSON export.
- **Security Hardening:** Extension allow-list, magic-byte file signature verification, sanitized filenames, `X-Content-Type-Options: nosniff`, and optional constant-time `X-API-Key` auth.

---

## Technology Stack

| Component | Technology |
|---|---|
| **Backend API** | Python 3.12, FastAPI, Uvicorn |
| **Database & Keyword Search** | SQLite (WAL mode + FTS5), SQLAlchemy 2 |
| **Vector / Semantic Search** | `faiss-cpu` (`IndexFlatIP`) + `scikit-learn` TF-IDF (optional `sentence-transformers`) |
| **PDF & OCR** | PyMuPDF (`pymupdf`), Pillow, `pytesseract`, Tesseract OCR 5.4 |
| **Spreadsheets** | `pandas`, `openpyxl`, `xlrd` |
| **Frontend** | React 18, Vite 8, `lucide-react` |
| **Testing & Evaluation** | `pytest`, `httpx` TestClient, synthetic 12-file benchmark |

---

## Installation & Setup (Windows 10 / 11)

### Prerequisites
- Python 3.10+ (tested on Python 3.12)
- Node.js 18+ & npm (tested on Node 26 LTS)
- Tesseract OCR installed (auto-detected in `PATH` or `C:\Program Files\Tesseract-OCR\tesseract.exe`)

### 1. Start Backend (Terminal 1)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

- **Backend API:** http://127.0.0.1:8001
- **Swagger UI:** http://127.0.0.1:8001/docs
- **Health Check:** http://127.0.0.1:8001/health

### 2. Start Frontend (Terminal 2)

```powershell
cd frontend
npm install
npm run dev
```

- **Dashboard UI:** http://localhost:5173 (proxies `/documents`, `/health`, `/stats`, `/search`, `/cross-verify`, and `/export` to `127.0.0.1:8001`).

---

## Automated Tests & Benchmark Evaluation

### Run `pytest` Suite
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
**Measured Result:** **16 passed, 0 failed** in **4.50s**.

### Run 12-File Multi-Format Evaluation
```powershell
cd backend
.\.venv\Scripts\python.exe generate_samples.py
.\.venv\Scripts\python.exe evaluate.py
```
**Measured Result (Synthetic Benchmark):**
- **Documents:** 12 (Digital PDF, Multi-page PDF, Scanned PDF, PNG, Degraded JPG, 2-frame TIFF, Multi-sheet XLSX, Mismatched XLSX, CSVs, Corrupted PDF)
- **Field Exact-Match Accuracy (11 valid docs):** `100.0%` (`88/88` fields)
- **Validation Rule Accuracy:** `100.0%` (`11/11` expected validation outcomes)
- **Success / Failure Rate:** `91.67%` succeeded / `8.33%` failed (expected failure on corrupted PDF)
- **Avg Processing Time:** `156.37 ms/doc` (`1876.49 ms` total)

See [`docs/EVALUATION_REPORT.md`](docs/EVALUATION_REPORT.md) and [`docs/EVALUATION_RESULTS.json`](docs/EVALUATION_RESULTS.json) for full details.

---

## Documentation Index
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — System architecture diagram, ER database schema, engineering tradeoffs, and API reference
- [`docs/EVALUATION_REPORT.md`](docs/EVALUATION_REPORT.md) — Actual measured test & benchmark evaluation report
- [`docs/AI_DISCLOSURE.md`](docs/AI_DISCLOSURE.md) — Attribution, license status notice, and AI assistance disclosure
- [`docs/WALKTHROUGH_SCRIPT.md`](docs/WALKTHROUGH_SCRIPT.md) — 3–4 minute screen-recording demo script
- [`docs/HANDOFF_PROMPT.md`](docs/HANDOFF_PROMPT.md) — Copy-paste prompt for handing off remaining tasks to another AI

---

## Submission Checklist
- [x] Multi-format document ingestion (PDF, JPG, PNG, TIFF, XLS, XLSX, CSV)
- [x] OCR preprocessing for scanned PDFs and low-quality images
- [x] Structured JSON & line-item extraction with `null` preservation
- [x] `Decimal` financial validation, duplicate detection, and PDF↔Excel cross-verification
- [x] FastAPI REST API with background processing, retry, history, and export
- [x] SQLite WAL + FTS5 keyword search + FAISS semantic search
- [x] Responsive React dashboard with tabbed Inspector & Cross-Verify view
- [x] Automated `pytest` suite (16/16 passing) & 12-file evaluation report
- [x] Architecture diagram, ER schema, AI disclosure, and walkthrough script
- [ ] Add `LICENSE` / confirm upstream repo permission (`shafinSI/careguide-document-intelligence`)
- [ ] Record 3–4 minute screen walkthrough video
- [ ] Submit repo, CV, portfolio, and references via Google Form
