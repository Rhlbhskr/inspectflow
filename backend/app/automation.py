"""Filesystem intake, report preparation, and review archival."""
import json
import os
import shutil
from time import perf_counter
from uuid import uuid4

from pydantic import Field, ValidationError

from inspectflow_cli.models import Extraction

from .analytics import approved
from .artifacts import generate_report
from .demo import templates
from .processing import analyze
from .reports import Section, workbook
from .schema import Document, ExtractRequest, Inspection, Kind, RequestModel
from .workspace import MAX_FILE, WorkspaceError, file_type, reviewed, safe_name, sha256, timestamp, with_event


class Source(RequestModel):
    filename: str = Field(min_length=1, max_length=140)
    kind: Kind


class Intake(RequestModel):
    client: str = Field(min_length=1, max_length=150)
    supplier: str = Field(min_length=1, max_length=150)
    reviewer: str = Field(min_length=1, max_length=150)
    checklistId: str
    documents: list[Source] = Field(min_length=1, max_length=50)
    language: str = "eng+ara"
    synthetic: bool = False


class Decision(RequestModel):
    inspectionId: str
    revision: str
    reviewer: str = Field(min_length=1, max_length=150)
    outcome: str
    reason: str = Field(min_length=1, max_length=500)


def atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    suffix = "." + uuid4().hex + ".part"
    draft = path.with_suffix(path.suffix + suffix)
    try:
        draft.write_bytes(value)
        draft.replace(path)
    finally:
        draft.unlink(missing_ok=True)


def atomic_json(path, value):
    atomic(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def read_object(path, schema):
    if path.stat().st_size > 100_000:
        raise WorkspaceError("The workflow manifest exceeds 100 KB.", 422)
    return schema.model_validate_json(path.read_text(encoding="utf-8"))


def intake(workspace, root, manifest):
    source = read_object(manifest, Intake)
    checklists = {item.id: item for item in [*templates(), *workspace.checklists()]}
    template = checklists.get(source.checklistId)
    if template is None or source.language not in {"eng", "ara", "eng+ara"}:
        raise WorkspaceError("Check the manifest checklist and OCR language.", 422)
    filedata = []
    size = 0
    for entry in source.documents:
        if safe_name(entry.filename) != entry.filename:
            raise WorkspaceError("Document names must be plain local filenames.", 422)
        path = (manifest.parent / entry.filename).resolve()
        if path.parent != manifest.parent.resolve() or not path.is_file():
            raise WorkspaceError("An intake source is unavailable or outside the batch folder.", 422)
        if path.stat().st_size > MAX_FILE:
            raise WorkspaceError("An intake source exceeds 20 MiB.", 413)
        data = path.read_bytes()
        size += len(data)
        if size > 120 * 1024 * 1024:
            raise WorkspaceError("Intake originals exceed the 120 MiB batch limit.", 413)
        _, mime = file_type(data)
        filedata.append((entry, data, mime))
    if len({entry.filename.casefold() for entry, _, _ in filedata}) != len(filedata):
        raise WorkspaceError("The intake manifest repeats a source file.", 422)
    fingerprint = sha256((source.model_dump_json() + ":" + ":".join(sha256(data) for _, data, _ in filedata)).encode())
    key = "intake-" + fingerprint[:24]
    ref = "IF-LOCAL-" + fingerprint[:16].upper()
    started = perf_counter()
    try:
        record = workspace.get(key)
    except WorkspaceError as error:
        if error.status != 404:
            raise
        now = timestamp()
        docs = [Document(id=f"{key}-{index}", name=entry.filename, mime=mime, kind=entry.kind,
                         size=len(data), addedAt=now) for index, (entry, data, mime) in enumerate(filedata, 1)]
        record = Inspection(id=key, reference=ref, client=source.client, supplier=source.supplier, reviewer=source.reviewer,
                            category=template.rules[0].category, date=now[:10], status="Draft", checklistId=template.id,
                            rules=template.rules, documents=docs, synthetic=source.synthetic, createdAt=now, updatedAt=now,
                            corrections={}, findings=[], audit=[], comments=[])
        record = with_event(record, "Status changed", "Desktop intake", "Draft", "Documents Uploaded", "Documents Uploaded")
        record = workspace.save(record, {doc.id: data for doc, (_, data, _) in zip(docs, filedata, strict=True)})
    if record.status == "Documents Uploaded":
        record = workspace.save(with_event(record, "Status changed", "Desktop intake", record.status, "Processing", "Processing"),
                                expected=record.updatedAt)
    if record.status == "Processing":
        for document in record.documents:
            if document.extractions:
                continue
            origin, _ = workspace.document(document.id)
            output = analyze(workspace, origin, document, ExtractRequest(documentId=document.id, language=source.language))
            runs = [Extraction.model_validate(run) for run in output["runs"]]
            docs = [doc.model_copy(update={"extractions": runs}) if doc.id == document.id else doc for doc in record.documents]
            change = with_event(record.model_copy(update={"documents": docs}), "Document processed", "Desktop intake", document.name,
                                [{"method": run.method, "error": run.error} for run in runs])
            record = workspace.save(change, expected=record.updatedAt)
        record = workspace.save(with_event(record, "Status changed", "Desktop extraction finished", record.status,
                                           "Awaiting Review", "Awaiting Review"), expected=record.updatedAt)
    destination = root / "processed" / ref
    destination.mkdir(parents=True, exist_ok=True)
    for entry, data, _ in filedata:
        atomic(destination / entry.filename, data)
    atomic_json(destination / "inspection.json", record.wire())
    atomic_json(root / "receipts" / (manifest.parent.name + ".json"), {"reference": ref, "fingerprint": fingerprint})
    workspace.log(key, "Document intake", record.status, inspectionId=record.id, reference=ref,
                  durationMs=round((perf_counter() - started) * 1000, 1))
    return {"reference": ref, "result": record.status}


def prepare(workspace, root, record):
    if record.status != "Awaiting Review" or not record.documents or not any(doc.extractions for doc in record.documents):
        return None
    path = root / "review" / (record.reference + ".json")
    archive = path.with_suffix(".zip")
    if archive.exists() and path.exists() and json.loads(path.read_text(encoding="utf-8")).get("revision") == record.updatedAt:
        return None
    data, metadata = generate_report(workspace, record.id, "zip")
    atomic(archive, data)
    atomic_json(path, {"inspectionId": record.id, "reference": record.reference, "revision": record.updatedAt,
                       "reviewer": record.reviewer, "readyForApproval": reviewed(record), "zipSHA256": sha256(data),
                       "status": record.status, "generatedAt": metadata["generatedAt"]})
    workspace.log(record.id + ":prepare:" + record.updatedAt, "Report preparation", record.status, reference=record.reference)
    return {"reference": record.reference, "result": "Prepared for review"}


def apply_decision(workspace, root, path):
    value = read_object(path, Decision)
    record = workspace.get(value.inspectionId)
    assigned = record.reviewer.strip().casefold()
    if not assigned or assigned != value.reviewer.strip().casefold() or not value.reason.strip():
        raise WorkspaceError("Decision reviewer or reason does not match the inspection.", 422)
    statuses = {"approve": "Approved", "reject": "Corrections Required"}
    target = statuses.get(value.outcome.lower())
    if target is None:
        raise WorkspaceError("Decision outcome must be approve or reject.", 422)
    receipt_id = sha256(f"{value.inspectionId}:{value.revision}:{target}".encode())[:32]
    receipt = root / "decisions-applied" / (receipt_id + ".json")
    if receipt.exists():
        return None
    previous = next((event for event in reversed(record.audit) if event.action == "Desktop decision recorded"
                     and event.before == value.revision and event.after == target), None)
    if previous is None:
        if record.updatedAt != value.revision or record.status != "Awaiting Review":
            raise WorkspaceError("The decision does not reference the current review revision.", 409)
        if target == "Approved" and not reviewed(record):
            raise WorkspaceError("Resolve each finding in the review queue before approving.", 409)
        changed = with_event(record, "Desktop decision recorded", value.reason, value.revision, target)
        changed = with_event(changed, "Status changed", value.reason, record.status, target, target)
        record = workspace.save(changed, expected=record.updatedAt)
    atomic_json(receipt, {"inspectionId": record.id, "reference": record.reference, "status": target, "recordedAt": record.updatedAt})
    workspace.log(record.id + ":decision:" + value.revision, "Desktop reviewer decision", target, reference=record.reference)
    return {"reference": record.reference, "result": target}


def archive(workspace, root, record):
    if record.status not in {"Approved", "Corrections Required", "Archived"} or not record.documents:
        return None
    if record.status == "Archived" and not approved(record):
        return None
    review_file = root / "review" / (record.reference + ".json")
    intake_file = root / "processed" / record.reference / "inspection.json"
    if not review_file.exists() and not intake_file.exists():
        return None
    folder = "corrections" if record.status == "Corrections Required" else "archive"
    destination = root / folder / (record.reference + ".zip")
    metadata = destination.with_suffix(".json")
    if destination.exists() and metadata.exists() and json.loads(metadata.read_text(encoding="utf-8")).get("revision") == record.updatedAt:
        return None
    data, _ = generate_report(workspace, record.id, "zip")
    atomic(destination, data)
    atomic_json(metadata, {"reference": record.reference, "revision": record.updatedAt, "status": record.status, "sha256": sha256(data)})
    stage = root / "completed-drafts" / record.reference
    if review_file.exists():
        stage.mkdir(parents=True, exist_ok=True)
        for path in (review_file, review_file.with_suffix(".zip")):
            if path.exists():
                shutil.move(path, stage / (record.updatedAt.replace(":", "") + "-" + path.name))
    workspace.log(record.id + ":archive:" + record.updatedAt, "Report routing", record.status, reference=record.reference)
    return {"reference": record.reference, "result": folder}


def run_once(workspace, root, action="run"):
    root = root.resolve()
    for folder in ("inbox", "processed", "review", "decisions", "archive", "corrections"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    lock = root / ".workflow.lock"
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as error:
        raise WorkspaceError("An automation run is active. Check for a stale lock after a forced shutdown.", 409) from error
    changes, failures = [], []
    try:
        with os.fdopen(descriptor, "w") as handle:
            handle.write(str(os.getpid()))
        operations = []
        if action in {"run", "intake"}:
            operations.extend(("Intake", path.name, lambda p=path: intake(workspace, root, p)) for path in
                              sorted((root / "inbox").glob("*/inspection.json"))[:20]
                              if not (root / "receipts" / (path.parent.name + ".json")).exists()
                              and path.resolve().is_relative_to(root / "inbox"))
        if action in {"run", "archive"}:
            operations.extend(("Decision", path.name, lambda p=path: apply_decision(workspace, root, p)) for path in
                              sorted((root / "decisions").glob("*.json"))[:50] if path.resolve().is_relative_to(root / "decisions"))
        for operation, key, callback in operations:
            attempt(workspace, changes, failures, operation, key, callback)
        for record in workspace.list():
            if action in {"run", "prepare"}:
                attempt(workspace, changes, failures, "Prepare", record.reference, lambda: prepare(workspace, root, record))
            if action in {"run", "archive"}:
                attempt(workspace, changes, failures, "Archive", record.reference, lambda: archive(workspace, root, record))
        records = workspace.list()
        count = [[row.reference, row.client, row.supplier, row.reviewer, row.status, row.updatedAt, len(row.documents),
                  sum(bool(run.error) for doc in row.documents for run in doc.extractions)] for row in records]
        atomic(root / "tracker.xlsx", workbook([Section("Inspection Tracker", [
            "Reference", "Client", "Supplier", "Reviewer", "Status", "Updated UTC", "Documents", "Extraction errors"], count)]))
        result = {"action": action, "changes": changes, "failures": failures, "tracked": len(records), "tracker": "tracker.xlsx"}
        atomic_json(root / "workflow-result.json", result)
        return result
    finally:
        lock.unlink(missing_ok=True)


def attempt(workspace, changes, failures, action, reference, callback):
    try:
        item = callback()
        if item:
            changes.append(item)
    except (WorkspaceError, OSError, ValueError, RuntimeError) as error:
        if isinstance(error, ValidationError):
            message = "Manifest schema is invalid."
        elif isinstance(error, WorkspaceError):
            message = str(error)[:300]
        else:
            message = "Local processing could not complete this file operation. Check source and folder access."
        failures.append({"action": action, "reference": reference, "error": message})
        workspace.log("failure:" + sha256((action + reference + message).encode())[:32], action, message, reference=reference)

