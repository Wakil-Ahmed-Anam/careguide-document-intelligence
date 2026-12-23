# Screen-Recording Walkthrough Script (3–4 Minutes)

Use OBS Studio, Windows Game Bar (`Win + G`), or Loom to record a crisp 1080p walkthrough with voiceover.

## Pre-Recording Setup (1 minute before recording)
1. Terminal 1: Start FastAPI backend:
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
   ```
2. Terminal 2: Start React frontend:
   ```powershell
   cd frontend
   npm run dev
   ```
3. Open Chrome tabs:
   - Tab 1: `http://localhost:5173` (Care Guide Dashboard)
   - Tab 2: `http://127.0.0.1:8001/docs` (FastAPI Swagger OpenAPI)
4. Keep `samples/benchmark/` folder ready in File Explorer for drag-and-drop.

---

## Script Outline

### 0:00 – 0:25 | Intro & Problem Statement
- Show **Overview** dashboard.
- Say: *"Hi, I'm presenting my AI-Powered Document Intelligence System for the Care Guide AI Engineer assessment. It automates ingestion of digital PDFs, scanned PDFs, images, multi-sheet Excel workbooks, and CSVs — extracting structured invoice JSON, running Decimal financial validation, cross-verifying PDF against Excel and other PDFs, and making everything searchable via FastAPI and React without requiring any paid API keys."*

### 0:25 – 1:05 | Multi-Format Upload & Live Processing
- Drag & drop from `samples/benchmark/`:
  - `inv_101_digital.pdf` (digital PDF with line items)
  - `inv_103_scanned.pdf` (scanned raster PDF → triggers Tesseract OCR)
  - `inv_105_low_quality.jpg` (degraded JPG → contrast/denoise preprocessing)
  - `inv_107_multisheet.xlsx` (multi-sheet Excel with line items)
  - `inv_108_mismatch.xlsx` (intentional `TOTAL_MISMATCH` + cross-verify conflict with `inv_101`)
  - `inv_109_matching.csv` (matching CSV for `inv_102`)
  - `inv_112_corrupted.pdf` (corrupted PDF → graceful failure)
- Click **Process Files**. Point out real-time status pills and KPI updates.

### 1:05 – 1:50 | Inspector, Manual Correction & Audit Trail
- Open `inv_108_mismatch.xlsx`:
  - Show **Validation** tab (`TOTAL_MISMATCH`: Subtotal 3500 + Tax 525 = 4025, Total is 4200).
  - Switch to **Fields & Items** tab, correct `Total` from `4200` to `4025`, click **Save Corrections**.
  - Point out status switches from **Review** → **Completed**!
  - Switch to **History** tab to show the chronological JSON diff audit trail.
- Open `inv_103_scanned.pdf` → show **Source / OCR** tab with inline PDF preview and extracted OCR text.
- Open `inv_112_corrupted.pdf` → show error message and **Retry** button.

### 1:50 – 2:20 | Cross-Verification Matrix (PDF ↔ Excel & PDF ↔ PDF)
- Click **Cross-Verify** in sidebar.
- Show **Matched** pairs and explain how changing `inv_108_mismatch.xlsx` resolved the discrepancy (or upload a fresh mismatch to show the amber Δ difference card live!).

### 2:20 – 2:45 | Keyword (FTS5) & Semantic Search (FAISS)
- Go to **Documents** tab.
- Search with **Keyword** mode (`INV-2026-101`).
- Switch toggle to **Semantic (FAISS)** mode (`medical supplies BDT`), pointing out similarity percentage scores and matched snippets.
- Click **System** tab to show live Tesseract OCR, FAISS index count, SQLite FTS5, and extraction engine diagnostics.

### 2:45 – 3:15 | Swagger API & Automated Testing / Evaluation
- Switch to Tab 2 (`http://127.0.0.1:8001/docs`) and scroll through endpoints (`/documents`, `/search/semantic`, `/cross-verify`, `/stats`, `/export/csv`).
- Briefly show terminal output of:
  - `pytest -q` (all passing tests)
  - `docs/EVALUATION_RESULTS.json` (honestly noting it's a 12-file synthetic benchmark, not production data).

### 3:15 – 3:35 | Engineering Tradeoffs & Closing
- Mention 8 GB RAM optimization (SQLite WAL, bounded worker pool, page-by-page PyMuPDF cleanup, lightweight TF-IDF + FAISS instead of heavy 2 GB PyTorch models).
- Be honest about limitations (durable Celery/Redis queue, real-world invoice benchmark, RBAC/malware scanning for production) and AI disclosure.
- Thank the Care Guide reviewing team!
