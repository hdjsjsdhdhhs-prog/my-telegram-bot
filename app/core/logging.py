"""Structured logging configuration."""

import logging
import re
import sys

import structlog
from structlog.typing import EventDict, Processor, WrappedLogger

from app.core.config import Settings

_BOT_TOKEN = re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{20,}\b")
_URL_CREDENTIALS = re.compile(
    r"([A-Za-z][A-Za-z0-9+.-]*://)([^\s/:@]+):([^\s/@]+)@"
)
_INIT_DATA = re.compile(r"(?i)\binit_?data(?:=|%3D)[^\s\"']+")
_SENSITIVE_KEYS = frozenset(
    {
        "authorization",
        "bot_token",
        "database_url",
        "init_data",
        "initdata",
        "password",
        "private_key",
        "redis_url",
        "secret",
        "token",
    }
)
_REDACTED = "[REDACTED]"


class SensitiveDataRedactor:
    """Remove configured secrets and credential-shaped values from log events."""

    def __init__(self, settings: Settings) -> None:
        self._configured_secrets = tuple(
            value
            for value in (settings.bot_token, settings.database_url, settings.redis_url)
            if value
        )

    def __call__(
        self,
        _logger: WrappedLogger,
        _method_name: str,
        event_dict: EventDict,
    ) -> EventDict:
        """Sanitize a rendered structlog event recursively."""
        return {
            key: (
                _REDACTED
                if key.lower().replace("-", "_") in _SENSITIVE_KEYS
                else self._redact_value(value)
            )
            for key, value in event_dict.items()
        }

    def _redact_value(self, value: object) -> object:
        if isinstance(value, str):
            sanitized = value
            for secret in self._configured_secrets:
                sanitized = sanitized.replace(secret, _REDACTED)
            sanitized = _BOT_TOKEN.sub(_REDACTED, sanitized)
            sanitized = _URL_CREDENTIALS.sub(r"\1[REDACTED]@", sanitized)
            return _INIT_DATA.sub("initData=[REDACTED]", sanitized)
        if isinstance(value, dict):
            return {
                key: (
                    _REDACTED
                    if isinstance(key, str)
                    and key.lower().replace("-", "_") in _SENSITIVE_KEYS
                    else self._redact_value(item)
                )
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [self._redact_value(item) for item in value]
        if isinstance(value, tuple):
            return tuple(self._redact_value(item) for item in value)
        return value


def configure_logging(settings: Settings) -> None:
    """Configure stdlib and structlog output once at process startup."""
    logging.basicConfig(
        format="%(message)s",
        level=getattr(logging, settings.log_level),
        stream=sys.stdout,
        force=True,
    )
    renderer: Processor = (
        structlog.processors.JSONRenderer()
        if settings.log_json
        else structlog.dev.ConsoleRenderer()
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            SensitiveDataRedactor(settings),
            renderer,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
