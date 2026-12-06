"""Configuration parsing and validation tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.config import MIN_TOKEN_LENGTH, Settings
from tests.conftest import TEST_TOKEN, build_settings


def test_defaults_are_development_friendly() -> None:
    settings = build_settings()

    assert settings.host == "0.0.0.0"
    assert settings.port == 8000
    assert settings.environment == "development"
    assert settings.log_level == "INFO"
    assert settings.app_version == "0.1.0"
    assert settings.server_name == "kafka-mcp-server"
    assert settings.mcp_api_token is None
    assert settings.auth_enabled is False


def test_environment_variables_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PORT", "9090")
    monkeypatch.setenv("HOST", "127.0.0.1")
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("MCP_API_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("APP_VERSION", "1.2.3")

    settings = Settings(_env_file=None)

    assert settings.port == 9090
    assert settings.host == "127.0.0.1"
    assert settings.environment == "staging"
    assert settings.log_level == "DEBUG"
    assert settings.app_version == "1.2.3"
    assert settings.auth_enabled is True


def test_production_requires_a_token() -> None:
    with pytest.raises(ValidationError, match="MCP_API_TOKEN is required"):
        build_settings(environment="production", mcp_api_token=None)


def test_production_accepts_a_token() -> None:
    settings = build_settings(environment="production", mcp_api_token=TEST_TOKEN)
    assert settings.auth_enabled is True


def test_short_token_is_rejected() -> None:
    with pytest.raises(ValidationError, match="at least"):
        build_settings(mcp_api_token="x" * (MIN_TOKEN_LENGTH - 1))


def test_blank_token_is_treated_as_missing() -> None:
    settings = build_settings(mcp_api_token="   ")
    assert settings.mcp_api_token is None
    assert settings.auth_enabled is False


@pytest.mark.parametrize("port", [0, 65536, -1])
def test_invalid_port_is_rejected(port: int) -> None:
    with pytest.raises(ValidationError):
        build_settings(port=port)


def test_invalid_log_level_is_rejected() -> None:
    with pytest.raises(ValidationError):
        build_settings(log_level="LOUD")


def test_token_is_not_exposed_by_repr() -> None:
    settings = build_settings(mcp_api_token=TEST_TOKEN)

    assert TEST_TOKEN not in repr(settings)
    assert settings.bearer_token() == TEST_TOKEN
