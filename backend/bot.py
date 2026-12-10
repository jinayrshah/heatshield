"""Telegram adapter for the chat core in `backend.conversation`.

Production receives updates by webhook (`POST /api/telegram/webhook/{secret}`
in `backend.main`). For local development, or to set the webhook up:

    python -m backend.bot poll                       # long-poll getUpdates
    python -m backend.bot set-webhook https://example.org
    python -m backend.bot delete-webhook

Plain HTTPS calls, no bot library. The token is never logged or put in an
error message, and neither are chat ids or locations.
"""

from __future__ import annotations

import logging
import sys
import time
from typing import Protocol

import requests

from .conversation import Conversation, Incoming, Reply

log = logging.getLogger("heatshield.bot")
API = "https://api.telegram.org/bot{token}/{method}"


class TelegramError(RuntimeError):
    pass


class Sender(Protocol):
    def call(self, method: str, payload: dict) -> dict: ...


class TelegramAPI:
    def __init__(self, token: str, timeout: float = 15.0):
        self.token = token
        self.timeout = timeout

    def call(self, method: str, payload: dict, timeout: float | None = None) -> dict:
        try:
            resp = requests.post(API.format(token=self.token, method=method), json=payload, timeout=timeout or self.timeout)
            body = resp.json()
        except (requests.RequestException, ValueError) as exc:
            # The URL holds the token, so never include the exception text.
            raise TelegramError(f"{method} failed ({type(exc).__name__})") from None
        if not body.get("ok"):
            raise TelegramError(f"{method} rejected (HTTP {resp.status_code}): {body.get('description', '')[:200]}")
        return body.get("result") or {}


def parse_update(update: dict) -> tuple[Incoming, str | None] | None:
    """An Incoming for the core, plus the callback id to acknowledge (if any).

    Only private chats are handled: alerts are personal.
    """
    cb = update.get("callback_query")
    if cb:
        chat = (cb.get("message") or {}).get("chat") or {}
        if chat.get("type") != "private" or not cb.get("data"):
            return None
        return Incoming("telegram", str(chat["id"]), button=cb["data"]), cb.get("id")
    msg = update.get("message")
    if not msg:
        return None
    chat = msg.get("chat") or {}
    if chat.get("type") != "private":
        return None
    sender = str(chat["id"])
    if "location" in msg:
        loc = msg["location"]
        return Incoming("telegram", sender, location=(float(loc["latitude"]), float(loc["longitude"]))), None
    if "text" in msg:
        return Incoming("telegram", sender, text=msg["text"][:500]), None
    return Incoming("telegram", sender, text=""), None


def reply_payload(chat_id: str, reply: Reply) -> dict:
    payload: dict = {"chat_id": chat_id, "text": reply.text}
    if reply.buttons:
        payload["reply_markup"] = {
            "inline_keyboard": [[{"text": b.label, "callback_data": b.id} for b in row] for row in reply.buttons]
        }
    elif reply.ask_location:
        payload["reply_markup"] = {
            "keyboard": [[{"text": "Share my location", "request_location": True}]],
            "resize_keyboard": True,
            "one_time_keyboard": True,
        }
    else:
        payload["reply_markup"] = {"remove_keyboard": True}
    return payload


def handle_update(conversation: Conversation, api: Sender, update: dict) -> int:
    """Process one Telegram update; returns the number of messages sent."""
    parsed = parse_update(update)
    if parsed is None:
        return 0
    incoming, callback_id = parsed
    if callback_id:
        try:
            api.call("answerCallbackQuery", {"callback_query_id": callback_id})
        except TelegramError:
            pass  # only stops the button spinner; not worth failing over
    replies = conversation.handle(incoming)
    for reply in replies:
        api.call("sendMessage", reply_payload(incoming.sender_id, reply))
    return len(replies)


COMMANDS = [
    ("now", "Heat risk this hour"),
    ("today", "Today's work and rest times"),
    ("outlook", "The next 7 days"),
    ("plan", "Best time for a job"),
    ("unwell", "Someone feels ill in the heat"),
    ("settings", "Place, work, hours, alerts"),
    ("web", "Open your account on the website"),
    ("pause", "Stop alerts for now"),
    ("resume", "Start alerts again"),
    ("stop", "Delete all your data"),
    ("help", "What I can do"),
]


def set_webhook(api: TelegramAPI, base_url: str, secret: str) -> None:
    url = base_url.rstrip("/") + f"/api/telegram/webhook/{secret}"
    api.call(
        "setWebhook",
        {"url": url, "secret_token": secret, "allowed_updates": ["message", "callback_query"], "drop_pending_updates": True},
    )
    api.call("setMyCommands", {"commands": [{"command": c, "description": d} for c, d in COMMANDS]})


def poll(conversation: Conversation, api: TelegramAPI) -> None:
    """Long-poll getUpdates and feed the same handler as the webhook."""
    api.call("deleteWebhook", {})
    offset = 0
    print("Polling Telegram. Press Ctrl+C to stop.")
    while True:
        try:
            updates = api.call("getUpdates", {"offset": offset, "timeout": 50}, timeout=60)
        except TelegramError as exc:
            log.warning("%s", exc)
            time.sleep(5)
            continue
        for update in updates:
            offset = update["update_id"] + 1
            try:
                handle_update(conversation, api, update)
            except Exception as exc:
                # Only the type: error text can contain chat ids or locations.
                log.error("could not handle a Telegram update: %s", type(exc).__name__)


def main(argv: list[str]) -> int:
    from .config import get_settings
    from .main import State

    settings = get_settings()
    if not settings.telegram_bot_token:
        print("Set TELEGRAM_BOT_TOKEN first (see .env.example).")
        return 2
    api = TelegramAPI(settings.telegram_bot_token)
    cmd = argv[0] if argv else ""
    if cmd == "poll":
        logging.basicConfig(level=logging.INFO)
        poll(State(settings).conversation, api)
        return 0
    if cmd == "set-webhook" and len(argv) == 2:
        if not settings.telegram_webhook_secret:
            print("Set TELEGRAM_WEBHOOK_SECRET first (see .env.example).")
            return 2
        set_webhook(api, argv[1], settings.telegram_webhook_secret)
        print("Webhook set.")
        return 0
    if cmd == "delete-webhook":
        api.call("deleteWebhook", {})
        print("Webhook removed.")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
