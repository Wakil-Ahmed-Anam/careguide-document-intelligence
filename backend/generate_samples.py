"""Generate realistic synthetic multi-format invoice benchmark files (no real customer data).

Creates samples/benchmark/ containing:
- Digital PDF, multi-page PDF, scanned raster PDF (OCR), corrupted PDF
- Clean PNG, degraded/noisy JPG (poor image quality), 2-frame TIFF
- Multi-sheet XLSX, mismatched XLSX (for PDF<->Excel cross-verification)
- Matching CSV, line-item mismatch CSV, missing-fields CSV
Plus samples/benchmark/labels.json ground-truth labels for evaluate.py.
"""

import csv
import json
import random
from pathlib import Path

from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "samples" / "benchmark"


def _load_font(size: int):
    candidates = [
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\calibri.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _render_text_image(lines: list[str], size=(1400, 1000), fg=(15, 23, 42), bg=(255, 255, 255), font_size=34):
    img = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(img)
    font = _load_font(font_size)
    y = 70
    for line in lines:
        draw.text((80, y), line, fill=fg, font=font)
        y += font_size + 22
    return img


def _make_digital_pdf(path: Path, pages: list[list[str]]):
    doc = pymupdf.open()
    for lines in pages:
        page = doc.new_page(width=595, height=842)
        y = 70
        for i, line in enumerate(lines):
            size = 18 if i == 0 else 11.5
            page.insert_text((50, y), line, fontsize=size, fontname="helv")
            y += 28 if i == 0 else 20
    doc.save(path)
    doc.close()


def _make_scanned_pdf(path: Path, lines: list[str]):
    img = _render_text_image(lines, size=(1650, 2200), font_size=40)
    # Save raster image directly into PDF with NO selectable text layer
    tmp_png = path.with_suffix(".tmp.png")
    img.save(tmp_png, dpi=(200, 200))
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, filename=str(tmp_png))
    doc.save(path)
    doc.close()
    tmp_png.unlink(missing_ok=True)


def generate():
    OUT.mkdir(parents=True, exist_ok=True)

    # 1. Clean digital PDF with line items
    _make_digital_pdf(
        OUT / "inv_101_digital.pdf",
        [[
            "TAX INVOICE",
            "Invoice Number: INV-2026-101",
            "Invoice Date: 2026-11-10",
            "Supplier: Dhaka MedSupply Ltd",
            "Customer: Care Guide Bangladesh",
            "Description | Qty | Unit Price | Amount",
            "Home Care First Aid Kit | 4 | 500.00 | 2000.00",
            "Digital Thermometer | 2 | 750.00 | 1500.00",
            "Subtotal: 3500.00",
            "Tax: 525.00",
            "Total: 4025.00",
            "Currency: BDT",
        ]],
    )

    # 2. Multi-page digital PDF (2 pages)
    _make_digital_pdf(
        OUT / "inv_102_multipage.pdf",
        [
            [
                "COMMERCIAL INVOICE - PAGE 1",
                "Invoice Number: INV-2026-102",
                "Invoice Date: 2026-11-12",
                "Supplier: Cottage Medical Equipment",
                "Customer: Cottage Home Care",
                "Description | Qty | Unit Price | Amount",
                "Patient Monitoring Sensor | 3 | 1200.00 | 3600.00",
            ],
            [
                "INVOICE SUMMARY - PAGE 2",
                "Continued from INV-2026-102",
                "Disposable Gloves Box | 10 | 140.00 | 1400.00",
                "Subtotal: 5000.00",
                "Tax: 500.00",
                "Total: 5500.00",
                "Currency: USD",
            ],
        ],
    )

    # 3. Scanned raster PDF (forces OCR fallback)
    _make_scanned_pdf(
        OUT / "inv_103_scanned.pdf",
        [
            "SCANNED INVOICE",
            "Invoice Number: INV-2026-103",
            "Invoice Date: 2026-11-14",
            "Supplier: GreenCare Diagnostics",
            "Customer: Care Guide Bangladesh",
            "Subtotal: 2000.00",
            "Tax: 300.00",
            "Total: 2300.00",
            "Currency: BDT",
        ],
    )

    # 4. Clean PNG invoice (OCR)
    _render_text_image([
        "INVOICE",
        "Invoice Number: INV-2026-104",
        "Invoice Date: 2026-11-15",
        "Supplier: Prime Healthcare Supplies",
        "Customer: Cottage Home Care",
        "Subtotal: 8000.00",
        "Tax: 1200.00",
        "Total: 9200.00",
        "Currency: BDT",
    ]).save(OUT / "inv_104_clean.png")

    # 5. Low-quality degraded JPG (faint contrast + slight blur + noise)
    low_q = _render_text_image(
        [
            "INVOICE",
            "Invoice Number: INV-2026-105",
            "Invoice Date: 2026-11-16",
            "Supplier: City Pharmacy Mart",
            "Customer: Care Guide",
            "Subtotal: 1500.00",
            "Tax: 150.00",
            "Total: 1650.00",
            "Currency: BDT",
        ],
        fg=(90, 95, 105),
        bg=(230, 232, 236),
        font_size=36,
    )
    low_q = low_q.filter(ImageFilter.GaussianBlur(radius=0.6))
    rng = random.Random(42)
    pixels = low_q.load()
    w, h = low_q.size
    for _ in range(3000):
        px = rng.randrange(0, w)
        py = rng.randrange(0, h)
        val = rng.randint(180, 240)
        pixels[px, py] = (val, val, val)
    low_q.save(OUT / "inv_105_low_quality.jpg", quality=55)

    # 6. Multi-frame TIFF (2 frames)
    frame1 = _render_text_image([
        "INVOICE PAGE 1",
        "Invoice Number: INV-2026-106",
        "Invoice Date: 2026-11-18",
        "Supplier: Apex Lab Instruments",
        "Customer: Care Guide",
    ])
    frame2 = _render_text_image([
        "INVOICE PAGE 2",
        "Subtotal: 3000.00",
        "Tax: 450.00",
        "Total: 3450.00",
        "Currency: USD",
    ])
    frame1.save(
        OUT / "inv_106_multiframe.tiff",
        save_all=True,
        append_images=[frame2],
        compression="tiff_deflate",
    )

    # 7. Multi-sheet XLSX (clean)
    wb = Workbook()
    s1 = wb.active
    s1.title = "Summary"
    for r in [
        ["Invoice Number", "INV-2026-107"],
        ["Invoice Date", "2026-11-20"],
        ["Supplier", "CareLogix Distributions"],
        ["Customer", "Care Guide Bangladesh"],
        ["Subtotal", 6000.00],
        ["Tax", 900.00],
        ["Total", 6900.00],
        ["Currency", "BDT"],
    ]:
        s1.append(r)
    s2 = wb.create_sheet("LineItems")
    s2.append(["Description", "Quantity", "Unit Price", "Amount"])
    s2.append(["Sterile Dressing Pack", 20, 150.00, 3000.00])
    s2.append(["Pulse Oximeter", 3, 1000.00, 3000.00])
    wb.save(OUT / "inv_107_multisheet.xlsx")

    # 8. XLSX with TOTAL_MISMATCH sharing INV-2026-101 (cross-verification discrepancy demo!)
    wb_bad = Workbook()
    sb = wb_bad.active
    sb.title = "InvoiceLedger"
    for r in [
        ["Invoice Number", "INV-2026-101"],
        ["Invoice Date", "2026-11-10"],
        ["Supplier", "Dhaka MedSupply Ltd"],
        ["Customer", "Care Guide Bangladesh"],
        ["Subtotal", 3500.00],
        ["Tax", 525.00],
        ["Total", 4200.00],
        ["Currency", "BDT"],
    ]:
        sb.append(r)
    wb_bad.save(OUT / "inv_108_mismatch.xlsx")

    # 9. Matching CSV for INV-2026-102 (cross-verification match demo!)
    with (OUT / "inv_109_matching.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Invoice Number", "INV-2026-102"])
        w.writerow(["Invoice Date", "2026-11-12"])
        w.writerow(["Supplier", "Cottage Medical Equipment"])
        w.writerow(["Customer", "Cottage Home Care"])
        w.writerow(["Subtotal", "5000.00"])
        w.writerow(["Tax", "500.00"])
        w.writerow(["Total", "5500.00"])
        w.writerow(["Currency", "USD"])

    # 10. CSV with line item mismatch & subtotal mismatch
    with (OUT / "inv_110_line_mismatch.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Invoice Number", "INV-2026-110"])
        w.writerow(["Invoice Date", "2026-11-22"])
        w.writerow(["Supplier", "QuickMed Logistics"])
        w.writerow(["Customer", "Care Guide"])
        w.writerow(["Description", "Quantity", "Unit Price", "Amount"])
        w.writerow(["IV Stand", "2", "1000.00", "2500.00"])
        w.writerow(["Subtotal", "2000.00"])
        w.writerow(["Tax", "200.00"])
        w.writerow(["Total", "2200.00"])
        w.writerow(["Currency", "BDT"])

    # 11. CSV with missing fields (must stay null, never invented!)
    with (OUT / "inv_111_missing_fields.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Invoice Number", "INV-2026-111"])
        w.writerow(["Subtotal", "500.00"])
        w.writerow(["Tax", "50.00"])
        w.writerow(["Total", "550.00"])
        w.writerow(["Currency", "USD"])

    # 12. Corrupted PDF (must fail gracefully)
    (OUT / "inv_112_corrupted.pdf").write_bytes(b"%PDF-1.4\n%%%CORRUPTED_GARBAGE_BYTES%%%")

    labels = {
        "inv_101_digital.pdf": {
            "category": "pdf_digital",
            "expect_success": True,
            "expected_issues": [],
            "fields": {
                "invoice_number": "INV-2026-101",
                "invoice_date": "2026-11-10",
                "supplier_name": "Dhaka MedSupply Ltd",
                "customer_name": "Care Guide Bangladesh",
                "subtotal": 3500.0,
                "tax": 525.0,
                "total": 4025.0,
                "currency": "BDT",
            },
        },
        "inv_102_multipage.pdf": {
            "category": "pdf_digital",
            "expect_success": True,
            "expected_issues": [],
            "fields": {
                "invoice_number": "INV-2026-102",
                "invoice_date": "2026-11-12",
                "supplier_name": "Cottage Medical Equipment",
                "customer_name": "Cottage Home Care",
                "subtotal": 5000.0,
                "tax": 500.0,
                "total": 5500.0,
                "currency": "USD",
            },
        },
        "inv_103_scanned.pdf": {
            "category": "pdf_scanned_ocr",
            "expect_success": True,
            "expected_issues": [],
            "fields": {
                "invoice_number": "INV-2026-103",
                "invoice_date": "2026-11-14",
                "supplier_name": "GreenCare Diagnostics",
                "customer_name": "Care Guide Bangladesh",
                "subtotal": 2000.0,
                "tax": 300.0,
                "total": 2300.0,
                "currency": "BDT",
            },
        },
        "inv_104_clean.png": {
            "category": "image_ocr",
            "expect_success": True,
            "expected_issues": [],
            "fields": {
                "invoice_number": "INV-2026-104",
                "invoice_date": "2026-11-15",
                "supplier_name": "Prime Healthcare Supplies",
                "customer_name": "Cottage Home Care",
                "subtotal": 8000.0,
                "tax": 1200.0,
                "total": 9200.0,
                "currency": "BDT",
            },
        },
        "inv_105_low_quality.jpg": {
            "category": "image_ocr_degraded",
            "expect_success": True,
            "expected_issues": [],
            "fields": {
                "invoice_number": "INV-2026-105",
                "invoice_date": "2026-11-16",
                "supplier_name": "City Pharmacy Mart",
                "customer_name": "Care Guide",
                "subtotal": 1500.0,
                "tax": 150.0,
                "total": 1650.0,
                "currency": "BDT",
            },
        },
        "inv_106_multiframe.tiff": {
            "category": "image_ocr_tiff",
            "expect_success": True,
            "expected_issues": [],
            "fields": {
                "invoice_number": "INV-2026-106",
                "invoice_date": "2026-11-18",
                "supplier_name": "Apex Lab Instruments",
                "customer_name": "Care Guide",
                "subtotal": 3000.0,
                "tax": 450.0,
                "total": 3450.0,
                "currency": "USD",
            },
        },
        "inv_107_multisheet.xlsx": {
            "category": "excel",
            "expect_success": True,
            "expected_issues": [],
            "fields": {
                "invoice_number": "INV-2026-107",
                "invoice_date": "2026-11-20",
                "supplier_name": "CareLogix Distributions",
                "customer_name": "Care Guide Bangladesh",
                "subtotal": 6000.0,
                "tax": 900.0,
                "total": 6900.0,
                "currency": "BDT",
            },
        },
        "inv_108_mismatch.xlsx": {
            "category": "excel",
            "expect_success": True,
            "expected_issues": ["TOTAL_MISMATCH"],
            "fields": {
                "invoice_number": "INV-2026-101",
                "invoice_date": "2026-11-10",
                "supplier_name": "Dhaka MedSupply Ltd",
                "customer_name": "Care Guide Bangladesh",
                "subtotal": 3500.0,
                "tax": 525.0,
                "total": 4200.0,
                "currency": "BDT",
            },
        },
        "inv_109_matching.csv": {
            "category": "csv",
            "expect_success": True,
            "expected_issues": [],
            "fields": {
                "invoice_number": "INV-2026-102",
                "invoice_date": "2026-11-12",
                "supplier_name": "Cottage Medical Equipment",
                "customer_name": "Cottage Home Care",
                "subtotal": 5000.0,
                "tax": 500.0,
                "total": 5500.0,
                "currency": "USD",
            },
        },
        "inv_110_line_mismatch.csv": {
            "category": "csv",
            "expect_success": True,
            "expected_issues": ["LINE_MISMATCH", "SUBTOTAL_MISMATCH"],
            "fields": {
                "invoice_number": "INV-2026-110",
                "invoice_date": "2026-11-22",
                "supplier_name": "QuickMed Logistics",
                "customer_name": "Care Guide",
                "subtotal": 2000.0,
                "tax": 200.0,
                "total": 2200.0,
                "currency": "BDT",
            },
        },
        "inv_111_missing_fields.csv": {
            "category": "csv",
            "expect_success": True,
            "expected_issues": ["MISSING_FIELD"],
            "fields": {
                "invoice_number": "INV-2026-111",
                "invoice_date": None,
                "supplier_name": None,
                "customer_name": None,
                "subtotal": 500.0,
                "tax": 50.0,
                "total": 550.0,
                "currency": "USD",
            },
        },
        "inv_112_corrupted.pdf": {
            "category": "corrupted",
            "expect_success": False,
            "expected_issues": [],
            "fields": {},
        },
    }

    (OUT / "labels.json").write_text(json.dumps(labels, indent=2), encoding="utf-8")
    print(f"Generated {len(labels)} synthetic benchmark files in {OUT}")


if __name__ == "__main__":
    generate()
