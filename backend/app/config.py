from functools import lru_cache
from typing import Literal
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)
    environment: str = "development"
    database_url: str = "postgresql+psycopg://inbox:inbox@postgres:5432/inbox"
    redis_url: str = "redis://redis:6379/0"
    risk_shadow_url: str = ""
    risk_service_token: str = ""
    spam_shadow_url: str = ""
    spam_service_token: str = ""
    document_service_url: str = ""
    document_service_token: str = ""
    secret_key: str = Field(min_length=32)
    public_url: str = "http://localhost:3000"
    cookie_secure: bool = False
    session_hours: int = 12
    ollama_url: str = "http://ollama:11434"
    ollama_model: str = "qwen2.5:1.5b"
    embedding_model: str = "bge-m3"
    s3_endpoint: str = "http://minio:9000"
    s3_public_endpoint: str = "http://localhost:9000"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_bucket: str = "inbox"
    clamav_host: str = "clamav"
    clamav_port: int = 3310
    whisper_binary: str = "/opt/whisper/bin/whisper-cli"
    whisper_model: str = "/models/ggml-base.bin"
    max_attachment_bytes: int = 20 * 1024 * 1024
    gmail_client_id: str = ""
    gmail_client_secret: str = ""
    gmail_push_audience: str = ""
    gmail_push_service_account: str = ""
    meta_api_version: str = "v23.0"
    meta_webhook_apps: dict[str, dict[str, str]] = Field(default_factory=dict)
    retention_days: int = 365
    category_accept_threshold: float = 0.65
    category_review_threshold: float = 0.45
    category_margin: float = 0.05
    spam_model_path: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_tls_mode: Literal["starttls", "ssl", "plain"] = "starttls"
    sms_gateway_url: str = ""
    sms_gateway_token: str = ""

    @model_validator(mode="after")
    def production_transport(self):
        if self.environment == "production" and (not self.cookie_secure or not self.public_url.startswith("https://")):
            raise ValueError("Production requires HTTPS PUBLIC_URL and COOKIE_SECURE=true")
        if self.environment == "production" and self.smtp_host and self.smtp_tls_mode == "plain":
            raise ValueError("Production SMTP requires TLS")
        if self.environment == "production" and self.sms_gateway_url and not self.sms_gateway_url.startswith("https://"):
            raise ValueError("Production SMS gateway requires HTTPS")
        return self


@lru_cache
def settings() -> Settings:
    return Settings()
