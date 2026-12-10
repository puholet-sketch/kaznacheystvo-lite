---
project: kaznacheystvo-lite
v: 4
---

# Казначейство Лайт

Лайт-казначейство заявок на оплату + OCR/LLM (self-host OSS).

## Факты

- БТ: `Казначейство лайт.docx`.
- Lenovo `sa` / `192.168.1.39`, ключ `id_samostroy_lenovo`, каталог `~/kaznacheystvo-lite`.
- Порты: UI 3011, API 3010, OCR 3020, PG 5434, Ollama 11434. Не трогать 8787/5433/3001.
- OCR: pdfplumber (текст PDF) + Tesseract rus+eng (CPU; PaddleOCR SIGSEGV на Lenovo). LLM: Ollama `qwen2.5:3b`.
- UI: Vite/React nginx; прокси `/api` → api.
