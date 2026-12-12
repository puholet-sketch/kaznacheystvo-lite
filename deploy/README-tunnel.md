# Cloudflare tunnel — Казна (кратко)

Канон: [`docs/PUBLIC_DEPLOY.md`](../docs/PUBLIC_DEPLOY.md)

## Sole connector

- **Docker `kazna-cf-mtu`** на Lenovo (`cloudflare/cloudflared:2024.12.2`, network MTU **1280**)
- Tunnel: `kazna-public` → hostname `api-kazna.vzapare.ru` → `127.0.0.1:3010`
- UI `kazna.vzapare.ru` = **GitHub Pages**, DNS **grey-cloud** (не через tunnel)

## Не делать

- Не поднимать параллельно `samostroy-tunnel.service` для того же kazna tunnel
- Не запускать cloudflared kazna на Windows/ASUS
- Не оранжевить DNS `kazna`

## Amnezia

Только на Lenovo, если с ISP Wi‑Fi нет `Registered tunnel connection`. Клиентам не нужна.

## Проверка

```bash
docker ps --filter name=kazna-cf-mtu
docker logs kazna-cf-mtu --tail 20   # ожидать Registered
curl -sf https://api-kazna.vzapare.ru/health
```

Token / credentials — только runtime Lenovo, не в git.
