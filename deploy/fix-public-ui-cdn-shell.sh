#!/usr/bin/env bash
# Public Host kazna.vzapare.ru: SPA shell (address bar stays), assets from GH Pages CDN.
# LAN default_server: full local SPA + API proxy. No github.io redirect.
set -euo pipefail

CDN='https://puholet-sketch.github.io/kaznacheystvo-lite'
JS='assets/index-BTCl188V.js'
CSS='assets/index-BVGC3IUn.css'

python3 - <<PY
from pathlib import Path

cdn = "${CDN}"
js = "${JS}"
css = "${CSS}"
shell = f'''<!doctype html>
<html lang="ru">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <meta http-equiv="Cache-Control" content="no-store" />
    <title>Казначейство Лайт</title>
    <meta name="description" content="Заявки на оплату и распознавание счетов" />
    <link rel="canonical" href="https://kazna.vzapare.ru/" />
    <link rel="preconnect" href="https://fonts.googleapis.com" />
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
    <link href="https://fonts.googleapis.com/css2?family=Figtree:wght@400;500;600;700&family=Syne:wght@600;700;800&display=swap" rel="stylesheet" />
    <script type="module" crossorigin src="{cdn}/{js}"></script>
    <link rel="stylesheet" crossorigin href="{cdn}/{css}" />
  </head>
  <body>
    <div id="root"></div>
  </body>
</html>
'''
Path('/tmp/kazna_index_public.html').write_text(shell, encoding='utf-8')

lan = '''<!doctype html>
<html lang="ru">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Казначейство Лайт</title>
    <meta name="description" content="Заявки на оплату и распознавание счетов" />
    <link rel="preconnect" href="https://fonts.googleapis.com" />
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
    <link href="https://fonts.googleapis.com/css2?family=Figtree:wght@400;500;600;700&family=Syne:wght@600;700;800&display=swap" rel="stylesheet" />
    <script type="module" crossorigin src="/assets/index-BG9-AGtN.js"></script>
    <link rel="stylesheet" crossorigin href="/assets/index-BVGC3IUn.css" />
  </head>
  <body>
    <div id="root"></div>
  </body>
</html>
'''
Path('/tmp/kazna_index_lan.html').write_text(lan, encoding='utf-8')

cfg = '''{
  "note": "UI hostname kazna.vzapare.ru; static JS/CSS via Pages CDN (CF tunnel truncates large bodies). API via api-kazna tunnel.",
  "apiBase": "https://api-kazna.vzapare.ru",
  "preferredApiBase": "https://api-kazna.vzapare.ru",
  "fallbackApiBase": "https://api-kazna.vzapare.ru",
  "uiPublic": "https://kazna.vzapare.ru"
}
'''
Path('/tmp/kazna_api_config.json').write_text(cfg, encoding='utf-8')
print('wrote shells')
PY

# nginx conf with CDN baked in (avoid nested-quote expansion bugs)
python3 - <<'PY'
from pathlib import Path
cdn = "https://puholet-sketch.github.io/kaznacheystvo-lite"
conf = f'''server {{
    listen 80;
    server_name kazna.vzapare.ru;
    root /usr/share/nginx/html;

    gzip on;
    gzip_comp_level 5;
    gzip_min_length 128;
    gzip_types text/css application/javascript application/json text/html;
    gzip_vary on;

    location = /api-config.json {{
        add_header Cache-Control "no-store" always;
        add_header Access-Control-Allow-Origin "*" always;
        try_files /api-config.json =404;
    }}

    location = /kaznacheystvo-lite/api-config.json {{
        add_header Cache-Control "no-store" always;
        add_header Access-Control-Allow-Origin "*" always;
        try_files /api-config.json =404;
    }}

    # Large assets: 302 to CDN (tunnel truncates ~3KB); page origin stays kazna
    location /assets/ {{
        return 302 {cdn}$request_uri;
    }}

    location ~ ^/kaznacheystvo-lite/(assets/.+)$ {{
        return 302 {cdn}/$1;
    }}

    location / {{
        add_header Cache-Control "no-store" always;
        try_files /index.html =404;
    }}
}}

server {{
    listen 80 default_server;
    server_name _;
    root /usr/share/nginx/html;
    index index.tunnel.html;

    gzip on;
    gzip_comp_level 5;
    gzip_min_length 256;
    gzip_types text/css application/javascript application/json;
    gzip_vary on;

    location /assets/ {{
        add_header Access-Control-Allow-Origin "*" always;
        add_header Cache-Control "public, max-age=14400" always;
        try_files $uri =404;
    }}

    location = /api-config.json {{
        add_header Cache-Control "no-store" always;
        try_files /api-config.json =404;
    }}

    location / {{
        try_files $uri $uri/ /index.tunnel.html;
    }}

    location /api/ {{
        proxy_pass http://api:3010/api/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_read_timeout 300s;
        client_max_body_size 40m;
    }}

    location /health {{
        proxy_pass http://api:3010/health;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
    }}

    location /docs {{
        proxy_pass http://api:3010/docs;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
    }}

    location /openapi.json {{
        proxy_pass http://api:3010/openapi.json;
    }}

    location /files/ {{
        proxy_pass http://api:3010/api/v1/files/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
    }}
}}
'''
Path('/tmp/kazna_nginx_default.conf').write_text(conf, encoding='utf-8')
print('wrote nginx conf')
PY

docker cp /tmp/kazna_index_public.html kazna-ui:/usr/share/nginx/html/index.html
docker cp /tmp/kazna_index_lan.html kazna-ui:/usr/share/nginx/html/index.tunnel.html
docker cp /tmp/kazna_api_config.json kazna-ui:/usr/share/nginx/html/api-config.json
docker exec kazna-ui sh -c 'mkdir -p /usr/share/nginx/html/kaznacheystvo-lite && cp /usr/share/nginx/html/api-config.json /usr/share/nginx/html/kaznacheystvo-lite/api-config.json'
docker cp /tmp/kazna_nginx_default.conf kazna-ui:/etc/nginx/conf.d/default.conf

docker exec kazna-ui nginx -t
docker exec kazna-ui nginx -s reload

echo '=== public host shell ==='
curl -sS -H 'Host: kazna.vzapare.ru' --max-time 5 http://127.0.0.1:3011/ | head -25
echo '=== LAN shell ==='
curl -sS -H 'Host: 192.168.1.39' --max-time 5 http://127.0.0.1:3011/ | grep -E 'script|root'
echo '=== redirect checks ==='
if curl -sS -H 'Host: kazna.vzapare.ru' --max-time 5 http://127.0.0.1:3011/ | grep -q 'location.replace'; then
  echo 'FAIL: location.replace still present' >&2
  exit 1
fi
if curl -sS -H 'Host: kazna.vzapare.ru' --max-time 5 http://127.0.0.1:3011/ | grep -q 'id="root"'; then
  echo 'root OK'
else
  echo 'FAIL: no root' >&2
  exit 1
fi
curl -sS -o /dev/null -w "asset302:%{http_code} redirect=%{redirect_url}\n" -H 'Host: kazna.vzapare.ru' --max-time 5 http://127.0.0.1:3011/assets/index-BTCl188V.js
