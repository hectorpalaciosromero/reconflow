from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.gemini import DEFAULT_MODEL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ReconFlow Core API"
    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    database_url: str = Field(default="sqlite+pysqlite:///./reconflow_local.db")
    redis_url: str = Field(default="")

    hmac_secret: str = Field(default="changeme_local_dev_hmac_secret_32_bytes")
    hmac_ttl_seconds: int = Field(default=86400, ge=60, le=604800)

    cors_origins: str = Field(default="http://localhost:3000,http://127.0.0.1:3000")

    storage_backend: Literal["local", "s3"] = "local"
    local_storage_path: str = Field(default="./storage_data")
    s3_endpoint_url: str = Field(default="http://minio:9000")
    s3_access_key: str = Field(default="changeme_minio_root")
    s3_secret_key: str = Field(default="changeme_minio_password")
    s3_bucket: str = Field(default="reconflow-invoices")
    s3_region: str = Field(default="us-east-1")

    reconciliation_tolerance_pct: Decimal = Field(default=Decimal("1.00"))
    auto_approve_max_amount: Decimal = Field(default=Decimal("5000.00"))

    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default=DEFAULT_MODEL)
    copilot_gemini_enabled: bool = False
    n8n_webhook_base_url: str = Field(default="")
    n8n_ingest_webhook_path: str = Field(default="webhook/reconflow-ingest")

    @field_validator("hmac_secret")
    @classmethod
    def validate_hmac_secret(cls, value: str) -> str:
        if len(value) < 16:
            raise ValueError("HMAC_SECRET must be at least 16 characters")
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [item.strip() for item in self.cors_origins.split(",") if item.strip()]
        return origins or ["http://localhost:3000"]

    def assert_production_ready(self) -> None:
        if self.app_env == "production" and self.hmac_secret.startswith("changeme"):
            raise RuntimeError("HMAC_SECRET must not use the example placeholder in production")


@lru_cache
def get_settings() -> Settings:
    return Settings()
