"""Shared rendering for the API, CLI, and desktop file workflows."""
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pandas as pd
from docx import Document as WordDocument
from docx.enum.section import WD_ORIENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo
from PIL import Image
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Image as PDFImage, LongTable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, TableStyle
from xml.sax.saxutils import escape

from inspectflow_cli.validate import decimal

from .analytics import approved, metrics
from .compliance import effective_fields
from .workspace import safe_name

NAVY = "17354A"
TEAL = "19695E"
MIMES = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "zip": "application/zip"}
DISCLAIMER = "Findings and recommendations require reviewer verification. Visible marks document appearance only. Local reviewer identity is self-reported."


@dataclass
class Section:
    title: str
    columns: list[str]
    rows: list


@dataclass
class Artifact:
    title: str
    reference: str
    status: str
    sections: list[Section]
    images: list[tuple[str, bytes, int, int]]


def safe(value):
    if isinstance(value, str):
        value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)[:32760]
        if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
    return value


def add_sheet(workbook, title, headers, rows):
    sheet = workbook.create_sheet(title)
    sheet.append(headers)
    frame = pd.DataFrame(rows, columns=headers, dtype=object)
    for row in frame.where(pd.notna(frame), None).itertuples(index=False, name=None):
        sheet.append([safe(value) for value in row])
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    if sheet.max_row > 1:
        table = Table(displayName=f"InspectFlowTable{len(workbook.worksheets)}", ref=sheet.dimensions)
        table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        sheet.add_table(table)
    for cell in sheet[1]:
        cell.fill = PatternFill("solid", fgColor=NAVY)
        cell.font = Font(color="FFFFFF", bold=True)
    for index, header in enumerate(headers, 1):
        sheet.column_dimensions[get_column_letter(index)].width = 46 if header in {"Evidence", "Value", "Error", "English", "Arabic"} else 21
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if isinstance(cell.value, datetime):
                cell.number_format = "yyyy-mm-dd hh:mm"
            elif isinstance(cell.value, (int, float)) and headers[cell.column - 1] not in {"Line", "Page"}:
                cell.number_format = "#,##0.00;[Red]-#,##0.00"
    if "Result" in headers and sheet.max_row > 1:
        col = get_column_letter(headers.index("Result") + 1)
        sheet.conditional_formatting.add(f"{col}2:{col}{sheet.max_row}", FormulaRule(
            formula=[f'{col}2="Fail"'], fill=PatternFill("solid", fgColor="FCE2E2")))
    return sheet


def workbook(sections):
    output = BytesIO()
    book = Workbook()
    book.remove(book.active)
    for section in sections:
        sheet = add_sheet(book, section.title, section.columns, section.rows)
        if section.title == "Operational Metrics":
            positions = {row[0]: index for index, row in enumerate(section.rows, 2)}
            if all(key in positions for key in ("Completion rate (%)", "Inspections", "Completed inspections")):
                sheet.cell(positions["Completion rate (%)"], 2,
                           f"=IFERROR(B{positions['Completed inspections']}/B{positions['Inspections']}*100,0)")
    book.save(output)
    return output.getvalue()


def string(value):
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds", sep=" ")
    return "" if value is None else str(value)


def cleaned(value):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", string(value))


def pdf_text(value):
    value = unicodedata.normalize("NFD", cleaned(value))
    value = "".join(char for char in value if not unicodedata.combining(char))
    value = value.translate(str.maketrans({"—": "-", "–": "-", "×": "x", "→": ">", "·": "/", "’": "'", "‘": "'"}))
    return re.sub(r"[^\x20-\x7e\r\n]+(?:[ \t]+[^\x20-\x7e\r\n]+)*", "[See multilingual export]", value)


def pdf(artifact):
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), leftMargin=34, rightMargin=34, topMargin=44, bottomMargin=34,
                            title=artifact.title, author="InspectFlow", allowSplitting=True)
    base = getSampleStyleSheet()
    base["Title"].textColor = colors.HexColor("#" + NAVY)
    body = ParagraphStyle("BodyCell", fontName="Helvetica", fontSize=7.8, leading=10.2, alignment=TA_LEFT, splitLongWords=True)
    header = ParagraphStyle("HeaderCell", parent=body, fontName="Helvetica-Bold", textColor=colors.white)
    def cells(value, style):
        return Paragraph(escape(pdf_text(value)[:1500]).replace("\n", "<br/>"), style)

    blocks = [cells(artifact.title, base["Title"]), cells(f"{artifact.reference} / {artifact.status}", base["Heading2"]),
              cells(DISCLAIMER + " PDF body text uses ASCII. Word, Excel and JSON preserve the original multilingual text.", base["Normal"]),
              Spacer(1, 10)]
    for section in artifact.sections:
        selected = [index for index, column in enumerate(section.columns) if column not in {"Numeric or date", "Arabic"}]
        rows = [[cells(section.columns[index], header) for index in selected]]
        rows.extend([cells(row[index], body) for index in selected] for row in section.rows)
        weights = [2.0 if section.columns[index] in {"Evidence", "Value", "Reason", "English", "Before", "After"} else
                   0.55 if section.columns[index] in {"Line", "Page"} else 1.0 for index in selected]
        table = LongTable(rows, colWidths=[doc.width * weight / sum(weights) for weight in weights], repeatRows=1, splitInRow=1)
        table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#" + NAVY)),
                                   ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#EEF3F6")]),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
        blocks.extend([cells(section.title, base["Heading2"]), table, Spacer(1, 12)])
    for name, data, width, height in artifact.images:
        scale = min(doc.width / width, 430 / height)
        blocks.extend([PageBreak(), cells("Supporting image / " + name, base["Heading2"]),
                       PDFImage(BytesIO(data), width * scale, height * scale)])

    def stationery(canvas, template):
        page_width, page_height = template.pagesize
        canvas.setFillColor(colors.HexColor("#" + TEAL))
        canvas.rect(0, page_height - 8, page_width, 8, fill=1, stroke=0)
        canvas.setFont("Helvetica", 8)
        canvas.drawString(34, page_height - 26, "INSPECTFLOW   /   " + pdf_text(artifact.status))
        canvas.drawString(34, 20, pdf_text(artifact.reference))
        canvas.drawRightString(page_width - 34, 20, f"Page {template.page}")

    doc.build(blocks, onFirstPage=stationery, onLaterPages=stationery)
    return buffer.getvalue()


def word(artifact):
    output = BytesIO()
    doc = WordDocument()
    doc.core_properties.title = artifact.title
    doc.core_properties.author = "InspectFlow"
    page = doc.sections[0]
    page.orientation = WD_ORIENT.LANDSCAPE
    page.page_width, page.page_height = Inches(11.7), Inches(8.3)
    page.left_margin = page.right_margin = Inches(0.65)
    page.top_margin = page.bottom_margin = Inches(0.60)
    styles = doc.styles
    styles["Normal"].font.name = "Arial"
    styles["Normal"].font.size = Pt(10)
    styles["Title"].font.color.rgb = RGBColor(0, 0, 0)
    for border in styles["Title"].element.xpath(".//w:pBdr"):
        border.getparent().remove(border)
    styles["Heading 1"].font.color.rgb = RGBColor.from_string(NAVY)
    doc.add_heading(artifact.title, 0)
    doc.add_paragraph(artifact.reference + " / " + artifact.status)
    doc.add_paragraph(DISCLAIMER)
    for section in artifact.sections:
        doc.add_heading(section.title, 1)
        if not section.rows:
            doc.add_paragraph("No entries.")
            continue
        indices = [i for i, column in enumerate(section.columns) if column not in {"Numeric or date", "State", "Method", "Translation"}]
        weights = [2 if section.columns[i] in {"Evidence", "Value", "Reason", "English", "Arabic", "Before", "After"} else
                   0.5 if section.columns[i] in {"Line", "Page"} else 1 for i in indices]
        table = doc.add_table(rows=1, cols=len(indices))
        table.autofit = False
        widths = [Inches(10.4 * weight / sum(weights)) for weight in weights]
        for column, width in zip(table.columns, widths, strict=True):
            column.width = width
        rows = [section.columns, *section.rows]
        for index, entry in enumerate(rows):
            row = table.rows[0] if index == 0 else table.add_row()
            properties = row._tr.get_or_add_trPr()
            properties.append(OxmlElement("w:tblHeader" if index == 0 else "w:cantSplit"))
            for cell, position, width in zip(row.cells, indices, widths, strict=True):
                cell.width = width
                fill = OxmlElement("w:shd")
                fill.set(qn("w:fill"), NAVY if index == 0 else "EEF3F6" if index % 2 else "FFFFFF")
                cell._tc.get_or_add_tcPr().append(fill)
                paragraph = cell.paragraphs[0]
                paragraph.paragraph_format.space_after = Pt(4)
                paragraph.paragraph_format.space_before = Pt(3)
                raw = cleaned(entry[position])[:900]
                run = paragraph.add_run(raw)
                run.font.size = Pt(8.5)
                if index == 0:
                    run.bold = True
                    run.font.color.rgb = RGBColor(255, 255, 255)
                if raw and re.search(r"[\u0600-\u06ff]", raw):
                    run._element.get_or_add_rPr().append(OxmlElement("w:rtl"))
    for name, data, width, height in artifact.images:
        doc.add_heading(cleaned(name), 2)
        doc.add_picture(BytesIO(data), width=Inches(min(5.75, 6.8 * width / height)))
    doc.save(output)
    return output.getvalue()


def render(artifact, format):
    if format == "pdf":
        return pdf(artifact)
    if format == "docx":
        return word(artifact)
    if format == "xlsx":
        return workbook(artifact.sections)
    raise ValueError("Unknown report format")


def picture(path: Path, name: str):
    with Image.open(path) as image:
        image = image.convert("RGB")
        image.thumbnail((1250, 1000))
        stream = BytesIO()
        image.save(stream, format="JPEG", quality=88, optimize=True)
        return name, stream.getvalue(), image.width, image.height


def typed(field):
    if field.key in {"invoiceDate", "manufactureDate", "expiryDate"} and field.value:
        try:
            return datetime.strptime(field.value, "%Y-%m-%d")
        except ValueError:
            return None
    if field.key in {"quantity", "unitPrice", "lineTotal", "subtotal", "tax", "grandTotal"}:
        value = decimal(field.value)
        return float(value) if value is not None and len(value.as_tuple().digits) <= 15 else None
    return None


def package(record, sources, format, report_entries=()):
    documents = {document.id: document for document in record.documents}
    fields = effective_fields(record)
    field_columns = ["Document", "Line", "Field", "Value", "State", "Method", "Page", "Review", "Evidence", "Translation", "Numeric or date"]
    invoice_ids = {doc.id for doc in record.documents if doc.kind == "Invoice"}
    def field_rows(invoice):
        return [[documents[field.documentId].name if field.documentId in documents else "Inspection record",
                 field.line, field.key, field.value, field.state, field.method, field.page, field.review,
                 field.evidence, field.translated, typed(field)]
                for field in fields if (field.documentId in invoice_ids) == invoice]
    findings_columns = ["Rule", "Field", "Severity", "Result", "Observed", "Expected", "Evidence", "Decision", "Override reason"]

    def findings_rows(discrepancy):
        return [[row.rule, row.field, row.severity, row.override.outcome if row.override else row.outcome, row.left, row.right,
                 row.evidence, row.decision, row.override.reason if row.override else ""]
                for row in record.findings if (row.rule in {"Cross-document comparison", "Invoice line assignment"}) == discrepancy]

    status = ("APPROVED" if approved(record) else "DRAFT") + (" / SYNTHETIC DEMO" if record.synthetic else "")
    sections = [
        Section("Inspection Summary", ["Property", "Value"], [
            ("Reference", record.reference), ("Client", record.client), ("Supplier", record.supplier),
            ("Category", record.category), ("Date", datetime.fromisoformat(record.date)), ("Reviewer", record.reviewer),
            ("Status", record.status), ("Document status", status), ("Generated UTC", datetime.now(UTC).replace(tzinfo=None)),
        ]),
        Section("Invoice Data", field_columns, field_rows(True)),
        Section("Product Data", field_columns, field_rows(False)),
        Section("Compliance Results", findings_columns, findings_rows(False)),
        Section("Discrepancies", findings_columns, findings_rows(True)),
        Section("Recommendations", ["Rule", "Field", "English", "Arabic"], [
            [row.rule, row.field, row.recommendation, row.recommendationAr] for row in record.findings if row.recommendation]),
        Section("Review History", ["Time", "Reviewer", "Action", "Reason", "Before", "After"], [
            [row.at, row.actor, row.action, row.reason, json.dumps(row.before, ensure_ascii=False), json.dumps(row.after, ensure_ascii=False)]
            for row in record.audit] + [[row.at, row.author, "Reviewer comment", row.text, "", ""] for row in record.comments]),
        Section("Operational Metrics", ["Metric", "Value"], metrics([record], report_entries)),
    ]
    images = []
    if format != "xlsx":
        for doc in record.documents:
            if doc.mime.startswith("image/") and doc.kind != "Invoice":
                try:
                    images.append(picture(sources[doc.id], doc.name))
                except (OSError, ValueError):
                    sections[0].rows.append(("Image preview unavailable", doc.name))
    artifact = Artifact("InspectFlow inspection report", record.reference, status, sections, images)
    if format != "zip":
        return render(artifact, format)
    if sum(item.size for item in record.documents) > 120 * 1024 * 1024:
        raise ValueError("Package exceeds the 120 MiB original-file limit")
    contents = {safe_name(record.reference) + "." + choice: render(artifact, choice) for choice in ("pdf", "docx", "xlsx")}
    contents["results.json"] = json.dumps(record.wire(), ensure_ascii=False, indent=2).encode("utf-8")
    contents["audit.json"] = json.dumps([row.model_dump() for row in record.audit], ensure_ascii=False, indent=2).encode("utf-8")
    for doc in record.documents:
        folder = {"Invoice": "invoices", "Product": "images", "Artwork": "images", "Supporting": "supporting"}[doc.kind]
        contents[f"{folder}/{safe_name(doc.id)}-{safe_name(doc.name)}"] = sources[doc.id].read_bytes()
    manifest = [{"path": key, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()} for key, data in contents.items()]
    contents["manifest.json"] = json.dumps({"reference": record.reference, "status": status, "files": manifest}, indent=2).encode()
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=4) as archive:
        for key, data in contents.items():
            archive.writestr(key, data)
    return output.getvalue()

