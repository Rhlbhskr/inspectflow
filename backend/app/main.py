"""Loopback-first FastAPI workspace."""
import logging
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import ValidationError
from starlette.datastructures import UploadFile
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.concurrency import run_in_threadpool

from inspectflow_cli.models import Checklist

from .ai import Gemini
from .analytics import metrics
from .artifacts import generate_report, list_reports, read_report
from .backup import Backup, export_workspace, restore_workspace
from .compliance import validate_snapshot
from .config import Settings
from .demo import seed, templates
from .processing import bounded, process
from .reports import MIMES, Section, workbook
from .schema import AdviceRequest, ExtractRequest, Format, ID, Inspection, RequestModel
from .workspace import MAX_FILE, Workspace, WorkspaceError, reviewed, with_event

LOG = logging.getLogger("inspectflow")


class TextSetting(RequestModel):
    value: str


class ReviewRequest(RequestModel):
    action: str
    reason: str


class IntakeRequest(RequestModel):
    action: str = "run"


class LimitBody:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH"}:
            return await self.app(scope, receive, send)
        maximum = 205 * 1024 * 1024 if scope["path"] == "/api/workspace/backup" else 125 * 1024 * 1024
        length = dict(scope["headers"]).get(b"content-length", b"0")
        if length.isdigit() and int(length) > maximum:
            return await JSONResponse({"error": "Request exceeds the local workspace size limit."}, 413)(scope, receive, send)
        received = 0

        async def capped():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > maximum:
                raise WorkspaceError("Request exceeds the local workspace size limit.", 413)
            return message

        return await self.app(scope, capped, send)


def create_app(settings=None):
    @asynccontextmanager
    async def lifespan(service):
        service.state.workspace = Workspace(settings or Settings.from_env())
        yield
        service.state.workspace.engine.dispose()

    app = FastAPI(title="InspectFlow local API", version="0.2.0", lifespan=lifespan)
    app.add_middleware(LimitBody)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver", "backend"])
    origins = [f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (5173, 4173, 8080, 8000)]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST", "PUT", "DELETE"],
                       allow_headers=["Content-Type", "Idempotency-Key"])

    @app.middleware("http")
    async def protect(request, call_next):
        origin = request.headers.get("origin")
        if request.method in {"POST", "PUT", "DELETE", "PATCH"} and origin and origin not in origins:
            return JSONResponse({"error": "This origin is not authorized for the local workspace."}, 403)
        result = await call_next(request)
        result.headers["X-Content-Type-Options"] = "nosniff"
        result.headers["Cache-Control"] = "no-store"
        return result

    @app.exception_handler(WorkspaceError)
    async def workspace_error(_request, error):
        return JSONResponse({"error": str(error)}, error.status)

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(ValidationError)
    async def bad_input(_request, _error):
        return JSONResponse({"error": "The submitted data is invalid."}, 422)

    @app.exception_handler(Exception)
    async def failed(_request, error):
        LOG.error("Local request failed (%s).", type(error).__name__)
        return JSONResponse({"error": "The local service could not complete this request."}, 500)

    def ws(request):
        return request.app.state.workspace

    @app.get("/api/status")
    def status(request: Request):
        workspace = ws(request)
        return {"ready": True, "liveAI": workspace.settings.live_ai, "ocrEngine": workspace.settings.ocr_engine, "storage": "SQLite"}

    @app.get("/api/inspections")
    def list_inspections(request: Request):
        return {"records": [record.wire() for record in ws(request).list()], "invalid": 0}

    @app.get("/api/inspections/{inspection_id}")
    def get_inspection(inspection_id: ID, request: Request):
        return ws(request).get(inspection_id).wire()

    @app.post("/api/inspections", status_code=201)
    def create_inspection(record: Inspection, request: Request):
        return ws(request).save(record).wire()

    @app.put("/api/inspections/{inspection_id}")
    async def save_inspection(inspection_id: ID, request: Request):
        async with request.form(max_files=50, max_fields=3, max_part_size=24 * 1024 * 1024) as form:
            raw = form.get("record")
            expected = form.get("expected")
            if not isinstance(raw, str) or (expected is not None and not isinstance(expected, str)):
                raise WorkspaceError("Provide the inspection record and optional revision.", 422)
            record = Inspection.model_validate_json(raw)
            if record.id != inspection_id:
                raise WorkspaceError("Inspection identifier does not match the route.", 422)
            uploads = {}
            for field, item in form.multi_items():
                if isinstance(item, UploadFile):
                    if not field.startswith("file:") or field[5:] in uploads:
                        raise WorkspaceError("Unexpected document upload name.", 422)
                    data = await item.read(MAX_FILE + 1)
                    if len(data) > MAX_FILE:
                        raise WorkspaceError("Each file must be 20 MiB or smaller.", 413)
                    uploads[field[5:]] = data
        saved = await run_in_threadpool(ws(request).save, record, uploads, expected)
        return saved.wire()

    @app.delete("/api/inspections/{inspection_id}", status_code=204)
    def delete_inspection(inspection_id: ID, request: Request):
        ws(request).delete(inspection_id)

    @app.get("/api/documents/{document_id}")
    def download_document(document_id: ID, request: Request):
        path, item = ws(request).document(document_id)
        return FileResponse(path, media_type=item["mime"], filename=item["name"])

    @app.post("/api/inspections/{inspection_id}/extract")
    def extract_document(inspection_id: ID, options: ExtractRequest, request: Request,
                         idempotency_key: str | None = Header(default=None)):
        if idempotency_key and not re.fullmatch(r"[A-Za-z0-9_.-]{8,100}", idempotency_key):
            raise WorkspaceError("Invalid extraction request identifier.", 422)
        return process(ws(request), inspection_id, options, idempotency_key)

    @app.post("/api/inspections/{inspection_id}/validate")
    def validate_inspection(inspection_id: ID, request: Request):
        workspace = ws(request)
        record = workspace.get(inspection_id)
        if record.status not in {"Documents Uploaded", "Awaiting Review", "Corrections Required"} or not record.documents:
            raise WorkspaceError("Add source documents before running validation.", 409)
        revision = record.updatedAt
        record.findings = validate_snapshot(record, workspace.list())
        record = with_event(record, "Validation run")
        if record.status != "Awaiting Review":
            record = with_event(record, "Status changed", before=record.status, after="Awaiting Review", status="Awaiting Review")
        return workspace.save(record, expected=revision).wire()

    @app.get("/api/inspections/{inspection_id}/reconciliation")
    def reconciliation(inspection_id: ID, request: Request):
        record = ws(request).get(inspection_id)
        return [item.model_dump() for item in record.findings if item.rule in {"Cross-document comparison", "Invoice line assignment"}]

    @app.get("/api/inspections/{inspection_id}/recommendations")
    def recommendations(inspection_id: ID, request: Request):
        record = ws(request).get(inspection_id)
        return [{"rule": item.rule, "field": item.field, "evidence": item.evidence,
                 "english": item.recommendation, "arabic": item.recommendationAr} for item in record.findings if item.recommendation]

    @app.post("/api/inspections/{inspection_id}/review")
    def review(inspection_id: ID, review: ReviewRequest, request: Request):
        workspace = ws(request)
        record = workspace.get(inspection_id)
        choices = {"approve": "Approved", "corrections": "Corrections Required", "archive": "Archived"}
        status = choices.get(review.action)
        if not status or not review.reason.strip() or len(review.reason) > 500:
            raise WorkspaceError("Provide a review action with a reason.", 422)
        if status == "Approved" and not reviewed(record):
            raise WorkspaceError("Resolve all findings before approval.", 409)
        updated = with_event(record, "Status changed", review.reason, record.status, status, status)
        return workspace.save(updated, expected=record.updatedAt).wire()

    @app.get("/api/checklists")
    def list_checklists(request: Request):
        saved = ws(request).checklists()
        ids = {item.id for item in saved}
        return [*[item for item in templates() if item.id not in ids], *saved]

    @app.put("/api/checklists/{checklist_id}")
    def update_checklist(checklist_id: ID, value: Checklist, request: Request):
        if checklist_id != value.id or checklist_id.startswith("template-"):
            raise WorkspaceError("Save a custom copy of this checklist.", 422)
        return ws(request).save_checklist(value)

    @app.get("/api/settings/{key}")
    def setting(key: ID, request: Request):
        if key not in {"theme", "initialized"}:
            raise WorkspaceError("Unknown workspace setting.", 404)
        return {"value": ws(request).setting(key)}

    @app.put("/api/settings/{key}")
    def save_setting(key: ID, value: TextSetting, request: Request):
        if key != "theme" or value.value not in {"dark", "light"}:
            raise WorkspaceError("Invalid workspace setting.", 422)
        ws(request).set_setting(key, value.value)
        return {"value": value.value}

    @app.post("/api/workspace/seed")
    def seed_demo(request: Request, only_new: bool = False):
        return {"count": seed(ws(request), once=only_new)}

    @app.get("/api/workspace/storage")
    def storage(request: Request):
        workspace = ws(request)
        with workspace.engine.connect() as connection:
            database = connection.exec_driver_sql("PRAGMA page_count").scalar_one() * connection.exec_driver_sql("PRAGMA page_size").scalar_one()
        from sqlalchemy.orm import Session
        with Session(workspace.engine) as session:
            assets = sum(path.stat().st_size for key in workspace.asset_paths(session) if (path := workspace.resolve(key)).is_file())
        return {"databaseBytes": database, "assetBytes": assets}

    @app.get("/api/workspace/backup")
    def backup_workspace(request: Request):
        return export_workspace(ws(request))

    @app.put("/api/workspace/backup", status_code=204)
    def restore(backup: Backup, request: Request):
        restore_workspace(ws(request), backup)

    @app.delete("/api/workspace", status_code=204)
    def reset(request: Request):
        restore_workspace(ws(request), Backup(version=1, inspections=[], checklists=[], documents=[]))

    @app.get("/api/inspections/{inspection_id}/reports")
    def reports(inspection_id: ID, request: Request):
        return list_reports(ws(request), inspection_id)

    @app.post("/api/inspections/{inspection_id}/reports/{format}")
    def make_report(inspection_id: ID, format: Format, request: Request):
        data, entry = bounded(lambda: generate_report(ws(request), inspection_id, format), timeout=180)
        return Response(data, media_type=MIMES[format], headers={"Content-Disposition": f'attachment; filename="{entry["filename"]}"'})

    @app.get("/api/inspections/{inspection_id}/reports/{format}")
    def saved_report(inspection_id: ID, format: Format, request: Request):
        path, entry = read_report(ws(request), inspection_id, format)
        return FileResponse(path, media_type=MIMES[format], filename=entry["filename"])

    def filtered(request, start="", end="", category="", supplier="", status="", severity="", kind="", scope="all"):
        records = [record for record in ws(request).list() if
                   (not start or record.date >= start) and (not end or record.date <= end) and
                   (not category or record.category == category) and (not supplier or supplier.lower() in record.supplier.lower()) and
                   (not status or record.status == status) and (not severity or any(row.severity == severity for row in record.findings)) and
                   (not kind or any(doc.kind == kind for doc in record.documents)) and (scope == "all" or record.synthetic == (scope == "demo"))]
        return metrics(records, list_reports(ws(request)), severity, kind)

    @app.get("/api/analytics")
    def analytics(request: Request, start="", end="", category="", supplier="", status="", severity="", kind="", scope="all"):
        return {"metrics": filtered(request, start, end, category, supplier, status, severity, kind, scope)}

    @app.get("/api/analytics/export")
    def export_analytics(request: Request, start="", end="", category="", supplier="", status="", severity="", kind="", scope="all"):
        rows = filtered(request, start, end, category, supplier, status, severity, kind, scope)
        data = workbook([Section("Operational Metrics", ["Metric", "Value"], rows)])
        return Response(data, media_type=MIMES["xlsx"], headers={"Content-Disposition": 'attachment; filename="inspectflow-metrics.xlsx"'})

    @app.post("/api/advice")
    def advice(value: AdviceRequest, request: Request):
        workspace = ws(request)
        result = bounded(lambda: Gemini(workspace.settings).advice(value.task, value.model_dump_json(exclude={"consent"})), timeout=55)
        return {"advice": result}

    @app.get("/api/automation/events")
    def automation_events(request: Request):
        return ws(request).events()

    @app.post("/api/automation/run")
    def automation_run(options: IntakeRequest, request: Request):
        from .automation import run_once
        workspace = ws(request)
        if options.action not in {"run", "intake", "prepare", "archive"}:
            raise WorkspaceError("Unknown automation action.", 422)
        return bounded(lambda: run_once(workspace, workspace.root / "automation", options.action), timeout=240)

    return app


app = create_app()

