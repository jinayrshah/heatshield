"""Station and forecast collection, from saved real responses. No network."""

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import func, select

from backend import collect
from backend.db import ForecastArchive, JobRun, Observation, Station, make_session_factory

FIX = Path(__file__).parent / "fixtures"
IEM_CSV = (FIX / "iem_vabb_2026-11-29.csv").read_text()
HIST = json.loads((FIX / "openmeteo_historical_forecast_2026-11-29.json").read_text())
CELLS = [(19.1, 72.86), (18.9, 72.82)]


@pytest.fixture
def sessions():
    return make_session_factory("sqlite:///:memory:")


def count(sessions, model) -> int:
    with sessions() as s:
        return s.scalar(select(func.count()).select_from(model))


# ---------------------------------------------------------------- parsing


def test_parse_iem_csv_converts_units_and_keeps_raw():
    rows = collect.parse_iem_csv(IEM_CSV)
    assert len(rows) == 48  # METAR every 30 minutes for one UTC day
    first, noon = rows[0], rows[14]
    assert first["time_utc"] == datetime(2026, 11, 29, 0, 0, tzinfo=timezone.utc)
    assert (first["air_c"], first["rh_pct"], first["wind_ms"]) == (26.0, 47.58, 0.0)
    assert noon["time_utc"].hour == 7 and noon["air_c"] == 33.0
    assert noon["wind_ms"] == pytest.approx(3 * 0.514444, abs=0.01)
    assert first["pressure_hpa"] == pytest.approx(29.94 * 33.8639, abs=0.1)
    assert first["raw"]["mslp"] == "M" and first["raw"]["station"] == "VABB"


def test_parse_iem_missing_values_become_none():
    text = "station,valid,lon,lat,tmpc,dwpc,relh,drct,sknt,alti,mslp\nVABB,2026-11-29 00:00,72.8585,19.1005,M,M,M,M,M,M,M\n"
    [row] = collect.parse_iem_csv(text)
    assert row["air_c"] is None and row["wind_ms"] is None and row["pressure_hpa"] is None


def test_parse_open_meteo_historical_payload():
    rows = collect.parse_open_meteo(HIST, CELLS)
    assert len(rows) == 48
    assert rows[0]["cell"] == CELLS[0] and rows[24]["cell"] == CELLS[1]
    assert rows[0]["valid_time"] == datetime(2026, 11, 28, 18, 30, tzinfo=timezone.utc)  # local midnight
    assert rows[12]["temperature_2m"] == 32.8 and rows[12]["wind_speed_10m"] == 1.54
    with pytest.raises(ValueError):
        collect.parse_open_meteo(HIST, CELLS[:1])


# ---------------------------------------------------------------- quality


def obs(minutes, air=30.0, rh=60.0, wind=2.0):
    t0 = datetime(2026, 11, 29, tzinfo=timezone.utc)
    return {"time_utc": t0 + timedelta(minutes=minutes), "air_c": air, "rh_pct": rh, "wind_ms": wind}


def test_quality_flags_range_step_gap_and_stuck():
    series = [obs(0), obs(60, air=37.5), obs(120, rh=120.0), obs(360)]
    collect.quality_flags(series)
    assert series[0]["flags"] == []
    assert series[1]["flags"] == ["step:air_c"]
    assert series[2]["flags"] == ["range:rh_pct", "step:air_c"]  # back down from 37.5
    assert series[3]["flags"] == ["gap_before"]

    stuck = [obs(60 * h) for h in range(7)]
    collect.quality_flags(stuck)
    assert all("stuck" in o["flags"] for o in stuck)
    varied = [obs(60 * h, air=30 + h % 2) for h in range(7)]
    collect.quality_flags(varied)
    assert not any("stuck" in o["flags"] for o in varied)


def test_the_real_day_has_no_flags():
    rows = collect.parse_iem_csv(IEM_CSV)
    collect.quality_flags(rows)
    assert [r["flags"] for r in rows if r["flags"]] == []


# ------------------------------------------------------------ storing, runs


def test_run_stores_observations_and_forecast_once(sessions, settings):
    now = datetime(2026, 11, 29, 6, 10, tzinfo=timezone.utc)
    calls = []

    def iem(code, start, end):
        calls.append((code, start, end))
        return IEM_CSV

    def om(cells, historical=None):
        assert historical is None
        return HIST[: len(cells)]

    r1 = collect.run_collect(sessions, settings, now=now, iem=iem, open_meteo=om)
    assert r1["collect:iem:VABB"] == "48 new of 48"
    assert calls == [("VABB", date(2026, 11, 28), date(2026, 11, 30))]
    r2 = collect.run_collect(sessions, settings, now=now, iem=iem, open_meteo=om)
    assert r2["collect:iem:VABB"] == "0 new of 48"  # de-duplicated
    assert count(sessions, Observation) == 48

    with sessions() as s:
        st = s.get(Station, "iem:VABB")
        assert st.ward == "K/E"
        rows = s.scalars(select(ForecastArchive)).all()
        assert rows and all(r.source == "open-meteo" and r.lead_hours is not None and r.lead_hours >= 1 for r in rows)


def test_backfill_loads_history_and_marks_issue_time_unknown(sessions):
    seen = []

    def om(cells, historical=None):
        seen.append(historical)
        return HIST[: len(cells)]

    out = collect.backfill(sessions, date(2026, 11, 29), date(2026, 11, 29), iem=lambda c, a, b: IEM_CSV, open_meteo=om)
    assert out == {"observations": 48, "forecasts": 24}
    assert seen == [(date(2026, 11, 29), date(2026, 11, 29))]
    with sessions() as s:
        r = s.scalars(select(ForecastArchive)).first()
        assert r.source == "open-meteo-historical" and r.lead_hours is None
    again = collect.backfill(sessions, date(2026, 11, 29), date(2026, 11, 29), iem=lambda c, a, b: IEM_CSV, open_meteo=om)
    assert again == {"observations": 0, "forecasts": 0}


def test_one_failing_source_does_not_stop_the_other_and_operator_is_told_on_third_failure(sessions, settings):
    told = []

    def broken(code, start, end):
        raise collect.requests.ConnectionError("down")

    def om(cells, historical=None):
        return HIST[: len(cells)]

    for i in range(4):
        now = datetime(2026, 11, 29, 10 + i, 15, tzinfo=timezone.utc)
        r = collect.run_collect(sessions, settings, now=now, iem=broken, open_meteo=om, notify=told.append)
        assert r["collect:iem:VABB"].startswith("failed")
        assert r["collect:forecast"].endswith("rows")
    assert len(told) == 1 and "3 times in a row" in told[0]
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(JobRun).where(JobRun.ok.is_(False))) == 4


def test_flags_use_stored_readings_from_earlier_runs(sessions, settings):
    with sessions() as s:
        [st] = collect.ensure_stations(s)
        first = [{**obs(0, air=27.0), "solar_wm2": None, "pressure_hpa": None, "raw": {}}]
        collect.store_observations(s, st, first)
        second = [{**obs(60, air=34.0), "solar_wm2": None, "pressure_hpa": None, "raw": {}}]
        collect.store_observations(s, st, second)
        flags = [o.flags for o in s.scalars(select(Observation).order_by(Observation.time_utc))]
    assert flags == ["", "step:air_c"]


def test_station_status_reports_age(sessions, settings):
    collect.run_collect(
        sessions, settings, now=datetime(2026, 11, 29, 23, 50, tzinfo=timezone.utc),
        iem=lambda c, a, b: IEM_CSV, open_meteo=lambda cells, historical=None: HIST[: len(cells)],
    )  # fmt: skip
    with sessions() as s:
        [st] = collect.station_status(s, datetime(2026, 11, 30, 0, 30, tzinfo=timezone.utc))
    assert st["ward"] == "K/E" and st["last"]["air_c"] == 27.0 and st["last"]["age_min"] == 60
