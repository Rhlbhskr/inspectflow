"""Persisted replays and bounded synchronous analysis."""
import json
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from datetime import UTC, datetime
from threading import BoundedSemaphore
from uuid import uuid4

from inspectflow_cli.extract import extract
from inspectflow_cli.models import Extraction

from . import models as db
from .ai import Gemini
from .ocr import engine_for
from .workspace import WorkspaceError, sha256, timestamp

EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="inspectflow")
CAPACITY = BoundedSemaphore(2)
AI_MAX = 8 * 1024 * 1024


def bounded(call, timeout=240):
    if not CAPACITY.acquire(blocking=False):
        raise WorkspaceError("Processing is busy. Wait for an active task to finish.", 429)
    try:
        work = EXECUTOR.submit(call)
    except BaseException:
        CAPACITY.release()
        raise
    work.add_done_callback(lambda _: CAPACITY.release())
    try:
        return work.result(timeout=timeout)
    except FutureTimeout as error:
        raise WorkspaceError("The processing time limit was reached. Try a smaller file.", 504) from error


def analyze(workspace, path, document, options):
    needs_ai = options.method in {"gemini", "compare"}
    if needs_ai and not options.consent:
        raise WorkspaceError("Consent is required to send this document to Gemini.", 422)
    if needs_ai and not workspace.settings.live_ai:
        raise WorkspaceError("Live Gemini processing is disabled.", 503)
    modes = {"local": ("local",), "gemini": ("gemini",), "compare": ("local", "gemini")}[options.method]
    results = []
    for mode in modes:
        started = time.perf_counter()
        try:
            if mode == "local":
                result = extract(path, document.kind, language=options.language, document_id=document.id,
                                 rotation=document.rotation, grayscale=document.grayscale, contrast=document.contrast,
                                 ocr=engine_for(workspace.settings))
            else:
                if document.size > AI_MAX:
                    raise WorkspaceError("Gemini input exceeds 8 MiB. Use local extraction or split the document.", 413)
                result = Gemini(workspace.settings).extract(document.id, document.kind, document.mime, path.read_bytes())
            results.append(result.wire())
        except (WorkspaceError, OSError, ValueError, RuntimeError) as error:
            if isinstance(error, WorkspaceError):
                message = str(error)
            elif isinstance(error, RuntimeError) and str(error).startswith(("Install the backend", "Tesseract is unavailable")):
                message = str(error)
            else:
                message = f"Unable to read this source with {'Gemini' if mode == 'gemini' else workspace.settings.ocr_engine + ' or the PDF reader'}."
            method = "gemini" if mode == "gemini" else "pdf-text" if document.mime == "application/pdf" else "ocr"
            results.append(Extraction(documentId=document.id, method=method, fields=[], pages=[], error=message,
                                      durationMs=(time.perf_counter() - started) * 1000).wire())
    return {"runs": results}


def process(workspace, inspection_id, options, idempotency=None):
    record = workspace.get(inspection_id)
    document = next((item for item in record.documents if item.id == options.documentId), None)
    if document is None:
        raise WorkspaceError("Document not found on this inspection.", 404)
    path, _ = workspace.document(document.id)
    payload = json.dumps({"options": options.model_dump(), "document": document.model_dump(exclude={"extractions"}),
                          "asset": path.name}, sort_keys=True)
    digest = sha256(payload.encode())
    key = inspection_id + ":" + (idempotency or uuid4().hex)
    with workspace.write() as session:
        job = session.get(db.ExtractionJob, key)
        if job is not None:
            if job.fingerprint != digest:
                raise WorkspaceError("This request key belongs to a different extraction.", 409)
            if job.result:
                return job.result
            age = (datetime.now(UTC) - datetime.fromisoformat(job.started_at.replace("Z", "+00:00"))).total_seconds()
            if age < 285:
                raise WorkspaceError("This extraction is still in progress.", 409)
            job.started_at = timestamp()
        else:
            session.add(db.ExtractionJob(id=key, inspection_id=inspection_id, fingerprint=digest, started_at=timestamp()))
    try:
        value = bounded(lambda: analyze(workspace, path, document, options))
    except Exception as error:
        with workspace.write() as session:
            job = session.get(db.ExtractionJob, key)
            # Keep the lease while a timed-out native inference releases the worker.
            if job is not None and job.result is None and not (isinstance(error, WorkspaceError) and error.status == 504):
                session.delete(job)
        raise
    with workspace.write() as session:
        job = session.get(db.ExtractionJob, key)
        if job is not None:
            job.result = value
    return value

