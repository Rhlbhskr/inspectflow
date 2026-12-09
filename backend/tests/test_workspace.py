import json
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import decode
from app.artifacts import generate_report
from app.automation import run_once
from app.config import Settings
from app.demo import templates
from app.main import create_app
from app.models import AuditRow, FieldRow, InspectionRow, InvoiceRow
from app.schema import Document, Inspection
from app.workspace import Workspace, WorkspaceError, timestamp, with_event
from openpyxl import load_workbook
import pytest

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "public" / "demo"


def new_record():
    now = timestamp()
    template = templates()[0]
    return Inspection(id="test-case", reference="IF-TEST", client="Client", supplier="Supplier",
                      category=template.rules[0].category, date="2026-12-08", reviewer="Local reviewer", status="Draft",
                      checklistId=template.id, rules=template.rules, synthetic=True, createdAt=now, updatedAt=now, documents=[],
                      corrections={}, findings=[], audit=[], comments=[])


def move(record, status, reason=""):
    return with_event(record, "Status changed", reason, record.status, status, status)


def test_real_api_workflow_and_persistence(tmp_path):
    settings = Settings(tmp_path, demo_dir=DEMO, ocr_engine="tesseract")
    app = create_app(settings)
    with TestClient(app) as client:
        assert client.get("/api/status").json()["storage"] == "SQLite"
        assert client.post("/api/inspections", json=new_record().wire()).status_code == 201
        item = Inspection.model_validate(client.get("/api/inspections/test-case").json())
        data = (DEMO / "2100-invoice.pdf").read_bytes()
        doc = Document(id="invoice", name="invoice.pdf", kind="Invoice", mime="application/pdf", addedAt=timestamp(), size=len(data))
        ready = move(item.model_copy(update={"documents": [doc]}), "Documents Uploaded")
        response = client.put("/api/inspections/test-case", data={"record": ready.model_dump_json(), "expected": item.updatedAt},
                              files={"file:invoice": ("invoice.pdf", data, "application/pdf")})
        assert response.status_code == 200, response.text
        assert client.get("/api/documents/invoice").content == data
        assert client.post("/api/inspections/test-case/review", json={"action": "approve", "reason": "premature"}).status_code == 409
        request = {"documentId": "invoice", "method": "local", "language": "eng"}
        response = client.post("/api/inspections/test-case/extract", json=request, headers={"Idempotency-Key": "test-replay"})
        assert response.status_code == 200, response.text
        runs = response.json()["runs"]
        assert any(field["value"] == "INV-DUP" for field in runs[0]["fields"])
        assert client.post("/api/inspections/test-case/extract", json=request, headers={"Idempotency-Key": "test-replay"}).json()["runs"] == runs
        assert client.post("/api/inspections/test-case/extract", json={**request, "language": "ara"},
                           headers={"Idempotency-Key": "test-replay"}).status_code == 409

        from inspectflow_cli.models import Extraction
        saved = Inspection.model_validate(client.get("/api/inspections/test-case").json())
        updated = with_event(saved.model_copy(update={"documents": [doc.model_copy(update={"extractions": [Extraction.model_validate(runs[0])]})]}),
                             "Document processed")
        response = client.put("/api/inspections/test-case", data={"record": updated.model_dump_json(), "expected": saved.updatedAt})
        assert response.status_code == 200, response.text
        assert client.put("/api/inspections/test-case", data={"record": updated.model_dump_json(), "expected": saved.updatedAt}).status_code == 409
        review = client.post("/api/inspections/test-case/validate")
        assert review.status_code == 200
        assert review.json()["status"] == "Awaiting Review"
        zip_response = client.post("/api/inspections/test-case/reports/zip")
        assert zip_response.status_code == 200, zip_response.text
        with ZipFile(BytesIO(zip_response.content)) as bundle:
            assert bundle.testzip() is None
            assert bundle.read("IF-TEST.pdf").startswith(b"%PDF")
            assert "DRAFT" in json.loads(bundle.read("manifest.json"))["status"]
            excel = load_workbook(BytesIO(bundle.read("IF-TEST.xlsx")))
            assert excel["Invoice Data"].freeze_panes == "A2"
            assert "Recommendations" in excel.sheetnames
        backup = client.get("/api/workspace/backup").json()
        assert client.delete("/api/workspace").status_code == 204
        assert client.get("/api/inspections").json()["records"] == []
        assert client.put("/api/workspace/backup", json=backup).status_code == 204
    reopened = Workspace(settings)
    with Session(reopened.engine) as session:
        assert session.scalar(select(InspectionRow).where(InspectionRow.id == "test-case")).status == "Awaiting Review"
        assert session.scalar(select(InvoiceRow)).payload["documentId"] == "invoice"
        assert session.scalar(select(FieldRow)) is not None
        assert session.scalar(select(AuditRow)) is not None
    assert reopened.document("invoice")[0].is_file()


def test_demo_and_mocked_ai_contract(tmp_path):
    with TestClient(create_app(Settings(tmp_path, demo_dir=DEMO))) as client:
        assert client.post("/api/workspace/seed?only_new=true").json()["count"] == 14
        assert client.post("/api/workspace/seed?only_new=true").json()["count"] == 0
        assert all(record["synthetic"] for record in client.get("/api/inspections").json()["records"])
        assert client.post("/api/advice", json={"task": "translate", "consent": True, "text": "مرحبا"}).status_code == 503
        assert client.post("/api/workspace/seed", headers={"Origin": "https://external.example"}).status_code == 403
    with pytest.raises(WorkspaceError):
        decode('{"fields":null}', "demo-art", "Artwork", 12.0)
    evidence = {"key": "sku", "value": "A001", "state": "extracted", "page": 1, "evidence": "", "line": None}
    decoded = decode(json.dumps({"fields": [evidence], "pages": []}), "demo-art", "Artwork", 12.0)
    assert next(field for field in decoded.fields if field.key == "sku").state == "inferred"
    assert next(field for field in decoded.fields if field.key == "brand").value is None


def test_desktop_intake_and_archival(tmp_path):
    workspace = Workspace(Settings(tmp_path / "data", demo_dir=DEMO, ocr_engine="tesseract"))
    automation = tmp_path / "automation"
    inbox = automation / "inbox" / "sample"
    inbox.mkdir(parents=True)
    (inbox / "invoice.pdf").write_bytes((DEMO / "2100-invoice.pdf").read_bytes())
    (inbox / "inspection.json").write_text(json.dumps({
        "client": "Fictional", "supplier": "Example", "reviewer": "Desk reviewer", "checklistId": "template-0",
        "documents": [{"filename": "invoice.pdf", "kind": "Invoice"}], "synthetic": True, "language": "eng",
    }), encoding="utf-8")
    intake = run_once(workspace, automation)
    assert not intake["failures"], intake
    record = workspace.list()[0]
    assert record.status == "Awaiting Review"
    assert (automation / "review" / (record.reference + ".zip")).exists()
    assert not run_once(workspace, automation)["changes"]
    revision = record.updatedAt
    for finding in record.findings:
        finding.decision = "Accepted"
    record = workspace.save(with_event(record, "Finding reviewed"), expected=revision)
    decision = automation / "decisions" / (record.reference + ".json")
    decision.write_text(json.dumps({"inspectionId": record.id, "revision": record.updatedAt, "reviewer": record.reviewer,
                                   "outcome": "approve", "reason": "Source evidence reviewed"}), encoding="utf-8")
    archive = run_once(workspace, automation)
    assert not archive["failures"], archive
    assert workspace.get(record.id).status == "Approved"
    assert (automation / "archive" / (record.reference + ".zip")).exists()
    assert (automation / "tracker.xlsx").exists()
    with ZipFile(BytesIO(generate_report(workspace, record.id, "zip")[0])) as bundle:
        assert "APPROVED" in json.loads(bundle.read("manifest.json"))["status"]

