"""Central configuration. All infrastructure choices come from environment variables
so providers can be swapped without code changes."""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "StockSense AI"
    environment: str = "development"  # development | production | test
    api_prefix: str = "/api/v1"

    database_url: str = "postgresql+psycopg://stock:stock_dev_pw@localhost:5432/stockai"

    # Secrets: MUST be overridden in production (.env / secret manager)
    secret_key: str = "dev-only-change-me"
    encryption_key: str = ""  # Fernet key for encrypting camera credentials & provider secrets
    access_token_minutes: int = 60 * 12
    cookie_secure: bool = False

    cors_origins: str = "http://localhost:5173"

    # Storage adapter: local | s3
    storage_provider: str = "local"
    storage_dir: str = "./data/uploads"
    s3_bucket: str = ""
    s3_region: str = ""

    # Notification adapter: console | smtp
    notification_provider: str = "console"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    frontend_url: str = "http://localhost:5173"

    max_upload_mb: int = 10
    model_cache_dir: str = "./models_cache"  # YOLO weights
    bootstrap_super_admin_email: str = "superadmin@stocksense.local"
    bootstrap_super_admin_password: str = ""  # set to create the first super admin on startup


@lru_cache
def get_settings() -> Settings:
    return Settings()
