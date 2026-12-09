# Local setup and compatibility

Vendor documentation reviewed on 8 December 2026. The verification workspace uses Windows x64, Python 3.11, and Node.js 24. macOS and Linux can use the same commands when the OCR dependencies publish compatible wheels for the machine. Power Automate Desktop requires Windows.

| Component | Selected version and decision | Official documentation |
| --- | --- | --- |
| FastAPI and Pydantic | FastAPI 0.x with Pydantic 2.10+ and Uvicorn. FastAPI handles REST, OpenAPI, and multipart inputs. Pydantic validates inspection data, evidence, and AI responses. | [FastAPI uploads](https://fastapi.tiangolo.com/tutorial/request-files/) · [Pydantic models](https://docs.pydantic.dev/latest/concepts/models/) |
| SQLAlchemy and SQLite | SQLAlchemy 2.0, SQLite WAL, foreign keys, and forward-only migrations tracked by SQLite user_version. | [SQLite dialect](https://docs.sqlalchemy.org/en/20/dialects/sqlite.html) |
| PDF and image processing | PyMuPDF 1.26+ for text and image rasterization. OpenCV 4.10.0.84 handles rotation, grayscale and contrast. The contrib wheel version matches the PaddleOCR dependency. | [PyMuPDF text](https://pymupdf.readthedocs.io/en/latest/recipes-text.html) · [OpenCV CLAHE](https://docs.opencv.org/4.x/d5/daf/tutorial_py_histogram_equalization.html) |
| PaddleOCR | PaddleOCR 3.4.1 with PaddlePaddle 3.2.2 and PP-OCRv5. The English and Arabic recognizers run separately in combined mode. The API retains real polygons and confidence. | [PaddleOCR setup](https://www.paddleocr.ai/main/en/quick_start.html) · [OCR pipeline and Arabic model](https://www.paddleocr.ai/main/en/version3.x/pipeline_usage/OCR.html) |
| Gemini | Google GenAI Python SDK 1.x. Supply your available model identifier. Gemini 4 Hydrogen is listed with PDF and image support. Use structured responses and server-side consent checks. | [Official SDK](https://aistudio.google.com/docs/libraries) · [Model catalog](https://aistudio.google.com/docs/models) · [Structured output](https://aistudio.google.com/docs/structured-output) |
| React, Vite, Tailwind | React 19, TypeScript 5.9 strict mode, Vite 8, and Tailwind 4. The lockfile pins the resolved frontend tree. Vite proxies /api to FastAPI. | [React and TypeScript](https://react.dev/learn/typescript) · [Vite 8](https://vite.dev/blog/announcing-vite8) · [Tailwind Vite plugin](https://tailwindcss.com/docs/installation/using-vite) |
| Reports | python-docx 1.x for Word, ReportLab 4.4+ for paginated PDF, openpyxl 3.1+ and pandas 2.x for Excel. PDF body text uses ASCII. | [python-docx](https://python-docx.readthedocs.io/en/stable/user/quickstart.html) · [ReportLab tables](https://docs.reportlab.com/reportlab/userguide/ch7_tables/) · [openpyxl filters](https://openpyxl.readthedocs.io/en/latest/filters.html) · [pandas](https://pandas.pydata.org/docs/reference/api/pandas.ExcelWriter.html) |
| Desktop and containers | PAD invokes the Python executable using quoted paths. Docker Compose uses a persistent volume and exposes one loopback web port. | [Desktop scripting](https://learn.microsoft.com/en-us/power-automate/desktop-flows/actions-reference/scripting) · [Docker startup order](https://docs.docker.com/compose/how-tos/startup-order/) |

Python dependency ranges and optional extras live in [backend/pyproject.toml](../backend/pyproject.toml). The demo loads committed fixtures using SQLite and works without downloading OCR models or providing a Gemini key.

## Native installation

Install Python 3.11 or 3.12 and Node.js 24. Clone your GitHub copy to a writable directory and open two terminals at its root.

```sh
git clone <your-InspectFlow-GitHub-URL>
cd InspectFlow
```

Use PowerShell on Windows.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e "./backend[ocr,test]"
npm ci
Copy-Item .env.example .env
.\.venv\Scripts\inspectflow.exe init-db
.\.venv\Scripts\inspectflow.exe seed-demo
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Use a POSIX shell on macOS or Linux.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e "./backend[ocr,test]"
npm ci
cp .env.example .env
inspectflow init-db
inspectflow seed-demo
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In the second terminal run `npm run dev` and open http://127.0.0.1:5173. FastAPI documentation is at http://127.0.0.1:8000/docs. The workspace initializes on the first API startup. The UI seeds the fictional dataset once if the operator has never loaded or cleared it. `inspectflow reset-workspace` deletes the managed database records and assets. Use the Settings backup option before moving or clearing a workspace.

### OCR startup and recovery

PaddleOCR downloads public model assets the first time it uses a language. It processes document bytes locally. Set PADDLE_PDX_CACHE_HOME to a writable directory if the default cache is unsuitable. Use PADDLE_PDX_MODEL_SOURCE=bos if the official model repository resolves more reliably from your network. On supported machines, install the PaddleOCR extra and run a synthetic label first.

On a machine without compatible Paddle wheels, install `./backend[test]` and Tesseract with eng and ara language data, then set INSPECTFLOW_OCR_ENGINE=tesseract. Debian and Ubuntu provide tesseract-ocr and tesseract-ocr-ara packages. Homebrew provides tesseract and tesseract-lang. On Windows, point INSPECTFLOW_TESSERACT at the installed Tesseract executable if it is outside PATH. Run `tesseract --list-langs` to verify language data. The fallback uses a different recognition engine and currently reports confidence without polygons.

### Environment

| Variable | Purpose |
| --- | --- |
| INSPECTFLOW_DATA_DIR | Local storage root. The default is workspace-data under the project. |
| INSPECTFLOW_OCR_ENGINE | paddle by default. Use tesseract for the optional fallback. |
| ENABLE_LIVE_AI | false by default. Explicitly enable it to use Gemini. |
| GEMINI_API_KEY | Provider key, read by Python only. |
| GEMINI_MODEL | Multimodal model available to the configured provider account. |

The Vite development server uses http://127.0.0.1:8000 as its API target. Change INSPECTFLOW_API_TARGET only if the local backend uses a different port. Previous InspectFlow JSON workspace backups can be imported on Settings. Browser storage from earlier versions is separate from the new SQLite workspace.

## Docker Compose

Use Docker Desktop or Docker Engine with the Compose plugin, with the daemon running. From the repository root run:

```sh
docker compose up --build
```

Open http://127.0.0.1:8080. The backend is reachable inside the Compose network, and the frontend publishes only to loopback. The named volume retains SQLite, reports, originals, and model cache across container restarts. The first image build downloads Python, Node, and Linux packages. Use an x86-64 machine with the Paddle wheels or run the native fallback where required. Docker is optional for the local workflow.

## Tests

```sh
ruff check backend evaluation scripts --config backend/pyproject.toml
python -m pytest -q backend/tests
npm run lint
npm run typecheck
npm test
npm run build
npx playwright install chromium
npm run test:e2e
```

Use a Python environment where the backend is installed. Playwright starts its own isolated SQLite workspace and uses the Tesseract fallback. Install eng and ara trained data for the browser extraction test. Standard tests use synthetic data and make zero paid API calls.

