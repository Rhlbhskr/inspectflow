"""Run real extraction and report benchmarks on held-out synthetic cases."""
import argparse
import csv
import hashlib
import json
import os
import platform
import statistics
import sys
import time
import unicodedata
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate_fixtures import ROOT, generate  # noqa: E402
sys.path.insert(0, str(ROOT / "backend"))
from app.ai import Gemini  # noqa: E402
from app.config import Settings  # noqa: E402
from app.ocr import paddle_recognize  # noqa: E402
from inspectflow_cli.extract import extract  # noqa: E402
from inspectflow_cli.extract import recognize  # noqa: E402
from inspectflow_cli.models import Checklist  # noqa: E402
from inspectflow_cli.report import write_reports  # noqa: E402
from inspectflow_cli.validate import check_rules, financial, norm  # noqa: E402

LABEL_FIELDS = ("productName", "sku", "origin", "batch", "arabic", "manufactureDate", "expiryDate")
METHODS = ("native-pdf", "invoice-ocr", "label-ocr", "invoice-hybrid", "label-hybrid")
CASES = {"native-pdf": ("Invoice", "native"), "invoice-ocr": ("Invoice", "ocr"),
         "label-ocr": ("Artwork", "ocr"), "invoice-hybrid": ("Invoice", "hybrid"), "label-hybrid": ("Artwork", "hybrid"),
         "gemini-invoice": ("Invoice", "gemini"), "gemini-label": ("Artwork", "gemini")}


def distance(left, right):
    values = list(range(len(right) + 1))
    for index, a in enumerate(left, 1):
        next_values = [index]
        for j, b in enumerate(right, 1):
            next_values.append(min(next_values[-1] + 1, values[j] + 1, values[j - 1] + (a != b)))
        values = next_values
    return values[-1]


def benchmark_checklist(category):
    rules = []
    for key in ("productName", "origin", "batch", "arabic", "manufactureDate", "expiryDate"):
        operator = {"arabic": "language", "manufactureDate": "date", "expiryDate": "date-order"}.get(key, "present")
        expected = {"arabic": "ar", "expiryDate": "manufactureDate"}.get(key, "")
        rules.append({"id": key, "name": key, "description": "", "category": category, "field": key,
                      "operator": operator, "expected": expected, "secondary": "", "severity": "Major",
                      "jurisdiction": "", "source": "InspectFlow benchmark illustration", "version": "1",
                      "effectiveDate": "", "evidence": "", "illustrative": True})
    return Checklist(id="benchmark", name="Benchmark checklist", rules=rules)


def gold_findings(row, kind):
    if kind == "Invoice":
        return {"lineTotal-1"} if row["variant"] == "bad-total" else set()
    return {
        "missing-origin": {"origin"}, "missing-batch": {"batch"}, "unreadable": {"origin"},
        "missing-arabic": {"arabic"}, "bad-dates": {"expiryDate"},
    }.get(row["variant"], set())


def score(row, method, fixtures, ocr, provider=None):
    kind, mode = CASES[method]
    doc = row["documents"][0 if kind == "Invoice" else 1]
    truth = row["truth"]["invoice" if kind == "Invoice" else "product"]
    expected = {key: truth.get(key) for key in (truth.keys() if kind == "Invoice" else LABEL_FIELDS)}
    expected = {key: None if value == "[unreadable]" else value for key, value in expected.items()}
    if kind == "Invoice":
        for line, item in enumerate(row["truth"]["lineItems"], 1):
            for index, key in enumerate(("productName", "sku", "quantity", "unitPrice", "lineTotal")):
                expected[(line, key)] = item[index]
    data = {"case": row["reference"], "variant": row["variant"], "method": method,
            "fields": len(expected), "exact": 0, "normalized": 0, "missingTP": 0, "missingFP": 0, "missingFN": 0,
            "findingTP": 0, "findingFP": 0, "findingFN": 0, "cerEdits": 0, "cerReferenceChars": 0,
            "requiresReview": 0, "manualReviewSignal": 0, "reportAttempted": 0, "reportSuccess": 0, "durationMs": 0, "error": ""}
    started = time.perf_counter()
    actual = {}
    findings = []
    try:
        source = fixtures / doc["path"]
        if mode == "gemini":
            result = provider.extract(source.stem, kind, "application/pdf" if kind == "Invoice" else "image/png", source.read_bytes())
        else:
            result = extract(source, kind, mode=mode, ocr=ocr)
        actual = {(field.key if field.line is None else (field.line, field.key)): field.value for field in result.fields}
        findings = financial(result) if kind == "Invoice" else check_rules(result, benchmark_checklist(row["category"]))
        data["requiresReview"] = sum(item["outcome"] == "Requires Review" for item in findings)
        if mode == "hybrid":
            data["reportAttempted"] = 1
            with TemporaryDirectory() as temp:
                artifacts = write_reports(result, findings, Path(temp), fixtures / doc["path"])
                for artifact in artifacts:
                    if artifact.suffix == ".pdf":
                        with pymupdf.open(artifact) as document:
                            assert document.page_count and "InspectFlow" in document[0].get_text()
                    else:
                        with ZipFile(artifact) as archive:
                            assert archive.testzip() is None
            data["reportSuccess"] = 1
    except (OSError, ValueError, RuntimeError, AssertionError, BadZipFile) as error:
        data["error"] = type(error).__name__ + ": " + str(error)[:200]
    data["durationMs"] = round((time.perf_counter() - started) * 1000, 3)
    if mode == "ocr" and not data["error"]:
        # CER uses labelled fields only, preserving the transcribed character order.
        for key, value in expected.items():
            if value:
                left = unicodedata.normalize("NFC", value)
                right = unicodedata.normalize("NFC", actual.get(key) or "")
                data["cerEdits"] += distance(left, right)
                data["cerReferenceChars"] += len(left)
    for key, value in expected.items():
        observed = actual.get(key)
        data["exact"] += observed == value
        data["normalized"] += norm(observed or "") == norm(value or "")
        data["missingTP"] += observed is None and value is None
        data["missingFP"] += observed is None and value is not None
        data["missingFN"] += observed is not None and value is None
    expected_findings = gold_findings(row, kind)
    detected = {item["id"] for item in findings if item["outcome"] in {"Fail", "Missing", "Unreadable"}}
    data["findingTP"] = len(expected_findings & detected)
    data["findingFP"] = len(detected - expected_findings)
    data["findingFN"] = len(expected_findings - detected)
    data["manualReviewSignal"] = int(bool(data["error"] or detected or data["requiresReview"]))
    return data


def ratio(num, den):
    return round(num / den, 6) if den else None


def aggregate(rows):
    def count(key):
        return sum(row[key] for row in rows)
    tp, fp, fn = (count(name) for name in ("findingTP", "findingFP", "findingFN"))
    mtp, mfp, mfn = (count(name) for name in ("missingTP", "missingFP", "missingFN"))
    ms = count("durationMs")
    return {
        "cases": len(rows), "fields": count("fields"), "exactMatch": ratio(count("exact"), count("fields")),
        "normalizedMatch": ratio(count("normalized"), count("fields")),
        "missingPrecision": ratio(mtp, mtp + mfp), "missingRecall": ratio(mtp, mtp + mfn),
        "fieldTranscriptCharacterErrorRate": ratio(count("cerEdits"), count("cerReferenceChars")),
        "findingPrecision": ratio(tp, tp + fp), "findingRecall": ratio(tp, tp + fn), "findingF1": ratio(2 * tp, 2 * tp + fp + fn),
        "meanMs": round(statistics.mean(row["durationMs"] for row in rows), 3),
        "medianMs": round(statistics.median(row["durationMs"] for row in rows), 3),
        "failureRate": ratio(sum(bool(row["error"]) for row in rows), len(rows)),
        "reviewSignalRate": ratio(count("manualReviewSignal"), len(rows)),
        "sequentialDocumentsPerSecond": ratio(len(rows) * 1000, ms),
        "reportReliability": ratio(count("reportSuccess"), count("reportAttempted")),
    }


def main(argv=None):
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--fixtures", type=Path, default=ROOT / "outputs" / "evaluation-fixtures")
    args.add_argument("--output", type=Path, default=ROOT / "evaluation" / "results")
    args.add_argument("--count", type=int, default=56)
    args.add_argument("--skip-ocr", action="store_true")
    args.add_argument("--engine", choices=("tesseract", "paddle"), default="paddle")
    args.add_argument("--live-gemini", type=int, metavar="CASES", help="Add live Gemini scores for this many synthetic cases")
    args.add_argument("--send-synthetic", action="store_true", help="Consent to transmitting these freshly generated fictional examples")
    known = args.parse_args(argv)
    if not 50 <= known.count <= 200:
        args.error("--count must be between 50 and 200")
    fixtures = generate(known.fixtures, known.count)
    methods = ["native-pdf"] if known.skip_ocr else list(METHODS)
    provider = None
    if known.live_gemini is not None:
        settings = Settings.from_env()
        if not known.send_synthetic or not settings.live_ai or not 1 <= known.live_gemini <= known.count:
            args.error("Gemini evaluation requires a configured provider, consent, and a case limit within the fixture count")
        methods.extend(["gemini-invoice", "gemini-label"])
        provider = Gemini(settings)
    ocr = paddle_recognize if known.engine == "paddle" else recognize
    results = []
    for method in methods:
        rows = fixtures[:known.live_gemini] if method.startswith("gemini") else fixtures
        subset = [score(row, method, known.fixtures, ocr, provider) for row in rows]
        results.extend(subset)
        print(method, json.dumps(aggregate(subset)), flush=True)
    known.output.mkdir(parents=True, exist_ok=True)
    aggregate_rows = {method: aggregate([row for row in results if row["method"] == method]) for method in methods}
    env = {"python": platform.python_version(), "platform": platform.system(),
           "ocrBinding": None if known.skip_ocr else "PaddleOCR" if known.engine == "paddle" else
           "tesserocr" if os.environ.get("INSPECTFLOW_TESSDATA") else "pytesseract"}
    value = {"dataset": "InspectFlow synthetic evaluation", "fixtureCount": known.count,
             "manifestSHA256": hashlib.sha256((known.fixtures / "index.json").read_bytes()).hexdigest(),
             "environment": env, "results": aggregate_rows,
             "unmeasured": [*([] if provider else ["Gemini API"]), "human review duration", "manual baseline", "real document accuracy"]}
    (known.output / "summary.json").write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    with (known.output / "cases.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    with (known.output / "summary.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["method", *next(iter(aggregate_rows.values())).keys()])
        writer.writeheader()
        writer.writerows({"method": name, **result} for name, result in aggregate_rows.items())


if __name__ == "__main__":
    main()

