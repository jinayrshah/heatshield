# Data card: ECMWF IFS open-data forecasts (raw archive)

| | |
|---|---|
| What | ECMWF's own IFS forecast, 0.25° grid, "oper" stream, 00 UTC run, steps 0 to 48 h every 3 h. Archived once a day for the station cells so B4 can compare Open-Meteo with the model it is built on |
| Where from | ECMWF open data, read from the AWS mirror `https://ecmwf-forecasts.s3.eu-central-1.amazonaws.com/<YYYYMMDD>/00z/ifs/0p25/oper/`. ECMWF lists the AWS, Azure and GCP copies as official replicas (<https://www.ecmwf.int/en/forecasts/datasets/open-data>, checked 10 Dec 2026). Each `.grib2` file has a JSON-lines `.index` with each field's byte range, so only six fields (~3 MB) per step are fetched |
| Licence | CC BY 4.0 and the ECMWF Terms of Use; redistribution allowed with attribution (same page, checked 10 Dec 2026). Attribution used: "Contains ECMWF open data (CC BY 4.0)." |
| Fields | `2t`, `2d`, `10u`, `10v`, `sp`, `ssrd` (surface). Stored as `forecast_archive` rows with source `ecmwf-ifs-0p25`: air °C, RH % (Magnus formula from 2t and 2d, Alduchov and Eskridge 1996), 10 m wind m/s, surface pressure hPa, shortwave W/m² |
| Radiation | `ssrd` is accumulated from the run start. We store the mean over the 3 h ending at the valid time. Open-Meteo's `shortwave_radiation` is a 1 h mean, so the two are not the same quantity at the hour |
| Not available | Direct radiation (`direct_radiation` is left empty). Hourly steps (open data is 3-hourly to 144 h) |
| Grid point | The model point nearest the cell. For the VABB cell (19.10 N, 72.86 E) eccodes picks **19.00 N, 72.75 E, 16 km away, which looks to be over the sea** off Mahim (not yet checked against the model's land-sea mask). A sea point runs cooler and damper by day, so B4 must check `lsm` and may need the nearest land point instead |
| History | The mirror keeps only recent days, so this cannot be back-filled: it only grows from the day it is deployed. The job also tries yesterday's run, so one missed day is caught up |
| Rate limits | The mirror answers `503 SlowDown` when asked too fast; the job waits and retries with back-off and pauses between steps |
| Checked | The real step-21 `.index` and `ssrd` field of the 9 Dec 2026 00 UTC run are saved in `tests/fixtures/` and decoded in `tests/test_ecmwf.py` (16.6 MJ/m² for that day, which is plausible for December). The mirror rate-limited the build sandbox, so `2t`, `2d`, `10u`, `10v` and `sp` were **not** decoded from real files here: check the first `collect:ecmwf` run on the operator page after deploy |
| Newer option | Since 20 Oct 2026 ECMWF also publishes 0.1° IFS fields. Not used yet: the files are about six times larger |
