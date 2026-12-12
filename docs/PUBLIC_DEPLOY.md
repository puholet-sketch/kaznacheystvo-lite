# Казна — публичный деплой (канон)

Единый SSOT для Windows (ASUS16) + Lenovo. Паттерн как у СамоСтрой: **UI на GitHub Pages (grey-cloud)**, **API через Cloudflare tunnel (orange)**.

## URL и порты

| Что | URL / порт |
|-----|------------|
| UI public | `http://kazna.vzapare.ru` (HTTPS — когда GH Pages cert готов после unproxy) |
| API public | `https://api-kazna.vzapare.ru` → Lenovo `127.0.0.1:3010` |
| UI LAN | `http://192.168.1.39:3011` |
| API LAN | `http://192.168.1.39:3010` |
| OCR / PG / Ollama | `3020` / `5434` / `11434` (loopback на Lenovo) |

Не пересекать СамоСтрой `8787`/`5433` и TITAN `3001`.

## DNS (Cloudflare, зона vzapare.ru)

| Имя | Тип | Цель | Proxy |
|-----|-----|------|-------|
| `kazna` | CNAME | `puholet-sketch.github.io` | **DNS only (grey cloud)** |
| `api-kazna` | CNAME / tunnel route | named tunnel → origin `:3010` | **Proxied (orange)** ок |

**Не** оранжевить UI `kazna` — ломает GH Pages cert / Happy Eyeballs.

## Tunnel / connector

- Tunnel name: `kazna-public` (id `01b3681a-6fb9-4ff6-b0b3-428c7753599e`)
- **Единственный** connector на Lenovo: Docker **`kazna-cf-mtu`**
  - image `cloudflare/cloudflared:2024.12.2`
  - network MTU **1280** (`NetworkMode=cfmtu1280`)
  - token только в runtime Lenovo (не в git)
- `samostroy-tunnel.service` для kazna **не** поднимать параллельно
- Windows / ASUS **не** запускает cloudflared для kazna (задачи Disabled)

Amnezia на Lenovo — **только** если с голого Wi‑Fi не проходит CF `Registered`. Клиентам Amnezia **не** нужна.

## CORS (обязательно http + https UI)

Дефолт в `api/app/config.py` / опционально `CORS_ORIGINS` в `.env`:

- `https://kazna.vzapare.ru`
- `http://kazna.vzapare.ru` ← пока Pages HTTPS cert pending
- `https://puholet-sketch.github.io`
- `http://192.168.1.39:3011`
- `http://127.0.0.1:3011`, `http://localhost:3011`, `http://localhost:5173`

Pages UI читает `docs/api-config.json` → `apiBase: https://api-kazna.vzapare.ru`.

## Что НЕ делать

1. Dual tunnel: host `samostroy-tunnel` **и** `kazna-cf-mtu` сразу
2. cloudflared для kazna на Windows
3. Orange-cloud на `kazna` (UI)
4. Требовать Amnezia у клиентов
5. Крутить CF token в docs / git
6. Рестартить здоровый Registered connector «на всякий»

## Recovery: баннер UI «Нет связи с API»

1. CORS: origin браузера (`http://` vs `https://`) есть в списке → ACAO в ответе `/health`
2. Tunnel: `docker ps` → `kazna-cf-mtu` Up; лог `Registered tunnel connection`; `curl -4 -m 12 https://api-kazna.vzapare.ru/health` = 200
3. **IPv6 Happy Eyeballs (частая причина у коллег вне LAN):** CF для orange `api-kazna` отдаёт и A, и AAAA. Windows/браузер сначала лезет в AAAA; битый IPv6-путь → таймаут → баннер «Нет связи», хотя IPv4 жив. Проверка: `Resolve-DnsName api-kazna.vzapare.ru -Type AAAA` непусто + `curl.exe -4 --ssl-no-revoke -m 12 https://api-kazna.vzapare.ru/health` = 200.
4. Пока нет GH Pages cert → открывать UI по **`http://kazna.vzapare.ru`** (не https), затем «Повторить».
5. Тот же Wi‑Fi что Lenovo → запасной UI `http://192.168.1.39:3011`. Amnezia клиентам **не** нужна.

### Mitigation IPv6 (без Amnezia у клиентов)

- Cloudflare Dashboard → зона `vzapare.ru` → **Network** → **IPv6 Compatibility** → **Off** (если зона не залочена). Убирает AAAA у proxied-хостов, в т.ч. `api-kazna`. UI `kazna` остаётся grey-cloud — не оранжевить.
- AAAA у orange-записей вручную не удаляются — ими управляет CF.
- Не поднимать Windows cloudflared и не dual `samostroy-tunnel` «от IPv6».

## Health checklist

```bash
# Lenovo
curl -sf http://127.0.0.1:3010/health
curl -sf -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3011/
docker ps --filter name=kazna-

# С любой машины с нормальным исходящим
curl -sf https://api-kazna.vzapare.ru/health
curl -sI -H 'Origin: http://kazna.vzapare.ru' https://api-kazna.vzapare.ru/health | grep -i access-control
curl -sI -H 'Origin: https://kazna.vzapare.ru' https://api-kazna.vzapare.ru/health | grep -i access-control
```

Синк исходников ASUS → Lenovo: `pwsh deploy/sync-to-lenovo.ps1` (`.env` с секретами не копируется).
