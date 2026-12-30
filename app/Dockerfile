# syntax=docker/dockerfile:1.7

FROM node:22.12.0-bookworm-slim AS frontend
WORKDIR /src
COPY app/frontend/package.json app/frontend/package-lock.json* ./
RUN npm install --no-fund --no-audit
COPY app/frontend/ ./
RUN npm run build

FROM python:3.12.8-slim-bookworm
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TUITION_STATIC_DIR=/app/static

RUN apt-get update && apt-get install -y --no-install-recommends \
      tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin tesseract-ocr-mal \
      poppler-utils \
      libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY app/backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY app/backend/ /app/
COPY prompts/ /prompts/
COPY fixtures/ /fixtures/
COPY n8n/workflows/ /n8n-workflows/
COPY --from=frontend /src/dist /app/static

RUN mkdir -p /data
EXPOSE 8080
CMD ["python", "-m", "uvicorn", "tuition.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
