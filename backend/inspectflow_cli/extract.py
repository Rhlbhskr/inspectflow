"""Native PDF and OCR extraction with page-linked evidence."""
import os
import re
import time
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from PIL import Image

from .models import Evidence, Extraction, Method, Page, Region

TITLES = {
    "invoiceNumber": r"invoice number|invoice no\.?|invoice #", "invoiceDate": "invoice date|date",
    "supplier": "supplier|seller", "supplierAddress": "supplier address", "client": "client|bill to|buyer",
    "clientAddress": "client address", "currency": "currency", "origin": "country of origin|origin|made in",
    "subtotal": "subtotal", "tax": "tax|vat", "taxRate": "tax rate|vat rate", "grandTotal": "grand total|amount due|invoice total",
    "productName": "product name|product|item", "description": "description", "sku": "sku|item code|stock code",
    "model": r"model|model number|model no\.?", "brand": "brand", "quantity": "quantity|qty",
    "unitPrice": "unit price", "lineTotal": "line total", "netQuantity": "net quantity|net weight|net volume",
    "manufacturer": "manufacturer", "batch": "batch number|batch|lot", "importer": "importer",
    "ingredients": "ingredients", "manufactureDate": "manufacturing date|mfg date|mfg",
    "expiryDate": "expiry date|expires|exp", "warnings": "safety warnings|warnings", "instructions": "usage instructions",
    "storage": "storage instructions", "barcode": "barcode", "marks": "visible certification markings",
    "english": "english text", "arabic": "arabic text|العربية",
}
INVOICE = ("invoiceNumber", "invoiceDate", "supplier", "supplierAddress", "client", "clientAddress",
           "currency", "subtotal", "tax", "grandTotal", "origin", "taxRate")
ITEM = ("productName", "description", "sku", "model", "brand", "quantity", "unitPrice",
        "lineTotal", "netQuantity", "origin", "manufacturer", "batch")
PRODUCT = ("productName", "brand", "model", "sku", "netQuantity", "origin", "manufacturer",
           "importer", "ingredients", "batch", "manufactureDate", "expiryDate", "warnings",
           "instructions", "storage", "barcode", "marks", "english", "arabic")
COLUMNS = ("productName", "sku", "quantity", "unitPrice", "lineTotal", "description", "model", "brand",
           "netQuantity", "origin", "manufacturer", "batch")


def identify(path: Path):
    if path.stat().st_size > 20 * 1024 * 1024:
        raise ValueError("Source document exceeds 20 MiB")
    with path.open("rb") as source:
        signature = source.read(8)
    if signature.startswith(b"%PDF-"):
        return "pdf"
    if signature.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
        return "image"
    raise ValueError("Expected a PDF, JPEG, or PNG file signature")


def preprocess(image: Image.Image, rotation=0, grayscale=False, contrast=False):
    frame = np.asarray(image.convert("RGB"))
    rotations = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}
    if rotation in rotations:
        frame = cv2.rotate(frame, rotations[rotation])
    if grayscale or contrast:
        frame = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
    if contrast:
        frame = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8)).apply(frame)
    height, width = frame.shape[:2]
    scale = min(1, 3000 / max(width, height))
    if scale < 1:
        frame = cv2.resize(frame, (max(1, int(width * scale)), max(1, int(height * scale))), interpolation=cv2.INTER_AREA)
    return Image.fromarray(frame)


def recognize(image: Image.Image, language: str):
    binding_data = os.environ.get("INSPECTFLOW_TESSDATA")
    if binding_data:
        import tesserocr
        with tesserocr.PyTessBaseAPI(path=binding_data, lang=language, psm=tesserocr.PSM.AUTO) as api:
            api.SetImage(image)
            return api.GetUTF8Text(), float(api.MeanTextConf())
    import pytesseract
    binary = os.environ.get("INSPECTFLOW_TESSERACT")
    if binary:
        pytesseract.pytesseract.tesseract_cmd = binary
    try:
        data = pytesseract.image_to_data(image, lang=language, timeout=35, output_type=pytesseract.Output.DICT)
    except pytesseract.TesseractNotFoundError as error:
        raise RuntimeError("Tesseract is unavailable. Install Tesseract and the requested language data.") from error
    positions = {}
    scores = []
    for text, score, block, paragraph, line in zip(data["text"], data["conf"], data["block_num"], data["par_num"], data["line_num"], strict=True):
        if text.strip() and float(score) >= 0:
            positions.setdefault((block, paragraph, line), []).append(text.strip())
            scores.append(float(score))
    return "\n".join(" ".join(words) for words in positions.values()), sum(scores) / len(scores) if scores else 0.0


def parse(document_id: str, kind: str, method: Method, pages: list[Page], duration: float, page_methods=None):
    per_page = {page.page: page for page in pages}

    def make(key, value=None, state="missing", page=None, quote="", line=None):
        source = per_page.get(page)
        confidence = None
        if source and quote and source.regions:
            match = next((region for region in source.regions if region.text.strip() == quote.strip()), None)
            confidence = match.confidence if match else None
        return Evidence(key=key, value=value[:5000] if value else None, state=state, page=page,
                        evidence=quote[:2500], line=line, documentId=document_id,
                        method=(page_methods or {}).get(page, method), confidence=confidence)

    def field(key, line=None):
        pattern = re.compile(r"^[^\S\r\n]*(?:" + TITLES[key] + r")[^\S\r\n]*[:：][^\S\r\n]*(.+)$", re.I | re.M)
        for page in pages:
            match = pattern.search(page.text)
            if match:
                value = match[1].strip()
                unreadable = bool(re.fullmatch(r"[?\[\] ]+|\[unreadable\]", value, re.I))
                return make(key, None if unreadable else value, "unreadable" if unreadable else "extracted",
                            page.page, match[0].strip(), line)
        return make(key, line=line)

    fields = [field(key) for key in (INVOICE if kind == "Invoice" else PRODUCT)]
    if kind == "Invoice":
        position = 0
        for page in pages:
            for row in page.text.splitlines():
                cells = re.split(r"\s*[|;\t]\s*| {2,}", row.strip())
                if not 5 <= len(cells) <= len(COLUMNS) or not cells[0] or not cells[1]:
                    continue
                if not all(re.fullmatch(r"[+-]?\d[\d,]*(?:\.\d+)?", cell) for cell in cells[2:5]):
                    continue
                position += 1
                if position > 500:
                    raise ValueError("Split invoices with more than 500 line items")
                values = dict(zip(COLUMNS, cells))
                fields.extend(make(key, values.get(key), "extracted" if values.get(key) else "missing",
                                   page.page, row, position) for key in ITEM)
        if not position:
            candidate = [field(key, 1) for key in ITEM]
            if any(item.key in {"sku", "quantity", "productName"} and item.value for item in candidate):
                fields.extend(candidate)
    else:
        arabic = next(item for item in fields if item.key == "arabic")
        if arabic.state == "missing":
            for page in pages:
                lines = "\n".join(row for row in page.text.splitlines() if re.search(r"[\u0620-\u06ff]", row)).strip()
                if lines:
                    fields[fields.index(arabic)] = make("arabic", lines, "extracted", page.page, lines)
                    break
    return Extraction(documentId=document_id, method=method, pages=pages, fields=fields, durationMs=duration)


def extract(path: Path, kind: str, *, language="eng+ara", mode="hybrid", rotation=0,
            grayscale=False, contrast=False, document_id=None, ocr: Callable = recognize):
    started = time.perf_counter()
    source = identify(path)
    pages = []
    methods = {}

    def scan(image: Image.Image, page: int):
        output = ocr(preprocess(image, rotation, grayscale, contrast), language)
        text, confidence = output[:2]
        regions = None
        if len(output) == 3:
            transforms = {90: lambda x, y: [y, 1 - x], 180: lambda x, y: [1 - x, 1 - y], 270: lambda x, y: [1 - y, x]}
            invert = transforms.get(rotation, lambda x, y: [x, y])
            regions = [Region(text=region["text"][:5000], confidence=region["confidence"],
                              points=[invert(x, y) for x, y in region["points"]]) for region in output[2][:1000]]
        pages.append(Page(page=page, text=text[:100_000], confidence=confidence, regions=regions))
        methods[page] = "ocr"

    if source == "image":
        if mode == "native":
            raise ValueError("Native text extraction requires a PDF")
        with Image.open(path) as image:
            scan(image, 1)
    else:
        with pymupdf.open(path) as pdf:
            if pdf.page_count > 40:
                raise ValueError("Split PDFs longer than 40 pages before processing")
            for number, page in enumerate(pdf, 1):
                native = page.get_text() if mode != "ocr" else ""
                if mode == "native" or sum(char.isalnum() for char in native) >= 12:
                    pages.append(Page(page=number, text=native[:100_000]))
                    methods[number] = "pdf-text"
                else:
                    size = max(page.rect.width, page.rect.height)
                    matrix = pymupdf.Matrix(min(2.4, 3000 / size), min(2.4, 3000 / size))
                    image = page.get_pixmap(matrix=matrix, alpha=False)
                    with Image.open(BytesIO(image.tobytes("png"))) as png:
                        scan(png, number)
    method = "ocr" if "ocr" in methods.values() else "pdf-text"
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "-", path.stem)[:80] or "document"
    result = parse(document_id or safe_id, kind, method, pages, 0, methods)
    result.durationMs = (time.perf_counter() - started) * 1000
    return result

