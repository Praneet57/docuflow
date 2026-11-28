"""
app/config.py

Centralised application configuration loaded from environment variables.
Uses Pydantic Settings so every setting is validated at startup.
"""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    All application settings.
    Values are read from the .env file or environment variables.
    Environment variables take priority over the .env file.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",  # ignore unknown env vars
    )

    # ── Application ──────────────────────────────────────────────────────────
    app_name: str = "DocuFlow AI"
    app_version: str = "1.0.0"
    app_description: str = (
        "AI-powered document intake, extraction, and workflow automation platform."
    )
    debug: bool = False

    # ── Database ─────────────────────────────────────────────────────────────
    database_url: str = (
        "postgresql+asyncpg://docuflow:docuflow_pass@localhost:5432/docuflow_db"
    )
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_pre_ping: bool = True  # validates connections before use

    # ── Redis ─────────────────────────────────────────────────────────────────
    redis_url: str = "redis://localhost:6379/0"

    # ── Ollama ────────────────────────────────────────────────────────────────
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:0.5b"
    ollama_timeout_seconds: int = 120  # LLM calls can be slow

    # ── Security ──────────────────────────────────────────────────────────────
    secret_key: str = "changeme_in_production_use_a_long_random_string"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    # ── File Upload ───────────────────────────────────────────────────────────
    upload_dir: str = "uploads"
    max_upload_size_mb: int = 20
    allowed_extensions: list[str] = ["pdf", "docx", "jpg", "jpeg", "png"]
    allowed_mime_types: list[str] = [
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "image/jpeg",
        "image/png",
    ]

    # ── AI Extraction ─────────────────────────────────────────────────────────
    confidence_threshold: float = 0.80  # below this → human review queue
    max_extraction_retries: int = 2     # retry Ollama call if output is invalid

    # ── Celery ────────────────────────────────────────────────────────────────
    celery_max_retries: int = 3
    celery_retry_backoff: int = 60  # seconds between retries

    # ── Rate Limiting ─────────────────────────────────────────────────────────
    rate_limit_uploads: str = "10/minute"   # max upload requests per IP
    rate_limit_auth: str = "5/minute"       # max login/register attempts per IP

    # ── Webhooks ──────────────────────────────────────────────────────────────
    webhook_url: str = ""  # POST extraction results here; empty = disabled

    # ── CORS ──────────────────────────────────────────────────────────────────
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:8080"]

    # ── Computed helpers ──────────────────────────────────────────────────────
    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def celery_broker_url(self) -> str:
        return self.redis_url

    @property
    def celery_result_backend(self) -> str:
        return self.redis_url


@lru_cache
def get_settings() -> Settings:
    """
    Returns a cached Settings instance.
    Use this everywhere instead of constructing Settings() directly
    so the .env file is only parsed once.
    """
    return Settings()


# Module-level singleton — import this in other modules:
#   from app.config import settings
settings = get_settings()
