# HeatShield — Architecture

## System overview

```
                 ┌────────────────────── DATA SOURCES ───────────────────────┐
                 │ Open-Meteo forecast   ERA5 history   Landsat/MODIS LST    │
                 │ Sentinel-2 NDVI       ESA WorldCover   OSM   CPCB/IMD AWS │
                 │ HeatShield sensor nodes (ESP32 → MQTT)                    │
                 └───────────────┬───────────────────────────────────────────┘
                                 ▼
   ┌──────────── PIPELINE (scheduled, hourly / daily) ────────────┐
   │ fetch forecast → WBGT engine (heatshield.wbgt)  ✅            │
   │ static features (Earth Engine, monthly) → ML downscaler (ml/) │
   │ → hourly WBGT grid (~100 m) stored in PostGIS                 │
   └───────────────┬──────────────────────────────────────────────┘
                   ▼
   ┌──────────── API (FastAPI) ───────────────────────────────────┐
   │ /wbgt?lat&lon&hours   /risk?cell&workload   /users  /alerts   │
   │ risk engine (heatshield.risk)  ✅                              │
   └───────┬──────────────────────┬───────────────────────┬───────┘
           ▼                      ▼                       ▼
   Alert scheduler          Inbound webhooks        Dashboard (React +
   (6 am daily + peak       (WhatsApp/SMS replies:   MapLibre): map,
   reminders)               STOP, symptoms, Q&A)     hotspots, placement
           │
           ▼
   WhatsApp (Gupshup / Meta Cloud API) · SMS (MSG91/Twilio, DLT templates)
   · Voice (Exotel/Twilio + IndicTTS pre-rendered audio)
```

## Repository layout

```
heatshield/        Python package — physics + risk (pure, no I/O except forecast.py)
  solar.py         sun position (NOAA)
  wbgt.py          Liljegren WBGT model
  risk.py          NIOSH/ISO 7243 limits → risk level + work/rest
  forecast.py      Open-Meteo client → hourly WBGT
  cli.py           command-line forecast
tests/             pytest suite (no network)
backend/           FastAPI service ✅: API, DB models, alert job, messaging channels
web/               React + Vite + MapLibre web app ✅ (PWA), served by the backend
ml/                downscaling notebooks + training code (planned)
firmware/          ESP32 sensor node (parked)
docs/              proposal, architecture, roadmap
```

## Key design decisions

| Decision | Choice | Why |
|---|---|---|
| Heat metric | WBGT (Liljegren physics) | Occupational standard; captures Mumbai humidity |
| Validation of physics | Compare with Liljegren's own C code (compiled) and ECMWF `thermofeel` 2.3.0 | Two implementations we did not write; inputs and outputs kept in `tests/reference/` |
| Wind at 2 m | 10 m forecast wind × (2/10)^p, with p from the Pasquill-Gifford stability class (solar radiation and wind by day, wind by night) and Liljegren's urban exponents 0.15–0.30; floor 0.13 m/s | Same method and floor as Liljegren's `wbgt.c` (`stab_srdt`, `est_wind_speed`, `MIN_SPEED`) and `thermofeel` `wind_speed_2m`. Calm air really does raise WBGT in sun: the C code gives the same high values |
| Limits | NIOSH REL/RAL formulas (= ISO 7243) | Published, citable, workload-aware |
| Risk logic | Rules, not ML | Transparent and auditable for safety advice |
| Downscaling | LightGBM on satellite features | Strong on tabular data, explainable via SHAP |
| Storage | PostgreSQL + PostGIS | Spatial queries on grid cells |
| Location privacy | Store grid cell id, not coordinates | Minimises personal data |
| Messaging | Channel adapters behind one interface | Swap WhatsApp/SMS/voice providers freely |
| Chat bot | One conversation core, thin adapters per app; plain HTTPS to the Bot API, no bot library | WhatsApp (B1) reuses the same flows and wording; fewer dependencies |

## As built (2026-11-14)

- **One process**: `uvicorn backend.main:app` serves the API under `/api` and the built web app. APScheduler runs the alert job in the same process every 30 minutes (minute 0 and 30, so half-hour timezones like IST work) and once at start-up.
- **Forecast cache**: locations are rounded to 2 decimals (~1 km cell). One Open-Meteo call per cell per hour; the city map fetches all 24 ward centres in one multi-location call. If a refresh fails, the previous forecast is served and marked stale for up to 36 h.
- **Database**: SQLite by default, Postgres via `DATABASE_URL` (production). The schema is managed by Alembic migrations in `backend/migrations/`; the app runs `alembic upgrade head` on start, and a database made before migrations existed is adopted at the first revision. A test checks that the migrated schema equals the models, on SQLite and (in CI) Postgres. Tables: users (cell, not coordinates), alerts (unique per user, kind, day and slot, so a re-run never double-sends), anonymous counters, job runs.
- **Accounts**: no password or phone number. Sign-up returns a random token kept on the device; only its SHA-256 hash is stored. Telegram is linked with a one-time code.
- **Channels**: web inbox always; Telegram and WhatsApp switch on when their environment variables are set. A failed channel is recorded per alert and does not stop the others.
- **Chat bot** (A2): `backend/conversation.py` is a channel-neutral core (input: channel, sender, text or location or button; output: messages with buttons). `backend/bot.py` is the Telegram adapter; updates arrive by webhook at `/api/telegram/webhook/{secret}` (secret also checked in Telegram's header) or, in development, by `python -m backend.bot poll`. Multi-step flow state lives in a `conversations` table (channel, sender, state, data, updated_at), expires after 30 minutes, and is deleted with the account. A Telegram chat id is unique across accounts.
- **Data collection** (A4): `backend/collect.py` runs at minute 15 every hour in the same process. It stores METAR reports for VABB (Iowa Environmental Mesonet) in `observations` (raw row kept, quality flags, never deleted) and the next 48 hours of forecast for every station cell in `forecast_archive`. `python -m backend.collect backfill <from> <to>` loads the past, using Open-Meteo's Historical Forecast API for past forecasts. Each source is a separate `job_runs` entry; the operator is told after three failures in a row. `GET /api/stations` and the About page show the latest reading and its age. Data cards: `docs/data/`.
- **Map**: MapLibre with OpenFreeMap's hosted vector style (Positron; free, no key). If that style cannot be loaded, the map switches to OpenStreetMap raster tiles, which are not meant for production traffic and are only a fallback. Ward polygons from DataMeet, simplified to ~40 m (29 KB).

## Failure handling

| Failure | Behaviour |
|---|---|
| Forecast fetch fails | ✅ Serve previous forecast marked stale (alerts say "based on an earlier forecast"); retry every 5 min; failed job run recorded and operator told on Telegram |
| Missing hourly values | ✅ Skip that hour (never guess); job planner skips windows with a gap |
| Message provider down | ✅ Logged per alert and in delivery-rate stats; other channels still sent. SMS fallback later |
| Sensor offline | Exclude from validation; dashboard shows "stale" after 2 h |
| Model output out of range | Fall back to raw forecast WBGT for that cell |

A silent pipeline failure on a hot day is the worst outcome, so every job run
is recorded and `/api/health` reports `alert_job_healthy: false` if there has
been no successful run for 75 minutes, and then answers HTTP 503 so an outside
monitor sees it. Point UptimeRobot (free) at it.

## Deployment (A3)

One small VM (Azure for Students, B2ats v2 or B1s in Malaysia West) runs `docker-compose.yml`: the app
image (multi-stage `Dockerfile`: Node builds the web app, Python serves it),
Postgres 16 on a volume, a nightly `pg_dump` kept 14 days, and Caddy for
automatic HTTPS on a free `<ip>.sslip.io` name (Azure DNS label or DuckDNS also work). The app runs with exactly
one uvicorn worker because the alert job lives in the web process. Updates go
through `scripts/deploy.sh`, run by a manually triggered GitHub Action. Every
step is in [`DEPLOY.md`](DEPLOY.md).

## Hardening and privacy (A5)

`backend/hardening.py` adds security headers (a CSP that allows only our own
scripts and the two tile hosts), a 64 KB body limit, per-IP rate limits and a
generic 500 handler. `backend/logs.py` writes redacted JSON logs.
`backend/retention.py` runs daily inside the alert scheduler: it deletes old
alerts and warns, then deletes, inactive accounts. `/api/admin/summary` feeds
the operator page and returns counts only. Consent time and policy version are
stored on `users` (migration 0004), and "delete my data" removes the whole row.

## Browser notifications and offline (B2)

`WebPushChannel` (in `backend/messaging.py`) sits beside the web, Telegram and
WhatsApp channels. It encrypts each alert for every browser the account has
subscribed (`push_subscriptions`, migration 0005) and posts it to that
browser's push service, signed with our VAPID key. A 404 or 410 answer deletes
the subscription. `web/public/sw.js` shows the notification, and also serves
the app shell and the last forecast when the network is down, marked with an
`X-HeatShield-Offline` header that the page turns into a warning.

## Raw ECMWF archive (A4)

`backend/ecmwf.py` runs daily in the scheduler. It reads each step's `.index`,
downloads only six surface fields by byte range, decodes them with `eccodes`,
keeps the values at the station cells and drops the rest. Rows go into
`forecast_archive` with source `ecmwf-ifs-0p25`. See `docs/data/ecmwf-open-data.md`.
