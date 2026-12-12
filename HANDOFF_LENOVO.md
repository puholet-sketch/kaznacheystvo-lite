# HANDOFF — Казначейство Лайт (канон)

Дата: 2026-12-12  
Полный канон: [`docs/PUBLIC_DEPLOY.md`](./docs/PUBLIC_DEPLOY.md)

## Публично

- UI: `http://kazna.vzapare.ru` (HTTPS после GH Pages cert; DNS **grey-cloud** → Pages)
- API: `https://api-kazna.vzapare.ru` → Lenovo `:3010` (tunnel `kazna-public`)
- LAN: UI `:3011`, API `:3010`

## Sole connector

Docker **`kazna-cf-mtu`** (MTU 1280). Не параллелить с `samostroy-tunnel` для kazna. Windows CF — выкл.

## CORS

В API должны быть **оба** origin: `http://kazna.vzapare.ru` и `https://kazna.vzapare.ru` (+ Pages + LAN). См. `api/app/config.py`.

## Быстрая проверка

```bash
cd ~/kaznacheystvo-lite
docker ps --filter name=kazna-
curl -sf http://127.0.0.1:3010/health
# с внешней сети: https://api-kazna.vzapare.ru/health → 200
```

Amnezia на Lenovo — только если CF не делает `Registered` с голого Wi‑Fi. Клиентам VPN не нужен.

## Запреты

- Не dual-tunnel, не Windows CF, не orange UI `kazna`
- Не коммитить CF token / боевой `.env`
- Не рестартить здоровый Registered «на всякий»
