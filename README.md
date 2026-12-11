# Казначейство Лайт

Лайт-казначейство: заявки на оплату, OCR/LLM счетов, платёжные ведомости PDF, справочники.

**UI (основной):** https://kazna.vzapare.ru  
**API:** https://api-kazna.vzapare.ru → Lenovo `:3010`  
**Зеркало UI (GitHub Pages):** https://puholet-sketch.github.io/kaznacheystvo-lite/  
**Репозиторий:** https://github.com/puholet-sketch/kaznacheystvo-lite  
**БТ:** [`Казначейство лайт.docx`](./Казначейство%20лайт.docx) · статус: [`docs/BT_STATUS.md`](./docs/BT_STATUS.md)

> **Cloudflare:** named tunnel `kazna-public` (`01b3681a-…`). Connector: **WSL Ubuntu on ASUS** (`cloudflared-kazna.service`, `deploy/wsl-cloudflared-install.sh`) — Lenovo ISP/path cannot reliably `Registered tunnel connection`. Ingress origins → `192.168.1.39:3011/3010` (+ `api.vzapare.ru:8787`, `api-titan:3001`). Hostnames: `kazna`, `api-kazna`.  
> **Caveat:** keep Amnezia off (or exclude CF/`argotunnel`) on the ASUS host that runs WSL cloudflared; clients of the site do not need VPN.  
> **LHR (опциональный fallback):** `*.app.lhr.life` ротируется; primary всегда `https://api-kazna.vzapare.ru`.  
> **LAN:** http://192.168.1.39:3011 (UI) / http://192.168.1.39:3010 (API).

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

- **UI:** https://kazna.vzapare.ru (CF tunnel → nginx `:3011`)
- **API:** https://api-kazna.vzapare.ru (`/health`, `/api/v1/…`). CORS: `kazna.vzapare.ru` + GitHub Pages + LAN.
- **Зеркало:** https://puholet-sketch.github.io/kaznacheystvo-lite/ (тот же `apiBase`). OCR только через API (`:3020` не публикуется).

Пересборка Pages: `pwsh deploy/build-pages.ps1`  
(`VITE_API_BASE=https://api-kazna.vzapare.ru`, `docs/api-config.json`).

**LAN (Lenovo):**

- **UI:** http://192.168.1.39:3011/
- **API health:** http://192.168.1.39:3010/health
- **API docs:** http://192.168.1.39:3010/docs

LAN UI проксирует `/api` и `/health` (same-origin). CF/Pages UI читают `api-config.json` → `api-kazna`.

Опционально: `ACCESS_TOKEN` в `.env` + ввод токена в Настройки → Доступ.

### Cloudflare tunnel (Lenovo)

```bash
systemctl --user status samostroy-tunnel.service
# bring-up / refresh ingress+DNS (safe for api/api-titan):
bash ~/kaznacheystvo-lite/deploy/cf-bring-up.sh
```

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
