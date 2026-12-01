# HeatShield evaluation plan (pre-registration draft)

**Status: DRAFT, not yet frozen.** Version 0.1, 1 December 2026.
Thresholds marked *proposed* still need the project guide's agreement (roadmap
H8). Once agreed, this file is registered on OSF (osf.io) before 1 March 2027
and before the first pilot user is enrolled. After that, any change is added as
a dated amendment at the end of this file. Nothing above the amendments line is
edited again.

This plan says, for every claim HeatShield will make, what independent evidence
is collected, the exact calculation, and the mark it must reach. It follows
roadmap section 6. Results go in `docs/EVALUATION.md`, misses included.

## 0. Rules that apply to every target

1. **Report every target**, whether it passes, fails or cannot be measured. A
   target with too little data is reported as "not enough data", with the
   count, and never as a pass.
2. **No tuning on test data.** Any setting that could be tuned (model features,
   thresholds, the wind floor) is fixed before the test period starts. The
   date and git commit of the frozen system are recorded in `docs/EVALUATION.md`.
3. **Independent evidence only.** A target passes only on evidence produced
   outside HeatShield's code: a meter, a station, a delivery receipt, a person's
   answer, a reviewer's signature. A result checked only by our own code is
   labelled *unverified*.
4. **Missing data** is dropped hour by hour and the number dropped is reported.
   Nothing is filled in, interpolated or estimated to reach a mark.
5. **Reference worker.** Where a single risk level is needed, it is the level
   for *heavy work, acclimatised* (NIOSH REL, 415 W), the default at sign-up.
   Results for the other workloads are reported alongside, not used for the mark.
6. **Times** are local Mumbai time (IST). "Daytime" means hours starting 09:00
   to 16:00 inclusive (8 hours), when the sun is well above the horizon all year.
7. **Uncertainty.** Means are reported with a 95 % bootstrap interval (2,000
   resamples of whole days, so hours from the same day stay together).
   Proportions are reported with a 95 % Wilson interval. The pass mark is
   judged on the point estimate; the interval is always shown.
8. **Code.** Every number is produced by a script in the repository from saved
   raw data, so an examiner can rerun it from a clean checkout (target 11).

## 1. WBGT accuracy against a real instrument (A1, R3)

**Claim:** the WBGT HeatShield shows is close to what a WBGT instrument measures.

- **Evidence:** a calibrated WBGT meter that follows ISO 7243 (H13), or the R3
  sensor node, in an open sunny spot on campus. Record instrument make, model,
  serial, calibration date, globe diameter, and photos of the site.
- **Data:** instrument readings every 10 to 15 minutes, averaged to hourly
  means for the hour *ending* at each forecast hour (Open-Meteo values are means
  over the preceding hour). An hour counts only if at least 3 readings exist in it.
  Prediction: the HeatShield forecast for that hour and the site's 1 km cell,
  taken from the forecast archive (A4) as issued at or before 06:00 on the same
  day: the forecast the morning alert used.
- **Calculation**, over daytime hours:
  - error = predicted WBGT − measured WBGT (°C)
  - MAE = mean of |error|; bias = mean of error
  - also: the share of hours where the risk level (reference worker) is the
    same, one level apart, or two or more apart.
- **Secondary (to tell model error from forecast error):** where the site also
  records air temperature, humidity, wind and solar radiation, run the same
  model on those measurements and report MAE and bias again.
- **Pass (proposed):** MAE ≤ 1.0 °C and bias within ±0.5 °C, with at least 15
  days and 120 daytime hours of data.
- **Note:** a 50.8 mm globe (the model's) reads differently from a 150 mm
  globe (ISO 7243). If the instrument uses another size, the comparison uses the
  instrument's own WBGT and states the size; no correction is invented.

## 2. Uptime and restore (A3)

**Claim:** the service is up when people need it, and data can be recovered.

- **Evidence:** an external free uptime monitor (for example UptimeRobot)
  checking `/api/health` every 5 minutes; a restore done by hand on a fresh VM.
- **Calculation:** uptime = checks returning HTTP 200 ÷ all checks, from the
  first pilot enrolment to the end of the pilot. Monitor outages are excluded
  only if the monitor's own status page records them.
- **Restore:** take the latest nightly backup, restore it on a new VM, start
  the app, and compare row counts of every table with the live database at the
  backup time.
- **Pass:** uptime ≥ 99 %; restore serves `/api/health` as healthy and every
  row count matches.

## 3. Dangerous-hour detection against weather stations (A4, B4)

**Claim:** when the forecast says an hour is dangerous, it usually is, and
dangerous hours are rarely missed.

- **Evidence:** hourly observations from IMD Santacruz and Colaba (via
  Meteostat) and the airport METAR (VABB), not used anywhere in building the
  forecast. CPCB stations are added if their records pass the quality checks
  below.
- **Observed WBGT:** the model run on the station's air temperature, humidity,
  wind and pressure. Stations do not measure solar radiation, so the observed
  case uses ERA5 reanalysis radiation for that hour. This is stated as a
  limitation: the "observed" WBGT shares the model and the radiation source.
- **Forecast WBGT:** the archived forecast for the station's 1 km cell, issued
  at or before 06:00 that day.
- **Quality checks on station data**, decided now: drop hours with air
  temperature outside 10 to 48 °C, humidity outside 5 to 100 %, wind below 0
  or above 30 m/s, or a jump of more than 6 °C from the previous hour.
- **Event:** an hour at level High or Extreme for the reference worker.
- **Calculation**, over all hours (day and night) from 1 March to 31 May 2027:

  |  | Observed dangerous | Observed not dangerous |
  |---|---|---|
  | **Forecast dangerous** | a (hit) | b (false alarm) |
  | **Forecast not dangerous** | c (miss) | d |

  - Probability of detection POD = a ÷ (a + c)
  - False alarm ratio FAR = b ÷ (a + b)
  - Also reported: the list of every missed hour (c) with its date, station and
    both WBGT values.
- **Pass (proposed):** POD ≥ 0.9 and FAR ≤ 0.4, with at least 20 observed
  dangerous hours (a + c ≥ 20). Fewer than 20: "not enough data".

## 4. Street-level model beats the raw forecast (C2, C3)

**Claim:** the machine-learning correction makes air temperature closer to
what stations measure, without hiding dangerous hours.

- **Evidence:** the same station observations as target 3, held out as below.
- **Leave-one-station-out:** for each station, train on all other stations and
  predict the held-out one. **Later-weeks test:** train on data before
  1 April 2027, test on 1 April to 31 May 2027.
- **Calculation**, for each test: RMSE of air temperature for the model and for
  the raw forecast at the same hours; improvement = 1 − RMSE_model ÷ RMSE_raw.
  Dangerous-hour misses (c in target 3) counted for both.
- **Pass (proposed):** improvement ≥ 10 % in the pooled leave-one-station-out
  test *and* in the later-weeks test, *and* the model's misses are no more than
  the raw forecast's in both tests. Every station's own result is listed.

## 5. Medical review of safety wording (A5)

- **Evidence:** a doctor or public-health faculty member (H12) reviews every
  item in `docs/research/doctor-review-pack.md` and signs the sign-off table.
- **Pass:** every item is marked "approved", or "change requested" with the
  change made and re-approved, before the first pilot user is enrolled.
  Reviewer name, role, date and the git commit reviewed are recorded in
  `docs/research/safety-review.md`.

## 6. Messaging flows (A2, B1)

- **Evidence:** real Telegram and WhatsApp messages, saved once from the live
  services and replayed in tests; one real round trip (sign-up, alert, stop)
  shown as a screenshot or transcript with personal details removed.
- **Pass:** every saved flow passes in CI, and one real round trip per channel
  is shown.

## 7. Morning alerts arrive on time (D1)

- **Evidence:** the provider's own status. WhatsApp sends a "delivered" status
  to our webhook. Telegram has no delivery receipt; its "message accepted"
  reply is used and called "accepted", not "delivered".
- **Data needed (gap):** the system must store, per alert and channel, the time
  of the provider's reply or status. Today it stores only the alert's creation
  time. This is added in D1 before the pilot.
- **Calculation:** over pilot days, for active users with morning alerts on:
  on-time share = morning alerts with delivered (WhatsApp) or accepted
  (Telegram) time ≤ 06:15 ÷ morning alerts due. Web-inbox-only users are
  reported separately, as their delivery is the database row.
- **Pass (proposed):** on-time share ≥ 99 % per channel.

## 8. Workers understand and act on the alerts (R1, D1)

- **Evidence:** workers' own answers to the two in-chat questions after their
  3rd and 10th alert, and the end-of-pilot survey.
  - Q1 "Did you understand today's heat message?" Yes / Partly / No
  - Q2 (asked only the day after a High or Extreme day) "Did you change
    anything at work because of the message?" Yes / No / Could not
- **Calculation:** understood = Yes answers to Q1 ÷ all answers to Q1 (Partly
  counts as not understood). Changed = Yes answers to Q2 ÷ all answers to Q2.
  One answer per person per question time; response rate reported alongside.
- **Pass (proposed):** understood ≥ 70 % and changed ≥ 30 %, each with at least
  15 answers.

## 9. Usability (R6)

- **Evidence:** the standard 10-item System Usability Scale (Brooke 1996),
  filled in by test users after set tasks.
- **Calculation:** for each person, odd items score (answer − 1), even items
  score (5 − answer); SUS = sum × 2.5. Report the mean and every score.
- **Pass:** mean SUS ≥ 68, with at least 8 people.

## 10. Health outcome (R5)

There is **no pass mark**; the result is reported whatever it shows.

- **Evidence:** daily all-cause death registrations for Mumbai (MCGM, via H14),
  as many years as can be obtained. If they cannot be obtained, this is stated
  and nothing is substituted.
- **Exposure:** daily maximum WBGT for Mumbai from ERA5 (and stations where
  available), computed with the same model.
- **Model**, decided now: quasi-Poisson time-series regression with a
  distributed lag non-linear model (R package `dlnm`): cross-basis of daily
  maximum WBGT with a natural spline (knots at the 10th, 75th and 90th
  percentiles) and lags 0 to 10 days (natural spline, 3 df on the log scale);
  natural spline of time with 7 df per year; day of week.
- **Reported:** the cumulative exposure-response curve with 95 % interval; the
  minimum-mortality WBGT; and the cumulative relative risk at the mean daily
  maximum WBGT of days HeatShield would have marked High or Extreme for the
  reference worker, against the minimum-mortality WBGT.
- **Sensitivity checks**, decided now: lags 0 to 7 and 0 to 14; 6 and 8 df per
  year for time; air temperature instead of WBGT.
- **Limits stated in the report:** all-cause, city-level, no causes of death,
  no individual exposure.

## 11. Anyone can rerun the numbers (all)

- **Pass:** from a clean checkout, `docs/EVALUATION.md` can be regenerated by
  the documented commands, and every number in it matches. Raw data that cannot
  be published (for example death counts under a data agreement) is described,
  with the script that used it.

## Sign-off before freezing

| Role | Name | Date | Agreed thresholds (or changes) |
|---|---|---|---|
| Student (Bhagya) | | | |
| Project guide | | | |

OSF link: *(added when registered)*

---

## Amendments

*(None yet. Each amendment: date, what changed, why, and whether any data had
been seen when it was made.)*
