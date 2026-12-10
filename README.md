# Казначейство Лайт

Лайт-казначейство: заявки на оплату, OCR/LLM счетов, платёжные ведомости PDF, справочники.

**Приложение (GitHub Pages):** https://puholet-sketch.github.io/kaznacheystvo-lite/  
**Публичный API (сейчас):** https://7c9288665423f1.app.lhr.life — localhost.run с Lenovo (`:3010`)  
**CF hostname (цель):** https://api-kazna.vzapare.ru → `:3010` (ingress+DNS готовы; connector пока 0 conns / 1033)  
**Репозиторий:** https://github.com/puholet-sketch/kaznacheystvo-lite  
**БТ:** [`Казначейство лайт.docx`](./Казначейство%20лайт.docx) · статус: [`docs/BT_STATUS.md`](./docs/BT_STATUS.md)

> **LHR:** URL вида `*.app.lhr.life` **ротируется** при рестарте туннеля. Актуальный — в `docs/api-config.json` (`apiBase`) и `~/.config/kaznacheystvo-lite/public_api_url` на Lenovo. Watchdog на Lenovo: `deploy/install-kazna-lhr-watchdog.sh` (рестарт LHR + опц. publish `api-config.json` при наличии `GITHUB_TOKEN`).  
> **Надёжный LAN:** http://192.168.1.39:3011 (UI) / http://192.168.1.39:3010 (API) — не зависит от LHR/Pages. После ручной смены URL без токена: `pwsh deploy/build-pages.ps1` → commit/push `docs/`.

## Что умеет

- Шапка счетов: остаток · сумма заявок на сегодня · остаток после оплат
- Заявки: ручной ввод, PDF→OCR→LLM→HITL, фильтры, подсветка, статусы
- Платёжные ведомости PDF (+ вложения) из галочек «передать на оплату»
- Настройки: организации, банковские счета, контрагенты, статьи затрат
- Multi-org + переключатель «все»; RU UI; OSS self-host

## Стек

| Слой | Выбор |
|------|--------|
| UI | Vite + React (nginx `:3011`) |
| API | FastAPI (`:3010`) |
| OCR | pdfplumber + Tesseract rus+eng (`:3020`) |
| LLM | Ollama `qwen2.5:3b` (`:11434`) |
| БД | Postgres 16 (`:5434`) |
| PDF | reportlab + pypdf |

## Порты Lenovo (не трогать СамоСтрой/TITAN)

| Сервис | Порт |
|--------|------|
| UI | **3011** |
| API | 3010 |
| OCR | 3020 |
| Postgres | 5434 |
| Ollama | 11434 |

СамоСтрой `:8787` / PG `:5433`, TITAN `:3001` — **не трогать**.

## Как открыть

**Публично:**

- **UI:** https://puholet-sketch.github.io/kaznacheystvo-lite/
- **API:** https://7c9288665423f1.app.lhr.life (см. `docs/api-config.json`; LHR URL ротируется). CORS `*`. OCR только через API (`:3020` не публикуется).

Пересборка Pages: `pwsh deploy/build-pages.ps1` или вручную  
`VITE_BASE=/kaznacheystvo-lite/ VITE_API_BASE=https://… npm run build` → копировать `ui/dist` в `docs/` (+ `404.html`).  
Когда CF connector станет healthy — переключить `VITE_API_BASE` / `apiBase` на `https://api-kazna.vzapare.ru`.

**LAN (Lenovo):**

- **UI:** http://192.168.1.39:3011/
- **API health:** http://192.168.1.39:3010/health
- **API docs:** http://192.168.1.39:3010/docs

LAN UI проксирует `/api` и `/health` (same-origin). Pages UI читает `api-config.json`.

Опционально: `ACCESS_TOKEN` в `.env` + ввод токена в Настройки → Доступ.

## Запуск на Lenovo

```bash
cd ~/kaznacheystvo-lite
cp -n .env.example .env
docker compose up -d --build
docker exec kazna-ollama ollama pull qwen2.5:3b
curl -sf http://127.0.0.1:3010/health
curl -sf http://127.0.0.1:3011/ | head
```

Синк с ASUS: `deploy/sync-to-lenovo.ps1`.

## API (кратко)

| Метод | Путь | Назначение |
|-------|------|------------|
| GET | `/health` | Postgres + Ollama + OCR |
| GET | `/api/v1/dashboard` | шапка счетов |
| POST | `/api/v1/documents/upload` | OCR → LLM |
| POST | `/api/v1/jobs/{id}/confirm` | HITL → заявка |
| GET/POST/PATCH | `/api/v1/requests` | заявки + фильтры |
| POST | `/api/v1/requests/{id}/status` | workflow |
| GET/POST | `/api/v1/organizations` · `/accounts` · `/counterparties` · `/articles` | справочники |
| GET/POST | `/api/v1/sheets` | ведомости |
| GET | `/api/v1/sheets/{id}/pdf` | скачать PDF |

## Статусы заявок

`draft` → `needs_review` → `approved` → `to_pay` → `paid` / `rejected`
