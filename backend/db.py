"""Database models. SQLite by default; set DATABASE_URL for Postgres."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    inspect,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker
from sqlalchemy.pool import StaticPool


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        # One account per Telegram chat; empty means "not connected".
        Index(
            "uq_users_telegram_chat",
            "telegram_chat_id",
            unique=True,
            sqlite_where=text("telegram_chat_id != ''"),
            postgresql_where=text("telegram_chat_id != ''"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    name: Mapped[str] = mapped_column(String(80), default="")
    # Location is stored as a ~1 km cell, never as exact coordinates.
    area_label: Mapped[str] = mapped_column(String(160), default="")
    cell_lat: Mapped[float] = mapped_column(Float)
    cell_lon: Mapped[float] = mapped_column(Float)
    tz: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    workload: Mapped[str] = mapped_column(String(16), default="heavy")
    work_start: Mapped[int] = mapped_column(Integer, default=8)  # local hour, inclusive
    work_end: Mapped[int] = mapped_column(Integer, default=18)  # local hour, exclusive
    # Unacclimatised (stricter limits) up to and including this local date.
    new_to_heat_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    morning_alerts: Mapped[bool] = mapped_column(Boolean, default=True)
    peak_reminders: Mapped[bool] = mapped_column(Boolean, default=True)
    warm_night_alerts: Mapped[bool] = mapped_column(Boolean, default=True)
    telegram_link_code: Mapped[str] = mapped_column(String(32), default="", index=True)
    telegram_chat_id: Mapped[str] = mapped_column(String(32), default="")
    whatsapp_number: Mapped[str] = mapped_column(String(20), default="")
    # A5 / DPDP Act 2023: when the person agreed, and to which version of the privacy notice.
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    policy_version: Mapped[str] = mapped_column(String(16), default="")
    # Retention: accounts with no activity for 12 months are warned once, then deleted.
    last_active_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    inactivity_warned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # One-use code from the bot's /web command to open this account on another device.
    restore_hash: Mapped[str] = mapped_column(String(64), default="", server_default="")
    restore_expires: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    alerts: Mapped[list["Alert"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    push_subscriptions: Mapped[list["PushSubscription"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

    def acclimatised_on(self, day: date) -> bool:
        return self.new_to_heat_until is None or day > self.new_to_heat_until


class Alert(Base):
    __tablename__ = "alerts"
    # One alert of each kind per user per local day and slot: makes sending idempotent.
    __table_args__ = (UniqueConstraint("user_id", "kind", "local_date", "slot"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # morning | peak | warm_night | test
    local_date: Mapped[date] = mapped_column(Date)
    slot: Mapped[str] = mapped_column(String(32), default="")
    level: Mapped[str] = mapped_column(String(16), default="safe")
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    deliveries: Mapped[dict] = mapped_column(JSON, default=dict)  # channel -> "sent" | "failed: ..."
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped[User] = relationship(back_populates="alerts")


class PushSubscription(Base):
    """A browser's Web Push subscription (B2). The endpoint is a URL at the
    browser vendor's push service; the keys encrypt the message for that browser.
    Deleted with the account."""

    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(String(1024), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped[User] = relationship(back_populates="push_subscriptions")


class Conversation(Base):
    """Where a chat user is in a multi-step bot flow (sign-up, settings, ...).

    Holds no personal data beyond the chat id it is keyed on and the answers
    of an unfinished flow; it is deleted with the account (see delete_account)
    and expires after a while (backend.conversation.STATE_TTL).
    """

    __tablename__ = "conversations"
    __table_args__ = (UniqueConstraint("channel", "sender_id", name="uq_conversation_sender"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel: Mapped[str] = mapped_column(String(16))
    sender_id: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(32), default="")
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Station(Base):
    """A weather station whose observations are collected (work package A4)."""

    __tablename__ = "stations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # e.g. "iem:VABB"
    source: Mapped[str] = mapped_column(String(16))
    code: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(80))
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    ward: Mapped[str] = mapped_column(String(8), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Observation(Base):
    """One observed report, kept as received; doubtful values are flagged, never deleted."""

    __tablename__ = "observations"
    __table_args__ = (UniqueConstraint("station_id", "time_utc", name="uq_observation_station_time"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    station_id: Mapped[str] = mapped_column(ForeignKey("stations.id"), index=True)
    time_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    air_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    rh_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    wind_ms: Mapped[float | None] = mapped_column(Float, nullable=True)  # at the sensor height (10 m for METAR)
    solar_wm2: Mapped[float | None] = mapped_column(Float, nullable=True)
    pressure_hpa: Mapped[float | None] = mapped_column(Float, nullable=True)  # see docs/data for what each source reports
    flags: Mapped[str] = mapped_column(String(120), default="")  # comma-separated quality flags
    raw: Mapped[dict] = mapped_column(JSON, default=dict)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ForecastArchive(Base):
    """Forecasts as they were issued, to score them later against observations."""

    __tablename__ = "forecast_archive"
    __table_args__ = (
        UniqueConstraint("source", "cell_lat", "cell_lon", "issued_at", "valid_time", name="uq_forecast_archive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(32))  # "open-meteo" (live) or "open-meteo-historical"
    cell_lat: Mapped[float] = mapped_column(Float)
    cell_lon: Mapped[float] = mapped_column(Float)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # when we fetched it (see docs/data)
    valid_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    lead_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None when not known
    temperature_2m: Mapped[float | None] = mapped_column(Float, nullable=True)
    relative_humidity_2m: Mapped[float | None] = mapped_column(Float, nullable=True)
    surface_pressure: Mapped[float | None] = mapped_column(Float, nullable=True)
    wind_speed_10m: Mapped[float | None] = mapped_column(Float, nullable=True)
    shortwave_radiation: Mapped[float | None] = mapped_column(Float, nullable=True)
    direct_radiation: Mapped[float | None] = mapped_column(Float, nullable=True)


class Counter(Base):
    """Anonymous running totals for the public statistics page.

    Kept separately from alerts so the totals survive when a user deletes
    their data.
    """

    __tablename__ = "counters"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[int] = mapped_column(Integer, default=0)


class JobRun(Base):
    __tablename__ = "job_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job: Mapped[str] = mapped_column(String(32), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    detail: Mapped[str] = mapped_column(Text, default="")


def make_engine(url: str):
    if url.startswith("sqlite"):
        kwargs: dict = {"connect_args": {"check_same_thread": False}}
        if ":memory:" in url:
            kwargs["poolclass"] = StaticPool
        return create_engine(url, **kwargs)
    return create_engine(url, pool_pre_ping=True)


MIGRATIONS = Path(__file__).resolve().parent / "migrations"
# Databases made by create_all before migrations existed are adopted at the
# newest revision whose tables they already have (checked newest first).
BASELINES = [("0003", "conversations"), ("0002", "stations"), ("0001", "users")]


def migrate(engine) -> None:
    """Bring the database up to the newest migration (`alembic upgrade head`).

    A database created before migrations existed (it has tables but no
    alembic_version row) is stamped with the revision matching the tables it
    has (see BASELINES), and then upgraded.
    """
    from alembic import command
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        names = set(inspect(conn).get_table_names())
        if "alembic_version" not in names:
            for revision, table in BASELINES:
                if table in names:
                    command.stamp(cfg, revision)
                    break
        command.upgrade(cfg, "head")


def make_session_factory(url: str) -> sessionmaker[Session]:
    engine = make_engine(url)
    migrate(engine)
    return sessionmaker(engine, expire_on_commit=False)


def bump(session: Session, key: str, by: int = 1) -> None:
    row = session.get(Counter, key)
    if row is None:
        session.add(Counter(key=key, value=by))
    else:
        row.value += by
