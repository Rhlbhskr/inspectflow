# Compliance engine

Each inspection stores a checklist snapshot. Edit a checklist in Compliance Rules, then assign it to an inspection. A rule records category, field, operator, expected value or reference field, severity, source, version, jurisdiction, effective date, and any evidence requirement. The built-in templates are fictional examples. Operators must verify source applicability before using a rule in real work.

[Example checklist](../fixtures/food-label-checklist.json) · [Checklist schema](../shared/schemas/checklist-v1.json)

| Operator | Editor inputs and behavior |
| --- | --- |
| present | Requires readable evidence for the field |
| exact | Exact comparison with expected text |
| ignore-case | Unicode compatibility normalization, whitespace folding, and case folding |
| range | Expected value as lower bound, secondary value as upper bound |
| date | Strict ISO calendar date |
| date-order | Expected is the reference field, for example manufactureDate |
| min-length | Expected is the minimum number of code points |
| language | en uses Latin script and ar uses Arabic script |
| pattern | Expected is a bounded regular expression |
| allowed | Expected is a list separated by a pipe |
| compare | Expected is the invoice field key |
| conditional | Secondary is the condition field key, expected is its matching value |

Missing values produce Missing. An illegible value produces Unreadable. Rejected or inferred values, ambiguous cross-document matches, and unsupported checks route to Requires Review. A rule outside its condition yields Not Applicable. Script detection provides an indication of script presence. Language fluency and accurate translation require human review.

Invoice arithmetic checks use currency-specific minor units with half-up rounding. Workspace duplicate checks compare readable invoice identifiers in the same data scope. Cross-document reconciliation compares normalized values and converts supported metric mass and volume units within their own dimensions. Quantity comes from a separate reviewer observation. A possible spelling match remains a review task. Visible certification markings are recorded as observed evidence.

Reviewers can accept or reject model fields, record corrected values, resolve findings, and override an outcome with a reason. Re-running validation preserves a decision only where the finding ID, source and expected values, evidence, and deterministic outcome match the prior decision.

