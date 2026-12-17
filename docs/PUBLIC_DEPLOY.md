# Казна — публичный деплой (канон)

Единый SSOT для Windows (ASUS16) + Lenovo. Паттерн как у СамоСтрой: **UI на GitHub Pages (grey-cloud)**, **API через Cloudflare tunnel (orange)**.

## URL и порты

| Что | URL / порт |
|-----|------------|
| UI public | `http://kazna.vzapare.ru` (HTTPS — когда GH Pages cert готов после unproxy) |
| API public | `https://api-kazna.vzapare.ru` → tunnel → host `:3010` (`http://192.168.1.39:3010` из Docker connector) |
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
  - **ingress origin для Docker:** `http://192.168.1.39:3010` (порт опубликован на хосте).  
    Не `127.0.0.1:3010` (loopback контейнера) и не `host.docker.internal` (на Lenovo → CF **502**).
- `samostroy-tunnel.service` для kazna **не** поднимать параллельно
- Windows / ASUS **не** запускает cloudflared для kazna (задачи Disabled)

Amnezia на Lenovo — **только** если с голого Wi‑Fi не проходит CF `Registered`. Клиентам Amnezia **не** нужна.

## IPv6 / AAAA

**Статус: DONE (2026-12-17).** Зональный `settings/ipv6` для `vzapare.ru` выключен через API (`value=off`); `AAAA` для `api-kazna` пуст на `1.1.1.1`.

- **Как сделано:** API-токен с **Zone → Zone Settings → Edit** (+ Zone Read, zone `vzapare.ru`) → на Lenovo `bash deploy/disable-zone-ipv6.sh`.
- **Dashboard:** на Free toggle Network → IPv6 Compatibility **заблокирован** — API-токен единственный путь.
- **Перепроверка:** `dig +short AAAA api-kazna.vzapare.ru @1.1.1.1` → **пусто**; `curl -4 -m 12 https://api-kazna.vzapare.ru/health` = 200.
- **Гигиена токена:** токен светился в чате → пользователь **обязан удалить/roll** его в CF (My Profile → API Tokens). После revoke удалить файл на Lenovo: `rm ~/.config/kaznacheystvo/cf_api_token_settings`. Значение токена нигде не хранить.
- **Осталось:** подтверждение от коллеги, что баннер «Нет связи с API» ушёл.

Ниже — справка/история (до фикса): proxied `api-kazna` получал CF A+AAAA, пока зональный `settings/ipv6=on`.

**Почему toggle в Dashboard «задизейблен»:** на Free/Pro/Business Cloudflare **намеренно** убрал переключатель Network → IPv6 Compatibility (customize только Enterprise в UI). Это не баг зоны и не «сломанный» аккаунт. Токен DNS/tunnel даёт **9109** на `settings/ipv6` — у него нет **Zone Settings Edit**.

**Канон без VPS:** выключить IPv6 **через API** (на Free это всё ещё рабочий путь у сообщества CF; Dashboard — нет).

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
2. Tunnel: `docker ps` → `kazna-cf-mtu` Up; лог `Registered tunnel connection`; `curl -4 -m 12 https://api-kazna.vzapare.ru/health` = 200.  
   Если edge отдаёт **502** — ingress сбился на `host.docker.internal` / `127.0.0.1`: вернуть `http://192.168.1.39:3010` в CF tunnel config.
3. После reboot Lenovo: дождаться healthy контейнеров + Registered (Amnezia на Lenovo — только если Register не встаёт с Wi‑Fi).
4. **IPv6 Happy Eyeballs (частая причина у коллег вне LAN):** CF для orange `api-kazna` отдаёт и A, и AAAA. Windows/браузер сначала лезет в AAAA; битый IPv6-путь → таймаут → баннер «Нет связи», хотя IPv4 жив. Проверка: `Resolve-DnsName api-kazna.vzapare.ru -Type AAAA` непусто + `curl.exe -4 --ssl-no-revoke -m 12 https://api-kazna.vzapare.ru/health` = 200.
5. Пока нет GH Pages cert → открывать UI по **`http://kazna.vzapare.ru`** (не https), затем «Повторить».
6. Тот же Wi‑Fi что Lenovo → запасной UI `http://192.168.1.39:3011`. Amnezia клиентам **не** нужна.

### Mitigation IPv6 — **один путь (API, не Dashboard)** — выполнено 2026-12-17; повторять только если AAAA вернулся

IPv6 locked → **API `settings/ipv6=off`**, не клик в UI и не новый VPS «сразу».

1. Cloudflare Dashboard → **My Profile → API Tokens → Create Token → Custom**:
   - Permissions: **Zone → Zone Settings → Edit**, **Zone → Zone → Read**
   - Zone Resources: **Include → Specific zone → `vzapare.ru`**
2. На Lenovo (или ASUS): сохранить токен **отдельно** от DNS-токена:
   ```bash
   umask 077
   mkdir -p ~/.config/kaznacheystvo
   printf '%s' 'PASTE_TOKEN' > ~/.config/kaznacheystvo/cf_api_token_settings
   cd ~/kaznacheystvo-lite   # или D:\projects\КазначействоЛайт
   bash deploy/disable-zone-ipv6.sh
   # Windows: $env:CF_API_TOKEN='…'; .\deploy\Disable-ZoneIpv6.ps1
   ```
3. Проверка: `dig +short AAAA api-kazna.vzapare.ru @1.1.1.1` → **пусто**; `curl -4 -m 12 https://api-kazna.vzapare.ru/health` = 200.
4. После успеха: revoke токена в CF и `rm ~/.config/kaznacheystvo/cf_api_token_settings`.

Если PATCH вернёт plan/Enterprise (а не 9109) — CF окончательно закрыл customize на Free → тогда **план B: RU VPS A-only** (ниже). Пока 9109 — просто не хватает прав токена.

Что **не** помогает при включённом зональном IPv6:

- Grey-cloud / DNS-only на tunnel hostname (tunnel без CF proxy не работает).
- Второй CNAME в той же зоне (AAAA всё равно).
- UI timeout / «IPv4 hint» в браузере (нельзя форсировать).
- LHR/Pinggy параллельно с `kazna-cf-mtu`.
- Windows cloudflared / dual `samostroy-tunnel`.

### План B — RU VPS (только если API ipv6=off недоступен)

Минимально, без переноса БД/OCR с Lenovo:

1. Дешёвый VPS с публичным **IPv4** (Beget/Timeweb/Selectel и т.п.).
2. DNS: либо **A** `api-kazna` / `api2-kazna` **вне CF** (регистратор / другая зона **без** CF proxy), либо grey A в CF **без** orange — цель = IP VPS, **без AAAA**.
3. На VPS: nginx + Let's Encrypt → reverse proxy на Lenovo через WireGuard/SSH `-R` или frp (VPS ← Lenovo), upstream `127.0.0.1:3010` на туннеле.
4. UI: `docs/api-config.json` → новый `apiBase`; CORS в `api/app/config.py` добавить origin’ы при смене UI; tunnel `kazna-cf-mtu` можно оставить как запасной hostname.
5. Не покупать VPS, пока не проверен шаг API выше.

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
