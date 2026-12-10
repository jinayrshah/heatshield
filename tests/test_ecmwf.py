"""A4: raw ECMWF open-data archive.

Real fixtures from the 9 Dec 2026 00 UTC run (tests/fixtures/):
- ecmwf_20261209_21h.index: the real .index file for step 21
- ecmwf_20261209_21h_ssrd.grib2: the real ssrd field at step 21, fetched by its byte range

The mirror rate-limited the build sandbox, so the other five fields could not be
saved; they go through the same decoding path, and their unit conversions are
tested with known numbers below.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import select

from backend import ecmwf
from backend.db import ForecastArchive, JobRun, make_session_factory

FIX = Path(__file__).parent / "fixtures"
RUN = date(2026, 12, 9)
VABB_CELL = (19.10, 72.86)


def fixture(name: str) -> bytes:
    return (FIX / name).read_bytes()


def test_index_gives_byte_ranges_of_the_six_fields():
    ranges = ecmwf.ranges_from_index(fixture("ecmwf_20261209_21h.index").decode())
    assert set(ranges) == set(ecmwf.PARAMS)
    first, last = ranges["ssrd"]
    assert last - first + 1 == len(fixture("ecmwf_20261209_21h_ssrd.grib2"))


def test_urls_follow_the_mirror_layout():
    assert ecmwf.file_url(RUN, 24, "index") == (
        "https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com/20261209/00z/ifs/0p25/oper/20261209000000-24h-oper-fc.index"
    )


def test_real_grib_decodes_at_the_nearest_grid_point():
    values = ecmwf.nearest_values(fixture("ecmwf_20261209_21h_ssrd.grib2"), [VABB_CELL])
    assert set(values) == {"ssrd"}
    # Accumulated over 00-21 UTC, i.e. one whole Mumbai day of sunshine. December
    # daily totals in Mumbai are roughly 15-19 MJ/m2 (plausibility only).
    assert 12e6 < values["ssrd"][VABB_CELL] < 22e6


def test_relative_humidity_matches_published_values():
    # Same air and dew point: saturated.
    assert ecmwf.relative_humidity(30.0, 30.0) == pytest.approx(100.0)
    # 30 °C air, 20 °C dew point: 55 % (NOAA/NWS calculator gives 55 %).
    assert ecmwf.relative_humidity(30.0, 20.0) == pytest.approx(55.0, abs=0.6)


def test_radiation_mean_over_three_hours():
    cell = (19.1, 72.86)
    base = {"2t": {cell: 300.0}, "2d": {cell: 290.0}, "10u": {cell: 3.0}, "10v": {cell: 4.0}, "sp": {cell: 100_800.0}}
    by_step = {6: {**base, "ssrd": {cell: 1_000_000.0}}, 9: {**base, "ssrd": {cell: 1_000_000.0 + 3 * 3600 * 500}}}
    rows = {r["valid_time"].hour: r for r in ecmwf.to_rows(RUN, by_step, [cell])}
    assert rows[6]["shortwave_radiation"] is None  # no previous step to difference
    assert rows[9]["shortwave_radiation"] == pytest.approx(500.0)
    assert rows[9]["wind_speed_10m"] == pytest.approx(5.0)


def test_daily_job_stores_once_and_records_failures(monkeypatch):
    sessions = make_session_factory("sqlite:///:memory:")
    idx = fixture("ecmwf_20261209_21h.index")
    cell_fields = {"2t": 300.0, "2d": 295.0, "10u": 1.0, "10v": 2.0, "sp": 100_900.0, "ssrd": 0.0}
    calls = []

    def fake_get(url, byte_range=None):
        calls.append(url)
        if "20261210" in url:
            raise RuntimeError("ECMWF open data: HTTP 404")  # today's run not published yet
        return idx if url.endswith(".index") else b""

    # Decoding is tested on the real field above; here only the job logic.
    monkeypatch.setattr(ecmwf, "nearest_values", lambda grib, cells: {p: {c: v for c in cells} for p, v in cell_fields.items()})
    now = datetime(2026, 12, 10, 10, 5, tzinfo=timezone.utc)
    out = ecmwf.run_ecmwf(sessions, now=now, get=fake_get, pause=0)
    assert out["2026-12-09"].endswith("rows from the 2026-12-09 00 UTC run")
    assert out["2026-12-10"].startswith("failed: RuntimeError")
    with sessions() as s:
        rows = s.scalars(select(ForecastArchive).where(ForecastArchive.source == "ecmwf-ifs-0p25")).all()
        assert len(rows) == len(ecmwf.STEPS)
        assert {r.lead_hours for r in rows} == set(ecmwf.STEPS)
        assert rows[0].temperature_2m == pytest.approx(26.85)
        jobs = [(j.job, j.ok) for j in s.scalars(select(JobRun))]
        assert ("collect:ecmwf", True) in jobs and ("collect:ecmwf", False) in jobs

    # A second run does not fetch the stored day again.
    calls.clear()
    ecmwf.run_ecmwf(sessions, now=now, get=fake_get, pause=0)
    assert not any("20261209" in c for c in calls)
