"""Deterministic field and invoice checks."""
import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

from .models import Checklist, Extraction, Outcome


def norm(value):
    return " ".join(unicodedata.normalize("NFKC", value).lower().split())


def decimal(value):
    if value is None or len(value) > 24 or not re.fullmatch(r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", value.strip()):
        return None
    try:
        return Decimal(value.replace(",", ""))
    except InvalidOperation:
        return None


def iso(value):
    try:
        parsed = date.fromisoformat(value or "")
        return parsed if parsed.isoformat() == value else None
    except ValueError:
        return None


def readable(field):
    return field.value if field and field.state == "extracted" and field.review != "Rejected" else None


def matches(rule, value, other):
    expected = rule.expected
    match rule.operator:
        case "present" | "conditional":
            return bool(value.strip())
        case "exact":
            return value == expected
        case "ignore-case":
            return norm(value) == norm(expected)
        case "range":
            actual, minimum, maximum = map(decimal, (value, expected, rule.secondary))
            return minimum <= actual <= maximum if None not in (actual, minimum, maximum) else None
        case "date":
            return iso(value) is not None
        case "date-order":
            left, right = iso(value), iso(other)
            return left >= right if left and right else None
        case "min-length":
            length = decimal(expected)
            return len(value) >= length if length is not None else None
        case "language":
            if expected not in ("ar", "en"):
                return None
            script = "ARABIC" if expected == "ar" else "LATIN"
            return any(script in unicodedata.name(char, "") for char in value)
        case "pattern":
            if len(expected) > 100 or re.search(r"[()|*+]|\{\d{3,}", expected):
                return None
            try:
                return bool(re.search(expected, value[:500]))
            except re.error:
                return None
        case "allowed":
            return norm(value) in [norm(item) for item in expected.split("|")]
        case "compare":
            return norm(value) == norm(other) if other else None


def check_rules(result: Extraction, checklist: Checklist, counterpart: Extraction | None = None):
    def preferred(fields):
        selected = {}
        for field in fields:
            if field.key not in selected or (not readable(selected[field.key]) and readable(field)):
                selected[field.key] = field
        return selected
    source = preferred(result.fields)
    other_fields = preferred(counterpart.fields) if counterpart else source
    findings = []
    for rule in checklist.rules:
        field = source.get(rule.field)
        other_key = rule.secondary if rule.operator == "conditional" else rule.expected
        other = readable((other_fields if rule.operator == "compare" else source).get(other_key))
        value = readable(field)
        outcome: Outcome
        if rule.operator == "conditional" and other is None:
            outcome = "Requires Review"
        elif rule.operator == "conditional" and norm(other or "") != norm(rule.expected):
            outcome = "Not Applicable"
        elif field and (field.review == "Rejected" or field.state == "inferred"):
            outcome = "Requires Review"
        elif field and field.state == "unreadable":
            outcome = "Unreadable"
        elif not value:
            outcome = "Missing"
        elif rule.evidence and (not field.evidence or (field.method == "manual" and not field.page)):
            outcome = "Requires Review"
        else:
            match = matches(rule, value, other)
            outcome = "Requires Review" if match is None else "Pass" if match else "Fail"
        findings.append({"id": rule.id, "rule": rule.name, "field": rule.field, "severity": rule.severity,
                         "outcome": outcome, "left": field.value if field else None,
                         "right": other or rule.expected or None, "evidence": field.evidence if field else "",
                         "decision": "Pending"})
    return findings


def financial(result: Extraction):
    with localcontext() as context:
        context.prec = 60
        return _financial(result)


def _financial(result: Extraction):
    fields = {(field.line, field.key): readable(field) for field in result.fields}
    currency = fields.get((None, "currency"))
    # Common invoice currencies are supported explicitly by the desktop check.
    digits = {"AED": 2, "USD": 2, "EUR": 2, "GBP": 2, "SAR": 2, "JPY": 0, "KWD": 3, "OMR": 3, "BHD": 3,
              "QAR": 2, "INR": 2, "CAD": 2, "AUD": 2, "CNY": 2, "CHF": 2}.get(currency)
    rounding = Decimal(1).scaleb(-(digits if digits is not None else 2))

    def calculation(key, label, left, right):
        left = left.quantize(rounding, rounding=ROUND_HALF_UP) if left is not None else None
        right = right.quantize(rounding, rounding=ROUND_HALF_UP) if right is not None else None
        status = "Requires Review" if digits is None or None in (left, right) else "Pass" if left == right else "Fail"
        return {"id": key, "rule": label, "field": key.split("-")[0], "outcome": status,
                "left": str(left) if left is not None else None, "right": str(right) if right is not None else None}

    output = []
    totals = []
    for line in sorted({line for line, _ in fields if line is not None}):
        quantity, price, total = (decimal(fields.get((line, key))) for key in ("quantity", "unitPrice", "lineTotal"))
        output.append(calculation(f"lineTotal-{line}", "Quantity × unit price", total,
                                  quantity * price if None not in (quantity, price) else None))
        totals.append(total.quantize(rounding, rounding=ROUND_HALF_UP) if total is not None else None)
    subtotal, tax, total = (decimal(fields.get((None, key))) for key in ("subtotal", "tax", "grandTotal"))
    output.append(calculation("subtotal", "Sum of lines", subtotal, sum(totals) if totals and None not in totals else None))
    rate_text = fields.get((None, "taxRate"))
    if rate_text:
        rate = decimal(rate_text.strip().removesuffix("%"))
        expected_tax = subtotal * rate / Decimal(100) if subtotal is not None and rate is not None and 0 <= rate <= 100 else None
        output.append(calculation("tax", "Tax rate × subtotal", tax, expected_tax))
    output.append(calculation("grandTotal", "Subtotal plus tax", total,
                              subtotal.quantize(rounding, rounding=ROUND_HALF_UP) + tax.quantize(rounding, rounding=ROUND_HALF_UP)
                              if None not in (subtotal, tax) else None))
    return output

