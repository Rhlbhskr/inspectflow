# Local REST API

FastAPI exposes interactive documentation at http://127.0.0.1:8000/docs and an OpenAPI document at /openapi.json. The frontend proxies /api on the same local origin.

| Route | Methods and purpose |
| --- | --- |
| /api/status | GET workspace and OCR availability settings |
| /api/inspections | GET register or POST a validated draft |
| /api/inspections/{id} | GET details, PUT revision and optional files, DELETE local record |
| /api/documents/{id} | GET original source file |
| /api/inspections/{id}/extract | POST native/OCR, Gemini, or hybrid extraction |
| /api/inspections/{id}/validate | POST checklist and financial validation |
| /api/inspections/{id}/reconciliation | GET persisted discrepancies |
| /api/inspections/{id}/recommendations | GET deterministic bilingual guidance |
| /api/inspections/{id}/review | POST approval, correction request, or archival |
| /api/checklists and /api/checklists/{id} | GET templates and custom rules, PUT a custom checklist |
| /api/inspections/{id}/reports | GET saved report metadata |
| /api/inspections/{id}/reports/{format} | POST generation or GET saved PDF, DOCX, XLSX, ZIP |
| /api/advice | POST bilingual recommendations, translation, or evidence interpretation |
| /api/analytics and /api/analytics/export | GET metrics or export XLSX with filters |
| /api/automation/events and /api/automation/run | GET history or POST local folder processing |
| /api/workspace/seed, /backup and /storage | Seed fictional data, fetch or restore a JSON backup, and inspect storage |

The PUT inspection endpoint accepts multipart fields record (JSON), expected (the last updatedAt revision), and file:ID for each original added to the record. Existing source files remain linked until a record removes them. Attach replacements as new document IDs.

Extraction takes documentId, method (local, gemini, compare), language (eng, ara, eng+ara), and consent. Gemini and hybrid requests require consent true and a configured provider. Use an Idempotency-Key header for replay. Each response includes runs with versioned fields, page evidence, optional native OCR regions, duration and any local error. Save the returned fields with the inspection to add them to the review workflow.

Review takes action (approve, corrections or archive) and reason. Approving requires a current Awaiting Review record, reviewed findings, and usable extracted evidence. A local reviewer name is recorded as supplied by the application user.

Errors use an error message with an HTTP status. Common codes are 409 for revision and replay conflicts, 413 for size limits, 415 for unsupported file bytes, 422 for schema validation, 429 for busy processing, and 503 for a disabled or unavailable facility.

[Versioned extraction schema](../shared/schemas/extraction-v1.json) · [Checklist schema](../shared/schemas/checklist-v1.json)

