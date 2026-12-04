from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "OSINT Platform"
    app_version: str = "0.1.0"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    debug: bool = False

    database_url: str = (
        "postgresql+psycopg://osint_user:osint_password"
        "@127.0.0.1:5432/osint_db"
    )

    redis_url: str = "redis://127.0.0.1:6379/0"

    # Seconds allowed for health probes so a dead dependency does not hang API.
    health_check_timeout: float = 2.0

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
