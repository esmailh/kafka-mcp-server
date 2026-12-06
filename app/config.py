"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_TOKEN_LENGTH = 16

Environment = Literal["development", "staging", "production", "test"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    """Runtime settings.

    Every value can be overridden with an environment variable of the same
    (case-insensitive) name, for example ``PORT=9000`` or ``MCP_API_TOKEN=...``.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    host: str = Field(default="0.0.0.0", min_length=1)
    port: int = Field(default=8000, ge=1, le=65535)
    environment: Environment = "development"
    log_level: LogLevel = "INFO"
    app_version: str = Field(default="0.1.0", min_length=1)
    server_name: str = Field(default="kafka-mcp-server", min_length=1)
    mcp_api_token: SecretStr | None = None

    @field_validator("mcp_api_token", mode="before")
    @classmethod
    def _normalize_token(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @field_validator("mcp_api_token")
    @classmethod
    def _validate_token_length(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < MIN_TOKEN_LENGTH:
            raise ValueError(f"MCP_API_TOKEN must be at least {MIN_TOKEN_LENGTH} characters long")
        return value

    @model_validator(mode="after")
    def _require_token_in_production(self) -> Settings:
        if self.environment == "production" and self.mcp_api_token is None:
            raise ValueError(
                "MCP_API_TOKEN is required when ENVIRONMENT=production. "
                "Set it to a strong random value or use a non-production environment."
            )
        return self

    @property
    def auth_enabled(self) -> bool:
        """Bearer authentication is enabled whenever a token is configured."""
        return self.mcp_api_token is not None

    def bearer_token(self) -> str | None:
        """Return the raw token for constant-time comparison.

        Keep the result local; never log or serialize it.
        """
        if self.mcp_api_token is None:
            return None
        return self.mcp_api_token.get_secret_value()


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings instance."""
    return Settings()
