"""Command-line entry point for local document processing."""
import argparse
import hashlib
import json
import logging
import re
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from tempfile import NamedTemporaryFile

from openpyxl import Workbook

from .extract import extract
from .models import Checklist, Extraction
from .report import add_sheet, write_reports
from .validate import check_rules, financial

LOG = logging.getLogger("inspectflow")


def options(parser):
    parser.add_argument("--language", choices=("eng", "ara", "eng+ara"), default="eng+ara")
    parser.add_argument("--rotation", type=int, choices=(0, 90, 180, 270), default=0)
    parser.add_argument("--grayscale", action="store_true")
    parser.add_argument("--contrast", action="store_true")
    parser.add_argument("--engine", choices=("paddle", "tesseract"))


def result_for(path, kind, args, document_id=None):
    from dataclasses import replace
    from app.config import Settings
    from app.ocr import engine_for
    settings = Settings.from_env()
    if args.engine:
        settings = replace(settings, ocr_engine=args.engine)
    return extract(path, kind, language=args.language, mode="native" if getattr(args, "native_only", False) else "hybrid",
                   rotation=args.rotation, grayscale=args.grayscale, contrast=args.contrast, document_id=document_id,
                   ocr=engine_for(settings))


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", suffix=".tmp", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def emit(data, output):
    if output:
        atomic_json(output, data)
    else:
        print(json.dumps(data, ensure_ascii=True, indent=2))


def batch(args):
    if not args.input_folder.is_dir():
        raise ValueError("Input folder does not exist")
    if args.input_folder.resolve() == args.output_folder.resolve():
        raise ValueError("Use different input and output folders")
    args.output_folder.mkdir(parents=True, exist_ok=True)
    tracker_path = args.output_folder / "tracker.xlsx"
    rows = []
    rules = Checklist.model_validate_json(args.rules.read_text(encoding="utf-8")) if args.rules else None
    for path in sorted(args.input_folder.iterdir()):
        if not path.is_file() or path.suffix.lower() not in {".pdf", ".jpg", ".jpeg", ".png"}:
            continue
        key = re.sub(r"[^a-zA-Z0-9_-]", "-", path.stem)[:56] + "-" + hashlib.sha256(path.name.encode()).hexdigest()[:12]
        target = args.output_folder / key
        kind = "Invoice" if path.suffix.lower() == ".pdf" or "invoice" in path.stem.lower() else "Artwork"
        try:
            result = result_for(path, kind, args, key)
            findings = financial(result) if kind == "Invoice" else check_rules(result, rules) if rules else []
            write_reports(result, findings, target, path)
            atomic_json(target / "result.json", result.wire())
            atomic_json(target / "findings.json", findings)
            rows.append([path.name, kind, "Processed", round(result.durationMs, 2), key, ""])
        except Exception as error:
            LOG.error("Document %s could not be processed (%s).", key, type(error).__name__)
            atomic_json(target / "error.json", {"documentId": key, "error": str(error)[:500]})
            rows.append([path.name, kind, "Failed", None, key, str(error)[:500]])
    tracker = Workbook()
    tracker.remove(tracker.active)
    add_sheet(tracker, "Inspection Tracker", ["Filename", "Type", "Status", "Duration (ms)", "Output folder", "Error"], rows)
    tracker.save(tracker_path)
    atomic_json(args.output_folder / "batch.json", {
        "processed": sum(row[2] == "Processed" for row in rows), "failed": sum(row[2] == "Failed" for row in rows),
        "documents": [dict(zip(("name", "kind", "status", "durationMs", "resultPath", "error"), row, strict=True)) for row in rows],
        "tracker": tracker_path.name,
    })
    return 1 if any(row[2] == "Failed" for row in rows) else 0


def main(argv: Sequence[str] | None = None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("extract-invoice", "inspect-image"):
        command = sub.add_parser(name)
        command.add_argument("--input", type=Path, required=True)
        command.add_argument("--output", type=Path)
        command.add_argument("--native-only", action="store_true")
        options(command)
    validate = sub.add_parser("validate")
    validate.add_argument("--input", type=Path, required=True)
    validate.add_argument("--rules", type=Path, required=True)
    validate.add_argument("--counterpart", type=Path)
    validate.add_argument("--output", type=Path)
    report = sub.add_parser("generate-report")
    report_input = report.add_mutually_exclusive_group(required=True)
    report_input.add_argument("--input", type=Path)
    report_input.add_argument("--inspection-id")
    report.add_argument("--findings", type=Path)
    report.add_argument("--source", type=Path)
    report.add_argument("--output-folder", type=Path, default=Path("outputs"))
    report.add_argument("--format", choices=("zip", "pdf", "docx", "xlsx"), default="zip")
    group = sub.add_parser("batch")
    group.add_argument("--input-folder", type=Path, required=True)
    group.add_argument("--output-folder", type=Path, required=True)
    group.add_argument("--rules", type=Path)
    options(group)
    sub.add_parser("init-db")
    sub.add_parser("seed-demo")
    sub.add_parser("reset-workspace")
    workflow = sub.add_parser("workflow")
    workflow.add_argument("--folder", type=Path)
    workflow.add_argument("--action", choices=("run", "intake", "prepare", "archive"), default="run")
    workflow.add_argument("--watch", action="store_true")
    workflow.add_argument("--interval", type=float, default=5)
    import argparse as arguments
    benchmark = sub.add_parser("benchmark", add_help=False)
    benchmark.add_argument("benchmark_args", nargs=arguments.REMAINDER)
    incoming = list(argv if argv is not None else sys.argv[1:])
    if incoming and incoming[0] == "benchmark":
        import runpy
        from app.config import ROOT
        runner = runpy.run_path(str(ROOT / "evaluation" / "run_benchmark.py"))
        runner["main"](incoming[1:])
        return 0
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        if args.command in ("extract-invoice", "inspect-image"):
            kind = "Invoice" if args.command == "extract-invoice" else "Artwork"
            emit(result_for(args.input, kind, args).wire(), args.output)
        elif args.command == "batch":
            return batch(args)
        elif args.command in {"init-db", "seed-demo", "reset-workspace", "workflow"} or (
            args.command == "generate-report" and args.inspection_id
        ):
            from app.artifacts import generate_report
            from app.automation import atomic, run_once
            from app.backup import Backup, restore_workspace
            from app.config import Settings
            from app.demo import seed
            from app.workspace import Workspace
            workspace = Workspace(Settings.from_env())
            if args.command == "init-db":
                emit({"workspace": str(workspace.root), "initialized": True}, None)
            elif args.command == "seed-demo":
                emit({"added": seed(workspace)}, None)
            elif args.command == "reset-workspace":
                restore_workspace(workspace, Backup(version=1, inspections=[], checklists=[], documents=[]))
                emit({"cleared": True}, None)
            elif args.command == "workflow":
                if args.interval < 1:
                    raise ValueError("The monitoring interval must be at least one second")
                root = args.folder or workspace.root / "automation"
                while True:
                    result = run_once(workspace, root, args.action)
                    emit(result, None)
                    if not args.watch:
                        return 1 if result["failures"] else 0
                    time.sleep(args.interval)
            else:
                record = next((row for row in workspace.list() if args.inspection_id in {row.id, row.reference}), None)
                if record is None:
                    raise ValueError("Inspection not found")
                data, metadata = generate_report(workspace, record.id, args.format)
                path = args.output_folder / metadata["filename"]
                atomic(path, data)
                emit({"files": [str(path)], "inspectionId": record.id, "status": record.status}, None)
        else:
            value = Extraction.model_validate_json(args.input.read_text(encoding="utf-8"))
            if args.command == "validate":
                rules = Checklist.model_validate_json(args.rules.read_text(encoding="utf-8"))
                other = Extraction.model_validate_json(args.counterpart.read_text(encoding="utf-8")) if args.counterpart else None
                emit(check_rules(value, rules, other), args.output)
            else:
                findings = json.loads(args.findings.read_text(encoding="utf-8")) if args.findings else []
                files = write_reports(value, findings, args.output_folder, args.source)
                emit({"files": [str(path) for path in files]}, None)
        return 0
    except KeyboardInterrupt:
        return 130
    except (OSError, RuntimeError, ValueError) as error:
        # Pydantic errors can contain the source input. Report the error type only.
        if type(error).__name__ == "ValidationError":
            LOG.error("Invalid data schema. Check the input and the InspectFlow schema version.")
        else:
            LOG.error("%s", error)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

