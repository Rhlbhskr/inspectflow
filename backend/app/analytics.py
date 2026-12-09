"""Workspace metrics derived from persisted evidence and review history."""
from statistics import mean


def approved(record):
    return record.status == "Approved" or (record.status == "Archived" and any(
        entry.action == "Status changed" and entry.after == "Approved" for entry in record.audit))


def metrics(records, reports=(), severity="", kind=""):
    completed = sum(approved(record) for record in records)
    findings = [item for record in records for item in record.findings if not severity or item.severity == severity]
    documents = [doc for record in records for doc in record.documents if not kind or doc.kind == kind]
    runs = [run for doc in documents for run in doc.extractions]
    measured = [run for run in runs if run.method != "fixture" and not run.error]
    reviewed = sum(approved(record) or any(item.action in {
        "Finding reviewed", "Field reviewed", "Field corrected", "Finding overridden",
    } for item in record.audit) for record in records)
    valid = {record.id for record in records}
    with_reports = len({row["inspectionId"] for row in reports if row["inspectionId"] in valid})
    report_candidates = valid
    return [
        ("Inspections", len(records)), ("Awaiting review", sum(r.status == "Awaiting Review" for r in records)),
        ("Corrections required", sum(r.status == "Corrections Required" for r in records)),
        ("Completed inspections", completed), ("Completion rate (%)", completed / len(records) * 100 if records else 0),
        ("Failed checklist items", sum((r.override.outcome if r.override else r.outcome) == "Fail" for r in findings)),
        ("Documents processed", sum(any(not run.error for run in doc.extractions) for doc in documents)),
        ("Extraction errors", sum(bool(run.error) for run in runs)),
        ("Average extraction (s)", mean([run.durationMs / 1000 for run in measured]) if measured else None),
        ("Average OCR (s)", average_method(measured, "ocr")),
        ("Average Gemini (s)", average_method(measured, "gemini")),
        ("Human review frequency (%)", reviewed / len(records) * 100 if records else 0),
        ("Inspections with reports", with_reports),
        ("Report completion rate (%)", with_reports / len(report_candidates) * 100 if report_candidates else 0),
    ]


def average_method(runs, method):
    durations = [run.durationMs / 1000 for run in runs if run.method == method]
    return mean(durations) if durations else None

