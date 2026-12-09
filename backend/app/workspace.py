"""Transactional local workspace and versioned evidence files."""
import hashlib
import re
import unicodedata
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import create_engine, delete, event, select, text
from sqlalchemy.orm import Session

from inspectflow_cli.models import Checklist

from . import models as db
from .compliance import effective_fields, validate_snapshot
from .config import Settings
from .schema import Audit, Inspection

MAX_FILE = 20 * 1024 * 1024
FORMATS = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg"}
TRANSITIONS = {
    "Draft": {"Documents Uploaded", "Archived"},
    "Documents Uploaded": {"Processing", "Awaiting Review", "Archived"},
    "Processing": {"Awaiting Review", "Documents Uploaded", "Corrections Required"},
    "Awaiting Review": {"Processing", "Corrections Required", "Approved", "Archived"},
    "Corrections Required": {"Processing", "Awaiting Review", "Archived"},
    "Approved": {"Archived"}, "Archived": set(),
}


class WorkspaceError(RuntimeError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def timestamp(after=None):
    now = datetime.now(UTC)
    if after:
        now = max(now, datetime.fromisoformat(after.replace("Z", "+00:00")) + timedelta(milliseconds=1))
    return now.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def safe_name(value):
    name = unicodedata.normalize("NFKC", value)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", name).strip(" .")
    name = "".join(letter for letter in name if unicodedata.category(letter) != "Cf")
    return name[:140] or "document"


def file_type(data):
    for signature, extension in ((b"%PDF-", "pdf"), (b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpg")):
        if data.startswith(signature):
            return extension, FORMATS[extension]
    raise WorkspaceError("Only valid PDF, JPEG and PNG signatures are accepted.", 415)


def reviewed(record):
    return (bool(record.findings) and any(field.state == "extracted" and field.value and field.review != "Rejected"
                                         for doc in record.documents for run in doc.extractions if not run.error for field in run.fields)
            and all(row.decision == "Accepted" or row.override is not None for row in record.findings))


def with_event(record, action, reason="", before=None, after=None, status=None):
    at = timestamp(record.updatedAt)
    return record.model_copy(update={
        "updatedAt": at, "status": status or record.status,
        "audit": [*record.audit, Audit(at=at, actor=record.reviewer or "Local reviewer", action=action,
                                      reason=reason, before=before, after=after)],
    })


class Workspace:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.root = settings.data_dir.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine("sqlite:///" + (self.root / "inspectflow.sqlite3").as_posix(), connect_args={"timeout": 12})

        @event.listens_for(self.engine, "connect")
        def sqlite_pragmas(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA busy_timeout=12000")

        with self.engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA journal_mode=WAL")
        db.migrate(self.engine)

    @contextmanager
    def write(self):
        with Session(self.engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            yield session
            session.commit()

    def resolve(self, relative):
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root):
            raise WorkspaceError("Invalid workspace file path", 400)
        return path

    def put_asset(self, parent, name, data):
        relative = f"{parent}/{uuid4().hex}-{safe_name(name)}"
        target = self.resolve(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(target.suffix + ".part")
        try:
            partial.write_bytes(data)
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
        return relative

    def list(self, session=None):
        if session is None:
            with Session(self.engine) as current:
                return self.list(current)
        values = session.scalars(select(db.InspectionRow).order_by(db.InspectionRow.updated_at.desc()))
        return [Inspection.model_validate(row.payload) for row in values]

    def get(self, key, session=None):
        if session is None:
            with Session(self.engine) as current:
                return self.get(key, current)
        row = session.get(db.InspectionRow, key)
        if row is None:
            raise WorkspaceError("Inspection not found.", 404)
        return Inspection.model_validate(row.payload)

    def check_change(self, current, next, expected):
        if current is None:
            if expected or next.status not in {"Draft", "Documents Uploaded"}:
                raise WorkspaceError("New inspections must begin as drafts.", 409)
            return
        if expected != current.updatedAt:
            raise WorkspaceError("The inspection changed. Reload it before saving.", 409)
        if next.reference != current.reference or next.createdAt != current.createdAt or next.synthetic != current.synthetic:
            raise WorkspaceError("Inspection identity is immutable.", 422)
        if next.status != current.status and next.status not in TRANSITIONS[current.status]:
            raise WorkspaceError("Invalid inspection status transition.", 409)
        if current.status in {"Approved", "Archived"}:
            editable = {"status", "updatedAt", "audit"}
            if current.model_dump(exclude=editable) != next.model_dump(exclude=editable):
                raise WorkspaceError("Approved or archived inspection evidence is read-only.", 409)
        if next.status == "Approved" and current.status != "Approved" and not reviewed(next):
            raise WorkspaceError("Resolve or review all findings before approval.", 409)
        if current.status != next.status and next.status == "Corrections Required":
            events = [row for row in next.audit[len(current.audit):] if row.action == "Status changed" and row.reason.strip()]
            if not events:
                raise WorkspaceError("Corrections require a documented reason.", 422)

    def save(self, next, uploads=None, expected=None, *, trusted=False):
        uploads = uploads or {}
        added, obsolete = [], []
        try:
            with self.write() as session:
                next = self._save(session, next, uploads, expected, trusted, added, obsolete)
        except BaseException:
            for key in added:
                self.resolve(key).unlink(missing_ok=True)
            raise
        for key in obsolete:
            self.resolve(key).unlink(missing_ok=True)
        return next

    def _save(self, session, next, uploads, expected, trusted, added, obsolete):
        row = session.get(db.InspectionRow, next.id)
        current = Inspection.model_validate(row.payload) if row else None
        if not trusted:
            self.check_change(current, next, expected)
            if current and next.updatedAt <= current.updatedAt:
                next.updatedAt = timestamp(current.updatedAt)
            previous_documents = {doc.id: doc for doc in current.documents} if current else {}
            if any(doc.extractions[:len(previous_documents[doc.id].extractions)] != previous_documents[doc.id].extractions
                   for doc in next.documents if doc.id in previous_documents):
                raise WorkspaceError("Prior extraction results are immutable.", 409)
            if current and next.audit[:len(current.audit)] != current.audit:
                raise WorkspaceError("Prior audit events are immutable.", 409)
            relevant = ("documents", "rules", "corrections", "category", "date")
            if current is None or next.status == "Approved" and current.status != "Approved" or next.findings != current.findings or any(
                getattr(current, key) != getattr(next, key) for key in relevant
            ):
                next.findings = validate_snapshot(next, self.list(session))
            if current and next.status == "Approved" and current.status != "Approved" and not reviewed(next):
                raise WorkspaceError("Recalculated findings require review before approval.", 409)
        if session.scalar(select(db.InspectionRow.id).where(db.InspectionRow.reference == next.reference, db.InspectionRow.id != next.id)):
            raise WorkspaceError("An inspection already uses that reference.", 409)
        previous = {item.id: item for item in session.scalars(select(db.DocumentRow).where(db.DocumentRow.inspection_id == next.id))}
        if set(uploads) - {doc.id for doc in next.documents}:
            raise WorkspaceError("An uploaded file has no document record.", 422)
        if row is None:
            row = db.InspectionRow(id=next.id)
            session.add(row)
        row.reference, row.updated_at, row.status, row.payload = next.reference, next.updatedAt, next.status, next.wire()
        session.flush()
        for doc in next.documents:
            old = previous.pop(doc.id, None)
            if doc.id in uploads:
                if old is not None and not trusted:
                    raise WorkspaceError("Upload replacements as new evidence documents.", 409)
                data = uploads[doc.id]
                extension, mime = file_type(data)
                if mime != doc.mime or len(data) != doc.size or len(data) > MAX_FILE:
                    raise WorkspaceError("File bytes do not match the document record.", 422)
                relative = self.put_asset(f"documents/{next.id}", doc.name + "." + extension, data)
                added.append(relative)
                if old:
                    obsolete.append(old.asset_path)
                owner = session.get(db.DocumentRow, doc.id)
                if owner is not None and owner.inspection_id != next.id:
                    raise WorkspaceError("Document identifier is already in use.", 409)
                doc_row = old or db.DocumentRow(id=doc.id, inspection_id=next.id)
                doc_row.asset_path = relative
                session.add(doc_row)
            elif old is not None:
                doc_row = old
            else:
                raise WorkspaceError("Original file is missing.", 422)
            doc_row.payload = {"name": doc.name, "kind": doc.kind, "mime": doc.mime, "size": doc.size}
        for document in previous.values():
            obsolete.append(document.asset_path)
            session.delete(document)
        self._project(session, next)
        return next

    def _project(self, session, record):
        fields = effective_fields(record)
        per_document = {}
        for field in fields:
            per_document.setdefault(field.documentId, []).append(field)
        projections = {
            db.ProductRow: [{"documentId": doc.id, "fields": [field.model_dump() for field in per_document.get(doc.id, [])]}
                            for doc in record.documents if doc.kind in {"Product", "Artwork"}],
            db.InvoiceRow: [{"documentId": doc.id, "fields": [field.model_dump() for field in per_document.get(doc.id, []) if field.line is None]}
                            for doc in record.documents if doc.kind == "Invoice"],
            db.InvoiceLineRow: [{"documentId": doc.id, "line": line, "fields": [field.model_dump() for field in per_document.get(doc.id, []) if field.line == line]}
                                for doc in record.documents if doc.kind == "Invoice"
                                for line in sorted({field.line for field in per_document.get(doc.id, []) if field.line is not None})],
            db.FieldRow: [field.model_dump() for field in fields],
            db.FindingRow: [finding.model_dump() for finding in record.findings],
            db.DiscrepancyRow: [finding.model_dump() for finding in record.findings if finding.rule in {"Cross-document comparison", "Invoice line assignment"}],
            db.RecommendationRow: [{"finding": finding.id, "english": finding.recommendation, "arabic": finding.recommendationAr}
                                   for finding in record.findings if finding.recommendation],
            db.ReviewRow: [comment.model_dump() for comment in record.comments],
            db.AuditRow: [audit.model_dump() for audit in record.audit],
        }
        for model, items in projections.items():
            session.execute(delete(model).where(model.inspection_id == record.id))
            session.add_all(model(id=f"{record.id}:{index}", inspection_id=record.id, payload=value) for index, value in enumerate(items))

    def delete(self, key):
        with self.write() as session:
            row = session.get(db.InspectionRow, key)
            if row is None:
                return
            paths = self.asset_paths(session, key)
            session.delete(row)
        for path in paths:
            self.resolve(path).unlink(missing_ok=True)

    def asset_paths(self, session, key=None):
        paths = []
        for model in (db.DocumentRow, db.ReportRow):
            query = select(model.asset_path)
            paths.extend(session.scalars(query.where(model.inspection_id == key) if key else query))
        return paths

    def document(self, key):
        with Session(self.engine) as session:
            row = session.get(db.DocumentRow, key)
            if row is None:
                raise WorkspaceError("Source file not found.", 404)
            path = self.resolve(row.asset_path)
            if not path.is_file():
                raise WorkspaceError("Source file is unavailable.", 410)
            return path, row.payload

    def checklists(self):
        with Session(self.engine) as session:
            return [Checklist.model_validate(row.payload) for row in session.scalars(select(db.ChecklistRow))]

    def save_checklist(self, checklist, session=None):
        if session is None:
            with self.write() as working:
                return self.save_checklist(checklist, working)
        row = session.get(db.ChecklistRow, checklist.id)
        if row is None:
            row = db.ChecklistRow(id=checklist.id, payload=checklist.model_dump())
            session.add(row)
            session.flush()
        row.payload = checklist.model_dump()
        session.execute(delete(db.RuleRow).where(db.RuleRow.checklist_id == checklist.id))
        session.add_all(db.RuleRow(id=f"{checklist.id}:{index}", checklist_id=checklist.id, payload=rule.model_dump())
                        for index, rule in enumerate(checklist.rules))
        return checklist

    def setting(self, key):
        with Session(self.engine) as session:
            row = session.get(db.SettingRow, key)
            return row.value if row else None

    def set_setting(self, key, value):
        with self.write() as session:
            session.merge(db.SettingRow(id=key, value=value))

    def log(self, event_id, action, result, **extra):
        at = timestamp()
        payload = {"id": event_id, "action": action, "at": at, "result": result, **extra}
        with self.write() as session:
            session.merge(db.AutomationRow(id=event_id, at=at, payload=payload))
        return payload

    def events(self):
        with Session(self.engine) as session:
            rows = session.scalars(select(db.AutomationRow).order_by(db.AutomationRow.at.desc()).limit(100))
            return [row.payload for row in rows]


def sha256(data):
    return hashlib.sha256(data).hexdigest()

