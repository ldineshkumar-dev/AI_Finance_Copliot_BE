from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    env: str = "local"

    database_url: str
    test_database_url: str | None = None

    redis_url: str = "redis://localhost:6379/0"
    qdrant_url: str = "http://localhost:6333"

    jwt_secret: str
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480

    # Field-level OCR confidence threshold that gates human verification (INV-09 / Section 9.1
    # of the PRD). Not enforced by anything in this increment; stored here so later pipeline
    # code and the admin console share one source of truth.
    confidence_threshold: float = 0.85

    # "mock" until live GSTIN / penny-drop / e-invoice IRN provider keys are wired (Milestone 1).
    provider_mode: str = "mock"

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
