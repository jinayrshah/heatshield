"""Daily archive of raw ECMWF IFS open-data forecasts for the station cells (A4).

Why: B4 compares Open-Meteo with the model it is built on. Open-Meteo's
"best match" for India blends models, so we also keep ECMWF's own numbers.

Source: ECMWF open data, IFS 0.25° "oper" stream, through the AWS mirror that
ECMWF lists as an official source (`ecmwf-opendata` calls it source="aws").
Licence: CC BY 4.0, attribution "ECMWF" (https://www.ecmwf.int/en/forecasts/datasets/open-data).
Files: <run>/00z/ifs/0p25/oper/<run>000000-<step>h-oper-fc.grib2 with a JSON-lines
.index giving each field's byte range, so only the six fields we need are fetched.

What is stored (forecast_archive, source "ecmwf-ifs-0p25"), at the grid point
nearest each cell, every 3 hours out to 48 h from the 00 UTC run:
- temperature_2m        2t, kelvin to °C
- relative_humidity_2m  from 2t and 2d with the Magnus formula, Alduchov and
                        Eskridge (1996) coefficients (17.625, 243.04 °C), over water
- wind_speed_10m        sqrt(10u² + 10v²), m/s
- surface_pressure      sp, Pa to hPa
- shortwave_radiation   ssrd is accumulated J/m² since the run start; stored as the
                        mean W/m² over the 3 hours ending at valid_time
                        (Open-Meteo's value is a 1-hour mean: compare with care)
- direct_radiation      not in the open-data set: left empty

This is an archive for scoring only; nothing here feeds alerts.
"""

from __future__ import annotations

import json
import math
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone

import requests
from sqlalchemy.orm import Session

BASE_URL = "https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com"
SOURCE = "ecmwf-ifs-0p25"
PARAMS = ("2t", "2d", "10u", "10v", "sp", "ssrd")
STEPS = tuple(range(0, 49, 3))
STEP_HOURS = 3
ATTRIBUTION = "Contains ECMWF open data (CC BY 4.0)."

Cell = tuple[float, float]


def run_time(run: date) -> datetime:
    return datetime(run.year, run.month, run.day, tzinfo=timezone.utc)


def file_url(run: date, step: int, ext: str) -> str:
    d = run.strftime("%Y%m%d")
    return f"{BASE_URL}/{d}/00z/ifs/0p25/oper/{d}000000-{step}h-oper-fc.{ext}"


def ranges_from_index(index_text: str, params: tuple[str, ...] = PARAMS) -> dict[str, tuple[int, int]]:
    """Byte range (first, last) of each wanted surface field in a .index file."""
    out: dict[str, tuple[int, int]] = {}
    for line in index_text.splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        if entry.get("levtype") == "sfc" and entry.get("param") in params:
            start = int(entry["_offset"])
            out[entry["param"]] = (start, start + int(entry["_length"]) - 1)
    return out


def nearest_values(grib: bytes, cells: list[Cell]) -> dict[str, dict[Cell, float]]:
    """{param shortName: {cell: value}} at the grid point nearest each cell."""
    import eccodes  # imported here: only the daily job needs it

    out: dict[str, dict[Cell, float]] = {}
    pos = 0
    while pos < len(grib):
        start = grib.find(b"GRIB", pos)
        if start < 0:
            break
        length = int.from_bytes(grib[start + 8 : start + 16], "big")  # GRIB2 section 0
        gid = eccodes.codes_new_from_message(grib[start : start + length])
        try:
            name = eccodes.codes_get(gid, "shortName")
            out[name] = {
                cell: float(eccodes.codes_grib_find_nearest(gid, cell[0], cell[1])[0]["value"]) for cell in cells
            }
        finally:
            eccodes.codes_release(gid)
        pos = start + length
    return out


def relative_humidity(t_c: float, td_c: float) -> float:
    """RH % from air and dew-point temperature, Magnus formula with Alduchov and
    Eskridge (1996) coefficients. Capped at 100."""
    a, b = 17.625, 243.04
    rh = 100.0 * math.exp(a * td_c / (b + td_c) - a * t_c / (b + t_c))
    return min(rh, 100.0)


def to_rows(run: date, fields_by_step: dict[int, dict[str, dict[Cell, float]]], cells: list[Cell]) -> list[dict]:
    """Archive rows for every step that has all fields. Radiation needs the
    previous step too, so step 0 and steps after a gap have none."""
    issued = run_time(run)
    rows = []
    for step in sorted(fields_by_step):
        f = fields_by_step[step]
        if not all(p in f for p in ("2t", "2d", "10u", "10v", "sp")):
            continue  # never guess a missing field: skip the hour
        prev = fields_by_step.get(step - STEP_HOURS, {})
        for cell in cells:
            t_c = f["2t"][cell] - 273.15
            td_c = f["2d"][cell] - 273.15
            sw = None
            if step > 0 and "ssrd" in f and "ssrd" in prev:
                sw = max(0.0, (f["ssrd"][cell] - prev["ssrd"][cell]) / (STEP_HOURS * 3600))
            rows.append(
                {
                    "cell": cell,
                    "valid_time": issued + timedelta(hours=step),
                    "temperature_2m": round(t_c, 2),
                    "relative_humidity_2m": round(relative_humidity(t_c, td_c), 1),
                    "wind_speed_10m": round(math.hypot(f["10u"][cell], f["10v"][cell]), 2),
                    "surface_pressure": round(f["sp"][cell] / 100.0, 1),
                    "shortwave_radiation": None if sw is None else round(sw, 1),
                    "direct_radiation": None,
                }
            )
    return rows


def http_get(url: str, byte_range: tuple[int, int] | None = None, timeout: float = 60.0, tries: int = 5) -> bytes:
    """GET with backoff: the mirror answers 503 SlowDown when asked too fast."""
    headers = {"Range": f"bytes={byte_range[0]}-{byte_range[1]}"} if byte_range else {}
    for attempt in range(tries):
        resp = requests.get(url, headers=headers, timeout=timeout)
        if resp.status_code in (200, 206):
            return resp.content
        if resp.status_code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
            raise RuntimeError(f"ECMWF open data: HTTP {resp.status_code}")
        time.sleep(min(60, 5 * 2**attempt))
    raise RuntimeError("unreachable")


def fetch_run(
    run: date, cells: list[Cell], get: Callable[..., bytes] = http_get, pause: float = 1.0
) -> dict[int, dict[str, dict[Cell, float]]]:
    """Download the six fields for every step of one 00 UTC run, keeping only
    the values at our cells (a few kilobytes) and dropping the GRIB data."""
    out: dict[int, dict[str, dict[Cell, float]]] = {}
    for step in STEPS:
        ranges = ranges_from_index(get(file_url(run, step, "index")).decode())
        grib = b"".join(get(file_url(run, step, "grib2"), ranges[p]) for p in PARAMS if p in ranges)
        out[step] = nearest_values(grib, cells)
        if pause:
            time.sleep(pause)
    return out


def archive_run(session: Session, run: date, cells: list[Cell], get: Callable[..., bytes] = http_get, pause: float = 1.0) -> str:
    from .collect import store_forecasts

    rows = to_rows(run, fetch_run(run, cells, get, pause), cells)
    added = store_forecasts(session, SOURCE, rows, run_time(run))
    return f"{added} rows from the {run.isoformat()} 00 UTC run"


def run_ecmwf(
    session_factory,
    now: datetime | None = None,
    get: Callable[..., bytes] = http_get,
    notify: Callable[[str], None] | None = None,
    pause: float = 1.0,
) -> dict[str, str]:
    """Daily job: archive the latest 00 UTC runs (today's and yesterday's, so
    one missed day is caught up) that are not stored yet."""
    from sqlalchemy import select

    from .collect import FAILURES_BEFORE_ALERT, _record, cell_of, ensure_stations
    from .db import ForecastArchive

    now = now or datetime.now(timezone.utc)
    results: dict[str, str] = {}
    with session_factory() as session:
        cells = sorted({cell_of(s.lat, s.lon) for s in ensure_stations(session)})
        for run in (now.date() - timedelta(days=1), now.date()):
            have = session.scalar(
                select(ForecastArchive.id).where(ForecastArchive.source == SOURCE, ForecastArchive.issued_at == run_time(run))
            )
            if have or not cells:
                continue
            try:
                detail, ok = archive_run(session, run, cells, get, pause), True
            except Exception as exc:  # recorded; the next day's run tries again
                session.rollback()
                detail, ok = f"{type(exc).__name__}: {str(exc)[:200]}", False
            results[run.isoformat()] = detail if ok else f"failed: {detail}"
            streak = _record(session, "collect:ecmwf", ok, detail, now)
            if streak == FAILURES_BEFORE_ALERT and notify:
                notify(f"HeatShield data collection: ECMWF archive has failed {streak} times in a row. Last error: {detail}")
    return results
