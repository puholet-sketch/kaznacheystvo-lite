# Казначейство Лайт

Лайт-казначейство: заявки на оплату, OCR/LLM счетов, платёжные ведомости PDF, справочники.

**UI:** https://kazna.vzapare.ru → API `api-kazna` (статика на GitHub Pages custom domain; в адресной строке только kazna)  
**API:** https://api-kazna.vzapare.ru → Lenovo `:3010` (ASUS cloudflared)  
**Репозиторий:** https://github.com/puholet-sketch/kaznacheystvo-lite  
**БТ:** [`Казначейство лайт.docx`](./Казначейство%20лайт.docx) · статус: [`docs/BT_STATUS.md`](./docs/BT_STATUS.md)

> **Cloudflare:** named tunnel `kazna-public` (`01b3681a-…`). Sole connector: **ASUS** pinned `cloudflared-2024.12.2` — **no** `GODEBUG` tlskyber. Lenovo tunnel **masked**. Ingress: `api-kazna` / `api` / `api-titan` only (UI hostname **not** via tunnel).  
> **UI DNS:** `kazna.vzapare.ru` CNAME → `puholet-sketch.github.io` (proxied). Do not thrash a healthy Registered connector.  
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

- **UI:** https://kazna.vzapare.ru (piBase → pi-kazna). Не использовать github.io в адресной строке.
- **API:** https://api-kazna.vzapare.ru (/health, /api/v1/…). CORS: kazna.vzapare.ru + Pages + LAN.

Пересборка Pages: pwsh deploy/build-pages.ps1 (для custom domain задайте VITE_BASE=/).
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
