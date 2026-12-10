FROM python:3.12-slim

WORKDIR /app

# Tesseract RU/EN + OpenCV runtime libs (CPU-friendly, no Paddle segfault)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    tesseract-ocr \
    tesseract-ocr-rus \
    tesseract-ocr-eng \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

ENV PYTHONUNBUFFERED=1 \
    OCR_LANG=rus+eng

EXPOSE 3020

HEALTHCHECK --interval=15s --timeout=10s --retries=10 --start-period=20s \
  CMD curl -sf http://127.0.0.1:3020/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "3020"]
