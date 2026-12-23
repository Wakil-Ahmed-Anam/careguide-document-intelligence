"""Financial validation, duplicate detection, and PDF-PDF / PDF-Excel cross-verification."""

import json
import re
from datetime import datetime
from decimal import Decimal

from .db import Document
from .processors import money


def _norm_key(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"[^a-z0-9]", "", str(value).casefold())


def _is_valid_date(value: str | None) -> bool:
    if not value:
        return False
    s = str(value).strip()
    for fmt in (
        "%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y",
        "%m/%d/%Y", "%m-%d-%Y",
        "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y",
    ):
        try:
            datetime.strptime(s, fmt)
            return True
        except ValueError:
            continue
    return False


def validate(data: dict, db=None, exclude_id: str | None = None, file_sha256: str | None = None) -> list[dict]:
    """Run deterministic financial, schema, date, and duplicate checks using Decimal."""
    issues: list[dict] = []

    required_fields = ("invoice_number", "invoice_date", "supplier_name", "total")
    for key in required_fields:
        if data.get(key) in (None, ""):
            issues.append({
                "code": "MISSING_FIELD",
                "severity": "error",
                "field": key,
                "message": f"Missing required field: {key}",
            })

    if data.get("currency") in (None, ""):
        issues.append({
            "code": "MISSING_CURRENCY",
            "severity": "warning",
            "field": "currency",
            "message": "Currency could not be determined from document",
        })

    if data.get("invoice_date") not in (None, "") and not _is_valid_date(str(data["invoice_date"])):
        issues.append({
            "code": "INVALID_DATE",
            "severity": "warning",
            "field": "invoice_date",
            "message": f"Unrecognized date format: {data['invoice_date']}",
        })

    sub, tax, total = [money(data.get(k)) for k in ("subtotal", "tax", "total")]

    for key, val in (("subtotal", sub), ("tax", tax), ("total", total)):
        raw = data.get(key)
        if raw not in (None, "") and val is None:
            issues.append({
                "code": "INVALID_NUMBER",
                "severity": "error",
                "field": key,
                "message": f"Invalid monetary value for {key}: {raw}",
            })
        if val is not None and val < 0:
            issues.append({
                "code": "NEGATIVE_VALUE",
                "severity": "error",
                "field": key,
                "message": f"Negative amount detected for {key}: {val}",
            })

    if None not in (sub, tax, total):
        expected = sub + tax
        if abs(expected - total) > Decimal("0.02"):
            issues.append({
                "code": "TOTAL_MISMATCH",
                "severity": "error",
                "field": "total",
                "message": f"Subtotal ({sub}) + Tax ({tax}) = {expected}, but Total is {total}",
            })

    items = data.get("line_items") or []
    item_sum = Decimal("0")
    usable = 0

    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        q, p, a = [money(item.get(k)) for k in ("quantity", "unit_price", "amount")]
        if None not in (q, p, a):
            usable += 1
            item_sum += a
            if q < 0 or p < 0 or a < 0:
                issues.append({
                    "code": "NEGATIVE_LINE_VALUE",
                    "severity": "error",
                    "field": f"line_items[{i}]",
                    "message": f"Negative value in line item #{i + 1}",
                })
            expected_amt = q * p
            if abs(expected_amt - a) > Decimal("0.02"):
                issues.append({
                    "code": "LINE_MISMATCH",
                    "severity": "error",
                    "field": f"line_items[{i}]",
                    "message": (
                        f"Line item #{i + 1}: {q} × {p} = {expected_amt}, "
                        f"but amount is {a}"
                    ),
                })

    if items and usable == len(items):
        if sub is not None and abs(item_sum - sub) > Decimal("0.02"):
            issues.append({
                "code": "SUBTOTAL_MISMATCH",
                "severity": "error",
                "field": "subtotal",
                "message": f"Line items sum ({item_sum}) does not equal subtotal ({sub})",
            })
        elif sub is None and tax is not None and total is not None:
            if abs(item_sum + tax - total) > Decimal("0.02"):
                issues.append({
                    "code": "LINE_TOTAL_MISMATCH",
                    "severity": "error",
                    "field": "total",
                    "message": f"Line items ({item_sum}) + tax ({tax}) != total ({total})",
                })

    # Duplicate detection against database
    if db is not None:
        if file_sha256:
            dup_file = (
                db.query(Document)
                .filter(Document.id != exclude_id, Document.sha256 == file_sha256)
                .first()
            )
            if dup_file:
                issues.append({
                    "code": "DUPLICATE_FILE",
                    "severity": "warning",
                    "field": "file",
                    "message": f"Identical file content already uploaded as '{dup_file.filename}' ({dup_file.id[:8]})",
                })

        if data.get("invoice_number") and data.get("supplier_name"):
            new_key = (_norm_key(data["invoice_number"]), _norm_key(data["supplier_name"]))
            existing_docs = (
                db.query(Document)
                .filter(
                    Document.id != exclude_id,
                    Document.status.in_(["completed", "review"]),
                )
                .all()
            )
            for other in existing_docs:
                try:
                    old = json.loads(other.data_json or "{}")
                except Exception:
                    continue
                old_key = (_norm_key(old.get("invoice_number")), _norm_key(old.get("supplier_name")))
                if old_key == new_key and new_key != ("", ""):
                    issues.append({
                        "code": "DUPLICATE_INVOICE",
                        "severity": "error",
                        "field": "invoice_number",
                        "message": (
                            f"Duplicate invoice '{data['invoice_number']}' from "
                            f"'{data['supplier_name']}' (matches '{other.filename}', id {other.id[:8]})"
                        ),
                    })
                    break

    return issues


def _compare_pair(doc_a: dict, doc_b: dict) -> dict:
    """Compare two extracted invoice records sharing the same normalized invoice number."""
    a_data = doc_a["data"]
    b_data = doc_b["data"]
    diffs = []

    for num_field in ("subtotal", "tax", "total"):
        va = money(a_data.get(num_field))
        vb = money(b_data.get(num_field))
        if va is not None and vb is not None and abs(va - vb) > Decimal("0.02"):
            diffs.append({
                "field": num_field,
                "source_a": str(va),
                "source_b": str(vb),
                "difference": str(abs(va - vb)),
            })

    for txt_field in ("supplier_name", "invoice_date", "currency"):
        va = (a_data.get(txt_field) or "").strip()
        vb = (b_data.get(txt_field) or "").strip()
        if va and vb and _norm_key(va) != _norm_key(vb):
            diffs.append({
                "field": txt_field,
                "source_a": va,
                "source_b": vb,
            })

    items_a = a_data.get("line_items") or []
    items_b = b_data.get("line_items") or []
    if items_a and items_b and len(items_a) != len(items_b):
        diffs.append({
            "field": "line_items_count",
            "source_a": str(len(items_a)),
            "source_b": str(len(items_b)),
        })

    types = sorted({doc_a["file_type"], doc_b["file_type"]})
    pair_type = f"{types[0].upper()} ↔ {types[1].upper()}"

    return {
        "invoice_number": a_data.get("invoice_number") or b_data.get("invoice_number"),
        "pair_type": pair_type,
        "status": "discrepancy" if diffs else "matched",
        "doc_a": {
            "id": doc_a["id"],
            "filename": doc_a["filename"],
            "file_type": doc_a["file_type"],
            "total": a_data.get("total"),
            "currency": a_data.get("currency"),
        },
        "doc_b": {
            "id": doc_b["id"],
            "filename": doc_b["filename"],
            "file_type": doc_b["file_type"],
            "total": b_data.get("total"),
            "currency": b_data.get("currency"),
        },
        "differences": diffs,
    }


def cross_verify_all(db) -> dict:
    """
    Reconcile invoices across all processed documents (PDF↔PDF, PDF↔Excel/CSV, Image↔PDF).
    Groups documents by normalized invoice_number and compares every pair.
    """
    docs = (
        db.query(Document)
        .filter(Document.status.in_(["completed", "review"]))
        .order_by(Document.created_at.desc())
        .all()
    )

    groups: dict[str, list[dict]] = {}
    for doc in docs:
        try:
            data = json.loads(doc.data_json or "{}")
        except Exception:
            continue
        inv = _norm_key(data.get("invoice_number"))
        if not inv:
            continue
        groups.setdefault(inv, []).append({
            "id": doc.id,
            "filename": doc.filename,
            "file_type": doc.file_type or "unknown",
            "data": data,
        })

    pairs = []
    matched_count = 0
    discrepancy_count = 0

    for _key, group in groups.items():
        if len(group) < 2:
            continue
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                result = _compare_pair(group[i], group[j])
                pairs.append(result)
                if result["status"] == "matched":
                    matched_count += 1
                else:
                    discrepancy_count += 1

    return {
        "total_invoice_groups": len(groups),
        "multi_source_groups": sum(1 for g in groups.values() if len(g) >= 2),
        "total_pairs_checked": len(pairs),
        "matched_pairs": matched_count,
        "discrepancy_pairs": discrepancy_count,
        "pairs": pairs,
    }
