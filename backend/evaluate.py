"""Genuine multi-format evaluation against synthetic labeled benchmark dataset.

Runs the real document processing, OCR, extraction, and validation pipeline on
samples/benchmark/ and writes measured results to docs/EVALUATION_RESULTS.json.
Never fabricates metrics.
"""

import json
import time
from collections import defaultdict
from pathlib import Path

from app.core import extract_with_meta, parse_document_rich, validate

ROOT = Path(__file__).resolve().parents[1]
BENCH_DIR = ROOT / "samples" / "benchmark"
LABELS_PATH = BENCH_DIR / "labels.json"


def _field_matches(expected, actual) -> bool:
    if expected is None:
        return actual in (None, "")
    if actual is None:
        return False
    if isinstance(expected, (int, float)):
        try:
            return abs(float(expected) - float(actual)) < 0.01
        except (ValueError, TypeError):
            return False
    return str(expected).strip().casefold() == str(actual).strip().casefold()


def run_evaluation():
    if not LABELS_PATH.exists():
        raise FileNotFoundError(
            f"{LABELS_PATH} missing. Run `python generate_samples.py` first."
        )

    labels = json.loads(LABELS_PATH.read_text(encoding="utf-8"))
    total_start = time.perf_counter()

    total_fields = 0
    correct_fields = 0
    succeeded = 0
    failed = 0
    validation_checks_total = 0
    validation_checks_passed = 0
    by_category = defaultdict(lambda: {"docs": 0, "succeeded": 0, "failed": 0, "correct": 0, "fields": 0, "ms": 0.0})
    details = []

    for filename, meta in labels.items():
        path = BENCH_DIR / filename
        cat = meta["category"]
        expected_fields = meta.get("fields", {})
        expected_issues = set(meta.get("expected_issues", []))
        expect_success = meta.get("expect_success", True)

        by_category[cat]["docs"] += 1
        t0 = time.perf_counter()

        try:
            parsed = parse_document_rich(path, path.suffix)
            data, method, _conf = extract_with_meta(
                parsed.text,
                structured_hint=parsed.structured_data,
            )
            issues = validate(data)
            duration_ms = round((time.perf_counter() - t0) * 1000, 2)

            succeeded += 1
            by_category[cat]["succeeded"] += 1
            by_category[cat]["ms"] = round(by_category[cat]["ms"] + duration_ms, 2)

            field_hits = 0
            mismatches = {}
            for k, exp_val in expected_fields.items():
                act_val = data.get(k)
                total_fields += 1
                by_category[cat]["fields"] += 1
                if _field_matches(exp_val, act_val):
                    field_hits += 1
                    correct_fields += 1
                    by_category[cat]["correct"] += 1
                else:
                    mismatches[k] = {"expected": exp_val, "actual": act_val}

            actual_issue_codes = {i["code"] for i in issues}
            if expect_success:
                validation_checks_total += 1
                val_ok = expected_issues.issubset(actual_issue_codes) and (
                    True if expected_issues else not any(i.get("severity") == "error" for i in issues)
                )
                if val_ok:
                    validation_checks_passed += 1
            else:
                val_ok = False

            details.append({
                "file": filename,
                "category": cat,
                "status": "parsed",
                "method": method,
                "ocr_pages": parsed.ocr_pages,
                "correct_fields": field_hits,
                "total_fields": len(expected_fields),
                "mismatches": mismatches,
                "detected_issues": sorted(actual_issue_codes),
                "expected_issues": sorted(expected_issues),
                "validation_check_passed": val_ok,
                "line_items_extracted": len(data.get("line_items") or []),
                "duration_ms": duration_ms,
            })
        except Exception as exc:
            duration_ms = round((time.perf_counter() - t0) * 1000, 2)
            failed += 1
            by_category[cat]["failed"] += 1
            by_category[cat]["ms"] = round(by_category[cat]["ms"] + duration_ms, 2)
            details.append({
                "file": filename,
                "category": cat,
                "status": "failed",
                "expected_failure": not expect_success,
                "error": str(exc)[:300],
                "duration_ms": duration_ms,
            })

    total_ms = round((time.perf_counter() - total_start) * 1000, 2)
    doc_count = len(labels)

    category_summary = {}
    for cat, stats in by_category.items():
        category_summary[cat] = {
            "documents": stats["docs"],
            "succeeded": stats["succeeded"],
            "failed": stats["failed"],
            "field_exact_match_accuracy": round(stats["correct"] / stats["fields"], 4) if stats["fields"] else None,
            "avg_duration_ms": round(stats["ms"] / stats["docs"], 2) if stats["docs"] else 0.0,
        }

    report = {
        "dataset": "12 synthetic multi-format benchmark files (PDF digital, PDF scanned OCR, PNG, degraded JPG, multi-frame TIFF, multi-sheet XLSX, CSV, corrupted PDF)",
        "note": "Synthetic benchmark for functional verification; NOT a substitute for evaluating on real-world production invoices.",
        "total_documents": doc_count,
        "valid_documents_expected": sum(1 for m in labels.values() if m.get("expect_success", True)),
        "succeeded_documents": succeeded,
        "failed_documents": failed,
        "document_success_rate": round(succeeded / doc_count, 4) if doc_count else 0.0,
        "document_failure_rate": round(failed / doc_count, 4) if doc_count else 0.0,
        "field_exact_match_accuracy": round(correct_fields / total_fields, 4) if total_fields else None,
        "correct_fields": correct_fields,
        "total_fields": total_fields,
        "validation_rule_accuracy": round(validation_checks_passed / validation_checks_total, 4) if validation_checks_total else None,
        "total_processing_ms": total_ms,
        "avg_processing_ms_per_doc": round(total_ms / doc_count, 2) if doc_count else 0.0,
        "by_category": category_summary,
        "details": details,
    }

    out_path = ROOT / "docs" / "EVALUATION_RESULTS.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    run_evaluation()
