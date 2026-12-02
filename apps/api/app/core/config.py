"""Centralised, validated application configuration.

All settings come from environment variables (optionally a local `.env`).
Invalid or missing required configuration fails fast at startup.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
EmailBackend = Literal["smtp", "memory", "disabled"]
SmtpSecurity = Literal["none", "starttls", "ssl"]


def _split_csv(v: object) -> object:
    if isinstance(v, str):
        return [o.strip().rstrip("/") for o in v.split(",") if o.strip()]
    return v


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Environment = Environment.DEVELOPMENT
    app_name: str = "KVL AI CALL"
    service_name: str = "kvl-ai-call-api"
    api_version: str = "v1"

    # Build metadata (injected by CI / Docker build args).
    build_version: str = "development"
    build_commit: str = "unknown"
    build_time: str = "unknown"

    # Secret: never logged, never returned by any endpoint.
    database_url: SecretStr = Field(..., description="PostgreSQL connection URL")
    database_pool_size: int = Field(default=5, ge=1, le=50)
    # Restricted role the API switches to on every connection so PostgreSQL row-level
    # security applies (ADR-301). Empty = connect as the login role unchanged (only valid
    # when the login role itself is NOSUPERUSER/NOBYPASSRLS — checked by /ready).
    database_runtime_role: str | None = "kvl_app"
    database_connect_timeout_s: int = Field(default=3, ge=1, le=30)

    log_level: LogLevel = "INFO"
    log_json: bool = True

    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )

    # ---- Authentication & sessions (ADR-201 / ADR-202) ----
    # Public base URL of the web app; used to build links in emails.
    web_base_url: str = "http://localhost:3000"
    registration_enabled: bool = True
    invitation_ttl_hours: int = Field(default=168, ge=1, le=24 * 30)
    password_min_length: int = Field(default=12, ge=8, le=64)
    session_idle_timeout_minutes: int = Field(default=720, ge=5, le=60 * 24 * 7)
    session_absolute_lifetime_hours: int = Field(default=168, ge=1, le=24 * 90)
    # Secure cookies require HTTPS; mandatory outside development/test.
    session_cookie_secure: bool = False
    verification_token_ttl_minutes: int = Field(default=1440, ge=5, le=60 * 24 * 7)
    password_reset_token_ttl_minutes: int = Field(default=30, ge=5, le=240)
    rate_limit_enabled: bool = True
    # Development only: GET /api/v1/auth/dev-login signs the browser in as a local dev
    # user (with its own workspace) so the UI can be used without the sign-in flow.
    # Refused in staging/production.
    dev_auto_login: bool = False
    # Account dev-login signs in as. Created (verified) if missing; an existing unverified
    # account is marked verified and given a workspace if it has none.
    dev_auto_login_email: str = "dev@kvl.local"
    # Proxies allowed to set X-Forwarded-For: CIDRs (10.0.0.0/8) or host names (web).
    trusted_proxies: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # ---- Telephony (Phase 6, ADR-601/602) ----
    # Fernet keys (urlsafe base64, 32 bytes). First key encrypts; all keys decrypt
    # (rotation). Kept OUTSIDE the database; required in staging/production.
    telephony_encryption_keys: Annotated[list[SecretStr], NoDecode] = Field(default_factory=list)
    # Phase 20 (ADR-2001): separate Fernet key(s) for MFA secrets; first key encrypts, all decrypt.
    mfa_encryption_keys: Annotated[list[SecretStr], NoDecode] = Field(default_factory=list)
    # Platform tools need an MFA-verified session. Unset = on in staging/production, off in
    # development/test (so local work and the E2E suite are not blocked); never off in production.
    platform_mfa_required: bool | None = None
    # Ops health flags the backup as stale after this many hours.
    backup_max_age_hours: int = Field(default=26, ge=1, le=24 * 30)
    # Public HTTPS base URL providers call for webhooks (signature checks use it).
    public_api_base_url: str = "http://localhost:8000"
    # Provider API base override — honoured only in development/test (contract tests).
    telephony_twilio_api_base: str = "https://api.twilio.com"
    telephony_http_timeout_s: float = Field(default=10.0, ge=1, le=60)

    # ---- Email delivery (ADR-203) ----
    email_backend: EmailBackend = "smtp"
    email_from: str = "KVL AI CALL <no-reply@kvl-ai-call.local>"
    smtp_host: str = "localhost"
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    # Phase 8 voice engine providers (ADR-801). Server-side only; unset = provider
    # reported unavailable with that reason (never faked).
    deepgram_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    elevenlabs_api_key: SecretStr | None = None
    # Phase 9 knowledge base (ADR-901). Limits are surfaced to users; keep them honest.
    voyage_api_key: SecretStr | None = None
    # Phase 19 billing (ADR-1901). Stripe is disabled until both keys are set; the manual
    # provider (platform staff record bank/UPI payments) always works.
    stripe_secret_key: SecretStr | None = None
    stripe_webhook_secret: SecretStr | None = None
    # Tax rate, e.g. 18 for GST once the owner confirms; credits above the threshold need 2 staff.
    billing_tax_percent: float = Field(default=0.0, ge=0, le=50)
    billing_tax_label: str = "GST"
    billing_invoice_due_days: int = Field(default=7, ge=0, le=60)
    billing_grace_days: int = Field(default=7, ge=0, le=60)
    billing_credit_approval_minor: int = Field(default=500000, ge=0)
    kb_storage_dir: str = "./var/kb"
    kb_max_upload_bytes: int = 15 * 1024 * 1024
    kb_max_document_pages: int = 500
    kb_max_csv_rows: int = 5000
    kb_max_chunk_tokens: int = 350
    kb_chunk_overlap_tokens: int = 40
    kb_embedding_model: str = "voyage-3.5"
    kb_embedding_dimension: int = 1024
    kb_worker_concurrency: int = 2
    kb_job_timeout_seconds: int = 300
    kb_retry_limit: int = 3
    kb_retrieval_top_k: int = 6
    kb_context_token_budget: int = 1200
    kb_url_ingestion_enabled: bool = False  # stays off until the SSRF suite passes (spec §3.14)
    # Phase 11 voice studio (ADR-1101). Limits are enforced server-side.
    voice_preview_enabled: bool = True
    voice_preview_max_text_length: int = Field(default=300, ge=20, le=1000)
    # Preview generations per workspace per 24 h (each one spends provider characters).
    voice_preview_max_requests: int = Field(default=100, ge=1, le=5000)
    # Preview audio is never stored: it is streamed back once (retention = 0).
    voice_preview_retention_s: int = Field(default=0, ge=0, le=0)
    voice_catalog_cache_ttl_s: int = Field(default=3600, ge=60, le=7 * 24 * 3600)
    # Comma list of model keys the platform allows; empty = every registered model.
    voice_provider_allowed_models: str = ""
    elevenlabs_api_base: str = "https://api.elevenlabs.io"
    # Phase 12 testing lab (ADR-1201). Simulation only: never places calls.
    testing_enabled: bool = True
    testing_max_turns: int = Field(default=12, ge=2, le=40)
    testing_daily_session_limit: int = Field(default=200, ge=1, le=10000)
    testing_daily_audio_limit: int = Field(default=100, ge=0, le=5000)
    testing_suite_max_cases: int = Field(default=50, ge=1, le=500)
    testing_case_timeout_s: int = Field(default=180, ge=30, le=1800)
    testing_case_max_attempts: int = Field(default=2, ge=1, le=5)
    deepgram_api_base: str = "https://api.deepgram.com"
    # Self-hosted TTS (services/tts, Piper on CPU): internal URL + shared token.
    kvl_tts_url: str = ""
    # Own-voice studio recordings (ADR-1103): server volume, never served publicly.
    voice_data_dir: str = "/data/voice"
    kvl_tts_token: SecretStr | None = None
    # Phase 14 auto dialer (ADR-1401). Platform-level guardrails over every workspace.
    dialer_enabled: bool = True
    # Platform emergency stop: no new dispatch in any workspace while true.
    dialer_platform_stop: bool = False
    dialer_platform_max_concurrency: int = Field(default=20, ge=1, le=500)
    dialer_lease_s: int = Field(default=120, ge=30, le=900)
    # Attempts with no provider confirmation after this are reconciled with the provider.
    dialer_reconcile_after_s: int = Field(default=180, ge=60, le=3600)
    smtp_security: SmtpSecurity = "none"
    smtp_timeout_s: int = Field(default=10, ge=1, le=60)

    @field_validator(
        "smtp_password",
        "deepgram_api_key",
        "anthropic_api_key",
        "elevenlabs_api_key",
        "voyage_api_key",
        "stripe_secret_key",
        "stripe_webhook_secret",
        "kvl_tts_token",
        mode="before",
    )
    @classmethod
    def _blank_secret_is_unset(cls, v: object) -> object:
        # Compose passes `KEY=` for unset keys: an empty secret means "not configured".
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("cors_origins", "trusted_proxies", mode="before")
    @classmethod
    def _split_lists(cls, v: object) -> object:
        return _split_csv(v)

    @field_validator("database_runtime_role", mode="before")
    @classmethod
    def _runtime_role(cls, v: object) -> object:
        if isinstance(v, str):
            v = v.strip()
            if not v:
                return None
            if not v.replace("_", "").isalnum():
                raise ValueError("DATABASE_RUNTIME_ROLE must be a plain role name")
        return v

    @field_validator("platform_mfa_required", mode="before")
    @classmethod
    def _blank_bool_is_unset(cls, v: object) -> object:
        # Compose passes `PLATFORM_MFA_REQUIRED=` when unset: empty means "use the default".
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("telephony_encryption_keys", "mfa_encryption_keys", mode="before")
    @classmethod
    def _split_keys(cls, v: object) -> object:
        if isinstance(v, str):
            return [k.strip() for k in v.split(",") if k.strip()]
        return v

    @field_validator("public_api_base_url")
    @classmethod
    def _strip_api_base(cls, v: str) -> str:
        if not v.startswith(("http://", "https://")):
            raise ValueError("PUBLIC_API_BASE_URL must be an absolute http(s) URL")
        return v.rstrip("/")

    @field_validator("web_base_url")
    @classmethod
    def _strip_web_base(cls, v: str) -> str:
        if not v.startswith(("http://", "https://")):
            raise ValueError("WEB_BASE_URL must be an absolute http(s) URL")
        return v.rstrip("/")

    @field_validator("database_url")
    @classmethod
    def _validate_db_url(cls, v: SecretStr) -> SecretStr:
        raw = v.get_secret_value()
        if not raw.startswith(("postgresql://", "postgresql+psycopg://", "postgres://")):
            raise ValueError("DATABASE_URL must be a PostgreSQL URL")
        return v

    @model_validator(mode="after")
    def _environment_rules(self) -> Settings:
        if self.app_env in (Environment.STAGING, Environment.PRODUCTION):
            if "*" in self.cors_origins:
                raise ValueError("Wildcard CORS origins are not allowed in staging/production")
            if any(o.startswith("http://") for o in self.cors_origins):
                raise ValueError("CORS origins must use https in staging/production")
            if not self.session_cookie_secure:
                raise ValueError("SESSION_COOKIE_SECURE must be true in staging/production")
            if not self.web_base_url.startswith("https://"):
                raise ValueError("WEB_BASE_URL must use https in staging/production")
            if self.dev_auto_login:
                raise ValueError("DEV_AUTO_LOGIN is not allowed in staging/production")
            if not self.rate_limit_enabled:
                raise ValueError("Rate limiting cannot be disabled in staging/production")
            if self.email_backend != "smtp":
                raise ValueError("EMAIL_BACKEND must be smtp in staging/production")
            if self.smtp_security == "none":
                raise ValueError("SMTP_SECURITY must be starttls or ssl in staging/production")
            if not self.telephony_encryption_keys:
                raise ValueError("TELEPHONY_ENCRYPTION_KEYS is required in staging/production")
            if not self.mfa_encryption_keys:
                raise ValueError("MFA_ENCRYPTION_KEYS is required in staging/production")
            if self.platform_mfa_required is False:
                raise ValueError("PLATFORM_MFA_REQUIRED cannot be false in staging/production")
            if not self.public_api_base_url.startswith("https://"):
                raise ValueError("PUBLIC_API_BASE_URL must use https in staging/production")
            if self.telephony_twilio_api_base != "https://api.twilio.com":
                raise ValueError(
                    "Provider API base overrides are not allowed in staging/production"
                )
        return self

    @property
    def is_production_like(self) -> bool:
        return self.app_env in (Environment.STAGING, Environment.PRODUCTION)

    @property
    def mfa_required_for_platform(self) -> bool:
        if self.platform_mfa_required is None:
            return self.is_production_like
        return self.platform_mfa_required

    @property
    def sqlalchemy_url(self) -> str:
        """Database URL normalised to the psycopg3 SQLAlchemy driver."""
        raw = self.database_url.get_secret_value()
        for prefix in ("postgresql+psycopg://", "postgresql://", "postgres://"):
            if raw.startswith(prefix):
                return "postgresql+psycopg://" + raw[len(prefix) :]
        return raw

    @property
    def docs_enabled(self) -> bool:
        """OpenAPI docs are exposed only in development and test."""
        return self.app_env in (Environment.DEVELOPMENT, Environment.TEST)


@lru_cache
def get_settings() -> Settings:
    return Settings()
