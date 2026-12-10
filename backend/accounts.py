"""Account helpers shared by the web API and the chat bots."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete
from sqlalchemy.orm import Session

from . import wards
from .db import Conversation, User
from .weather import LocationForecast

NEW_TO_HEAT_DAYS = 14
# Version of the privacy notice (web/src/pages/Privacy.tsx and the bot's PRIVACY
# text). Change it whenever either text changes, so stored consent says which one
# the person agreed to.
POLICY_VERSION = "2026-12-10"


def record_consent(user: User, now: datetime) -> None:
    user.consent_at = now
    user.policy_version = POLICY_VERSION
    user.last_active_at = now


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_user(**fields) -> tuple[User, str]:
    """A user with a fresh web token (returned once; only its hash is stored)."""
    token = secrets.token_urlsafe(32)
    user = User(token_hash=hash_token(token), cell_lat=0.0, cell_lon=0.0, **fields)
    return user, token


def apply_location(user: User, fc: LocationForecast, label: str | None) -> None:
    """Store the forecast cell (about 1 km), never the exact point."""
    user.cell_lat, user.cell_lon, user.tz = fc.lat, fc.lon, fc.tz
    if label is not None:
        user.area_label = label.strip()
    if not user.area_label:
        ward = wards.ward_at(fc.lat, fc.lon)
        user.area_label = f"{ward['areas']} ({ward['ward']} ward)" if ward else f"{fc.lat:.2f}, {fc.lon:.2f}"


def set_new_to_heat(user: User, new: bool) -> None:
    today = datetime.now(ZoneInfo(user.tz)).date()
    if new and user.acclimatised_on(today):
        user.new_to_heat_until = today + timedelta(days=NEW_TO_HEAT_DAYS - 1)  # including today
    elif not new:
        user.new_to_heat_until = None


def delete_account(session: Session, user: User) -> None:
    """Delete the account, its alerts, and any chat conversation state."""
    senders = [("telegram", user.telegram_chat_id), ("whatsapp", user.whatsapp_number)]
    for channel, sender in senders:
        if sender:
            session.execute(delete(Conversation).where(Conversation.channel == channel, Conversation.sender_id == sender))
    session.delete(user)
    session.commit()
