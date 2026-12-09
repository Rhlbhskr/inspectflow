"""Single-document CLI output using the shared report renderers."""
from datetime import UTC, datetime
from pathlib import Path

from app.reports import Artifact, Section, add_sheet, picture, render, safe
from .models import Extraction

__all__ = ["add_sheet", "safe", "write_reports"]


def write_reports(result: Extraction, findings: list[dict], output: Path, source: Path | None = None):
    output.mkdir(parents=True, exist_ok=True)
    sections = [
        Section("Inspection Summary", ["Property", "Value"],
                [["Reference", result.documentId], ["Status", "DRAFT"], ["Method", result.method],
                 ["Duration (ms)", round(result.durationMs, 2)], ["Generated UTC", datetime.now(UTC).replace(tzinfo=None)]]),
        Section("Extracted fields", ["Field", "Line", "Value", "State", "Page", "Method", "Evidence"],
                [[field.key, field.line, field.value, field.state, field.page, field.method, field.evidence] for field in result.fields]),
        Section("Findings", ["Rule", "Field", "Result", "Observed", "Expected", "Evidence"],
                [[row.get(key) for key in ("rule", "field", "outcome", "left", "right", "evidence")] for row in findings]),
    ]
    images = [picture(source, source.name)] if source and source.suffix.lower() in {".png", ".jpg", ".jpeg"} else []
    artifact = Artifact("InspectFlow extraction report", result.documentId, "DRAFT", sections, images)
    files = []
    for extension in ("xlsx", "docx", "pdf"):
        target = output / ("inspection." + extension)
        temporary = target.with_suffix(target.suffix + ".part")
        try:
            temporary.write_bytes(render(artifact, extension))
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        files.append(target)
    return files

