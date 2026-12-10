docker-compose.yml | UI/API/OCR/PG/Ollama stack
ocr/ | Tesseract+pdfplumber OCR worker :3020
api/app/main.py | FastAPI health/upload/jobs/HITL/requests
api/app/pipeline/extract.py | OCR→Ollama JSON extract
ui/ | Vite React UI :3011
README.md | runbook ports UI/API
docs/index.html | GitHub Pages landing
deploy/sync-to-lenovo.ps1 | ASUS→Lenovo sync
