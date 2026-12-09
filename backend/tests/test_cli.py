import json
from pathlib import Path
from zipfile import ZipFile

from openpyxl import load_workbook
from PIL import Image

from inspectflow_cli.__main__ import main
from inspectflow_cli.extract import extract, preprocess
from inspectflow_cli.models import Extraction
from inspectflow_cli.report import safe, write_reports
from inspectflow_cli.validate import financial

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "public" / "demo"


def test_pdf_native_and_finance():
    result = extract(DEMO / "2111-invoice.pdf", "Invoice", mode="native")
    assert len(result.pages) == 2
    assert any(field.line == 2 and field.page == 2 and field.key == "sku" for field in result.fields)
    assert all(item["outcome"] == "Pass" for item in financial(result))
    assert Extraction.model_validate(result.wire()) == result


def test_missing_ocr_and_preprocess():
    def ocr(image, language):
        assert image.mode == "L"
        assert language == "eng+ara"
        return "Product name: Example\nCountry of origin: [unreadable]", 87.5
    result = extract(DEMO / "2100-label.png", "Artwork", grayscale=True, ocr=ocr)
    assert result.pages[0].confidence == 87.5
    assert next(field for field in result.fields if field.key == "origin").state == "unreadable"
    assert preprocess(Image.new("RGB", (30, 20)), 90).size == (20, 30)


def test_reports_and_batch(tmp_path):
    result = extract(DEMO / "2104-invoice.pdf", "Invoice", mode="native")
    output = tmp_path / "reports"
    excel, word, pdf = write_reports(result, financial(result), output)
    assert load_workbook(excel)["Findings"]["C2"].value == "Fail"
    assert ZipFile(word).testzip() is None
    assert pdf.read_bytes().startswith(b"%PDF-")
    assert safe(" =1+1") == "' =1+1"
    source = tmp_path / "in"
    source.mkdir()
    (source / "invoice.pdf").write_bytes((DEMO / "2100-invoice.pdf").read_bytes())
    (source / "bad.png").write_text("invalid", encoding="utf-8")
    target = tmp_path / "out"
    assert main(["batch", "--input-folder", str(source), "--output-folder", str(target)]) == 1
    tracker = json.loads((target / "batch.json").read_text())
    assert (tracker["processed"], tracker["failed"]) == (1, 1)
    assert (target / "tracker.xlsx").is_file()

