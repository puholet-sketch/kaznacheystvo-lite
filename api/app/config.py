from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://kazna:kazna_change_me@postgres:5432/kaznacheystvo"
    ollama_base_url: str = "http://ollama:11434"
    ollama_model: str = "qwen2.5:3b"
    ocr_base_url: str = "http://ocr:3020"
    ocr_timeout_sec: float = 180.0
    upload_dir: str = "/data/uploads"
    sheets_dir: str = "/data/uploads/sheets"
    app_name: str = "kaznacheystvo-lite"
    build_stamp: str = "2026-12-10 · batch-ocr"
    # Если задан — все /api/* требуют заголовок X-Access-Token (LAN без токена)
    access_token: str = ""


settings = Settings()
