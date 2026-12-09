"""Generate fictional inspection source documents and labelled ground truth."""
import argparse
import json
import os
from pathlib import Path

import pymupdf as fitz
from PIL import features
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = (
    "Food packaging", "General consumer goods", "Cosmetic packaging", "Electrical product labels",
)
PRODUCTS = (
    ("Silver Dune Tea", "Duneleaf", "SDT", "250 g"),
    ("Coastline Travel Flask", "Aster Quay", "CTF", "500 ml"),
    ("Cedar Cloud Balm", "Vela Meadow", "CCB", "30 g"),
    ("Tideglass Desk Light", "Tideglass", "TDL", "1 unit"),
    ("Saffron Trail Biscuits", "Duneleaf", "STB", "300 g"),
    ("Pine Harbor Organizer", "Aster Quay", "PHO", "1 unit"),
    ("Pearl Vale Hand Cream", "Vela Meadow", "PVC", "75 ml"),
    ("Canopy Task Lamp", "Tideglass", "CTL", "1 unit"),
)
CLIENTS = ("Northline Retail", "Quayfield Trading", "Harbor Market Co.", "Valegrove Supply",
           "Redwood Mercantile", "Lumen District Stores", "Stonepath Distribution", "Sundial Wholesale")
SUPPLIERS = ("Duneleaf Foods", "Aster Quay Products", "Vela Meadow Labs", "Tideglass Manufacturing")
REVIEWERS = ("Nora Haddad", "Mina Chen", "Samir Aziz", "Leila Rahman")
VARIANTS = ("complete", "missing-origin", "missing-batch", "unreadable", "bad-total",
            "sku-mismatch", "missing-arabic", "bad-dates", "duplicate", "low-resolution",
            "rotated", "multi-page", "multi-item", "scanned")
ARABIC = "بلد المنشأ: الإمارات العربية المتحدة"
LABELS = {
    "productName": "Product name", "brand": "Brand", "sku": "SKU", "model": "Model",
    "netQuantity": "Net quantity", "origin": "Country of origin", "manufacturer": "Manufacturer",
    "batch": "Batch number", "manufactureDate": "Manufacturing date", "expiryDate": "Expiry date",
    "ingredients": "Ingredients", "warnings": "Safety warnings", "arabic": "Arabic text",
    "invoiceNumber": "Invoice number", "invoiceDate": "Invoice date", "supplier": "Supplier",
    "supplierAddress": "Supplier address", "client": "Client", "clientAddress": "Client address",
    "currency": "Currency", "subtotal": "Subtotal", "tax": "Tax", "grandTotal": "Grand total",
}
STATUS = ("Awaiting Review", "Awaiting Review", "Approved", "Corrections Required",
          "Documents Uploaded", "Approved", "Awaiting Review", "Archived", "Approved",
          "Corrections Required", "Documents Uploaded", "Approved", "Awaiting Review", "Approved")


def title_font(size: int, bold: bool = False):
    font_candidates = [
        Path(os.environ.get("INSPECTFLOW_FONT_BOLD" if bold else "INSPECTFLOW_FONT", "")),
        Path("C:/Windows/Fonts/tahomabd.ttf" if bold else "C:/Windows/Fonts/tahoma.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/" + ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")),
    ]
    for path in font_candidates:
        if path.is_file():
            return ImageFont.truetype(path, size)
    raise RuntimeError("Set INSPECTFLOW_FONT and INSPECTFLOW_FONT_BOLD to Arabic-capable fonts.")


def shown(key, value):
    return LABELS[key] + ": " + value


def render_label(path: Path, fields: dict, variant: str, index: int):
    palette = [("#143e38", "#e7eee1"), ("#23374e", "#ecf1f5"), ("#634f62", "#f4ecf4"), ("#3f464d", "#eff0ee")]
    dark, light = palette[index % len(palette)]
    image = Image.new("RGB", (1150, 900), "white")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((24, 20, 1126, 877), 30, fill=light, outline=dark, width=2)
    draw.rounded_rectangle((24, 20, 1126, 176), 29, fill=dark)
    draw.rectangle((24, 143, 1126, 176), fill=dark)
    draw.text((72, 54), fields["brand"].upper(), font=title_font(42, True), fill="white")
    draw.text((75, 118), "PRODUCT LABEL  /  SYNTHETIC DEMONSTRATION", font=title_font(18), fill="#e5efed")
    for row, (key, value) in enumerate(fields.items()):
        if key == "arabic":
            if features.check("raqm"):
                draw.text((1065, 203 + row * 47), value, font=title_font(25), fill=dark, anchor="ra", direction="rtl")
            else:
                import arabic_reshaper
                from bidi.algorithm import get_display
                draw.text((1065, 203 + row * 47), get_display(arabic_reshaper.reshape(value)),
                          font=title_font(25), fill=dark, anchor="ra")
        else:
            draw.text((74, 206 + row * 47), shown(key, value), font=title_font(24), fill="#15232a")
    if variant == "low-resolution":
        image = image.resize((230, 180), Image.Resampling.LANCZOS)
    if variant == "rotated":
        image = image.rotate(90, expand=True)
    image.save(path, optimize=True)


def render_invoice(path: Path, pages: list[list[str]], variant: str):
    pdf = fitz.open()
    for index, rows in enumerate(pages):
        page = pdf.new_page(width=595, height=842)
        page.draw_rect(fitz.Rect(0, 0, 595, 122), fill=(0.075, 0.18, 0.24), color=None)
        page.insert_text((45, 55), "COMMERCIAL INVOICE", fontname="hebo", fontsize=23, color=(1, 1, 1))
        page.insert_text((46, 80), "SYNTHETIC DEMONSTRATION   /   PAGE " + str(index + 1), fontsize=10, color=(0.75, 0.86, 0.9))
        for position, row in enumerate(rows):
            page.insert_text((45, 156 + position * 27), row, fontsize=10.5, color=(0.09, 0.17, 0.22))
        page.insert_text((45, 795), "InspectFlow  /  Fictional example for engineering evaluation", fontsize=9)
    if variant == "scanned":
        scan = fitz.open()
        for page in pdf:
            output = scan.new_page(width=page.rect.width, height=page.rect.height)
            pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            output.insert_image(output.rect, stream=pixmap.tobytes("png"))
        scan.save(path, deflate=True, no_new_id=True)
        scan.close()
    else:
        pdf.save(path, deflate=True, no_new_id=True)
    pdf.close()


def generate(output: Path, count: int, demo=False):
    output.mkdir(parents=True, exist_ok=True)
    records = []
    for index in range(count):
        variant = VARIANTS[index % len(VARIANTS)]
        number = (2100 if demo else 5100) + index
        reference = ("IF-DEMO-" if demo else "IF-EVAL-") + str(number)
        name, brand, prefix, net = PRODUCTS[index % len(PRODUCTS)]
        sku = f"{prefix}-{number}"
        client = CLIENTS[index % len(CLIENTS)]
        supplier = SUPPLIERS[index % len(SUPPLIERS)]
        invoice = {
            "invoiceNumber": ("INV-DUP" if variant in {"duplicate", "complete"} else "INV-" + str(number)),
            "invoiceDate": "2026-11-30", "supplier": supplier, "supplierAddress": "14 Seafield Road, Example City",
            "client": client, "clientAddress": "8 Alder Wharf, Example City", "currency": "AED",
            "origin": "UAE",
        }
        label = {"productName": name, "brand": brand, "sku": sku, "model": prefix + "-A", "netQuantity": net,
                 "origin": "UAE", "manufacturer": supplier, "batch": "B" + str(number),
                 "manufactureDate": "2026-11-01", "expiryDate": "2027-11-01",
                 "ingredients": "Tea and natural flavour" if index % 4 == 0 else "See product specifications",
                 "warnings": "Store in a dry place", "arabic": ARABIC}
        if variant == "missing-origin":
            label.pop("origin")
        elif variant == "missing-batch":
            label.pop("batch")
        elif variant == "unreadable":
            label["origin"] = "[unreadable]"
        elif variant == "sku-mismatch":
            label["sku"] += "-X"
        elif variant == "missing-arabic":
            label.pop("arabic")
        elif variant == "bad-dates":
            label["expiryDate"] = "2026-10-01"
        rows = [[name, sku, "12", "10.50", "127.00" if variant == "bad-total" else "126.00",
                 "Retail carton", prefix + "-A", brand, net, "UAE", supplier, "B" + str(number)]]
        if variant in {"multi-item", "multi-page"}:
            rows.append(["Spare sample pack", "SAMPLE-" + str(number), "2", "5.00", "10.00"])
        subtotal = sum(float(row[4]) for row in rows)
        invoice.update(subtotal=f"{subtotal:.2f}", tax="5.00", grandTotal=f"{subtotal + 5:.2f}")
        invoice_lines = [shown(key, value) for key, value in invoice.items() if key not in {"subtotal", "tax", "grandTotal"}]
        item_lines = [" | ".join(row) for row in rows]
        totals = [shown(key, invoice[key]) for key in ("subtotal", "tax", "grandTotal")]
        pages = [invoice_lines + item_lines + totals]
        if variant == "multi-page":
            pages = [invoice_lines + item_lines[:1], item_lines[1:] + totals]
        invoice_file = f"{number}-invoice.pdf"
        label_file = f"{number}-label.png"
        render_invoice(output / invoice_file, pages, variant)
        render_label(output / label_file, label, variant, index)
        fixture = {
            "reference": reference, "client": client, "supplier": supplier, "reviewer": REVIEWERS[index % len(REVIEWERS)],
            "category": CATEGORIES[index % len(CATEGORIES)], "status": STATUS[index % len(STATUS)],
            "days": max(0, 15 - index) + index % 3, "variant": variant, "synthetic": True,
            "documents": [
                {"path": invoice_file, "kind": "Invoice", "pages": [
                    {"page": page, "text": "\n".join(lines)} for page, lines in enumerate(pages, 1)
                ]},
                {"path": label_file, "kind": "Artwork", "pages": [{"page": 1, "text": "\n".join(shown(key, value) for key, value in label.items())}]},
            ],
            "truth": {"invoice": invoice, "product": label, "lineItems": rows},
        }
        if demo and fixture["status"] == "Documents Uploaded":
            for document in fixture["documents"]:
                document["pages"] = []
        records.append(fixture)
    (output / "index.json").write_text(json.dumps(records, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return records


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "public" / "demo")
    parser.add_argument("--count", type=int, default=14)
    parser.add_argument("--evaluation", action="store_true")
    options = parser.parse_args()
    if not 1 <= options.count <= 200:
        parser.error("--count must be between 1 and 200")
    generate(options.output, options.count, demo=not options.evaluation)


if __name__ == "__main__":
    cli()

