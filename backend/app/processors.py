"""Multi-format document ingestion, magic-byte validation, and OCR preprocessing."""

import csv
import gc
import io
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from decimal import Decimal, InvalidOperation


SUPPORTED_EXTENSIONS = {
    ".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".xlsx", ".xls", ".csv"
}

FILE_TYPE_MAP = {
    ".pdf": "pdf",
    ".jpg": "image",
    ".jpeg": "image",
    ".png": "image",
    ".tif": "image",
    ".tiff": "image",
    ".xlsx": "excel",
    ".xls": "excel",
    ".csv": "csv",
}

MAGIC_SIGNATURES = {
    ".pdf": [b"%PDF-"],
    ".png": [b"\x89PNG\r\n\x1a\n"],
    ".jpg": [b"\xff\xd8\xff"],
    ".jpeg": [b"\xff\xd8\xff"],
    ".tif": [b"II*\x00", b"MM\x00*"],
    ".tiff": [b"II*\x00", b"MM\x00*"],
    ".xlsx": [b"PK\x03\x04"],
    ".xls": [b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"],
}


def configure_tesseract() -> str | None:
    """Locate Tesseract binary including common Windows install locations."""
    import pytesseract

    env_cmd = os.getenv("TESSERACT_CMD")
    if env_cmd and Path(env_cmd).exists():
        pytesseract.pytesseract.tesseract_cmd = env_cmd
        return env_cmd

    found = shutil.which("tesseract")
    if found:
        pytesseract.pytesseract.tesseract_cmd = found
        return found

    win_candidates = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        str(Path.home() / "AppData/Local/Programs/Tesseract-OCR/tesseract.exe"),
    ]
    for candidate in win_candidates:
        if Path(candidate).exists():
            pytesseract.pytesseract.tesseract_cmd = candidate
            return candidate
    return None


def tesseract_status() -> dict:
    """Check whether Tesseract OCR is available and report version."""
    import pytesseract

    cmd = configure_tesseract()
    if not cmd:
        return {"available": False, "path": None, "version": None}
    try:
        version = str(pytesseract.get_tesseract_version())
        return {"available": True, "path": cmd, "version": version}
    except Exception as exc:
        return {"available": False, "path": cmd, "version": None, "error": str(exc)}


def validate_file_signature(header: bytes, suffix: str) -> tuple[bool, str]:
    """Validate basic file magic bytes to reject mismatched or clearly invalid uploads."""
    suffix = suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        return False, f"Unsupported extension: {suffix}"
    if suffix == ".csv":
        # Reject obvious binary executables disguised as CSV
        if header.startswith((b"MZ", b"\x7fELF", b"%PDF-", b"PK\x03\x04", b"\x89PNG")):
            return False, "File content does not match CSV format"
        if b"\x00" in header[:512]:
            return False, "Binary data detected inside CSV file"
        return True, "ok"
    expected = MAGIC_SIGNATURES.get(suffix)
    if expected and not any(header.startswith(sig) for sig in expected):
        return False, f"File header does not match expected {suffix.upper()} signature"
    return True, "ok"


@dataclass
class ParseResult:
    text: str
    page_count: int = 0
    sheet_count: int = 0
    ocr_pages: int = 0
    is_scanned: bool = False
    structured_data: dict | None = None
    warnings: list[str] = field(default_factory=list)


def money(x) -> Decimal | None:
    """Parse monetary strings into Decimal safely without inventing values."""
    if x is None or x == "":
        return None
    if isinstance(x, bool):
        return None
    try:
        cleaned = str(x).strip()
        cleaned = re.sub(r"(?i)\b(?:BDT|USD|EUR|GBP|INR|Tk\.?|Rs\.?)\b", "", cleaned)
        cleaned = (
            cleaned.replace("/-", "")
            .replace(",", "")
            .replace("$", "")
            .replace("€", "")
            .replace("£", "")
            .replace("৳", "")
            .replace("₹", "")
            .strip()
        )
        if not cleaned or cleaned in {"-", ".", "N/A", "n/a", "null", "None"}:
            return None
        # Handle parentheses negative accounting notation e.g. (100.00)
        if cleaned.startswith("(") and cleaned.endswith(")"):
            cleaned = "-" + cleaned[1:-1].strip()
        value = Decimal(cleaned)
        if not value.is_finite():
            return None
        return value
    except (InvalidOperation, ValueError):
        return None


def _preprocess_image(im, adaptive_threshold: bool = False):
    """Improve contrast and readability of scanned/poor-quality invoice images."""
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps

    image = ImageOps.exif_transpose(im)
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    gray = ImageOps.grayscale(image)

    # Upscale small images so Tesseract gets sufficient character height
    w, h = gray.size
    if w < 1200 and w > 0:
        scale = min(2.5, 1600.0 / w)
        new_size = (max(1, int(w * scale)), max(1, int(h * scale)))
        gray = gray.resize(new_size, Image.Resampling.LANCZOS)

    gray = ImageOps.autocontrast(gray, cutoff=1)
    gray = gray.filter(ImageFilter.MedianFilter(size=3))
    gray = ImageEnhance.Contrast(gray).enhance(1.7)
    gray = ImageEnhance.Sharpness(gray).enhance(1.5)

    if adaptive_threshold:
        # Simple global threshold fallback for very faint/noisy scans
        gray = gray.point(lambda p: 255 if p > 155 else 0, mode="1").convert("L")

    return gray


def _ocr_image(im) -> tuple[str, list[str]]:
    """Run Tesseract OCR with preprocessing and a threshold fallback for faint images."""
    import pytesseract

    warnings: list[str] = []
    if not configure_tesseract():
        raise RuntimeError(
            "Tesseract OCR is not installed or not found. "
            "Install Tesseract OCR to process scanned PDFs and images."
        )

    processed = _preprocess_image(im, adaptive_threshold=False)
    config = "--oem 3 --psm 6"
    text = pytesseract.image_to_string(processed, config=config).strip()

    # Retry with automatic page segmentation and binarization if text is sparse
    if len(text) < 25:
        warnings.append("Low OCR text density on initial pass; retried with threshold preprocessing.")
        alt = _preprocess_image(im, adaptive_threshold=True)
        alt_text = pytesseract.image_to_string(alt, config="--oem 3 --psm 3").strip()
        if len(alt_text) > len(text):
            text = alt_text

    return text, warnings


def _extract_structured_from_rows(rows: list[list[str]]) -> tuple[dict | None, str]:
    """
    Parse rows from CSV or Excel sheet preserving ALL columns.
    Supports:
      1. Key-value invoice format: [['Invoice Number', 'INV-1'], ...]
      2. Mixed format: key-value header rows + a line-items table header row
      3. Standard tabular invoice rows (where columns represent Description, Qty, Unit Price, Amount)
    """
    cleaned_rows: list[list[str]] = []
    for raw_row in rows:
        cells = [str(c).strip() if c is not None else "" for c in raw_row]
        # Trim trailing empty cells
        while cells and cells[-1] == "":
            cells.pop()
        if any(c != "" for c in cells):
            cleaned_rows.append(cells)

    if not cleaned_rows:
        return None, ""

    key_map = {
        "invoice number": "invoice_number",
        "invoice no": "invoice_number",
        "invoice no.": "invoice_number",
        "inv no": "invoice_number",
        "inv #": "invoice_number",
        "invoice #": "invoice_number",
        "bill no": "invoice_number",
        "invoice date": "invoice_date",
        "date": "invoice_date",
        "supplier": "supplier_name",
        "supplier name": "supplier_name",
        "vendor": "supplier_name",
        "vendor name": "supplier_name",
        "from": "supplier_name",
        "seller": "supplier_name",
        "customer": "customer_name",
        "customer name": "customer_name",
        "bill to": "customer_name",
        "client": "customer_name",
        "buyer": "customer_name",
        "subtotal": "subtotal",
        "sub total": "subtotal",
        "sub-total": "subtotal",
        "tax": "tax",
        "vat": "tax",
        "gst": "tax",
        "total": "total",
        "grand total": "total",
        "total amount": "total",
        "total due": "total",
        "amount due": "total",
        "currency": "currency",
    }

    item_header_aliases = {
        "description": "description",
        "item": "description",
        "product": "description",
        "service": "description",
        "particulars": "description",
        "qty": "quantity",
        "quantity": "quantity",
        "units": "quantity",
        "unit price": "unit_price",
        "unit_price": "unit_price",
        "rate": "unit_price",
        "price": "unit_price",
        "amount": "amount",
        "line total": "amount",
        "total price": "amount",
        "total": "amount",
    }

    extracted = {}
    line_items = []
    text_lines = []
    in_items = False
    col_mapping: dict[int, str] = {}

    for cells in cleaned_rows:
        lower_cells = [c.lower().strip() for c in cells]

        # Detect start of line-items header row
        matched_headers = {}
        for idx, val in enumerate(lower_cells):
            if val in item_header_aliases:
                target = item_header_aliases[val]
                if target not in matched_headers.values():
                    matched_headers[idx] = target

        if len(matched_headers) >= 3 and "description" in matched_headers.values():
            in_items = True
            col_mapping = matched_headers
            text_lines.append(" | ".join(cells))
            continue

        if in_items and col_mapping:
            first_key = lower_cells[0].rstrip(":")
            if first_key in {"subtotal", "sub total", "sub-total", "tax", "vat", "gst", "total", "grand total", "total due", "amount due", "currency"}:
                in_items = False
            else:
                item = {"description": None, "quantity": None, "unit_price": None, "amount": None}
                for idx, target in col_mapping.items():
                    if idx < len(cells) and cells[idx] != "":
                        if target == "description":
                            item["description"] = cells[idx]
                        else:
                            num = money(cells[idx])
                            item[target] = float(num) if num is not None else cells[idx]
                if any(v not in (None, "") for v in item.values()):
                    line_items.append(item)
                    text_lines.append(" | ".join(cells))
                    continue

        # Key-value row (2 columns, or label in col 0 and non-empty value in col 1)
        if len(cells) == 2 or (len(cells) >= 2 and lower_cells[0].rstrip(":") in key_map and all(c == "" for c in cells[2:])):
            label = cells[0].strip().rstrip(":")
            val = cells[1].strip()
            text_lines.append(f"{label}: {val}")
            mapped = key_map.get(label.lower())
            if mapped and val != "":
                if mapped in {"subtotal", "tax", "total"}:
                    num = money(val)
                    extracted[mapped] = float(num) if num is not None else val
                else:
                    extracted[mapped] = val
            continue

        # Check if it's a single-cell "Key: Value" line (like CSVs with plain lines)
        if len(cells) == 1 and ":" in cells[0]:
            text_lines.append(cells[0])
            k, v = cells[0].split(":", 1)
            mapped = key_map.get(k.strip().lower())
            if mapped and v.strip() != "":
                if mapped in {"subtotal", "tax", "total"}:
                    num = money(v.strip())
                    extracted[mapped] = float(num) if num is not None else v.strip()
                else:
                    extracted[mapped] = v.strip()
            continue

        # Preserve ALL columns for generic multi-column rows
        text_lines.append(" | ".join(cells))

    if extracted or line_items:
        structured = {
            "invoice_number": extracted.get("invoice_number"),
            "invoice_date": extracted.get("invoice_date"),
            "supplier_name": extracted.get("supplier_name"),
            "customer_name": extracted.get("customer_name"),
            "subtotal": extracted.get("subtotal"),
            "tax": extracted.get("tax"),
            "total": extracted.get("total"),
            "currency": extracted.get("currency"),
            "line_items": line_items,
        }
        return structured, "\n".join(text_lines)

    return None, "\n".join(text_lines)


def parse_document_rich(
    path: Path,
    suffix: str,
    progress_cb: Callable[[int, int], None] | None = None,
) -> ParseResult:
    """Parse PDF, image, Excel, or CSV into text plus metadata and optional structured data."""
    suffix = suffix.lower()

    if suffix == ".pdf":
        import pymupdf
        from PIL import Image

        max_pages = int(os.getenv("MAX_PDF_PAGES", "1200"))
        with pymupdf.open(path) as pdf:
            page_count = pdf.page_count
            if page_count == 0:
                raise ValueError("PDF contains no pages")
            if page_count > max_pages:
                raise ValueError(f"PDF has {page_count} pages, exceeding limit of {max_pages}")

            texts = []
            warnings = []
            ocr_pages = 0

            for idx, page in enumerate(pdf, start=1):
                content = page.get_text("text", sort=True).strip()
                if len(content) < 25:
                    ocr_pages += 1
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(2.0, 2.0), alpha=False)
                    try:
                        image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                        ocr_text, ocr_warn = _ocr_image(image)
                        content = ocr_text
                        for w in ocr_warn:
                            warnings.append(f"Page {idx}: {w}")
                        del image
                    finally:
                        del pix

                if page_count > 1:
                    texts.append(f"--- Page {idx} ---\n{content}")
                else:
                    texts.append(content)

                if progress_cb:
                    progress_cb(idx, page_count)

                # Keep peak memory low on 8GB RAM machines for large multi-page PDFs
                if idx % 25 == 0:
                    gc.collect()

            return ParseResult(
                text="\n\n".join(texts),
                page_count=page_count,
                ocr_pages=ocr_pages,
                is_scanned=(ocr_pages > 0 and ocr_pages == page_count),
                warnings=warnings,
            )

    if suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff"}:
        from PIL import Image

        with Image.open(path) as im:
            n_frames = getattr(im, "n_frames", 1)
            texts = []
            warnings = []
            for i in range(n_frames):
                im.seek(i)
                frame_text, frame_warn = _ocr_image(im.copy())
                if n_frames > 1:
                    texts.append(f"--- Frame {i + 1} ---\n{frame_text}")
                else:
                    texts.append(frame_text)
                warnings.extend(frame_warn)
                if progress_cb:
                    progress_cb(i + 1, n_frames)

            return ParseResult(
                text="\n\n".join(texts),
                page_count=n_frames,
                ocr_pages=n_frames,
                is_scanned=True,
                warnings=warnings,
            )

    if suffix in {".xlsx", ".xls"}:
        import pandas as pd

        sheets = pd.read_excel(path, sheet_name=None, header=None, dtype=str)
        texts = []
        merged_structured: dict | None = None
        sheet_names = list(sheets.keys())

        for s_idx, (name, df) in enumerate(sheets.items(), start=1):
            rows = df.fillna("").values.tolist()
            structured, sheet_text = _extract_structured_from_rows(rows)
            texts.append(f"Sheet: {name}\n{sheet_text}")
            if structured:
                if merged_structured is None:
                    merged_structured = structured
                else:
                    # Merge non-null fields and append additional line items from subsequent sheets
                    for k, v in structured.items():
                        if k == "line_items":
                            merged_structured["line_items"].extend(v or [])
                        elif merged_structured.get(k) in (None, "") and v not in (None, ""):
                            merged_structured[k] = v
            if progress_cb:
                progress_cb(s_idx, len(sheet_names))

        return ParseResult(
            text="\n\n".join(texts),
            sheet_count=len(sheet_names),
            structured_data=merged_structured,
        )

    if suffix == ".csv":
        raw = path.read_bytes()
        try:
            content = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            content = raw.decode("latin-1")

        rows = list(csv.reader(io.StringIO(content)))
        structured, csv_text = _extract_structured_from_rows(rows)
        if progress_cb:
            progress_cb(1, 1)

        return ParseResult(
            text=csv_text,
            sheet_count=1,
            structured_data=structured,
        )

    raise ValueError(f"Unsupported format: {suffix}")


def parse_document(path: Path, suffix: str) -> str:
    """Backward-compatible helper returning extracted text only."""
    return parse_document_rich(path, suffix).text
