"""Keeps secrets (authkeys, cookies) out of every log line."""

from __future__ import annotations

import logging
import re

_SECRET_PATTERNS = [
    re.compile(r"(authkey=)[^&\s\"']+", re.IGNORECASE),
    re.compile(r"(\"authkey\"\s*:\s*\")[^\"]+", re.IGNORECASE),
    re.compile(
        r"((?:ltoken|ltuid|ltmid|cookie_token|account_id|account_mid|stoken|mid)(?:_v2)?=)"
        r"[^;&\s\"']+",
        re.IGNORECASE,
    ),
    re.compile(
        r"(\"(?:ltoken|cookie_token|stoken|password|authkey)(?:_v2)?\"\s*:\s*\")[^\"]+",
        re.IGNORECASE,
    ),
]


def redact(text: str) -> str:
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(r"\1***", text)
    return text


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        cleaned = redact(message)
        if cleaned != message:
            record.msg = cleaned
            record.args = None
        if record.exc_info and record.exc_info[1] is not None:
            exc = record.exc_info[1]
            text = redact(str(exc))
            if text != str(exc):
                # Drop the traceback: it may hold the secret in frame locals or messages.
                record.exc_info = None
                record.exc_text = None
                record.msg = f"{record.msg} [exception redacted: {type(exc).__name__}: {text}]"
        return True


_FILTER = RedactingFilter()
_LOGGERS = ("", "uvicorn", "uvicorn.error", "uvicorn.access", "fastapi", "httpx", "httpcore")


def install_log_redaction() -> None:
    """Attach the filter to every logger and handler we know about.

    httpx logs full request URLs at INFO, so it's also capped at WARNING.
    """
    for name in _LOGGERS:
        logger = logging.getLogger(name)
        if _FILTER not in logger.filters:
            logger.addFilter(_FILTER)
        for handler in logger.handlers:
            if _FILTER not in handler.filters:
                handler.addFilter(_FILTER)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
