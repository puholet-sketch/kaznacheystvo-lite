# Казначейство Лайт

Лайт-казначейство: заявки на оплату, распознавание счетов/платёжек (self-host OCR + LLM), платёжные ведомости.

**Лендинг (GitHub Pages):** https://puholet-sketch.github.io/kaznacheystvo-lite/  
**Репозиторий:** https://github.com/puholet-sketch/kaznacheystvo-lite

## Цель v1 (пилот)

- Загрузка PDF/скана/фото → OCR (Tesseract rus / текстовый PDF) → LLM (Ollama) → заявка в Postgres (HITL).
- Список и создание/подтверждение заявок через веб-UI.
- **Без** ABBYY / Yandex OCR (только OSS).

Полные БТ: [`Казначейство лайт.docx`](./Казначейство%20лайт.docx).  
Скоуп: [`docs/v1-scope.md`](./docs/v1-scope.md).

## Стек (бесплатный self-host)

| Слой | Выбор |
|------|--------|
| UI | Vite + React (nginx) |
| API | FastAPI |
| OCR | отдельный worker: pdfplumber (текст PDF) + Tesseract `rus+eng` (сканы) |
| БД | Postgres 16 |
| LLM | Ollama `qwen2.5:3b` (CPU) |

## Порты на Lenovo (не пересекаются с СамоСтрой/TITAN)

| Сервис | Хост |
|--------|------|
| **UI** | **`3011`** |
| API | `3010` |
| OCR worker | `3020` (localhost) |
| Postgres | `5434` → контейнер `5432` |
| Ollama | `11434` |

СамоСтрой `:8787` / PG `:5433`, TITAN `:3001` — **не трогать**.

## Как открыть

На Lenovo / в LAN:

- **UI:** http://192.168.1.39:3011/
- **API health:** http://192.168.1.39:3010/health
- **API docs:** http://192.168.1.39:3010/docs

UI проксирует `/api` и `/health` на API (same-origin).

## Запуск на Lenovo

```bash
cd ~/kaznacheystvo-lite
cp -n .env.example .env
docker compose up -d --build
# один раз подтянуть модель (если ещё нет)
docker exec kazna-ollama ollama pull qwen2.5:3b
curl -sf http://127.0.0.1:3010/health | jq .
curl -sf http://127.0.0.1:3020/health
```

Синк с ASUS: `deploy/sync-to-lenovo.ps1`.

Smoke upload:

```bash
curl -sf -F "file=@invoice.pdf" http://127.0.0.1:3010/api/v1/documents/upload
```

Ожидание: `mode` содержит `pdf_text` или `tesseract` (не `stub`), в `ocr_text_preview` — реальный текст; при неполных полях — `needs_hitl`.

> На Lenovo CPU `PaddleOCR`/`paddlepaddle` давал SIGSEGV при импорте — в v1 стоит Tesseract. Paddle можно вернуть на машине с совместимым стеком.

## API (кратко)

| Метод | Путь | Назначение |
|-------|------|------------|
| GET | `/health` | Postgres + Ollama + OCR |
| POST | `/api/v1/documents/upload` | загрузка → OCR → LLM |
| GET | `/api/v1/jobs/{id}` | результат job |
| POST | `/api/v1/jobs/{id}/confirm` | HITL confirm → заявка |
| POST | `/api/v1/jobs/{id}/reject` | HITL reject |
| GET/POST/PATCH | `/api/v1/requests` | список / создание / обновление заявок |

## Железо Lenovo (факт)

- CPU Intel i5-1035G1 (8 threads), **без NVIDIA**
- RAM ~34 GiB
- OCR (Tesseract) быстрый; LLM `qwen2.5:3b` на CPU — десятки секунд / минута на документ

## Известные ограничения v1

- CPU-only: PaddleOCR + qwen2.5:3b медленнее GPU
- Сложные фото/кривые сканы → чаще HITL
- Платёжная ведомость PDF и полный CRUD справочников — следующие итерации
