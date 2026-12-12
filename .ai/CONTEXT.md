---
project: kaznacheystvo-lite
v: 4
---

# Казначейство Лайт

Лайт-казначейство заявок на оплату + OCR/LLM (self-host OSS).

## Факты

- БТ: `Казначейство лайт.docx`. Канон публички: `docs/PUBLIC_DEPLOY.md`.
- Lenovo `sa` / `192.168.1.39`, ключ `id_samostroy_lenovo`, каталог `~/kaznacheystvo-lite`.
- Порты: UI 3011, API 3010, OCR 3020, PG 5434, Ollama 11434. Не трогать 8787/5433/3001.
- UI public: `http://kazna.vzapare.ru` (Pages; DNS grey CNAME → `puholet-sketch.github.io`). HTTPS после cert.
- API public: `https://api-kazna.vzapare.ru` → tunnel `kazna-public` → Lenovo `:3010`.
- Sole CF connector: Docker `kazna-cf-mtu` (MTU 1280). Не dual с `samostroy-tunnel`; Windows CF off.
- CORS: оба `http://` и `https://` kazna.vzapare.ru (+ Pages + LAN) в `api/app/config.py`.
- Amnezia на Lenovo только для CF Register с РФ Wi‑Fi; клиентам не нужна.
- OCR: pdfplumber + Tesseract rus+eng. LLM: Ollama `qwen2.5:3b`. UI: Vite/React nginx.
