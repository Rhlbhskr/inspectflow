"""Inspection-level deterministic rules and reconciliation."""
import re
from decimal import Decimal
from difflib import SequenceMatcher

from inspectflow_cli.models import Checklist, Extraction
from inspectflow_cli.validate import check_rules, decimal, financial, norm, readable

from .schema import Finding, Inspection

ISSUES = {
    "Missing": ("Request the missing {field} from the supplier and attach the source evidence.", "اطلب البيانات الناقصة من المورد وأرفق المستند الأصلي."),
    "Unreadable": ("Request a sharper or correctly oriented copy and verify {field}.", "اطلب نسخة أوضح أو صحّح الاتجاه ثم تحقّق من الحقل."),
    "Fail": ("Resolve the discrepancy in {field} with the issuer and attach corrected evidence.", "صحّح التعارض مع مُصدر المستند وأرفق الدليل المحدّث."),
    "Requires Review": ("Check {field} against the original evidence and record your decision.", "طابق الحقل مع المستند الأصلي وسجّل قرار المراجعة."),
}
COMPARE = ("productName", "brand", "sku", "model", "quantity", "netQuantity", "manufacturer", "origin", "batch")
REQUIRED = ("invoiceNumber", "invoiceDate", "supplier", "client", "currency", "grandTotal")


def field_id(field):
    return f"{field.documentId}:{field.line or 0}:{field.key}"


def effective_fields(record: Inspection):
    fields = {}
    for document in record.documents:
        for run in document.extractions:
            for field in run.fields:
                key = field_id(field)
                if field.state != "missing" or key not in fields or fields[key].state == "missing":
                    fields[key] = field
    fields.update(record.corrections)
    return list(fields.values())


def compare_unit(value):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(kg|g|mg|ml|l)", norm(value))
    if not match or len(match.group(1)) > 18:
        return norm(value)
    factor = {"kg": 1_000_000, "g": 1000, "mg": 1, "l": 1000, "ml": 1}
    unit = match.group(2)
    return ("volume" if unit in {"l", "ml"} else "mass", Decimal(match.group(1)) * factor[unit])


def select(fields, key, *, ship=False):
    candidates = [field for field in fields if field.key == key and (not ship or field.documentId == "inspection")]
    return next((field for field in candidates if readable(field)), candidates[0] if candidates else None)


def make(id, rule, field, outcome, left=None, right=None, evidence="", severity="Major", advice=None):
    english, arabic = ISSUES.get(outcome, ("", ""))
    label = re.sub(r"([a-z])([A-Z])", r"\1 \2", field).lower()
    return Finding(id=id, rule=rule, field=field, outcome=outcome, left=left, right=right, evidence=evidence, severity=severity,
                   recommendation=advice or english.format(field=label), recommendationAr=arabic)


def reconcile(invoice, product, reference):
    results = []
    for key in COMPARE:
        left_field = select(invoice, key)
        right_field = select(product, key, ship=key == "quantity")
        left, right = readable(left_field), readable(right_field)
        if left is None and right is None:
            continue
        advice = None
        if left is None or right is None:
            outcome = "Requires Review"
        else:
            if key == "quantity":
                equal = decimal(left) is not None and decimal(left) == decimal(right)
            elif key == "netQuantity":
                equal = compare_unit(left) == compare_unit(right)
            else:
                equal = norm(left) == norm(right)
            names = (re.sub(r"[\W_]", "", norm(left)), re.sub(r"[\W_]", "", norm(right)))
            similar = key == "productName" and not equal and min(map(len, names)) >= 4 and SequenceMatcher(None, *names).ratio() >= 0.9
            outcome = "Pass" if equal else "Requires Review" if similar else "Fail"
            if similar:
                advice = "Product names are similar. Confirm the match against the original wording and SKU."
        quote = " | ".join(field.evidence for field in (left_field, right_field) if field and field.evidence)
        results.append(make(f"{reference}:{key}", "Cross-document comparison", key, outcome, left, right, quote, advice=advice))
    return results


def validate_snapshot(record: Inspection, others=()):
    fields = effective_fields(record)
    manual = [field for field in fields if field.documentId == "inspection"]
    invoices = [doc for doc in record.documents if doc.kind == "Invoice"]
    products = [doc for doc in record.documents if doc.kind in {"Product", "Artwork"}]
    by_doc = {doc.id: [field for field in fields if field.documentId == doc.id] for doc in record.documents}
    invoice_fields = [field for invoice in invoices for field in by_doc[invoice.id]]
    matches = invoice_fields + [field for other in others if other.id != record.id and other.synthetic == record.synthetic
                                for field in effective_fields(other) if field.key == "invoiceNumber"]
    results = []
    rules_by_id = {rule.id: rule for rule in record.rules if rule.category == record.category}
    for doc_id in [doc.id for doc in products] or ["inspection"]:
        selected = by_doc.get(doc_id, []) + manual
        for rule in rules_by_id.values():
            result_id = f"rule-{doc_id}-{rule.id}"
            if rule.effectiveDate and rule.effectiveDate > record.date:
                results.append(make(result_id, rule.name, rule.field, "Not Applicable", record.date, rule.effectiveDate, severity=rule.severity))
                continue
            counterpart = invoice_fields
            if rule.operator == "compare":
                values = {norm(field.value) for field in counterpart if field.key == rule.expected and readable(field)}
                if len(values) > 1:
                    results.append(make(result_id, rule.name, rule.field, "Requires Review", severity=rule.severity,
                                        advice="More than one invoice value is available. Confirm the associated line before comparison."))
                    continue
            extracted = Extraction(documentId=doc_id, method="manual", fields=selected, pages=[], durationMs=0.0)
            invoice_context = Extraction(documentId="counterpart", method="manual", fields=counterpart, pages=[], durationMs=0.0)
            row = check_rules(extracted, Checklist(id="rule", name=rule.name, rules=[rule]), invoice_context)[0]
            results.append(make(result_id, rule.name, rule.field, row["outcome"], row["left"], row["right"], row["evidence"], rule.severity))
    for invoice in invoices:
        data = by_doc[invoice.id]
        header = [field for field in data if field.line is None]
        for key in REQUIRED:
            field = select(header, key)
            outcome = ("Pass" if readable(field) else "Unreadable" if field and field.state == "unreadable"
                       else "Requires Review" if field and (field.state == "inferred" or field.review == "Rejected") else "Missing")
            results.append(make(f"{invoice.id}:required:{key}", "Required invoice field", key, outcome, readable(field), evidence=field.evidence if field else ""))
        for row in financial(Extraction(documentId=invoice.id, method="manual", fields=data, pages=[], durationMs=0.0)):
            quote = " | ".join(f.evidence for f in data if f.key == row["field"] and f.evidence)
            results.append(make(invoice.id + ":" + row["id"], row["rule"], row["field"], row["outcome"], row["left"], row["right"], quote[:2000]))
        ref = readable(select(header, "invoiceNumber"))
        if ref:
            duplicates = [field for field in matches if field.key == "invoiceNumber" and field.documentId != invoice.id and norm(readable(field) or "") == norm(ref)]
            if duplicates:
                results.append(make(invoice.id + ":duplicate", "Duplicate invoice reference", "invoiceNumber", "Requires Review", ref, ref,
                                    " | ".join(field.evidence for field in duplicates)[:2000]))
        for doc in products:
            product = by_doc[doc.id] + manual
            sku = readable(select(product, "sku"))
            lines = {field.line for field in data if field.line is not None}
            candidates = {field.line for field in data if field.key == "sku" and sku and norm(readable(field) or "") == norm(sku)}
            key = invoice.id + ":" + doc.id
            if len(lines) > 1 and len(candidates.intersection(lines)) != 1:
                results.append(make(key + ":assignment", "Invoice line assignment", "sku", "Requires Review", right=sku,
                                    advice="Confirm which invoice line applies to this product view before matching fields."))
                continue
            picked = [field for field in data if field.line is None or len(lines) <= 1 or field.line in candidates]
            # A line-level country or manufacturer takes priority over invoice header context.
            results.extend(reconcile(sorted(picked, key=lambda field: field.line is None), product, key))
    previous = {finding.id: finding for finding in record.findings}
    for finding in results:
        item = previous.get(finding.id)
        if item and (item.outcome, item.left, item.right, item.evidence) == (finding.outcome, finding.left, finding.right, finding.evidence):
            finding.decision, finding.override = item.decision, item.override
    return results

