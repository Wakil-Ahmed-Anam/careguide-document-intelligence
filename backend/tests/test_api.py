"""REST API integration tests (uses isolated sync background mode)."""

import os
import uuid
from fastapi.testclient import TestClient

os.environ["USE_SYNC_BACKGROUND"] = "1"

from app.main import app  # noqa: E402

client = TestClient(app)


def test_health_and_stats():
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["semantic_search"]["faiss_available"] is True

    rs = client.get("/stats")
    assert rs.status_code == 200
    assert "by_status" in rs.json()


def test_upload_inspect_correct_semantic_cross_verify_delete():
    inv_no = f"API-{uuid.uuid4().hex[:6].upper()}"
    csv_a = (
        f"Invoice Number,{inv_no}\n"
        f"Invoice Date,2026-11-25\n"
        f"Supplier,CareGuide Test Vendor\n"
        f"Customer,Care Guide\n"
        f"Subtotal,1000.00\n"
        f"Tax,150.00\n"
        f"Total,1150.00\n"
        f"Currency,BDT\n"
    ).encode("utf-8")

    # Upload 1st doc
    r1 = client.post("/documents", files=[("files", ("vendor_a.csv", csv_a, "text/csv"))])
    assert r1.status_code == 202
    id1 = r1.json()["ids"][0]

    # Inspect
    d1 = client.get(f"/documents/{id1}")
    assert d1.status_code == 200
    assert d1.json()["data"]["invoice_number"] == inv_no
    assert d1.json()["status"] == "completed"

    # Manual correction + history audit
    patch = client.patch(f"/documents/{id1}", json={"data": {"total": 1200.0}})
    assert patch.status_code == 200
    assert patch.json()["status"] == "review"
    assert any(i["code"] == "TOTAL_MISMATCH" for i in patch.json()["issues"])

    hist = client.get(f"/documents/{id1}/history")
    assert hist.status_code == 200
    assert any(h["event"] == "manual_correction" for h in hist.json())

    # Upload matching PDF-style doc with original 1150 to trigger cross-verification discrepancy
    import pymupdf
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((50, 70), f"Invoice Number: {inv_no}")
    page.insert_text((50, 95), "Invoice Date: 2026-11-25")
    page.insert_text((50, 120), "Supplier: CareGuide Test Vendor")
    page.insert_text((50, 145), "Subtotal: 1000.00")
    page.insert_text((50, 170), "Tax: 150.00")
    page.insert_text((50, 195), "Total: 1150.00")
    page.insert_text((50, 220), "Currency: BDT")
    pdf_bytes = pdf.tobytes()
    pdf.close()

    r2 = client.post("/documents", files=[("files", ("vendor_a.pdf", pdf_bytes, "application/pdf"))])
    assert r2.status_code == 202
    id2 = r2.json()["ids"][0]

    # Cross-verification detects discrepancy (1200 vs 1150)
    cv = client.get("/cross-verify")
    assert cv.status_code == 200
    matched_pair = [p for p in cv.json()["pairs"] if p["invoice_number"] == inv_no]
    assert matched_pair and matched_pair[0]["status"] == "discrepancy"

    # Keyword + FAISS semantic search
    kw = client.get(f"/documents?q={inv_no}")
    assert kw.status_code == 200
    assert len(kw.json()) >= 2

    sem = client.get(f"/search/semantic?q=CareGuide+Test+Vendor+{inv_no}")
    assert sem.status_code == 200
    assert len(sem.json()["results"]) >= 1
    assert "FAISS" in sem.json()["engine"]

    # Export CSV & JSON
    exp_csv = client.get("/export/csv")
    assert exp_csv.status_code == 200
    assert inv_no in exp_csv.text

    exp_json = client.get("/export/json")
    assert exp_json.status_code == 200

    # Cleanup
    assert client.delete(f"/documents/{id1}").status_code == 200
    assert client.delete(f"/documents/{id2}").status_code == 200


def test_corrupted_pdf_upload_and_retry():
    bad_pdf = b"%PDF-1.4\nGARBAGE_CORRUPTED"
    r = client.post("/documents", files=[("files", ("corrupt.pdf", bad_pdf, "application/pdf"))])
    assert r.status_code == 202
    doc_id = r.json()["ids"][0]

    d = client.get(f"/documents/{doc_id}")
    assert d.json()["status"] == "failed"

    retry = client.post(f"/documents/{doc_id}/retry")
    assert retry.status_code == 202

    d_after = client.get(f"/documents/{doc_id}")
    assert d_after.json()["attempts"] >= 2

    assert client.delete(f"/documents/{doc_id}").status_code == 200


def test_security_rejections():
    # Disallowed extension
    r_ext = client.post("/documents", files=[("files", ("malware.exe", b"MZ\x90\x00", "application/octet-stream"))])
    assert r_ext.status_code == 415

    # Spoofed extension (MZ bytes disguised as .pdf)
    r_spoof = client.post("/documents", files=[("files", ("fake.pdf", b"MZ\x90\x00fake", "application/pdf"))])
    assert r_spoof.status_code == 400

    # Empty file
    r_empty = client.post("/documents", files=[("files", ("empty.csv", b"", "text/csv"))])
    assert r_empty.status_code == 400

    # Unexpected field in PATCH
    r_notfound = client.patch("/documents/does-not-exist", json={"data": {"hack": 1}})
    assert r_notfound.status_code == 400
