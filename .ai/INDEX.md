docker-compose.yml | UI/API/OCR/PG/Ollama stack
ocr/ | Tesseract+pdfplumber OCR worker :3020
api/app/main.py | FastAPI dashboard/requests/sheets/dicts/HITL
api/app/pdf_sheet.py | PDF платёжной ведомости (reportlab)
api/sql/002_bt_full.sql | миграция БТ (sheets, поля орг/счетов)
ui/ | Vite React UI :3011 (заявки/ведомости/настройки)
docs/BT_STATUS.md | чеклист БТ → done/partial
README.md | runbook ports UI/API
deploy/sync-to-lenovo.ps1 | ASUS→Lenovo sync
Казначейство лайт.docx | исходные БТ
