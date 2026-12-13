from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.gemini import DEFAULT_MODEL


class Reviewer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    role: Literal["FINANCE_ANALYST", "FINANCE_MANAGER", "CFO"]
    orders: list[str] = Field(min_length=1)
    telegram_id: int | None = Field(default=None, gt=0)
    can_receive: bool = False


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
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
    reviewers: dict[str, Reviewer] = Field(default_factory=dict)
    workflow_api_key: str = Field(default="", repr=False)
    telegram_chat_id: str = ""
    telegram_webhook_secret: str = Field(default="", repr=False)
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
        identities = [u.key_sha256 for u in self.reviewers.values()]
        telegram = [u.telegram_id for u in self.reviewers.values() if u.telegram_id is not None]
        if len(set(identities)) != len(identities) or len(set(telegram)) != len(telegram):
            raise RuntimeError("Reviewer credentials and Telegram IDs must be unique")
        if any(not 2 <= len(name) <= 100 for name in self.reviewers):
            raise RuntimeError("Reviewer names must contain 2 to 100 characters")
        if self.telegram_webhook_secret:
            if (not self.telegram_chat_id or len(self.telegram_webhook_secret) < 32
                    or self.hmac_secret.startswith("changeme") or not telegram):
                raise RuntimeError("Configure Telegram chat, reviewer IDs and dedicated signing secrets")
        if self.reviewers and self.n8n_webhook_base_url and len(self.workflow_api_key) < 32:
            raise RuntimeError("Configure a dedicated WORKFLOW_API_KEY for n8n")
        if self.app_env == "production":
            if not self.reviewers:
                raise RuntimeError("Configure REVIEWERS before starting production")
            if len(self.hmac_secret) < 32 or self.hmac_secret.startswith("changeme"):
                raise RuntimeError("Configure a random HMAC_SECRET before starting production")

    @property
    def local_demo(self) -> bool:
        return self.app_env != "production" and not self.reviewers


@lru_cache
def get_settings() -> Settings:
    return Settings()
