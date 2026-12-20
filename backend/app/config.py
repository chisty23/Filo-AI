from functools import lru_cache
from pathlib import Path
import tempfile
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """Backend settings loaded from environment and backend/.env when present."""

    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    upload_max_file_size_mb: int = Field(default=20, gt=0)
    upload_max_total_size_mb: int = Field(default=50, gt=0)
    upload_max_storage_mb: int = Field(default=200, gt=0)
    upload_max_files: int = Field(default=5, gt=0)
    upload_ttl_minutes: int = Field(default=60, gt=0)
    upload_storage_dir: Path = Path(tempfile.gettempdir()) / "filo"
    ai_provider: Literal["openrouter"] = "openrouter"
    ai_model: str = "openrouter/free"
    openrouter_api_key: SecretStr | None = None
    ai_timeout_seconds: float = Field(default=45, gt=0, le=180)
    ai_max_history_messages: int = Field(default=20, ge=2, le=50)
    ai_max_input_tokens: int = Field(default=6000, ge=256, le=32000)
    ai_max_output_tokens: int = Field(default=1024, ge=64, le=4096)
    file_processing_timeout_seconds: float = Field(default=15, gt=0, le=60)
    file_processing_max_files: int = Field(default=5, ge=1, le=10)
    file_processing_max_total_size_mb: int = Field(default=40, gt=0, le=200)
    file_processing_max_output_size_mb: int = Field(default=25, gt=0, le=100)
    file_processing_max_text_chars: int = Field(default=20000, ge=1000, le=100000)
    file_processing_max_pdf_pages: int = Field(default=100, ge=1, le=500)
    file_processing_max_image_pixels: int = Field(default=16000000, ge=100000, le=40000000)
    file_processing_max_image_files: int = Field(default=3, ge=1, le=5)
    frontend_base_url: str = "http://localhost:5173"
    transfer_ttl_minutes: int = Field(default=30, ge=1, le=1440)
    transfer_max_files: int = Field(default=5, ge=1, le=10)
    transfer_max_downloads: int = Field(default=20, ge=1, le=500)

    @field_validator("ai_model")
    @classmethod
    def require_free_model(cls, value: str) -> str:
        model = value.strip()
        if model != "openrouter/free" and not model.endswith(":free"):
            raise ValueError("Filo is configured for free OpenRouter models only.")
        return model

    @field_validator("frontend_base_url")
    @classmethod
    def validate_frontend_base_url(cls, value: str) -> str:
        base_url = value.strip().rstrip("/")
        parsed = urlsplit(base_url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Frontend base URL must be an HTTP or HTTPS origin.")
        return f"{parsed.scheme}://{parsed.netloc}"

    model_config = SettingsConfigDict(
        env_prefix="FILO_",
        env_file=BACKEND_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
