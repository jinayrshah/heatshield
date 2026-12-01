# Data card: Mumbai airport (VABB) METAR, via the Iowa Environmental Mesonet

| | |
|---|---|
| What | Routine and special METAR reports for Chhatrapati Shivaji Maharaj International Airport, Mumbai (ICAO `VABB`), usually every 30 minutes |
| Where from | Iowa Environmental Mesonet (IEM), Iowa State University: ASOS/AWOS download service `https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py` |
| Station position | 19.1005 N, 72.8585 E, as IEM reports it. This is in ward **K/E**. Meteostat lists the IMD Santacruz station (WMO 43003) at 19.12 N, 72.85 E, about 2 km away |
| Variables we keep | Air temperature `tmpc` (°C), relative humidity `relh` (%), wind speed `sknt` (knots, stored as m/s at 10 m), altimeter setting `alti` (inches of mercury, stored as hPa). The full CSV row is kept in `raw` |
| Resolution | Temperature and dew point are whole degrees C (METAR). Wind is whole knots. Calm is reported as 0 |
| Pressure | `alti` is the altimeter setting (QNH, reduced to sea level), not station pressure. At 14 m elevation the two differ by about 2 hPa, which changes WBGT by much less than 0.1 °C |
| Licence | IEM: "The materials found on this website are in the public domain and may be used freely by anyone for any lawful purpose. Attributing the Iowa Environmental Mesonet of Iowa State University would be appreciated." (<https://mesonet.agron.iastate.edu/disclaimer.php>, checked 1 Dec 2026) |
| History | The service takes any date range; we back-fill a month per request. How far back VABB goes has **not been checked** yet |
| Checked | A real response for 29 Nov 2026 (48 reports, no gaps) is saved as `tests/fixtures/iem_vabb_2026-11-29.csv` and parsed in `tests/test_collect.py` |
| Not measured | Solar radiation and globe temperature. WBGT from these readings needs radiation from elsewhere (evaluation plan, target 3) |

## Cleaning

Nothing is changed or deleted. Each report gets flags (see `backend/collect.py`):
`range:<field>` outside the evaluation-plan limits, `step:air_c` for a change
of more than 6 °C within an hour, `gap_before` after more than 2 hours without
a report, `stuck` when air, humidity and wind are all identical for 6 hours or
more. Because METAR temperatures are whole degrees, a calm night can trip
`stuck`; flagged reports are reviewed, not dropped.
