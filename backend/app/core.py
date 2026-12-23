"""Core document intelligence pipeline orchestration and backward-compatible exports."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .db import (
    Base,
    DB_URL,
    Document,
    FTS_AVAILABLE,
    History,
    InvoiceLineItem,
    ROOT,
    STORE,
    Session,
    delete_fts,
    engine,
    event,
    now,
    search_fts_ids,
    sync_fts,
)
from .extractor import (
    FIELDS,
    PROMPT,
    active_llm_mode,
    compute_confidence,
    extract,
    extract_with_meta,
    heuristic_extract,
)
from .processors import (
    FILE_TYPE_MAP,
    ParseResult,
    SUPPORTED_EXTENSIONS,
    configure_tesseract,
    money,
    parse_document,
    parse_document_rich,
    tesseract_status,
    validate_file_signature,
)
from .validator import cross_verify_all, validate
from .vector_search import semantic_index

# Bounded worker pool (2 workers) keeps peak RAM low on 8GB Windows machines
EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="doc-worker")


def sync_line_items(db, doc_id: str, data: dict):
    """Synchronize normalized invoice_line_items rows from structured data dict."""
    db.query(InvoiceLineItem).filter(InvoiceLineItem.document_id == doc_id).delete()
    currency = data.get("currency")
    for idx, item in enumerate(data.get("line_items") or []):
        if not isinstance(item, dict):
            continue
        q = money(item.get("quantity"))
        p = money(item.get("unit_price"))
        a = money(item.get("amount"))
        db.add(
            InvoiceLineItem(
                document_id=doc_id,
                line_index=idx,
                description=str(item.get("description") or ""),
                quantity=float(q) if q is not None else None,
                unit_price=float(p) if p is not None else None,
                amount=float(a) if a is not None else None,
                currency=str(currency) if currency else None,
            )
        )


def serialize(doc: Document, include_text: bool = False) -> dict:
    payload = {
        "id": doc.id,
        "filename": doc.filename,
        "file_type": doc.file_type or FILE_TYPE_MAP.get(Path(doc.filename).suffix.lower(), "unknown"),
        "file_size_bytes": doc.file_size_bytes or 0,
        "sha256": doc.sha256,
        "status": doc.status,
        "progress": round(float(doc.progress or 0.0), 1),
        "page_count": doc.page_count or 0,
        "pages_processed": doc.pages_processed or 0,
        "sheet_count": doc.sheet_count or 0,
        "is_scanned": bool(doc.is_scanned),
        "ocr_pages": doc.ocr_pages or 0,
        "extraction_method": doc.extraction_method or "heuristic",
        "duplicate_of": doc.duplicate_of,
        "created_at": doc.created_at,
        "updated_at": doc.updated_at,
        "data": json.loads(doc.data_json or "{}"),
        "issues": json.loads(doc.issues_json or "[]"),
        "confidence": json.loads(doc.confidence_json or "{}"),
        "error": doc.error or "",
        "duration_ms": doc.duration_ms or 0.0,
        "attempts": doc.attempts or 0,
    }
    if include_text:
        payload["text_preview"] = (doc.extracted_text or "")[:30000]
    return payload


def process(doc_id: str):
    """Run full document processing pipeline with progress updates and audit history."""
    start = time.monotonic()

    with Session() as db:
        doc = db.get(Document, doc_id)
        if not doc:
            return

        doc.status = "processing"
        doc.progress = 5.0
        doc.attempts = (doc.attempts or 0) + 1
        doc.error = ""
        doc.updated_at = now()
        event(db, doc_id, "processing", f"Attempt #{doc.attempts} started")
        db.commit()

        try:
            suffix = Path(doc.filename).suffix.lower()
            path = STORE / (doc.id + suffix)
            if not path.exists():
                raise FileNotFoundError(f"Stored file missing for document {doc_id}")

            last_report = [0.0]

            def on_progress(done: int, total: int):
                pct = 5.0 + (done / max(total, 1)) * 65.0
                # Throttle DB updates to avoid SQLite churn on 1000-page PDFs
                if done == total or (pct - last_report[0]) >= 5.0:
                    last_report[0] = pct
                    try:
                        with Session() as pdb:
                            pdoc = pdb.get(Document, doc_id)
                            if pdoc:
                                pdoc.pages_processed = done
                                pdoc.page_count = total if suffix == ".pdf" or suffix in {".tif", ".tiff"} else pdoc.page_count
                                pdoc.progress = round(pct, 1)
                                pdoc.updated_at = now()
                                pdb.commit()
                    except Exception:
                        pass

            parsed: ParseResult = parse_document_rich(path, suffix, progress_cb=on_progress)

            if not parsed.text or not parsed.text.strip():
                raise ValueError("No readable text detected in document")

            doc.page_count = parsed.page_count
            doc.pages_processed = parsed.page_count if parsed.page_count else parsed.sheet_count
            doc.sheet_count = parsed.sheet_count
            doc.is_scanned = 1 if parsed.is_scanned else 0
            doc.ocr_pages = parsed.ocr_pages
            doc.progress = 75.0
            doc.updated_at = now()
            db.commit()

            data, method, confidence = extract_with_meta(
                parsed.text,
                structured_hint=parsed.structured_data,
            )

            issues = validate(
                data,
                db=db,
                exclude_id=doc_id,
                file_sha256=doc.sha256,
            )

            # Append any OCR quality warnings as informational warnings
            for w in parsed.warnings[:5]:
                issues.append({
                    "code": "OCR_WARNING",
                    "severity": "warning",
                    "field": "document",
                    "message": w,
                })

            dup_issue = next((i for i in issues if i["code"] == "DUPLICATE_INVOICE"), None)
            doc.duplicate_of = dup_issue["message"] if dup_issue else None

            doc.extracted_text = parsed.text
            doc.data_json = json.dumps(data)
            doc.issues_json = json.dumps(issues)
            doc.confidence_json = json.dumps(confidence)
            doc.extraction_method = method

            has_errors = any(i.get("severity", "error") == "error" for i in issues)
            doc.status = "review" if (issues and has_errors) or len(issues) > 0 else "completed"
            doc.progress = 100.0
            doc.error = ""

            sync_line_items(db, doc_id, data)
            sync_fts(db, doc)

            event(
                db,
                doc_id,
                doc.status,
                json.dumps({
                    "method": method,
                    "pages": parsed.page_count,
                    "ocr_pages": parsed.ocr_pages,
                    "sheets": parsed.sheet_count,
                    "issues": len(issues),
                    "line_items": len(data.get("line_items") or []),
                }),
            )

        except Exception as error:
            doc.status = "failed"
            doc.progress = 100.0
            doc.error = str(error)[:600]
            event(db, doc_id, "failed", doc.error)

        doc.duration_ms = round((time.monotonic() - start) * 1000, 2)
        doc.updated_at = now()
        db.commit()

    semantic_index.mark_dirty()


__all__ = [
    "Base",
    "DB_URL",
    "Document",
    "EXECUTOR",
    "FIELDS",
    "FTS_AVAILABLE",
    "FILE_TYPE_MAP",
    "History",
    "InvoiceLineItem",
    "PROMPT",
    "ROOT",
    "STORE",
    "SUPPORTED_EXTENSIONS",
    "Session",
    "active_llm_mode",
    "configure_tesseract",
    "cross_verify_all",
    "delete_fts",
    "engine",
    "event",
    "extract",
    "extract_with_meta",
    "heuristic_extract",
    "money",
    "now",
    "parse_document",
    "parse_document_rich",
    "process",
    "search_fts_ids",
    "semantic_index",
    "serialize",
    "sync_fts",
    "sync_line_items",
    "tesseract_status",
    "validate",
    "validate_file_signature",
]
