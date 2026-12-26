"""Care Guide AI-Powered Document Intelligence REST API (FastAPI)."""

import csv
import hashlib
import hmac
import io
import json
import mimetypes
import os
import uuid
from pathlib import Path

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    Header,
    HTTPException,
    Query,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import or_

from .core import (
    Document,
    EXECUTOR,
    FILE_TYPE_MAP,
    FTS_AVAILABLE,
    History,
    STORE,
    SUPPORTED_EXTENSIONS,
    Session,
    active_llm_mode,
    cross_verify_all,
    delete_fts,
    event,
    now,
    process,
    search_fts_ids,
    semantic_index,
    serialize,
    sync_fts,
    sync_line_items,
    tesseract_status,
    validate,
    validate_file_signature,
)

app = FastAPI(
    title="Care Guide Document Intelligence API",
    description=(
        "AI-powered invoice and financial document extraction, validation, "
        "PDF↔PDF / PDF↔Excel cross-verification, FTS5 keyword search, and FAISS semantic search."
    ),
    version="2.0.0",
)

origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

MAX_BYTES = int(os.getenv("MAX_UPLOAD_MB", "25")) * 1024 * 1024
MAX_FILES = int(os.getenv("MAX_FILES_PER_REQUEST", "20"))
ALLOWED_EDIT_FIELDS = {
    "invoice_number",
    "invoice_date",
    "supplier_name",
    "customer_name",
    "subtotal",
    "tax",
    "total",
    "currency",
    "line_items",
}


def auth(x_api_key: str | None = Header(default=None)):
    secret = os.getenv("APP_API_KEY")
    if secret and not (x_api_key and hmac.compare_digest(x_api_key, secret)):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith("/documents/") and request.url.path.endswith("/file"):
        # Allow inline PDF/image preview in the deployed frontend (Vercel / local dev)
        default_ancestors = "'self' https://careguide-document-intelligence-kappa.vercel.app http://localhost:5173 http://127.0.0.1:5173"
        if origins and "*" not in origins:
            ancestors = "'self' " + " ".join(origins)
        else:
            ancestors = os.getenv("FRAME_ANCESTORS", default_ancestors)
        response.headers["Content-Security-Policy"] = f"frame-ancestors {ancestors}"
    else:
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


class Correction(BaseModel):
    data: dict


def _enqueue(doc_id: str, background_tasks: BackgroundTasks):
    """Run processing in bounded executor during live server, or sync-friendly BackgroundTasks in tests."""
    if os.getenv("USE_SYNC_BACKGROUND", "0") == "1":
        background_tasks.add_task(process, doc_id)
    else:
        background_tasks.add_task(EXECUTOR.submit, process, doc_id)


@app.get("/health", tags=["System"])
def health():
    with Session() as db:
        total_docs = db.query(Document).count()
    return {
        "status": "ok",
        "version": "2.0.0",
        "documents_count": total_docs,
        "fts5_available": FTS_AVAILABLE,
        "tesseract": tesseract_status(),
        "semantic_search": semantic_index.status(),
        "extraction_engine": active_llm_mode(),
        "supported_extensions": sorted(SUPPORTED_EXTENSIONS),
    }


@app.get("/stats", dependencies=[Depends(auth)], tags=["Analytics"])
def stats():
    with Session() as db:
        docs = db.query(Document).all()
        by_status = {"queued": 0, "processing": 0, "completed": 0, "review": 0, "failed": 0}
        by_type = {"pdf": 0, "image": 0, "excel": 0, "csv": 0, "unknown": 0}
        currency_totals: dict[str, float] = {}
        durations = []
        total_issues = 0
        ocr_docs = 0

        for d in docs:
            st = d.status or "queued"
            by_status[st] = by_status.get(st, 0) + 1
            ft = d.file_type or "unknown"
            by_type[ft] = by_type.get(ft, 0) + 1
            if d.duration_ms and d.duration_ms > 0:
                durations.append(float(d.duration_ms))
            if (d.ocr_pages or 0) > 0:
                ocr_docs += 1
            try:
                issues = json.loads(d.issues_json or "[]")
                total_issues += len(issues)
            except Exception:
                pass
            try:
                data = json.loads(d.data_json or "{}")
                total_val = data.get("total")
                curr = (data.get("currency") or "UNKNOWN").upper()
                if isinstance(total_val, (int, float)):
                    currency_totals[curr] = round(currency_totals.get(curr, 0.0) + float(total_val), 2)
            except Exception:
                pass

        finished = by_status["completed"] + by_status["review"] + by_status["failed"]
        succeeded = by_status["completed"] + by_status["review"]
        cv = cross_verify_all(db)

        return {
            "total_documents": len(docs),
            "by_status": by_status,
            "by_type": by_type,
            "ocr_documents": ocr_docs,
            "total_issues": total_issues,
            "currency_totals": currency_totals,
            "avg_duration_ms": round(sum(durations) / len(durations), 2) if durations else 0.0,
            "success_rate": round((succeeded / finished) * 100, 1) if finished else 0.0,
            "cross_verify": {
                "pairs_checked": cv["total_pairs_checked"],
                "matched": cv["matched_pairs"],
                "discrepancies": cv["discrepancy_pairs"],
            },
        }


@app.post("/documents", dependencies=[Depends(auth)], status_code=202, tags=["Documents"])
async def upload(background_tasks: BackgroundTasks, files: list[UploadFile] = File(...)):
    if not files:
        raise HTTPException(status_code=400, detail="No files provided")
    if len(files) > MAX_FILES:
        raise HTTPException(status_code=400, detail=f"Max {MAX_FILES} files per request")

    ids = []
    accepted = []

    for file in files:
        name = Path(file.filename or "document").name
        suffix = Path(name).suffix.lower()
        if suffix not in SUPPORTED_EXTENSIONS:
            raise HTTPException(status_code=415, detail=f"Unsupported file type: {name}")

        doc_id = str(uuid.uuid4())
        path = STORE / (doc_id + suffix)
        digest = hashlib.sha256()
        size = 0
        header_buf = bytearray()

        try:
            with path.open("wb") as dest:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise HTTPException(status_code=413, detail=f"File too large (max {MAX_BYTES // (1024 * 1024)} MB): {name}")
                    if len(header_buf) < 512:
                        header_buf.extend(chunk[: 512 - len(header_buf)])
                    digest.update(chunk)
                    dest.write(chunk)

            if size == 0:
                raise HTTPException(status_code=400, detail=f"Empty file: {name}")

            # Verify file magic bytes match extension (prevents spoofed uploads)
            sig_ok, sig_msg = validate_file_signature(bytes(header_buf), suffix)
            if not sig_ok:
                raise HTTPException(status_code=400, detail=f"{name}: {sig_msg}")

            file_type = FILE_TYPE_MAP.get(suffix, "unknown")
            with Session() as db:
                db.add(
                    Document(
                        id=doc_id,
                        filename=name,
                        file_type=file_type,
                        file_size_bytes=size,
                        sha256=digest.hexdigest(),
                        status="queued",
                        progress=0.0,
                        created_at=now(),
                        updated_at=now(),
                    )
                )
                event(db, doc_id, "queued", f"Uploaded {size} bytes ({file_type})")
                db.commit()

            ids.append(doc_id)
            accepted.append({"id": doc_id, "filename": name, "file_type": file_type, "size_bytes": size})
            _enqueue(doc_id, background_tasks)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        finally:
            await file.close()

    return {
        "ids": ids,
        "accepted": accepted,
        "message": f"Queued {len(ids)} document(s) for background processing",
    }


@app.get("/documents", dependencies=[Depends(auth)], tags=["Documents"])
def list_documents(
    q: str = "",
    status: str = "",
    file_type: str = "",
    has_issues: bool | None = Query(default=None),
    limit: int = 50,
    offset: int = 0,
):
    limit = min(max(limit, 1), 200)
    offset = max(offset, 0)
    with Session() as db:
        query = db.query(Document)
        if status:
            query = query.filter(Document.status == status)
        if file_type:
            query = query.filter(Document.file_type == file_type.lower())
        if q.strip():
            fts_ids = search_fts_ids(db, q)
            if fts_ids is not None:
                if fts_ids:
                    query = query.filter(
                        or_(
                            Document.id.in_(fts_ids),
                            Document.filename.ilike(f"%{q}%"),
                            Document.data_json.ilike(f"%{q}%"),
                        )
                    )
                else:
                    query = query.filter(
                        or_(
                            Document.filename.ilike(f"%{q}%"),
                            Document.extracted_text.ilike(f"%{q}%"),
                            Document.data_json.ilike(f"%{q}%"),
                        )
                    )
            else:
                query = query.filter(
                    or_(
                        Document.filename.ilike(f"%{q}%"),
                        Document.extracted_text.ilike(f"%{q}%"),
                        Document.data_json.ilike(f"%{q}%"),
                    )
                )

        if has_issues is True:
            query = query.filter(Document.issues_json != "[]", Document.issues_json.isnot(None))
        elif has_issues is False:
            query = query.filter(or_(Document.issues_json == "[]", Document.issues_json.is_(None)))

        rows = query.order_by(Document.created_at.desc()).offset(offset).limit(limit).all()
        return [serialize(x) for x in rows]


@app.get("/documents/{doc_id}", dependencies=[Depends(auth)], tags=["Documents"])
def get_document(doc_id: str):
    with Session() as db:
        doc = db.get(Document, doc_id)
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found")
        payload = serialize(doc, include_text=True)
        payload["history"] = [
            {"event": h.event, "timestamp": h.timestamp, "detail": h.detail}
            for h in db.query(History).filter_by(document_id=doc_id).order_by(History.id).all()
        ]
        return payload


@app.get("/documents/{doc_id}/file", dependencies=[Depends(auth)], tags=["Documents"])
def download_original(doc_id: str):
    with Session() as db:
        doc = db.get(Document, doc_id)
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found")
        suffix = Path(doc.filename).suffix.lower()
        path = STORE / (doc.id + suffix)
        if not path.exists():
            raise HTTPException(status_code=404, detail="Stored file not found")
        media_type = mimetypes.guess_type(doc.filename)[0] or "application/octet-stream"
        # Serve safely as inline only for PDF/images; attachment for spreadsheets
        disposition = "inline" if suffix in {".pdf", ".png", ".jpg", ".jpeg"} else "attachment"
        return FileResponse(
            path,
            media_type=media_type,
            headers={"Content-Disposition": f'{disposition}; filename="{doc.filename}"'},
        )


@app.get("/documents/{doc_id}/history", dependencies=[Depends(auth)], tags=["Documents"])
def get_history(doc_id: str):
    with Session() as db:
        if not db.get(Document, doc_id):
            raise HTTPException(status_code=404, detail="Document not found")
        return [
            {"event": x.event, "timestamp": x.timestamp, "detail": x.detail}
            for x in db.query(History).filter_by(document_id=doc_id).order_by(History.id).all()
        ]


@app.patch("/documents/{doc_id}", dependencies=[Depends(auth)], tags=["Documents"])
def correct_document(doc_id: str, body: Correction):
    unexpected = set(body.data) - ALLOWED_EDIT_FIELDS
    if unexpected:
        raise HTTPException(status_code=400, detail=f"Unexpected fields: {sorted(unexpected)}")

    with Session() as db:
        doc = db.get(Document, doc_id)
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found")

        original = json.loads(doc.data_json or "{}")
        changes = {}
        for k, new_val in body.data.items():
            old_val = original.get(k)
            if old_val != new_val:
                changes[k] = {"from": old_val, "to": new_val}
            original[k] = new_val

        issues = validate(original, db=db, exclude_id=doc_id, file_sha256=doc.sha256)
        doc.data_json = json.dumps(original)
        doc.issues_json = json.dumps(issues)
        dup_issue = next((i for i in issues if i["code"] == "DUPLICATE_INVOICE"), None)
        doc.duplicate_of = dup_issue["message"] if dup_issue else None
        doc.status = "review" if issues else "completed"
        doc.updated_at = now()

        sync_line_items(db, doc_id, original)
        sync_fts(db, doc)
        event(db, doc_id, "manual_correction", json.dumps(changes or list(body.data)))
        db.commit()

        semantic_index.mark_dirty()
        return serialize(doc, include_text=True)


@app.delete("/documents/{doc_id}", dependencies=[Depends(auth)], tags=["Documents"])
def delete_document(doc_id: str):
    with Session() as db:
        doc = db.get(Document, doc_id)
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found")
        suffix = Path(doc.filename).suffix.lower()
        path = STORE / (doc.id + suffix)
        delete_fts(db, doc_id)
        db.delete(doc)
        db.commit()
    path.unlink(missing_ok=True)
    semantic_index.mark_dirty()
    return {"deleted": True, "id": doc_id}


@app.post("/documents/{doc_id}/retry", dependencies=[Depends(auth)], status_code=202, tags=["Documents"])
def retry_document(doc_id: str, background_tasks: BackgroundTasks, force: bool = False):
    with Session() as db:
        doc = db.get(Document, doc_id)
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found")
        if doc.status != "failed" and not force:
            raise HTTPException(status_code=409, detail="Only failed jobs may be retried (pass ?force=true to reprocess)")
        doc.status = "queued"
        doc.progress = 0.0
        doc.error = ""
        doc.updated_at = now()
        event(db, doc_id, "requeued", "Manual retry requested" + (" (forced)" if force else ""))
        db.commit()
    _enqueue(doc_id, background_tasks)
    return {"id": doc_id, "status": "queued"}


@app.post("/documents/retry-failed", dependencies=[Depends(auth)], status_code=202, tags=["Documents"])
def retry_all_failed(background_tasks: BackgroundTasks):
    with Session() as db:
        failed_docs = db.query(Document).filter(Document.status == "failed").all()
        ids = []
        for doc in failed_docs:
            doc.status = "queued"
            doc.progress = 0.0
            doc.error = ""
            doc.updated_at = now()
            event(db, doc.id, "requeued", "Bulk retry failed jobs")
            ids.append(doc.id)
        db.commit()
    for doc_id in ids:
        _enqueue(doc_id, background_tasks)
    return {"requeued": len(ids), "ids": ids}


@app.get("/search/semantic", dependencies=[Depends(auth)], tags=["Search"])
def semantic_search(q: str = Query(..., min_length=1), limit: int = 10):
    with Session() as db:
        try:
            return semantic_index.search(db, q, limit=limit)
        except ImportError as exc:
            raise HTTPException(status_code=503, detail=f"Vector search dependency missing: {exc}")


@app.get("/cross-verify", dependencies=[Depends(auth)], tags=["Cross-Verification"])
def cross_verify():
    with Session() as db:
        return cross_verify_all(db)


@app.get("/export/csv", dependencies=[Depends(auth)], tags=["Export"])
def export_csv():
    with Session() as db:
        docs = db.query(Document).order_by(Document.created_at.desc()).all()
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "id", "filename", "file_type", "status", "invoice_number", "invoice_date",
            "supplier_name", "customer_name", "subtotal", "tax", "total", "currency",
            "line_items_count", "issues_count", "issues", "extraction_method",
            "duration_ms", "created_at",
        ])
        for d in docs:
            data = json.loads(d.data_json or "{}")
            issues = json.loads(d.issues_json or "[]")
            writer.writerow([
                d.id,
                d.filename,
                d.file_type,
                d.status,
                data.get("invoice_number") or "",
                data.get("invoice_date") or "",
                data.get("supplier_name") or "",
                data.get("customer_name") or "",
                data.get("subtotal") if data.get("subtotal") is not None else "",
                data.get("tax") if data.get("tax") is not None else "",
                data.get("total") if data.get("total") is not None else "",
                data.get("currency") or "",
                len(data.get("line_items") or []),
                len(issues),
                "; ".join(i.get("code", "") for i in issues),
                d.extraction_method or "",
                d.duration_ms or 0,
                d.created_at or "",
            ])
        output.seek(0)
        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="careguide_invoices_export.csv"'},
        )


@app.get("/export/json", dependencies=[Depends(auth)], tags=["Export"])
def export_json():
    with Session() as db:
        docs = db.query(Document).order_by(Document.created_at.desc()).all()
        return JSONResponse(
            content=[serialize(d) for d in docs],
            headers={"Content-Disposition": 'attachment; filename="careguide_invoices_export.json"'},
        )
