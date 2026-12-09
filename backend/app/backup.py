"""JSON workspace transport, including original documents and saved reports."""
import base64
import binascii

from pydantic import Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from inspectflow_cli.models import Checklist

from . import models as db
from .schema import Format, ID, Inspection, RequestModel, aware_datetime
from .workspace import MAX_FILE, WorkspaceError, safe_name

LIMIT = 150 * 1024 * 1024


class DocumentArchive(RequestModel):
    id: ID
    base64: str = Field(max_length=(MAX_FILE + 2) // 3 * 4)


class ReportArchive(RequestModel):
    inspectionId: ID
    filename: str = Field(min_length=1, max_length=150)
    format: Format
    revision: str
    generatedAt: str
    base64: str = Field(max_length=185 * 1024 * 1024)


class Backup(RequestModel):
    version: int = Field(ge=1, le=1)
    inspections: list[Inspection]
    checklists: list[Checklist]
    documents: list[DocumentArchive]
    reports: list[ReportArchive] = Field(default_factory=list)
    automationHistory: str | None = None


def export_workspace(workspace):
    with Session(workspace.engine) as session:
        records = workspace.list(session)
        documents = [(row.id, workspace.resolve(row.asset_path)) for row in session.scalars(select(db.DocumentRow))]
        reports = [(row.payload, workspace.resolve(row.asset_path)) for row in session.scalars(select(db.ReportRow))]
        checklists = [row.payload for row in session.scalars(select(db.ChecklistRow))]
        try:
            if sum(path.stat().st_size for _, path in documents + reports) > LIMIT:
                raise WorkspaceError("Workspace files exceed the single backup size limit. Export inspection packages individually.", 413)
            return {"version": 1, "inspections": [record.wire() for record in records], "checklists": checklists,
                    "documents": [{"id": key, "base64": base64.b64encode(path.read_bytes()).decode()} for key, path in documents],
                    "reports": [{**item, "base64": base64.b64encode(path.read_bytes()).decode()} for item, path in reports]}
        except OSError as error:
            raise WorkspaceError("A workspace file is missing.", 410) from error


def restore_workspace(workspace, backup):
    keys = {record.id for record in backup.inspections}
    document_keys = [doc.id for record in backup.inspections for doc in record.documents]
    files = {entry.id: entry.base64 for entry in backup.documents}
    if (len(keys) != len(backup.inspections) or len(set(document_keys)) != len(document_keys) or
            set(document_keys) != set(files) or len(files) != len(backup.documents) or
            len({entry.id for entry in backup.checklists}) != len(backup.checklists)):
        raise WorkspaceError("Backup records are duplicated or source files are missing.", 422)
    report_keys = {(item.inspectionId, item.format) for item in backup.reports}
    if len(report_keys) != len(backup.reports) or any(owner not in keys for owner, _ in report_keys):
        raise WorkspaceError("Invalid report references in backup.", 422)
    if sum(len(encoded) for encoded in files.values()) + sum(len(item.base64) for item in backup.reports) > LIMIT * 4 // 3 + 4:
        raise WorkspaceError("Workspace files exceed 150 MiB.", 413)
    added = []
    try:
        with workspace.write() as session:
            obsolete = workspace.asset_paths(session)
            for model in (db.InspectionRow, db.ChecklistRow, db.SettingRow, db.AutomationRow):
                session.execute(delete(model))
            for record in backup.inspections:
                uploads = {doc.id: base64.b64decode(files[doc.id], validate=True) for doc in record.documents}
                workspace._save(session, record, uploads, None, True, added, [])
            for item in backup.checklists:
                workspace.save_checklist(item, session)
            for item in backup.reports:
                data = base64.b64decode(item.base64, validate=True)
                if not data.startswith(b"%PDF-" if item.format == "pdf" else b"PK\x03\x04"):
                    raise WorkspaceError("An archived report failed content validation.", 422)
                metadata = item.model_dump(exclude={"base64"})
                metadata["filename"] = safe_name(item.filename)
                aware_datetime(item.revision)
                aware_datetime(item.generatedAt)
                path = workspace.put_asset(f"reports/{item.inspectionId}", metadata["filename"], data)
                added.append(path)
                session.add(db.ReportRow(id=f"{item.inspectionId}:{item.format}", inspection_id=item.inspectionId, asset_path=path, payload=metadata))
            session.add(db.SettingRow(id="initialized", value="true"))
    except BaseException as error:
        for path in added:
            workspace.resolve(path).unlink(missing_ok=True)
        if isinstance(error, (ValueError, binascii.Error)):
            raise WorkspaceError("Backup data failed validation.", 422) from error
        raise
    for path in obsolete:
        workspace.resolve(path).unlink(missing_ok=True)

