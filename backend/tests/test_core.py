"""Unit & integration tests for document parsing, OCR, extraction, validation, and cross-verification."""

import json
from pathlib import Path

import pytest
from openpyxl import Workbook
from PIL import Image, ImageDraw
import pymupdf

from app.core import (
    Document,
    Session,
    cross_verify_all,
    heuristic_extract,
    parse_document,
    parse_document_rich,
    tesseract_status,
    validate,
    validate_file_signature,
)


def test_heuristic_extract_and_validate():
    text = (
        "Invoice Number: INV-12\n"
        "Invoice Date: 2026-10-20\n"
        "Supplier: Example Supplies Ltd\n"
        "Customer: Care Guide\n"
        "Subtotal: 100.00\n"
        "Tax: 15.00\n"
        "Total: 115.00\n"
        "Currency: USD"
    )
    d = heuristic_extract(text)
    assert d["invoice_number"] == "INV-12"
    assert d["invoice_date"] == "2026-10-20"
    assert d["supplier_name"] == "Example Supplies Ltd"
    assert d["customer_name"] == "Care Guide"
    assert d["subtotal"] == 100.0
    assert d["tax"] == 15.0
    assert d["total"] == 115.0
    assert d["currency"] == "USD"
    assert not validate(d)


def test_heuristic_currency_symbols_and_dates():
    text = (
        "Inv #: CG-88\n"
        "Date: 25/10/2026\n"
        "Vendor: Bangla Care\n"
        "Subtotal: ৳1,000.00\n"
        "VAT: ৳150.00\n"
        "Grand Total: ৳1,150.00"
    )
    d = heuristic_extract(text)
    assert d["invoice_number"] == "CG-88"
    assert d["invoice_date"] == "2026-10-25"
    assert d["currency"] == "BDT"
    assert d["total"] == 1150.0


def test_line_items_pipe_extraction():
    text = (
        "Invoice Number: INV-55\n"
        "Date: 2026-11-01\n"
        "Supplier: Care Supply\n"
        "Bandages | 4 | 25.00 | 100.00\n"
        "Gloves | 2 | 50.00 | 100.00\n"
        "Subtotal: 200.00\n"
        "Tax: 20.00\n"
        "Total: 220.00\n"
        "USD"
    )
    d = heuristic_extract(text)
    assert len(d["line_items"]) == 2
    assert d["line_items"][0]["amount"] == 100.0
    assert not validate(d)


def test_invalid_total_and_negative():
    d = {
        "invoice_number": "A",
        "invoice_date": "2026-01-01",
        "supplier_name": "X",
        "subtotal": 100,
        "tax": 5,
        "total": 200,
        "currency": "USD",
        "line_items": [],
    }
    codes = {x["code"] for x in validate(d)}
    assert "TOTAL_MISMATCH" in codes

    d_neg = dict(d, subtotal=-10, total=-5)
    codes_neg = {x["code"] for x in validate(d_neg)}
    assert "NEGATIVE_VALUE" in codes_neg


def test_missing_fields_no_hallucination():
    d = heuristic_extract("Invoice Number: ONLY-ONE\nTotal: 500.00\nUSD")
    assert d["invoice_date"] is None
    assert d["supplier_name"] is None
    codes = {x["code"] for x in validate(d)}
    assert "MISSING_FIELD" in codes


def test_line_item_and_subtotal_mismatch():
    d = {
        "invoice_number": "A",
        "invoice_date": "2026-01-01",
        "supplier_name": "X",
        "subtotal": 10,
        "tax": 0,
        "total": 10,
        "currency": "USD",
        "line_items": [{"description": "Item", "quantity": 2, "unit_price": 5, "amount": 9}],
    }
    codes = {x["code"] for x in validate(d)}
    assert "LINE_MISMATCH" in codes
    assert "SUBTOTAL_MISMATCH" in codes


def test_csv_with_blank_line_and_items(tmp_path: Path):
    p = tmp_path / "inv.csv"
    p.write_text(
        "\nInvoice Number,INV-CSV-1\n"
        "Invoice Date,2026-11-02\n"
        "Supplier,CSV Vendor\n"
        "Description,Quantity,Unit Price,Amount\n"
        "Service A,2,50,100\n"
        "Subtotal,100\n"
        "Tax,15\n"
        "Total,115\n"
        "Currency,BDT\n",
        encoding="utf-8",
    )
    res = parse_document_rich(p, ".csv")
    assert res.structured_data is not None
    assert res.structured_data["invoice_number"] == "INV-CSV-1"
    assert len(res.structured_data["line_items"]) == 1
    assert res.structured_data["line_items"][0]["amount"] == 100.0


def test_multisheet_xlsx_preserves_all_columns(tmp_path: Path):
    p = tmp_path / "data.xlsx"
    wb = Workbook()
    ws1 = wb.active
    ws1.title = "Header"
    ws1.append(["Invoice Number", "INV-XL-1"])
    ws1.append(["Supplier", "Excel Co"])
    ws2 = wb.create_sheet("Items")
    ws2.append(["Description", "Quantity", "Unit Price", "Amount"])
    ws2.append(["Widget", 3, 200, 600])
    wb.save(p)

    res = parse_document_rich(p, ".xlsx")
    assert res.sheet_count == 2
    assert "Widget" in res.text
    assert "600" in res.text
    assert res.structured_data["invoice_number"] == "INV-XL-1"
    assert res.structured_data["line_items"][0]["amount"] == 600.0


def test_multipage_digital_pdf(tmp_path: Path):
    p = tmp_path / "multi.pdf"
    doc = pymupdf.open()
    for page_no in (1, 2):
        page = doc.new_page()
        page.insert_text((50, 80), f"Invoice Page {page_no} Content with enough characters for digital extraction")
    doc.save(p)
    doc.close()

    res = parse_document_rich(p, ".pdf")
    assert res.page_count == 2
    assert res.ocr_pages == 0
    assert "Page 1" in res.text and "Page 2" in res.text


def test_corrupted_pdf_fails_gracefully(tmp_path: Path):
    p = tmp_path / "broken.pdf"
    p.write_bytes(b"not a valid pdf")
    with pytest.raises(Exception):
        parse_document(p, ".pdf")


def test_magic_byte_validation():
    assert validate_file_signature(b"%PDF-1.7...", ".pdf")[0] is True
    assert validate_file_signature(b"MZ\x90\x00...", ".pdf")[0] is False
    assert validate_file_signature(b"MZ\x90\x00...", ".csv")[0] is False
    assert validate_file_signature(b"Invoice Number,A-1\n", ".csv")[0] is True
    assert validate_file_signature(b"\x89PNG\r\n\x1a\n...", ".png")[0] is True
    assert validate_file_signature(b"fake", ".png")[0] is False


@pytest.mark.skipif(not tesseract_status()["available"], reason="Tesseract OCR not installed")
def test_png_ocr_roundtrip(tmp_path: Path):
    from PIL import ImageFont

    font = None
    for candidate in (
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(candidate).exists():
            font = ImageFont.truetype(candidate, 38)
            break

    img = Image.new("RGB", (1200, 500), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((60, 80), "Invoice Number: OCR-99", fill=(0, 0, 0), font=font)
    draw.text((60, 160), "Total: 500.00", fill=(0, 0, 0), font=font)
    p = tmp_path / "ocr.png"
    img.save(p)
    res = parse_document_rich(p, ".png")
    assert res.is_scanned is True
    assert "OCR-99" in res.text or "500" in res.text
