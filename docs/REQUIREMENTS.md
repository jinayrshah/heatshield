# HeatShield — Requirements (living document)

Decisions agreed in the planning thread. Update this file whenever a decision changes.

## 1. Project context

| Item | Decision |
|---|---|
| Type | Final-year B.Tech major project |
| Duration | 2 semesters, delivered in phases (ship as soon as each phase is ready) |
| Team | 1 (solo) |
| Primary goal | A working, end-to-end product **deployed for real-world use** |
| Later (not now) | Research paper, publication, formal evaluation write-up |
| Angle | Product first |
| Budget | ≤ ₹1,500–2,000 total |
| Starting city | Mumbai (system must work for any location) |

## 2. Users

Broad, not tied to one NGO or employer:

- **Outdoor workers**: construction, delivery riders, vendors, drivers, security, sanitation, farm workers.
- **Supervisors / employers**: anyone responsible for a crew.
- **General public**: people planning outdoor activity (commuters, runners, parents, event organisers).
- **City / health officials, researchers**: read-only dashboard and open data.

## 3. Scope decisions

| Area | Decision |
|---|---|
| Language | English only for now (design so more can be added later) |
| Channels | Telegram **and** WhatsApp (Cloud API), plus a web app |
| Hardware sensors | **Out of scope for now.** Parked for later; architecture keeps a slot for them |
| Street-level ML model | In scope. Ground truth from public stations (CPCB, IMD) and satellite data, since own sensors are parked |
| Personal alerts + risk engine | In scope |
| Dashboard | In scope |
| Voice calls / SMS / regional languages | Later |

## 4. Features

Decision: **all features below are in scope.** Tiers only set build order (phases), not whether a feature is built.

### Must have (core product)
- Sign-up through the bot: location (pin or area name), work type, usual work hours.
- Daily morning alert: today's heat risk, dangerous hours, work/rest schedule, water guidance.
- Peak-hour reminders when risk is high or extreme.
- `/now` instant check for any location.
- "Plan my day": the safest windows for a task of a given length and effort.
- 3–7 day heat outlook.
- Symptom check flow with first aid and emergency numbers (108 / 112).
- Pause, stop and change settings at any time.
- Works for any location (Open-Meteo is global); Mumbai is the showcase.
- Web dashboard: WBGT map, hotspots, alert statistics.
- Street-level WBGT model for Mumbai.
- Deployed, monitored, with a heartbeat alert if the daily job fails.

### Should have (make it stand out)
- Supervisor / team mode: one person registers a crew, gets the crew schedule and a compliance log.
- Cooling and water map: drinking water, shade, cooling points (OpenStreetMap + user-submitted).
- Warm-night alert: nights too hot for the body to recover.
- Acclimatisation tracker: stricter limits for the first 1–2 weeks or after time away.
- Weekly heat-exposure summary per user.
- Forecast accuracy page: forecast vs observed station data.
- Public API and an embeddable widget.
- Progressive web app for people who use neither bot.

### Could have (if time allows)
- AI question answering in plain English, limited to the risk engine's numbers.
- Event / sports organiser mode.
- Heat-insurance style trigger alerts.
- Regional languages, SMS and voice calls.
- Hardware sensor nodes.

## 5. Budget plan (target ≤ ₹2,000)

| Item | Plan | ≈ Cost |
|---|---|---|
| Weather data | Open-Meteo, satellite data via Google Earth Engine | Free |
| Telegram bot | Telegram Bot API | Free |
| WhatsApp | Meta Cloud API free allowance for testing | Free–low |
| Hosting | Azure for Students VM (no card; B2ats v2 or B1s are free services; the public IP uses the US$100 credit), see `DEPLOY.md` | Free |
| Database | Postgres 16 on the same VM (PostGIS added only when C3 needs it) | Free |
| Domain (optional) | `.in` or `.com` | ₹700–1,000 / year |
| AI answers (optional) | Small model, capped usage | ₹0–500 |

## 6. Coverage plan (approved)

Decision (2026-11-09, approved by Bhagya Shah): **approved as below, with all 6 focus wards, including P/S.**

- **Alerts, forecasts and dashboard: all of Mumbai (and any location) from day one.**
- **Street-level ML model: runs over all of Mumbai**, because satellite data covers the whole city at no extra cost.
- **Deep validation and showcase: 6 contrasting focus wards** with nearby public weather stations:

| Ward | Areas | Why |
|---|---|---|
| M/E | Govandi, Mankhurd, Deonar | Most vulnerable: dense informal settlements, landfill, many outdoor workers |
| L | Kurla, Saki Naka | Dense mixed industry and housing, transport hub |
| G/N | Dharavi, Dadar, Mahim | Very dense, huge informal workforce |
| K/E | Andheri East, MIDC, airport | Industrial, construction-heavy, near IMD Santacruz |
| A | Colaba, Fort | Coastal control with sea breeze, IMD Colaba observatory |
| P/S | Goregaon East, Aarey | Green control near forest (BMC splits P into P/N and P/S; the focus ward is P/S) |

Station locations to be confirmed during data collection.

**Stations found so far (A4, 1 Dec 2026).** Only sources whose real responses
were checked are listed:

| Ward | Station | Source | Collected? |
|---|---|---|---|
| K/E | Mumbai airport VABB (METAR), 19.10 N 72.86 E | Iowa Environmental Mesonet | Yes, hourly, from A4 |
| A | IMD Colaba (WMO 43057), 18.90 N 72.82 E | Meteostat | Not yet: Meteostat's hourly record for it ends on 24 Aug 2025, so it is history only |
| M/E, L, G/N, P/S | **None confirmed yet** | CPCB air-quality stations may cover them; needs the data.gov.in key (H4) | No |

## 7. Built so far (2026-11-14)

Web app and backend on branch `feat/web-app`: heat now, 7-day outlook, plan a job,
Mumbai ward map with time slider and hotspot ranking, symptom check with first aid,
water and hospitals near me (OpenStreetMap), sign-up with no password, settings,
pause, delete my data, alerts inbox, morning / peak / warm-night alerts, acclimatisation
(14 days of stricter limits), usage statistics, health heartbeat, open API docs.
Telegram and WhatsApp delivery is coded and switches on with credentials.

Decisions taken while building (change here if you disagree):

| Item | Decision |
|---|---|
| Web accounts | Device token, no password or phone number; Telegram linked with a one-time code |
| Warm night | Coolest hour from 22:00 to 06:00 at or above 28 °C (configurable) |
| Peak reminder | At most one per risk level per day, only inside the user's working hours |
| Morning alert | From 06:00 local; catches up until 09:59 if a run was missed |
| Map tiles (A3) | OpenFreeMap hosted vector style (Positron), free with no key; OpenStreetMap raster tiles only as a fallback when it is unreachable |
| Hosting (A3, changed 10 Dec 2026) | One **Azure for Students** VM (sign-up needs no credit card; replaces Oracle): Ubuntu 24.04, B2ats v2 (else B1s), Malaysia West (student policy blocks Indian regions), 2 GiB swap because the VM has 1 GiB. Docker Compose: app, Postgres 16, nightly backups (14 days), Caddy HTTPS on the free `<ip>.sslip.io` name (the Azure DNS label did not resolve on 10 Dec 2026). Exactly one app worker. Credit and the subscription last 12 months and renew while a student; nothing is ever charged |
| Schema changes (A3) | Alembic migrations, applied automatically when the app starts |
| Telegram sign-up | Possible inside the chat, no website needed. The account gets a web token like any other, but it is not shown in the chat (chat history is not a safe place for it); opening a bot-made account on the web comes later |
| Chat location | A shared pin is reduced to the 1 km forecast cell before anything is stored, even in the unfinished-flow state |
| Safety wording review | The doctor review pack is generated from the app's own text (`python -m scripts.review_pack`); a test fails if the text changes without rebuilding it, so changed wording goes back to the reviewer |
| Wind for WBGT (A1, accepted by Bhagya 1 Dec 2026) | Liljegren's stability-based 10 m to 2 m conversion with urban exponents and a 0.13 m/s floor, as in his C code and ECMWF `thermofeel`. On the recorded sample it lowers WBGT by up to 0.64 °C in sunny, light-wind hours |
| Abuse limits (A5) | Per IP, in memory: 5 sign-ups an hour and 10 a day, 60 place searches and 20 water lookups a minute, 5 alert previews an hour. Caddy's last `X-Forwarded-For` entry is the client. Bodies over 64 KB are refused |
| Consent (A5) | Sign-up (web or Telegram) needs agreement to the privacy notice; the time and policy version (`2026-12-10`) are stored on the account. Privacy and Terms pages follow India's DPDP Act 2023 |
| Retention (A5) | Sent alerts are deleted after 90 days. An account unused for 365 days gets one warning and is deleted 30 days later. Runs daily at 03:10 IST |
| Operator page (A5) | `/#/admin`, opened with `ADMIN_TOKEN`; counts only, no personal data. Disabled (404) when the token is not set |
| Logs (A5) | JSON lines; tokens, secrets, phone-like numbers and coordinates are redacted and stack traces are reduced to the error type |
| Browser notifications (B2) | Web Push with our own VAPID keys (no third-party account). A browser's subscription is stored per account (at most 5) and deleted with "delete my data" or when the push service says it is gone. iPhone: only for the site added to the Home Screen (iOS 16.4+) |
| Offline (B2) | A service worker keeps the app shell and only the last forecast, city map and meta response. Offline, the page shows that copy under a warning with the time it was saved; it is never shown as current. Accounts, alerts and search are never cached |
| Raw model archive (A4) | Once a day (10:05 UTC) the 00 UTC ECMWF IFS 0.25° open-data run is archived for the station cells, steps 0 to 48 h every 3 h, from ECMWF's AWS mirror (CC BY 4.0). Scoring only, never used for alerts. Adds `eccodes` (no account) |
| Account on a new device (10 Dec 2026, Bhagya) | Still no passwords. My alerts offers a private "keep my account" link (the browser's own key in the URL fragment, never sent in requests or logs). The Telegram bot's `/web` sends a one-use link valid 15 minutes; using it issues a new key, so the website signs out elsewhere. Only the code's hash is stored, on the user row, so "delete my data" removes it |

## 8. Open questions

- Review and submission dates from the project guide (roadmap task H8).
- Evaluation thresholds: the *proposed* marks in `docs/research/evaluation-plan.md` need the guide's agreement before they are frozen on OSF (H16).

The plan and the tech stack are in [`ROADMAP.md`](ROADMAP.md).
