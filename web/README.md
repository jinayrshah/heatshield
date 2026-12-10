# web/

The HeatShield web app (React + TypeScript + Vite + MapLibre). Installable as a PWA.

| Page | What it does |
|---|---|
| Heat now | Risk right now, today's dangerous hours, hourly chart and table, 7-day outlook, "Get heat alerts on Telegram" card |
| Plan a job | Safest time windows for a job of N hours on a chosen day |
| City map | All 24 BMC wards coloured by risk, 48-hour time slider, hotspot ranking, usage stats |
| Feeling unwell | Step-by-step symptom check with first aid; water, shelters and hospitals near you |
| My alerts | Sign up (no password), alerts inbox, Telegram / WhatsApp, settings, pause, delete my data |
| Privacy, Terms | Plain-language notices (DPDP Act 2023); linked from the footer and the sign-up box |
| Operator (`#/admin`) | Job runs, deliveries, users by ward, stale forecasts; needs `ADMIN_TOKEN`, counts only |

```bash
npm install
npm run dev      # http://localhost:5173, forwards /api to the backend on :8000
npm run build    # output in dist/, served by the backend
```

Risk levels always show an icon and a word next to the colour, so they never rely on colour alone.

## Offline and notifications (B2)

- `public/sw.js`: service worker. Keeps the app shell and the last forecast, city map and meta response; offline, the page shows them under a warning with the time they were saved. Shows push notifications and opens My alerts when one is tapped.
- `src/push.ts`: asks permission and subscribes this browser; "Turn on notifications" is in My alerts.
- iPhone and iPad: notifications work only for the site added to the Home Screen (iOS 16.4+); the page says so instead of showing the button.
- The service worker registers only in the production build (`npm run build`), not in `npm run dev`.
