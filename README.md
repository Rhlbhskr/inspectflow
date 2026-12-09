# InspectFlow

**From documents to inspection decisions.**

InspectFlow is a locally executable, AI-powered inspection and compliance automation platform for product inspection, commercial invoice processing, multilingual (English and Arabic) packaging/artwork analysis, deterministic checklist validation, human-in-the-loop review, and automated Word, PDF, Excel, and ZIP report generation.

> **Independent portfolio project:** Inspired by real-world engineering inspection, testing, and quality assurance workflows. Not affiliated with or endorsed by any certification body. All sample checklists are illustrative and all demo brands, suppliers, and documents are fictional.

[![InspectFlow operational overview](docs/screenshots/overview.png)](docs/screenshots/overview.png)

---

## Problem Statement

Quality and compliance engineers routinely review mismatched commercial invoices, multilingual product labels, and inspection photos across spreadsheets, PDFs, and email threads. Manual cross-checking of SKUs, quantities, financial totals, origin declarations, and Arabic/English labeling is slow, error-prone, and difficult to audit.

InspectFlow unifies the workflow in a single local workspace:

1. **Traceable extraction** — Retains source document, page number, extraction method, confidence, and OCR bounding polygons alongside every extracted field.
2. **Deterministic verification** — Separates probabilistic OCR/LLM extraction from deterministic Python compliance rules, financial arithmetic checks, and cross-document reconciliation.
3. **Human-in-the-loop governance** — Preserves original AI/OCR output alongside reviewer corrections, overrides, reasons, and a full audit log before approval.
4. **Reproducible reporting & automation** — Generates printable PDF, editable Word, filterable Excel (with formula-injection protection), and SHA-256-verified ZIP packages from both the web UI and a shared Python CLI designed for Microsoft Power Automate Desktop.

---

## Key Features

- **Guided 9-step Inspection Lifecycle**: Details → Invoices → Artwork → Checklist → Extract → Validate → Review → Approval → Package, with enforced status transitions (`Draft`, `Documents Uploaded`, `Processing`, `Awaiting Review`, `Corrections Required`, `Approved`, `Archived`).
- **Commercial Invoice Intelligence**: Extracts header fields and multi-page line items from native PDFs (PyMuPDF), scanned PDFs, and JPG/PNG images; verifies line-item math, subtotals, tax, grand totals, and duplicate invoice numbers.
- **Multilingual Product & Artwork Inspection**: English + Arabic OCR via **PaddleOCR** (`PP-OCRv5` with polygon coordinates) or **Tesseract** fallback, **OpenCV** preprocessing (rotation, grayscale, CLAHE contrast), and optional **Google Gemini** multimodal extraction/translation.
- **Deterministic Compliance Engine**: Configurable checklist templates (consumer goods, cosmetics, food packaging, electrical) supporting presence, exact/case-insensitive match, numeric range, date/expiry ordering, regex, allowed values, language, and cross-document checks.
- **Cross-Document Reconciliation & Recommendations**: Compares invoice values against product labels and recorded measurements, surfaces discrepancies with fuzzy-match suggestions (never auto-accepted), and generates deterministic bilingual (English/Arabic) recommendations.
- **Human Review Queue & Audit Trail**: Side-by-side original document viewer, field correction, finding accept/reject/override with documented reasons, and immutable audit history.
- **Automated Report Packages**: Generates `.docx` (python-docx), `.pdf` (ReportLab), `.xlsx` (openpyxl/pandas with frozen headers, filters, conditional formatting, and formula-injection escaping), and `.zip` packages with SHA-256 file manifests.
- **Python CLI & Power Automate Desktop Integration**: Shared CLI (`inspectflow`) for intake, report preparation, approval/archival routing, batch processing, and Excel tracker updates.
- **Operational Analytics**: Persisted SQLite metrics with date, category, supplier, status, and severity filters plus CSV/Excel exports.

| Product & Evidence Review | Human Review Queue |
| :---: | :---: |
| [![Product review workspace](docs/screenshots/product-review.png)](docs/screenshots/product-review.png) | [![Human review queue](docs/screenshots/review-queue.png)](docs/screenshots/review-queue.png) |

---

## Architecture

```mermaid
flowchart LR
  R["React 19 + TypeScript + Vite"] --> A["FastAPI REST API"]
  P["Power Automate Desktop"] --> C["inspectflow Python CLI"]
  A --> B["Shared Python Core Services"]
  C --> B
  B --> S["SQLite (WAL) + Local Storage"]
  B --> O["PyMuPDF + OpenCV + PaddleOCR / Tesseract"]
  B --> E["ReportLab + python-docx + openpyxl"]
  B -->|"Optional, explicit consent"| G["Google Gemini SDK"]
```

### Technology Stack

- **Frontend**: React 19, TypeScript (strict), Vite 8, Tailwind CSS 4, React Router, TanStack Query, Recharts, Lucide icons
- **Backend**: Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2.0, SQLite (WAL mode), Uvicorn
- **Document & AI**: PyMuPDF, OpenCV, PaddleOCR (`PP-OCRv5`), Pillow, Pandas, NumPy, Google GenAI SDK (`google-genai`)
- **Reports**: python-docx, ReportLab, openpyxl, Python `zipfile`
- **Testing & CI**: pytest, Vitest, Playwright, Ruff, ESLint, GitHub Actions

### Repository Layout

| Path | Responsibility |
| --- | --- |
| `src/` & `shared/` | React frontend, TypeScript schemas, and API client |
| `backend/app/` | FastAPI endpoints, SQLAlchemy models, OCR, compliance engine, reports, and analytics |
| `backend/inspectflow_cli/` | Reusable CLI sharing backend extraction, validation, reporting, and workflow logic |
| `public/demo/` & `fixtures/` | 14 fictional demo cases, sample checklists, and annotated fixtures |
| `automation/` & `scripts/` | Power Automate Desktop sample JSON payloads and staging helper |
| `evaluation/` | 56-case synthetic dataset generator, benchmark suite, and recorded results |
| `docs/` | Setup, architecture, API, security, evaluation, Power Automate Desktop guide, and sample outputs |
| `backend/tests/`, `tests/`, `.github/workflows/` | pytest, Vitest, Playwright E2E, and CI workflow |

---

## Local Installation

Clone the repository and run locally with **Python 3.11 or 3.12** and **Node.js 24**. No external database server or Gemini API key is required for demo mode.

### Windows (PowerShell)

```powershell
git clone https://github.com/Rhlbhskr/inspectflow.git
cd inspectflow

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e "./backend[ocr,test]"
npm ci
Copy-Item .env.example .env

.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal:

```powershell
npm run dev
```

### macOS / Linux

```sh
git clone https://github.com/Rhlbhskr/inspectflow.git
cd inspectflow

python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e "./backend[ocr,test]"
npm ci
cp .env.example .env

python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal:

```sh
npm run dev
```

Open **http://127.0.0.1:5173** in your browser. Interactive FastAPI OpenAPI docs are available at **http://127.0.0.1:8000/docs**. The first launch seeds 14 fictional inspections into SQLite automatically.

### Optional Docker Compose

```sh
docker compose up --build
```

For full dependency versions, OCR fallback (`INSPECTFLOW_OCR_ENGINE=tesseract`), and environment variables, see [docs/SETUP.md](docs/SETUP.md).

---

## Walkthrough: From Invoice & Label to Inspection Package

1. Open **Inspections** and inspect **IF-DEMO-2100** (or start **New Inspection** and upload `public/demo/2100-invoice.pdf` and `public/demo/2100-label.png`).
2. Select the illustrative **Food Packaging** checklist and run **Native PDF text and local OCR** (`eng+ara`).
3. Open **Validate** and **Review** to inspect extracted values side-by-side with the original document, compare invoice quantities against label declarations, and accept or override findings with documented reasons.
4. On **Approval**, approve the verified draft (or request corrections), then open **Package** to download the generated **PDF**, **Word**, **Excel**, and **ZIP** package.

Sample generated outputs for `IF-DEMO-2100` are committed in [docs/examples/README.md](docs/examples/README.md).

---

## Python CLI & Power Automate Desktop

The `inspectflow` CLI shares the exact same business logic as the FastAPI backend and returns machine-readable JSON with structured exit codes (`0` success, `1` item failure, `2` workspace/command error):

```sh
inspectflow extract-invoice --input public/demo/2100-invoice.pdf
inspectflow inspect-image --input public/demo/2100-label.png --language eng+ara
inspectflow generate-report --inspection-id IF-DEMO-2100 --output-folder outputs/example
inspectflow batch --input-folder public/demo --output-folder outputs/batch
python scripts/stage_desktop_example.py
inspectflow workflow --action intake
inspectflow workflow --action prepare
inspectflow workflow --action archive
```

See [docs/POWER_AUTOMATE_DESKTOP.md](docs/POWER_AUTOMATE_DESKTOP.md) for the Windows Power Automate Desktop folder layout, variables, exact action sequences for **Intake**, **Report Preparation**, and **Approval/Archival**, and Excel tracker integration.

---

## Evaluation & Benchmark Results

The benchmark in `evaluation/run_benchmark.py` evaluates **56 synthetic inspection cases** across 14 issue variants (missing origin, missing batch number, arithmetic errors, SKU mismatches, low resolution, rotation, missing Arabic text, invalid dates, duplicates, and multi-page/multi-item invoices).

Recorded baseline on Windows (Python 3.11, PyMuPDF, `tesserocr` / Tesseract 5.5.4 `eng+ara`):

| Pipeline | Field Exact Match | Finding F1 | Mean Duration / Doc |
| --- | ---: | ---: | ---: |
| Native PDF invoices | 93.2% | 100.0% | 18 ms |
| Tesseract invoice OCR | 100.0% | 100.0% | 1,478 ms |
| Tesseract label OCR | 74.5% | 47.6% | 833 ms |
| Tesseract hybrid invoices | 100.0% | 100.0% | 573 ms |
| Tesseract hybrid labels | 74.5% | 47.6% | 1,318 ms |

Reproduce locally:

```sh
inspectflow benchmark --engine paddle --output outputs/paddle-reproduction
inspectflow benchmark --skip-ocr --output outputs/native-reproduction
```

See [docs/EVALUATION.md](docs/EVALUATION.md) and [evaluation/results/summary.json](evaluation/results/summary.json) for full precision, recall, character error rate, and failure-case analysis.

---

## Running Tests

```sh
# Backend lint & tests
ruff check backend evaluation scripts --config backend/pyproject.toml
pytest -q backend/tests

# Frontend lint, typecheck, unit tests & production build
npm run lint
npm run typecheck
npm test
npm run build

# End-to-end tests (Playwright)
npm run test:e2e
```

---

## Security & Known Limitations

- **Local-first & consent-gated AI**: Binds to `127.0.0.1` by default. Gemini is disabled (`ENABLE_LIVE_AI=false`) unless explicitly enabled and consented per request; API keys never reach the frontend.
- **Upload & export safety**: Validates file extensions, magic bytes, sizes, and path traversal; escapes spreadsheet formula-leading characters (`=`, `+`, `-`, `@`) on Excel exports; treats document text as untrusted data.
- **PDF multilingual limit**: ReportLab PDF body text uses ASCII; full Arabic/English text is preserved in Word, Excel, and JSON outputs.
- **Local identity**: Reviewer identities are self-reported for local demonstration rather than backed by enterprise SSO/RBAC.
- **Power Automate Desktop**: The Python workflow runner is tested; the Power Automate Desktop UI flow steps are documented in [docs/POWER_AUTOMATE_DESKTOP.md](docs/POWER_AUTOMATE_DESKTOP.md) without an exported proprietary `.pad` package.

Further documentation: [Architecture](docs/ARCHITECTURE.md) · [REST API](docs/API.md) · [Compliance Engine](docs/COMPLIANCE_ENGINE.md) · [Security](docs/SECURITY.md)

## License

[MIT](LICENSE)
