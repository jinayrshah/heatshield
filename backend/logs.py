"""Structured JSON logs that never contain tokens, phone numbers or coordinates (A5).

Every record, including uvicorn's access log, passes through `redact` before it
is written, so a careless log line elsewhere cannot leak a secret.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone

_RULES: list[tuple[re.Pattern, str]] = [
    # The Telegram webhook path carries the webhook secret.
    (re.compile(r"(/api/telegram/webhook/)[^\s?\"']+"), r"\1***"),
    # Telegram bot token: <bot id>:<35 characters>.
    (re.compile(r"\d{6,}:[A-Za-z0-9_-]{20,}"), "***"),
    (re.compile(r"(?i)(bearer\s+)\S+"), r"\1***"),
    (re.compile(r"(?i)\b(token|secret|password|key)=[^&\s\"']+"), r"\1=***"),
    # Coordinates in query strings and as "lat, lon" pairs.
    (re.compile(r"(?i)\b(lat|lon|latitude|longitude)=[^&\s\"']+"), r"\1=***"),
    (re.compile(r"-?\d{1,3}\.\d+\s*,\s*-?\d{1,3}\.\d+"), "***"),
    # Phone numbers and chat ids: 9 to 15 digits, optional +.
    (re.compile(r"\+?\b\d{9,15}\b"), "***"),
]


def redact(text: str) -> str:
    for pattern, repl in _RULES:
        text = pattern.sub(repl, text)
    return text


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = ()
        if record.exc_info:
            # Keep the exception type only: messages and tracebacks can hold data.
            record.msg += f" [{record.exc_info[0].__name__}]" if record.exc_info[0] else ""
            record.exc_info = None
            record.exc_text = None
        return True


class JSONFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(
            {
                "time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="seconds"),
                "level": record.levelname.lower(),
                "logger": record.name,
                "msg": record.getMessage(),
            },
            ensure_ascii=False,
        )


def setup_logging(level: int = logging.INFO) -> logging.Handler:
    """Send every log record (ours and uvicorn's) through one redacting JSON handler."""
    handler = logging.StreamHandler()
    handler.setFormatter(JSONFormatter())
    handler.addFilter(RedactFilter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "apscheduler"):
        lg = logging.getLogger(name)
        lg.handlers = []
        lg.propagate = True
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    return handler
