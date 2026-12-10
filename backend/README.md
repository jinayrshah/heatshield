# backend/

FastAPI service: forecasts, risk, accounts, the alert job and delivery channels.
It also serves the built web app from `web/dist`, so one process runs everything.

| File | What it does |
|---|---|
| `main.py` | API routes (`/api/...`) and the web app. Interactive docs at `/api/docs`. |
| `weather.py` | Open-Meteo client for any location, ~1 km cell cache, stale fallback, offline sample. |
| `service.py` | Hourly rows, day summaries (dangerous hours, warm nights) and "plan a job". |
| `hardening.py` | Security headers, body size limit, per-IP rate limits, generic error page. |
| `logs.py` | JSON log format with redaction of tokens, numbers and coordinates. |
| `retention.py` | Daily clean-up: alerts older than 90 days, warning then deletion of accounts unused for a year. |
| `ecmwf.py` | Daily raw ECMWF open-data archive for the station cells (A4), for later scoring. |
| `messaging.py` → `WebPushChannel` | Browser notifications (B2): encrypts and sends to each subscribed browser, deletes gone ones. |
| `collect.py` | Hourly station observations (VABB METAR via IEM) and forecast archive, quality flags, back-fill. |
| `jobs.py` | Alert job every 30 min: 06:00 morning alert, peak reminders, warm-night alert, heartbeat. |
| `messaging.py` | Alert and chat text, and the web, Telegram and WhatsApp channels. |
| `conversation.py` | Chat core for any messaging app: sign-up, commands, settings, `/plan`, `/unwell`, `/stop`. State in the `conversations` table. |
| `bot.py` | Telegram adapter: turns updates into core input and replies into Bot API calls; `poll`, `set-webhook` and `delete-webhook` commands. |
| `accounts.py` | Account helpers shared by the API and the bot: new user, location (1 km cell), new-to-heat, delete everything. |
| `db.py` | Users, alerts, chat conversations, stations, observations, forecast archive, anonymous counters, job runs (SQLite or Postgres). Runs the migrations on start. |
| `migrations/` | Alembic migrations. After changing a model: `alembic revision --autogenerate -m "what changed"`, read the file it makes, then run the tests (`tests/test_migrations.py` fails if the migrations and models differ). |
| `wards.py`, `data/` | Mumbai BMC ward boundaries and the recorded sample forecast. |
| `content.py` | First-aid symptom flow, the "no warning signs" steps, emergency numbers. |

## Main endpoints

| Endpoint | Purpose |
|---|---|
| `GET /api/forecast?lat&lon&workload&acclimatised` | Now, hourly rows and 7-day summaries |
| `GET /api/plan?lat&lon&duration_hours&day` | Best non-overlapping time windows for a job |
| `GET /api/city?workload` | 48 hours of WBGT and risk for all 24 wards |
| `GET /api/geocode?q` | Mumbai areas (offline) plus Open-Meteo place search |
| `GET /api/water?lat&lon` | Drinking water, shelters and hospitals from OpenStreetMap |
| `POST /api/users` | Sign up; returns a device token (no password) |
| `GET/PATCH/DELETE /api/me` | Settings, pause, delete all data |
| `GET /api/me/alerts`, `POST /api/me/alerts/preview` | Inbox; send today's alert now |
| `GET /api/stations` | Collected weather stations with their latest reading and its age |
| `GET /api/stats`, `GET /api/health` | Anonymous totals; alert-job heartbeat |
| `POST /api/telegram/webhook/{secret}` | Telegram updates; needs `TELEGRAM_WEBHOOK_SECRET` in the path and in Telegram's secret header |

## Telegram bot

`conversation.py` holds everything the bot says and does; `bot.py` only
translates between Telegram and the core, so WhatsApp (B1) can reuse the core.
People can sign up in the chat (`/start`), or link a web account with the
"Connect Telegram" button, which opens `t.me/<bot>?start=<code>` (one-time code,
`messaging.link_telegram`). A chat belongs to one account at a time.

Commands: `/now`, `/today`, `/outlook`, `/plan`, `/unwell`, `/settings`,
`/pause`, `/resume`, `/stop` (deletes everything after a confirm), `/help`.
Any other text gets the help message; the bot never answers medical questions
freely. An unfinished flow expires after 30 minutes. Setup steps are in the
main README.
