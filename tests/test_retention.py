"""A5 data retention: old alerts go, inactive accounts are warned once, then deleted."""

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from backend import accounts
from backend.db import Alert, Counter, JobRun, User, make_session_factory
from backend.retention import run_retention

@pytest.fixture
def sessions():
    return make_session_factory("sqlite:///:memory:")


NOW = datetime(2027, 12, 10, 3, 0, tzinfo=timezone.utc)


class Recorder:
    name = "web"

    def __init__(self):
        self.sent = []

    def ready_for(self, user):
        return True

    def send(self, user, title, body):
        self.sent.append((user.id, title))


def make_user(session, last_active):
    user, _ = accounts.new_user(workload="heavy", work_start=8, work_end=18)
    user.cell_lat, user.cell_lon = 19.07, 72.88
    user.created_at = last_active
    user.last_active_at = last_active
    session.add(user)
    session.commit()
    return user


def test_alerts_older_than_90_days_are_deleted(sessions):
    with sessions() as s:
        u = make_user(s, NOW)
        for days, slot in ((91, "old"), (89, "new")):
            s.add(Alert(user_id=u.id, kind="morning", local_date=date(2027, 1, 1), slot=slot, title="t", body="b",
                        created_at=NOW - timedelta(days=days)))
        s.add(Counter(key="alerts.morning", value=2))
        s.commit()
    result = run_retention(sessions, [], now=NOW)
    assert result["alerts_deleted"] == 1
    with sessions() as s:
        assert [a.slot for a in s.scalars(select(Alert))] == ["new"]
        assert s.scalar(select(Counter.value).where(Counter.key == "alerts.morning")) == 2  # totals stay
        assert s.scalar(select(JobRun).where(JobRun.job == "retention")).ok


def test_inactive_account_is_warned_once_then_deleted_after_30_days(sessions):
    ch = Recorder()
    with sessions() as s:
        active = make_user(s, NOW - timedelta(days=100)).id
        idle = make_user(s, NOW - timedelta(days=366)).id
    assert run_retention(sessions, [ch], now=NOW)["warned"] == 1
    assert [uid for uid, _ in ch.sent] == [idle]
    # Next day: no second warning, not deleted yet.
    r = run_retention(sessions, [ch], now=NOW + timedelta(days=1))
    assert (r["warned"], r["deleted"], len(ch.sent)) == (0, 0, 1)
    r = run_retention(sessions, [ch], now=NOW + timedelta(days=30))
    assert r["deleted"] == 1
    with sessions() as s:
        assert [u.id for u in s.scalars(select(User))] == [active]
        assert s.scalar(select(func.count(Alert.id))) == 0  # the warning went with the account


def test_activity_after_the_warning_keeps_the_account(sessions):
    ch = Recorder()
    with sessions() as s:
        uid = make_user(s, NOW - timedelta(days=400)).id
    run_retention(sessions, [ch], now=NOW)
    with sessions() as s:  # the person comes back (what current_user / the bot do)
        u = s.get(User, uid)
        u.last_active_at, u.inactivity_warned_at = NOW + timedelta(days=5), None
        s.commit()
    assert run_retention(sessions, [ch], now=NOW + timedelta(days=40))["deleted"] == 0
    with sessions() as s:
        assert s.get(User, uid) is not None
