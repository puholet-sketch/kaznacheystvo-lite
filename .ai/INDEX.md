| path | purpose |
|------|---------|
| `Казначейство лайт.docx` | БТ (поля заявок, UI, ведомость) |
| `README.md` | обзор v1, порты, деплой |
| `docker-compose.yml` | api + postgres + ollama |
| `api/app/main.py` | FastAPI: health, upload, jobs |
| `api/app/pipeline/` | OCR/LLM stub → JSON |
| `deploy/sync-to-lenovo.ps1` | rsync/scp на Lenovo |
| `.env.example` | порты и секреты |
| `docs/v1-scope.md` | БТ vs v1 |
