# Data card: Open-Meteo forecast archive

| | |
|---|---|
| What | The hourly forecast HeatShield uses (air temperature, humidity, surface pressure, 10 m wind, shortwave and direct radiation) for every station cell |
| Where from | Open-Meteo forecast API `https://api.open-meteo.com/v1/forecast` (live), and the Historical Forecast API `https://historical-forecast-api.open-meteo.com/v1/forecast` (back-fill) |
| Cells | Station position rounded to 2 decimals. Open-Meteo snaps each request to its nearest model grid point and returns that point's coordinates. For a Colaba cell (18.90, 72.82) the 29 Nov 2026 response came from 18.80 N, 72.92 E, which is over the sea: a reminder that coastal cells can be poorly represented |
| Live archive | Each hourly run stores the next 48 hours with `issued_at` = the hour we fetched it (UTC) and `lead_hours` = whole hours ahead, rounded up |
| Back-fill | The Historical Forecast API does not say when each value was issued. These rows use `source = open-meteo-historical`, `issued_at` = valid time and `lead_hours` = empty. Do not use them to judge how accuracy changes with lead time |
| Licence | CC BY 4.0. Open-Meteo asks for a link "Weather data by Open-Meteo.com" next to any place its data are displayed (<https://open-meteo.com/en/licence>, checked 1 Dec 2026) |
| Checked | A real Historical Forecast API response for two cells on 29 Nov 2026 is saved as `tests/fixtures/openmeteo_historical_forecast_2026-11-29.json` and parsed in `tests/test_collect.py` |
