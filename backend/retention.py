"""Data retention (A5), run once a day.

- Alerts older than 90 days are deleted (anonymous totals in `counters` stay).
- An account with no activity for 12 months gets one warning on its channels;
  if there is still no activity 30 days later, it is deleted with everything
  linked to it (accounts.delete_account).

Activity means the person did something: used the website while signed in,
or wrote to the bot. Receiving alerts does not count.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from . import accounts
from .db import Alert, JobRun, User
from .messaging import Channel, dispatch

log = logging.getLogger("heatshield.retention")

ALERT_DAYS = 90
INACTIVE_DAYS = 365
GRACE_DAYS = 30

WARNING_TITLE = "Do you still want HeatShield alerts?"
WARNING_BODY = (
    "You have not used HeatShield for a year. To keep your account, open the website "
    "or send any message to the bot in the next 30 days. If not, we will delete your "
    "account and everything stored with it."
)


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def run_retention(sessions: sessionmaker[Session], channels: list[Channel], now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    result = {"alerts_deleted": 0, "warned": 0, "deleted": 0}
    with sessions() as session:
        try:
            gone = session.execute(delete(Alert).where(Alert.created_at < now - timedelta(days=ALERT_DAYS)))
            result["alerts_deleted"] = gone.rowcount or 0
            session.commit()

            for user in list(session.scalars(select(User))):
                last = _aware(user.last_active_at) or _aware(user.created_at)
                warned = _aware(user.inactivity_warned_at)
                if last is None or now - last < timedelta(days=INACTIVE_DAYS):
                    continue
                if warned is None:
                    today = now.astimezone(ZoneInfo(user.tz)).date()
                    dispatch(session, channels, user, "notice", today, "inactive", "safe", WARNING_TITLE, WARNING_BODY)
                    user.inactivity_warned_at = now
                    session.commit()
                    result["warned"] += 1
                elif now - warned >= timedelta(days=GRACE_DAYS):
                    accounts.delete_account(session, user)
                    result["deleted"] += 1
            ok, detail = True, str(result)
        except Exception as exc:  # record the failure; the next day tries again
            session.rollback()
            ok, detail = False, type(exc).__name__
            log.error("retention failed: %s", detail)
        session.add(JobRun(job="retention", started_at=now, ok=ok, detail=detail))
        session.commit()
    return result
