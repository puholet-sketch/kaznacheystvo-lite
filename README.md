# Казначейство Лайт

Лайт-казначейство: заявки на оплату, распознавание счетов/платёжек (self-host OCR + LLM), платёжные ведомости.

**Лендинг (GitHub Pages):** https://puholet-sketch.github.io/kaznacheystvo-lite/  
**Репозиторий:** https://github.com/puholet-sketch/kaznacheystvo-lite

Портфолио-сайт ведётся отдельно — сюда не вмешиваемся.

## Цель v1 (пилот)

- Загрузка PDF/скана/фото → извлечение полей → заявка в Postgres (с HITL).
- CRUD заявок, организаций, контрагентов, статей затрат.
- Генерация платёжной ведомости (PDF) по отмеченным заявкам.
- **Без** ABBYY / Yandex OCR (только OSS).

Полные БТ: [`Казначейство лайт.docx`](./Казначейство%20лайт.docx).  
Скоуп каркаса: [`docs/v1-scope.md`](./docs/v1-scope.md).  
Архитектура распознавания (рядом в samostroy): `docs/Казначейство_лайт_распознавание_документов.docx`.

## Стек (бесплатный self-host)

| Слой | Выбор |
|------|--------|
| API | FastAPI |
| БД | Postgres 16 |
| OCR | stub → Docling + PaddleOCR (ru) |
| LLM | Ollama (CPU: `qwen2.5:3b`) |
| Docs | docxtpl / WeasyPrint (позже) |

## Порты на Lenovo (не пересекаются с СамоСтрой/TITAN)

| Сервис | Хост |
|--------|------|
| API | `3010` |
| Postgres | `5434` → контейнер `5432` |
| Ollama | `11434` |

СамоСтрой `:8787` / PG `:5433`, TITAN `:3001` — **не трогать**.

## Локально / Lenovo

```bash
# на Lenovo
cd ~/kaznacheystvo-lite
cp .env.example .env
docker compose up -d --build
# один раз подтянуть модель (CPU, ~2 GB)
docker exec kazna-ollama ollama pull qwen2.5:3b
curl -sf http://127.0.0.1:3010/health
```

Синк с ASUS: `deploy/sync-to-lenovo.ps1`.

Smoke upload:

```bash
curl -sf -F "file=@invoice.pdf" http://127.0.0.1:3010/api/v1/documents/upload
```

## Железо Lenovo (факт)

- CPU Intel i5-1035G1 (8 threads), **без NVIDIA**
- RAM ~34 GiB, диск ~400+ GiB свободно
- Модель Ollama: текстовая после OCR (`qwen2.5:3b`), не VL

## Статус

Каркас v1: API health/upload/pipeline stub + compose. Полный OCR/UI — следующие итерации.
