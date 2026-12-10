"""A5: logs are JSON and never contain tokens, phone numbers or coordinates."""

import io
import json
import logging

from backend.logs import JSONFormatter, RedactFilter, redact

BOT_TOKEN = "7123456789:AAHk3x9Zq_abcdefghijklmnopqrstuvwxy"


def test_redact_removes_secrets_numbers_and_coordinates():
    lines = [
        f"POST /api/telegram/webhook/9f2c1d8e7a6b HTTP/1.1 200",
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage failed",
        "Authorization: Bearer abc.def-123",
        "GET /api/forecast?lat=19.0876&lon=72.8867&workload=heavy HTTP/1.1",
        "user at 19.07, 72.88 asked",
        "sent to +919812345678 and chat 7715442284",
        "url ...?key=579b464db66ec23&format=json",
    ]
    out = "\n".join(redact(l) for l in lines)
    for secret in ("9f2c1d8e7a6b", BOT_TOKEN, "abc.def-123", "19.0876", "72.8867", "19.07", "72.88",
                   "9812345678", "7715442284", "579b464db66ec23"):
        assert secret not in out, secret
    assert "workload=heavy" in out  # harmless parts stay readable


def test_log_lines_are_json_and_redacted_including_exceptions():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JSONFormatter())
    handler.addFilter(RedactFilter())
    log = logging.getLogger("heatshield.test-logs")
    log.addHandler(handler)
    log.propagate = False
    try:
        log.warning("send to %s failed for token %s", "+919812345678", BOT_TOKEN)
        try:
            raise ValueError(f"chat 7715442284 at 19.07, 72.88")
        except ValueError:
            log.exception("update failed")
    finally:
        log.removeHandler(handler)
    lines = [json.loads(l) for l in stream.getvalue().splitlines()]
    assert [l["level"] for l in lines] == ["warning", "error"]
    text = stream.getvalue()
    for secret in ("9812345678", BOT_TOKEN, "7715442284", "19.07"):
        assert secret not in text
    assert "ValueError" in lines[1]["msg"] and "Traceback" not in text
