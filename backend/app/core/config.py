"""Centralized, validated application configuration.

All runtime configuration comes from environment variables (optionally loaded
from a ``.env`` file). Settings are validated at startup so misconfiguration
fails fast instead of surfacing later as obscure runtime errors.
"""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, PostgresDsn, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy import URL

Environment = Literal["development", "test", "production"]
LogFormat = Literal["json", "console"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Backend-local .env first, then the monorepo root .env (when run from backend/).
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Application -------------------------------------------------------
    app_name: str = "MedSignal"
    app_tagline: str = "AI-Powered Clinical Intelligence & Early Warning"
    app_version: str = "0.1.0"
    environment: Environment = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"

    # --- Logging -----------------------------------------------------------
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: LogFormat = "console"

    # --- CORS --------------------------------------------------------------
    # Comma-separated list in the environment, e.g. "http://localhost:3000,http://127.0.0.1:3000"
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )

    # --- Database ----------------------------------------------------------
    # Either provide DATABASE_URL directly, or the individual POSTGRES_* parts.
    database_url_override: PostgresDsn | None = Field(default=None, alias="DATABASE_URL")
    postgres_user: str = "medsignal"
    postgres_password: SecretStr | None = None
    postgres_host: str = "localhost"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = "medsignal"
    db_pool_size: int = Field(default=5, ge=1)
    db_max_overflow: int = Field(default=10, ge=0)
    db_echo: bool = False

    # --- Virtual hospital FHIR feed (local, synthetic only) ---------------------
    # Base URL of the local HAPI FHIR R4 server (in Docker: http://fhir:8080/fhir).
    fhir_base_url: str = "http://localhost:8090/fhir"
    # Logical identity of that server. Part of every resource's source identity, so the
    # same server reached through different URLs (Docker vs host) is not duplicated.
    fhir_source_system: str = "urn:medsignal:virtual-hospital:hapi-local"
    # Short slug used in normalized provenance columns (source_table etc.).
    fhir_source_key: str = Field(default="vh-local", pattern=r"^[a-z0-9-]{1,24}$")
    # Optional bearer token (the bundled local HAPI server needs none). Never logged.
    fhir_auth_token: SecretStr | None = None
    fhir_timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    fhir_max_retries: int = Field(default=3, ge=0, le=10)
    fhir_retry_backoff_seconds: float = Field(default=0.5, ge=0, le=30)
    fhir_page_size: int = Field(default=100, ge=1, le=500)
    fhir_max_pages_per_sync: int = Field(default=200, ge=1)
    # Re-read this much before the cursor to catch late-committed writes (idempotent).
    fhir_cursor_overlap_seconds: int = Field(default=60, ge=0, le=3600)
    # Effective times further than this in the future (vs. receipt) are quarantined.
    fhir_future_tolerance_seconds: int = Field(default=300, ge=0, le=86400)

    # --- AI assistant (optional LLM provider; see docs/AI_ASSISTANT_GUIDE.md) ----------
    # "none" (default): no provider; the assistant returns retrieved evidence only.
    ai_provider: Literal["none", "openai_compatible"] = "none"
    # Base URL of an OpenAI-compatible API, e.g. https://api.example.com/v1, or
    # http://localhost:11434/v1 for a local server. Requests go to {base}/chat/completions.
    ai_base_url: str | None = None
    ai_model: str | None = None
    # Server-side only; never logged, returned or sent to the browser.
    ai_api_key: SecretStr | None = None
    # "external": only synthetic Virtual Hospital context may be sent (default policy).
    # "local": the base URL must be a loopback address (verified; otherwise unavailable).
    ai_provider_locality: Literal["external", "local"] = "external"
    # Explicit opt-in: allow MIMIC-derived context to reach a *verified local* provider.
    # Never applies to external providers.
    ai_allow_local_mimic: bool = False
    ai_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    ai_max_output_tokens: int = Field(default=1200, ge=200, le=4000)
    # Request a JSON object response (response_format); disable for servers without it.
    ai_json_mode: bool = True

    @field_validator("ai_base_url", "ai_model", mode="before")
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("ai_api_key", mode="before")
    @classmethod
    def _blank_key_is_unset(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("database_url_override", mode="before")
    @classmethod
    def _blank_database_url_is_unset(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def _validate_settings(self) -> "Settings":
        if self.database_url_override is None and not self.postgres_password:
            raise ValueError(
                "Database credentials are not configured: set DATABASE_URL or POSTGRES_PASSWORD."
            )
        if self.environment == "production":
            if self.debug:
                raise ValueError("DEBUG must be false in production.")
            if "*" in self.cors_origins:
                raise ValueError("Wildcard CORS origins are not allowed in production.")
        return self

    @property
    def database_url(self) -> str:
        """SQLAlchemy URL using the psycopg (v3) driver.

        A plain property (not a computed field) so it never appears in repr/model_dump.
        """
        if self.database_url_override is not None:
            url = str(self.database_url_override)
        else:
            password = self.postgres_password.get_secret_value() if self.postgres_password else ""
            # URL.create percent-encodes credentials containing reserved characters.
            url = URL.create(
                drivername="postgresql+psycopg",
                username=self.postgres_user,
                password=password,
                host=self.postgres_host,
                port=self.postgres_port,
                database=self.postgres_db,
            ).render_as_string(hide_password=False)
        # Normalise to the psycopg3 driver regardless of how the URL was supplied.
        for prefix in ("postgresql+psycopg2://", "postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix) :]
        return url

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance (use as a FastAPI dependency or directly)."""
    return Settings()
