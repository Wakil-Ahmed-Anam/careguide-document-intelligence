# AI Assistance, Attribution & Licensing Disclosure

## 1. Starting Codebase Attribution & License Notice

This project builds upon the public starting repository:
- **Repository:** https://github.com/shafinSI/careguide-document-intelligence
- **License status found during audit:** No `LICENSE` file or explicit open-source license notice was present in the repository at the time of inspection.

> **Important Legal Note:** Under standard copyright law, a public GitHub repository without an explicit license defaults to **All Rights Reserved**. If you are the repository owner (`shafinSI`), please add an explicit license (e.g., MIT) or confirm ownership when submitting. If this repository belongs to a third party, obtain explicit written permission before redistributing or submitting derived code.

### Reused vs. Enhanced Components
- **Reused concept & baseline layout:** FastAPI + SQLAlchemy SQLite prototype structure, React + Vite frontend shell, original 5 synthetic sample files (`samples/invoice_*`), `Decimal` validation concept, and original `.env.example` variables.
- **Refactored / newly implemented:**
  - Modular backend architecture (`db.py`, `processors.py`, `extractor.py`, `validator.py`, `vector_search.py`, `core.py`, `main.py`).
  - Normalized `invoice_line_items` table, SQLite WAL mode, safe column auto-migration, and SQLite FTS5 keyword search.
  - Real `faiss-cpu` (`IndexFlatIP`) semantic search using lightweight L2-normalized TF-IDF bigram vectors (no paid API key or heavy PyTorch download required).
  - Fixed Excel multi-column parsing bug and CSV blank-line parsing bug; added structured line-item extraction for CSV, Excel, and text invoices.
  - Upgraded OCR preprocessing (EXIF rotation, upscaling, median denoising, contrast/sharpness, adaptive threshold fallback) + Windows Tesseract path discovery.
  - Magic-byte file signature validation, security response headers, constant-time API key comparison, bounded `ThreadPoolExecutor(max_workers=2)` for 8 GB RAM optimization.
  - Full **PDF↔PDF and PDF↔Excel/CSV Cross-Verification engine** (`/cross-verify` endpoint + UI matrix).
  - Redesigned responsive React dashboard with `lucide-react` icons, tabbed Inspector (Form + Line Items editor, Validation, Source/OCR inline preview, Raw JSON, History timeline), Keyword/Semantic search toggle, bulk retry, delete, CSV/JSON export, and System Diagnostics.
  - Comprehensive `pytest` suite and 12-file synthetic multi-format benchmark generator (`generate_samples.py`) + genuine evaluation script (`evaluate.py`).

## 2. AI-Assisted Development Disclosure

- **Original repository disclosure (preserved from upstream README):** ChatGPT (OpenAI) assisted with the initial architecture, scaffolding, tests, documentation, and debugging guidance in the upstream repository.
- **This completion pass:** Google DeepMind Antigravity AI coding assistant assisted with auditing the repository and assessment PDF, designing the modular refactor, writing backend/frontend/test code, setting up local dependencies, running automated tests and evaluations, and preparing documentation.
- **Prompting summary:** Instructions directed the assistant to act as a Senior Full-Stack AI Engineer, inspect the upstream repository and PDF requirements first, reuse working code honestly, flag licensing issues, avoid paid APIs, optimize for an 8 GB RAM Windows 10 PC, run real tests and evaluations without fabricating results, and produce honest submission deliverables.

## 3. Honesty & Verification Statement

All test counts, evaluation metrics, timings, and limitations reported in `docs/EVALUATION_REPORT.md` and `docs/EVALUATION_RESULTS.json` come exclusively from actual local executions performed against synthetic benchmark fixtures. No accuracy figures, screenshots, or production readiness claims have been fabricated.
