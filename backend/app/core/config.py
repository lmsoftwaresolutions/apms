from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: Literal["development", "production"] = "development"
    database_url: str = "postgresql+asyncpg://apms_app:apms_app@localhost:5432/apms"
    database_url_migrate: str = "postgresql+asyncpg://apms:apms@localhost:5432/apms"
    jwt_secret: str = "dev-only-change-me"
    jwt_ttl_minutes: int = 480
    cors_origins: str = "http://localhost:5173"
    app_base_url: str = "http://localhost:5173"
    pii_encryption_key: str = "dev-secret-pii-encryption-key-32b!"
    redis_url: str = "redis://localhost:6379/0"

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@localhost"
    smtp_use_tls: bool = True

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()
