"""Migrations: the schema they build must equal the models, on SQLite and Postgres."""

from __future__ import annotations

import os

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, select, text

from backend.db import Base, Counter, make_engine, make_session_factory, migrate

POSTGRES_URL = os.environ.get("HEATSHIELD_TEST_POSTGRES_URL", "")


def _diff(engine) -> list:
    with engine.connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"compare_type": True})
        return compare_metadata(ctx, Base.metadata)


def test_migrated_sqlite_schema_matches_models():
    engine = make_engine("sqlite:///:memory:")
    migrate(engine)
    assert _diff(engine) == []
    assert "alembic_version" in inspect(engine).get_table_names()


def test_migrate_twice_is_a_no_op():
    engine = make_engine("sqlite:///:memory:")
    migrate(engine)
    migrate(engine)
    with engine.connect() as conn:
        assert conn.scalar(text("select count(*) from alembic_version")) == 1


def test_database_made_before_migrations_is_adopted_and_keeps_rows(tmp_path):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    legacy = make_engine(url)
    # How databases were made before migrations: only the tables of revision 0001.
    first = [Base.metadata.tables[t] for t in ("users", "alerts", "counters", "job_runs")]
    Base.metadata.create_all(legacy, tables=first)
    with legacy.begin() as conn:
        conn.execute(Counter.__table__.insert().values(key="alerts_sent", value=7))
    legacy.dispose()

    sessions = make_session_factory(url)
    with sessions() as session:
        assert session.scalar(select(Counter.value).where(Counter.key == "alerts_sent")) == 7
    assert _diff(sessions.kw["bind"]) == []


def test_database_made_with_collector_tables_is_adopted_at_0002(tmp_path):
    url = f"sqlite:///{tmp_path / 'a4.db'}"
    legacy = make_engine(url)
    Base.metadata.create_all(legacy)  # includes stations, observations, forecast_archive
    legacy.dispose()
    sessions = make_session_factory(url)
    engine = sessions.kw["bind"]
    assert _diff(engine) == []
    with engine.connect() as conn:
        assert conn.scalar(text("select version_num from alembic_version")) == "0002"


@pytest.mark.skipif(not POSTGRES_URL, reason="set HEATSHIELD_TEST_POSTGRES_URL to an empty Postgres database")
def test_migrated_postgres_schema_matches_models():
    engine = make_engine(POSTGRES_URL)
    with engine.begin() as conn:
        conn.execute(text("drop schema public cascade"))
        conn.execute(text("create schema public"))
    migrate(engine)
    assert _diff(engine) == []
    sessions = make_session_factory(POSTGRES_URL)  # a restart: nothing to do, rows kept
    with sessions() as session:
        session.add(Counter(key="restart_check", value=1))
        session.commit()
    sessions = make_session_factory(POSTGRES_URL)
    with sessions() as session:
        assert session.get(Counter, "restart_check").value == 1
    engine.dispose()
