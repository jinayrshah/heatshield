"""Collect weather observations and archive forecasts (work package A4).

    python -m backend.collect run                          # one collection now
    python -m backend.collect backfill 2026-11-01 2026-11-30
    python -m backend.collect ecmwf                        # raw ECMWF archive now

Sources (see docs/data/ for what each one is, its limits and licence):

* ``iem``: hourly and half-hourly METAR reports for Mumbai airport (VABB) from
  the Iowa Environmental Mesonet ASOS/AWOS archive, a free CSV service.
* ``open-meteo``: the forecast we serve, stored for every station cell each
  time it is fetched, for the next 48 hours, so it can be scored later.
* ``ecmwf-ifs-0p25``: raw ECMWF IFS open-data forecasts from the 00 UTC run,
  every 3 hours to 48 h, once a day (``backend/ecmwf.py``).
* ``open-meteo-historical``: Open-Meteo's Historical Forecast API, to back-fill
  forecasts for past days.

Values are stored as received. Doubtful ones get quality flags and are never
deleted. One failing source does not stop the others; each run is recorded in
``job_runs`` and the operator is told when a source fails three times in a row.
"""

from __future__ import annotations

import csv
import io
import logging
import math
import sys
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone

import requests
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from heatshield.forecast import HOURLY_VARS

from . import wards
from .config import Settings
from .db import ForecastArchive, JobRun, Observation, Station
from .weather import Cell, cell_of

log = logging.getLogger("heatshield.collect")

IEM_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
HISTORICAL_FORECAST_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
KNOT_MS = 0.514444
INHG_HPA = 33.8639
ARCHIVE_HOURS = 48
FAILURES_BEFORE_ALERT = 3

# Stations we collect. Only sources whose real responses were checked are
# listed (see docs/data/). Coordinates are the ones the source reports.
STATIONS = [
    {"id": "iem:VABB", "source": "iem", "code": "VABB", "name": "Mumbai airport (Santacruz), METAR", "lat": 19.1005, "lon": 72.8585},
]

# Quality-control limits, the same as evaluation plan target 3 (WMO-style
# range, step and persistence checks). Flag, never delete.
RANGES = {"air_c": (10.0, 48.0), "rh_pct": (5.0, 100.0), "wind_ms": (0.0, 30.0)}
MAX_STEP_C = 6.0  # largest believable air temperature change within an hour
STUCK_HOURS = 6  # identical air, humidity and wind for this long: sensor may be stuck


# ------------------------------------------------------------------ parsing


def _num(value: str) -> float | None:
    value = (value or "").strip()
    if value in ("", "M", "T"):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def parse_iem_csv(text: str) -> list[dict]:
    """Rows of the IEM ASOS CSV (format=onlycomma, tz=Etc/UTC) as observations.

    Wind comes in knots (sknt) and pressure as the altimeter setting in inches
    of mercury (alti, which is sea-level pressure, QNH).
    """
    rows = []
    for rec in csv.DictReader(io.StringIO(text)):
        if not rec.get("valid") or not rec.get("station"):
            continue
        time_utc = datetime.strptime(rec["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
        sknt, alti = _num(rec.get("sknt", "")), _num(rec.get("alti", ""))
        rows.append(
            {
                "code": rec["station"],
                "time_utc": time_utc,
                "air_c": _num(rec.get("tmpc", "")),
                "rh_pct": _num(rec.get("relh", "")),
                "wind_ms": round(sknt * KNOT_MS, 2) if sknt is not None else None,
                "solar_wm2": None,
                "pressure_hpa": round(alti * INHG_HPA, 1) if alti is not None else None,
                "raw": dict(rec),
            }
        )
    return rows


def parse_open_meteo(payloads: list[dict] | dict, cells: list[Cell]) -> list[dict]:
    """Hourly forecast rows per requested cell from an Open-Meteo payload (unix times)."""
    payloads = payloads if isinstance(payloads, list) else [payloads]
    if len(payloads) != len(cells):
        raise ValueError(f"expected {len(cells)} locations, got {len(payloads)}")
    out = []
    for cell, p in zip(cells, payloads):
        h = p["hourly"]
        for i, t in enumerate(h["time"]):
            row = {"cell": cell, "valid_time": datetime.fromtimestamp(t, timezone.utc)}
            for v in HOURLY_VARS:
                row[v] = h[v][i]
            out.append(row)
    return out


# ---------------------------------------------------------------- quality


def quality_flags(obs: list[dict]) -> None:
    """Add a "flags" list to each observation of ONE station, sorted by time."""
    for o in obs:
        o["flags"] = []
        for key, (lo, hi) in RANGES.items():
            v = o.get(key)
            if v is not None and not lo <= v <= hi:
                o["flags"].append(f"range:{key}")
    for prev, cur in zip(obs, obs[1:]):
        gap = cur["time_utc"] - prev["time_utc"]
        if prev["air_c"] is not None and cur["air_c"] is not None and gap <= timedelta(hours=1):
            if abs(cur["air_c"] - prev["air_c"]) > MAX_STEP_C:
                cur["flags"].append("step:air_c")
        if gap > timedelta(hours=2):
            cur["flags"].append("gap_before")
    # Persistence: everything identical over STUCK_HOURS or more.
    start = 0
    for i in range(1, len(obs) + 1):
        same = i < len(obs) and all(obs[i][k] == obs[start][k] for k in ("air_c", "rh_pct", "wind_ms"))
        if same and obs[i]["air_c"] is not None:
            continue
        if obs[start]["air_c"] is not None and obs[i - 1]["time_utc"] - obs[start]["time_utc"] >= timedelta(hours=STUCK_HOURS):
            for o in obs[start:i]:
                o["flags"].append("stuck")
        start = i


# ----------------------------------------------------------------- storing


def ensure_stations(session: Session) -> list[Station]:
    for s in STATIONS:
        if session.get(Station, s["id"]) is None:
            ward = wards.ward_at(s["lat"], s["lon"])
            session.add(Station(**s, ward=ward["ward"] if ward else "", active=True))
    session.commit()
    return list(session.scalars(select(Station).where(Station.active.is_(True))))


def store_observations(session: Session, station: Station, obs: list[dict]) -> int:
    """Insert new observations; reports already stored (same station and time) are skipped.

    Quality checks run over the new reports together with the stored ones from
    the preceding hours, so a step or a stuck sensor across two runs is caught.
    """
    if not obs:
        return 0
    new = {o["time_utc"]: o for o in obs}
    lo = min(new) - timedelta(hours=STUCK_HOURS)
    stored = {
        _utc(o.time_utc): {"time_utc": _utc(o.time_utc), "air_c": o.air_c, "rh_pct": o.rh_pct, "wind_ms": o.wind_ms}
        for o in session.scalars(
            select(Observation).where(Observation.station_id == station.id, Observation.time_utc >= lo)
        )
    }
    series = sorted({**new, **stored}.values(), key=lambda o: o["time_utc"])
    quality_flags(series)
    added = 0
    for o in series:
        if o["time_utc"] in stored:
            continue
        session.add(
            Observation(
                station_id=station.id,
                time_utc=o["time_utc"],
                air_c=o["air_c"],
                rh_pct=o["rh_pct"],
                wind_ms=o["wind_ms"],
                solar_wm2=o["solar_wm2"],
                pressure_hpa=o["pressure_hpa"],
                flags=",".join(o["flags"]),
                raw=o["raw"],
            )
        )
        added += 1
    session.commit()
    return added


def store_forecasts(session: Session, source: str, rows: list[dict], issued_at: datetime | None) -> int:
    """Archive forecast rows. With issued_at=None (historical back-fill) the issue
    time is unknown: it is stored equal to the valid time and lead_hours is None."""
    added = 0
    for r in rows:
        issued = issued_at or r["valid_time"]
        lat, lon = r["cell"]
        exists = session.scalar(
            select(ForecastArchive.id).where(
                ForecastArchive.source == source,
                ForecastArchive.cell_lat == lat,
                ForecastArchive.cell_lon == lon,
                ForecastArchive.issued_at == issued,
                ForecastArchive.valid_time == r["valid_time"],
            )
        )
        if exists:
            continue
        # Whole hours ahead, rounded up (Mumbai's forecast hours fall on :30 UTC).
        lead = math.ceil((r["valid_time"] - issued_at).total_seconds() / 3600) if issued_at else None
        session.add(
            ForecastArchive(
                source=source,
                cell_lat=lat,
                cell_lon=lon,
                issued_at=issued,
                valid_time=r["valid_time"],
                lead_hours=lead,
                **{v: r[v] for v in HOURLY_VARS},
            )
        )
        added += 1
    session.commit()
    return added


def _utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- fetching


Fetcher = Callable[..., str | list | dict]


def fetch_iem(code: str, start: date, end: date, timeout: float = 30.0) -> str:
    """IEM CSV for [start, end) in UTC. `end` is exclusive, as in the IEM service."""
    params = [
        ("station", code),
        *[("data", d) for d in ("tmpc", "dwpc", "relh", "drct", "sknt", "alti", "mslp")],
        ("year1", start.year), ("month1", start.month), ("day1", start.day),
        ("year2", end.year), ("month2", end.month), ("day2", end.day),
        ("tz", "Etc/UTC"), ("format", "onlycomma"), ("latlon", "yes"), ("elev", "no"),
        ("missing", "M"), ("trace", "T"), ("direct", "no"), ("report_type", 3), ("report_type", 4),
    ]  # fmt: skip
    resp = requests.get(IEM_URL, params=params, timeout=timeout, headers={"User-Agent": "HeatShield/0.1"})
    resp.raise_for_status()
    return resp.text


def fetch_open_meteo(cells: list[Cell], historical: tuple[date, date] | None = None, timeout: float = 30.0):
    params = {
        "latitude": ",".join(str(c[0]) for c in cells),
        "longitude": ",".join(str(c[1]) for c in cells),
        "hourly": ",".join(HOURLY_VARS),
        "wind_speed_unit": "ms",
        "timezone": "auto",
        "timeformat": "unixtime",
    }
    if historical:
        params.update(start_date=historical[0].isoformat(), end_date=historical[1].isoformat())
        url = HISTORICAL_FORECAST_URL
    else:
        params["forecast_days"] = 3
        url = OPEN_METEO_URL
    resp = requests.get(url, params=params, timeout=timeout)
    resp.raise_for_status()
    return resp.json()


# -------------------------------------------------------------------- jobs


def _record(session: Session, job: str, ok: bool, detail: str, now: datetime) -> int:
    """Record a run; return how many runs of this job in a row have failed."""
    session.add(JobRun(job=job, started_at=now, ok=ok, detail=detail[:500]))
    session.commit()
    streak = 0
    for run in session.scalars(select(JobRun).where(JobRun.job == job).order_by(JobRun.id.desc()).limit(10)):
        if run.ok:
            break
        streak += 1
    return streak


def run_collect(
    session_factory: sessionmaker[Session],
    settings: Settings,
    now: datetime | None = None,
    iem: Callable[[str, date, date], str] = fetch_iem,
    open_meteo: Callable[..., list | dict] = fetch_open_meteo,
    notify: Callable[[str], None] | None = None,
) -> dict:
    """One collection run: new observations for every station, and the forecast
    for every station cell. Each source succeeds or fails on its own."""
    now = now or datetime.now(timezone.utc)
    results: dict[str, str] = {}
    with session_factory() as session:
        stations = ensure_stations(session)

        def step(job: str, work: Callable[[], str]) -> None:
            try:
                detail, ok = work(), True
            except Exception as exc:  # one source must not stop the others
                session.rollback()
                detail, ok = f"{type(exc).__name__}: {str(exc)[:200]}", False
            results[job] = detail if ok else f"failed: {detail}"
            streak = _record(session, job, ok, detail, now)
            if streak == FAILURES_BEFORE_ALERT and notify:
                notify(f"HeatShield data collection: {job} has failed {streak} times in a row. Last error: {detail}")

        for st in [s for s in stations if s.source == "iem"]:

            def iem_work(st=st) -> str:
                # Yesterday and today (UTC) catch late reports; duplicates are skipped.
                start = (now - timedelta(days=1)).date()
                rows = [r for r in parse_iem_csv(iem(st.code, start, now.date() + timedelta(days=1))) if r["code"] == st.code]
                return f"{store_observations(session, st, rows)} new of {len(rows)}"

            step(f"collect:{st.id}", iem_work)

        cells = sorted({cell_of(s.lat, s.lon) for s in stations})

        def forecast_work() -> str:
            issued = now.replace(minute=0, second=0, microsecond=0)
            rows = parse_open_meteo(open_meteo(cells), cells)
            rows = [r for r in rows if issued < r["valid_time"] <= issued + timedelta(hours=ARCHIVE_HOURS)]
            return f"{store_forecasts(session, 'open-meteo', rows, issued)} rows"

        if cells:
            step("collect:forecast", forecast_work)
    return results


def backfill(
    session_factory: sessionmaker[Session],
    start: date,
    end: date,
    iem: Callable[[str, date, date], str] = fetch_iem,
    open_meteo: Callable[..., list | dict] = fetch_open_meteo,
) -> dict:
    """Load past observations and past forecasts for [start, end], a month at a time."""
    out = {"observations": 0, "forecasts": 0}
    with session_factory() as session:
        stations = ensure_stations(session)
        cells = sorted({cell_of(s.lat, s.lon) for s in stations})
        day = start
        while day <= end:
            chunk_end = min(day + timedelta(days=30), end)
            for st in [s for s in stations if s.source == "iem"]:
                rows = [r for r in parse_iem_csv(iem(st.code, day, chunk_end + timedelta(days=1))) if r["code"] == st.code]
                out["observations"] += store_observations(session, st, rows)
            if cells:
                payload = open_meteo(cells, historical=(day, chunk_end))
                out["forecasts"] += store_forecasts(session, "open-meteo-historical", parse_open_meteo(payload, cells), None)
            day = chunk_end + timedelta(days=1)
    return out


def station_status(session: Session, now: datetime) -> list[dict]:
    """Each station with its latest reading and how old it is, for /api/stations."""
    out = []
    for st in session.scalars(select(Station).order_by(Station.id)):
        last = session.scalar(
            select(Observation).where(Observation.station_id == st.id).order_by(Observation.time_utc.desc()).limit(1)
        )
        item = {
            "id": st.id,
            "name": st.name,
            "source": st.source,
            "ward": st.ward,
            "lat": st.lat,
            "lon": st.lon,
            "active": st.active,
            "last": None,
        }
        if last is not None:
            t = _utc(last.time_utc)
            item["last"] = {
                "time": t.isoformat(),
                "age_min": round((now - t).total_seconds() / 60),
                "air_c": last.air_c,
                "rh_pct": last.rh_pct,
                "wind_ms": last.wind_ms,
                "flags": [f for f in last.flags.split(",") if f],
            }
        out.append(item)
    return out


def main(argv: list[str]) -> int:
    from .config import get_settings
    from .db import make_session_factory

    logging.basicConfig(level=logging.INFO)
    settings = get_settings()
    sessions = make_session_factory(settings.database_url)
    if argv[:1] == ["run"]:
        print(run_collect(sessions, settings))
        return 0
    if argv[:1] == ["ecmwf"]:
        from .ecmwf import run_ecmwf

        print(run_ecmwf(sessions))
        return 0
    if argv[:1] == ["backfill"] and len(argv) == 3:
        print(backfill(sessions, date.fromisoformat(argv[1]), date.fromisoformat(argv[2])))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
