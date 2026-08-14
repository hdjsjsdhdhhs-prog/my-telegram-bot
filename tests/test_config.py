"""Regression tests for environment-backed configuration."""

from pytest import MonkeyPatch

from app.core.config import Settings


def test_admin_ids_accept_comma_separated_environment_value(monkeypatch: MonkeyPatch) -> None:
    """Operator-friendly comma-separated IDs bypass JSON decoding."""
    monkeypatch.setenv("ADMIN_IDS", "123, 456")

    assert Settings().admin_ids == (123, 456)


def test_channel_id_normalizes_numeric_environment_value(monkeypatch: MonkeyPatch) -> None:
    """Numeric channel IDs become integers for Telegram API calls."""
    monkeypatch.setenv("CHANNEL_ID", "-100123")

    assert Settings().channel_id == -100123


def test_runtime_token_validation_never_echoes_invalid_secret() -> None:
    """Startup rejects malformed tokens through a generic, non-sensitive message."""
    configured = Settings(bot_token="sensitive-but-invalid")

    errors = configured.runtime_errors()

    assert errors == ("BOT_TOKEN format is invalid",)
    assert configured.bot_token not in str(errors)
