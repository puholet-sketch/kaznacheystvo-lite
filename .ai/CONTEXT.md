---
project: kaznacheystvo-lite
v: 4
---

# Казначейство Лайт

Лайт-казначейство заявок на оплату + OCR/LLM извлечение реквизитов (self-host OSS).

## Факты

- БТ: `Казначейство лайт.docx` (заявки, мульторг, ведомость PDF, настройки).
- Архитектура OCR: samostroy `docs/Казначейство_лайт_распознавание_документов.docx`.
- Lenovo `i5lenovo` / `sa` / `192.168.1.39`, ключ `id_samostroy_lenovo`.
- Нет NVIDIA; Ollama CPU `qwen2.5:3b`.
- Порты: API 3010, PG 5434, Ollama 11434. Не трогать 8787/5433/3001.
- Деплой-каталог: `~/kaznacheystvo-lite`.
