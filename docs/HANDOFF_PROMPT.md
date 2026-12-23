# Handoff Guide — Continuing Work with Another AI

If you want to hand off remaining tasks (such as pushing to GitHub, tailoring your CV/portfolio, deploying to a cloud demo, or reviewing your screen recording) to another AI assistant (ChatGPT, Claude, Cursor, Gemini, etc.), copy and paste the prompt below.

---

## Copy-Paste Handoff Prompt

```text
I am completing the Care Guide AI Engineer Assessment (AI-Powered Document Intelligence System).
The project is already implemented and tested locally at:
C:\Users\Administrator\.gemini\antigravity\scratch\careguide-document-intelligence

Current verified state:
- Backend: FastAPI + SQLAlchemy SQLite (WAL + FTS5) + PyMuPDF + Tesseract OCR 5.4 + pandas/openpyxl + faiss-cpu (TF-IDF IndexFlatIP) + Decimal validation + PDF↔PDF / PDF↔Excel cross-verification.
- Frontend: React 18 + Vite 8 + lucide-react (`npm run build` passes).
- Tests: `backend/.venv/Scripts/python.exe -m pytest -v` -> 16/16 passed.
- Evaluation: `backend/evaluate.py` on 12 synthetic multi-format benchmark files -> 100% field exact-match on 11 valid files, 1 expected failure on corrupted PDF (saved in `docs/EVALUATION_RESULTS.json` and `docs/EVALUATION_REPORT.md`).
- Docs: `README.md`, `docs/ARCHITECTURE.md`, `docs/EVALUATION_REPORT.md`, `docs/AI_DISCLOSURE.md`, `docs/WALKTHROUGH_SCRIPT.md`.

Rules you MUST follow:
1. Do not fabricate test results, accuracy metrics, or features.
2. Preserve all existing comments and documentation integrity.
3. Read files before editing them, and re-run `pytest -v` and `npm run build` after any code change.

My next task for you is:
[DESCRIBE YOUR NEXT TASK HERE — e.g.:
- "Initialize git, add an MIT LICENSE (I am the owner), commit all changes, and help me push to GitHub."
- "Tailor my CV and portfolio summary for Care Guide / Cottage Home Care based on this project."
- "Help me deploy the backend to Render/Railway and frontend to Vercel for a live demo URL."]
```
