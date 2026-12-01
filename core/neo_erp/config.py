from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings read from environment variables (prefix NEO_)."""

    model_config = SettingsConfigDict(env_prefix="NEO_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://neo:neo@localhost:5432/neo_erp"


@lru_cache
def get_settings() -> Settings:
    return Settings()
