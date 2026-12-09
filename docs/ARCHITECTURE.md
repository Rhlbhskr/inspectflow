# InspectFlow architecture

React provides the inspection workspace. FastAPI owns document processing, compliance validation, report rendering, and persistence. The CLI and Power Automate Desktop workflows call the same Python services in the same machine workspace.

```mermaid
flowchart LR
  Browser["React and Vite workspace"] --> API["FastAPI / OpenAPI"]
  API --> Services["Python inspection services"]
  CLI["Python CLI"] --> Services
  PAD["Power Automate Desktop"] --> CLI
  Services --> DB["SQLite + SQLAlchemy"]
  Services --> Evidence["Versioned source and report files"]
  Services --> OCR["PyMuPDF, OpenCV and PaddleOCR"]
  Services --> Rules["Deterministic validation and reconciliation"]
  Services --> Reports["ReportLab, python-docx, openpyxl and pandas"]
  Services -->|"Explicit consent"| Gemini["Gemini structured extraction"]
```

## Evidence and revision model

The database keeps a validated inspection aggregate and searchable SQLAlchemy projections for documents, invoices, line items, products, extracted fields, findings, discrepancies, recommendations, reviews, audit events, rules, automation events, and reports. A save updates the aggregate and its projections in one transaction. Original files receive unique disk paths beneath the configured workspace. Records refer to those paths indirectly through the document ID. SQLite WAL allows the API and CLI to share one local database.

The server enforces allowed state transitions and optimistic revisions. New extraction runs append evidence. Reviewer corrections overlay the original evidence and preserve the audit trail. Deterministic findings are recomputed when evidence, checklist rules, or decisions change. Earlier decisions survive while the deterministic outcome, compared values, and evidence remain the same. Approved evidence is read-only.

Extraction accepts an idempotency key and stores the result for matching requests. The backend processes a bounded number of concurrent requests. Browser batches run sequentially to isolate file errors. Precomputed demo fixtures have their own source method and contribute no measured OCR or Gemini timings.

The local parser targets labelled fields and regular row layouts. The report renderer supports drafts, approval state, photos, and structured evidence. A ZIP manifest records each filename, size, and checksum. The folder runner organizes intake, drafts, decisions, and archival with a revision check and durable tracker output.

