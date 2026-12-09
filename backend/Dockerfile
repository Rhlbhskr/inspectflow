FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENV INSPECTFLOW_DEMO_DIR=/opt/inspectflow/public/demo
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 tesseract-ocr tesseract-ocr-ara && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/inspectflow
COPY backend /opt/inspectflow/backend
COPY public/demo /opt/inspectflow/public/demo
RUN python -m pip install --no-cache-dir "/opt/inspectflow/backend[ocr]"
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

