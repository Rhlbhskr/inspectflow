import json
from datetime import UTC, datetime, timedelta

from inspectflow_cli.extract import parse
from inspectflow_cli.models import Checklist, Page, Rule

from .compliance import validate_snapshot
from .models import SettingRow
from .schema import Audit, Document, Inspection
from .workspace import FORMATS, WorkspaceError

RULE_SETS = {
    "General consumer goods": ["productName", "origin", "sku", "arabic"],
    "Cosmetic packaging": ["productName", "origin", "batch", "ingredients", "arabic"],
    "Food packaging": ["productName", "origin", "batch", "ingredients", "netQuantity", "arabic", "manufactureDate", "expiryDate"],
    "Electrical product labels": ["productName", "origin", "model", "warnings", "arabic"],
}
LABELS = {"productName": "Product name", "origin": "Country of origin", "sku": "SKU", "arabic": "Arabic text",
          "batch": "Batch number", "ingredients": "Ingredients", "netQuantity": "Net quantity", "manufactureDate": "Manufacturing date",
          "expiryDate": "Expiry date", "model": "Model", "warnings": "Safety warnings"}


def templates():
    result = []
    for index, (category, fields) in enumerate(RULE_SETS.items()):
        template = f"template-{index}"
        rules = []
        for key in fields:
            operator, expected = {"arabic": ("language", "ar"), "manufactureDate": ("date", ""),
                                  "expiryDate": ("date-order", "manufactureDate")}.get(key, ("present", ""))
            rules.append(Rule(id=f"{template}-{key}", name=LABELS[key], category=category, field=key, operator=operator,
                              expected=expected, secondary="", description="", severity="Critical" if key == "expiryDate" else "Major",
                              jurisdiction="", source="InspectFlow illustrative template", version="1", effectiveDate="",
                              evidence="", illustrative=True))
        result.append(Checklist(id=template, name=category + " · Illustrative", rules=rules))
    return result


def seed(workspace, once=False):
    added = []
    try:
        with workspace.write() as session:
            if once and session.get(SettingRow, "initialized") is not None:
                return 0
            fixture_dir = workspace.settings.demo_dir
            try:
                batch = json.loads((fixture_dir / "index.json").read_text(encoding="utf-8"))
            except OSError as error:
                raise WorkspaceError("Synthetic demo source files are unavailable.", 503) from error
            existing = workspace.list(session)
            references = {record.reference for record in existing}
            checklists = {item.rules[0].category: item for item in templates()}
            drafts = []
            for source in batch:
                reference = source["reference"]
                if reference in references:
                    continue
                at = datetime.now(UTC) - timedelta(days=source["days"], minutes=25)
                stamp = at.isoformat(timespec="milliseconds").replace("+00:00", "Z")
                template = checklists[source["category"]]
                document_list = []
                files = {}
                for index, info in enumerate(source["documents"]):
                    path = (fixture_dir / info["path"]).resolve()
                    if not path.is_relative_to(fixture_dir):
                        raise WorkspaceError("A demo source file reference is invalid.")
                    key = reference.lower() + "-" + str(index + 1)
                    data = path.read_bytes()
                    extension = path.suffix.lower().lstrip(".")
                    pages = [Page(**page) for page in info["pages"]]
                    runs = [parse(key, info["kind"], "fixture", pages, 0.0)] if pages else []
                    document_list.append(Document(id=key, name=path.name, kind=info["kind"], mime=FORMATS[extension],
                                                  size=len(data), addedAt=stamp, extractions=runs))
                    files[key] = data
                record = Inspection(id=reference.lower(), reference=reference, client=source["client"], supplier=source["supplier"],
                                    category=source["category"], date=at.date().isoformat(), reviewer=source["reviewer"], status="Draft",
                                    checklistId=template.id, rules=template.rules, synthetic=True, createdAt=stamp, updatedAt=stamp,
                                    documents=document_list, corrections={}, findings=[],
                                    audit=[Audit(at=stamp, actor=source["reviewer"], action="Inspection created", reason="Synthetic demonstration")],
                                    comments=[])
                drafts.append((record, files, source["status"], at))
            all_records = existing + [draft[0] for draft in drafts]
            for record, files, status, at in drafts:
                def move(next_status, reason=""):
                    nonlocal record
                    instant = (at + timedelta(minutes=3 * len(record.audit))).isoformat(timespec="milliseconds").replace("+00:00", "Z")
                    record.audit.append(Audit(at=instant, actor=record.reviewer, action="Status changed", reason=reason,
                                              before=record.status, after=next_status))
                    record.status, record.updatedAt = next_status, instant

                if record.documents and status != "Draft":
                    move("Documents Uploaded")
                if status in {"Awaiting Review", "Approved", "Archived", "Corrections Required"}:
                    record.findings = validate_snapshot(record, all_records)
                    move("Awaiting Review")
                if status == "Corrections Required":
                    move(status, "Synthetic example: clarify source evidence.")
                if status in {"Approved", "Archived"}:
                    for item in record.findings:
                        item.decision = "Accepted"
                    move("Approved", "Simulated reviewer accepted the recorded findings.")
                if status == "Archived":
                    move("Archived")
                workspace._save(session, record, files, None, True, added, [])
            session.merge(SettingRow(id="initialized", value="true"))
            return len(drafts)
    except BaseException:
        for path in added:
            workspace.resolve(path).unlink(missing_ok=True)
        raise

