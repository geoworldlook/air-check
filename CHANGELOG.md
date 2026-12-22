# Changelog

Versions follow semantic versioning (major.minor.patch).

## 1.5.3 - 2026-12-22

- **Panel on a phone.** The page was about 650 px wide on a 390 px screen, because the table of the selected city pushed
  the layout apart. It now fits the screen. On a computer the same table no longer sticks out of its card.
  Layout only; data, calculations and texts unchanged.

## 1.5.2 - 2026-12-22

- **Zero forecasts are rejected.** On 2026-12-15 the provider returned 0.0 µg/m³ for every station and two runs
  published it for a few hours. A daily mean of zero, below zero or empty is now dropped before saving (the lowest
  value in the whole archive is 0.95 µg/m³). If nothing is left, the run fails loudly and the earlier forecast of the
  day and the panel stay as they were. The quality gate now counts stations with a forecast for tomorrow.
- **A newer forecast gets a new correction.** When a later run of the same day saved a newer raw forecast, the corrected
  value stayed from the first run. In 171 of 823 station-days the saved correction is off by more than 1 µg/m³. The
  correction is now recomputed together with the raw forecast. Saved values are not rewritten: the deviation, the
  recomputed values and the rule for the final verdict are in `docs/evidence/A2_odstepstwa.md`.
- **Backtest and tomorrow told apart.** "27 of 27 cities" comes from the hold-out year, where the correction knows the
  measurement of the day before. The forecast for tomorrow only has the one from two days before the target day. The same year
  with that older measurement gives 25 of 27 cities and a median error of 4.7 instead of 4.0 µg/m³ (descriptive, not
  part of the protocol). Panel and README now say so. New fields: `holdout.corrected_lag2` per station,
  `corrected_lag2_beats_persistence` and `median_rmse_corrected_lag2` in the summary (additive).
- Station name fixed: Milano Pascal Città Studi (broken character).

## 1.5.1 - 2026-12-04

- **Copernicus attribution as the licence asks** (CAMS licence, points 1.2–1.3): "Contains modified Copernicus
  Atmosphere Monitoring Service information [years]" with what was changed, plus "Neither the European Commission nor
  ECMWF is responsible…", for the forecast (`attribution` in `aircheck_data.json`) and for the reanalysis background
  (`attribution` in `reanalysis/index.json`, rebuilt from the years present).
- Reanalysis background downloaded for 2022–2025 (2022–2023 validated, 2024–2025 interim): 1,461 days, none
  skipped, about 4 MB of images. At the 27 stations, per year: mean difference +0.5 to +0.9 µg/m³, correlation
  0.90–0.92 (about 9,600 station-days a year; not independent, the stations are assimilated).
- Legend: a grey dot on a past day reads "No measurement that day".

## 1.5.0 - 2026-12-04

- **History on the map.** A time slider (day by day, jump to a month, play) shows the measured daily mean PM2.5 at
  each station from 2022 in the EEA index colours. A day without a valid measurement is a grey dot; nothing is filled
  in. New export `docs/showcase/aircheck_history.json` (also embedded in the panel); `aircheck_data.json` is unchanged
  apart from `pm25_bands[].upper`.
- **Background from the CAMS European reanalysis (optional layer).** New command `python -m aircheck reanalysis --year
  YYYY` and a manual workflow `reanalysis.yml`: monthly files from the Atmosphere Data Store → daily mean (UTC) →
  crop, 0.2° → PNG per day in the same EEA colours, semi-transparent, rows in Web Mercator for the map. The panel
  labels it as a model with assimilated EEA measurements, not a measurement, and reports its agreement with the
  stations per year (not an independent check, because the stations were assimilated). Needs an ADS account and the
  repository secret `ADS_KEY`; until then the panel says the background is not downloaded yet. The request fields
  for the ADS form are unverified until the first run, which fails loudly on a wrong field.
- Extra dependencies only for this command: `pip install -e ".[reanalysis]"` (cdsapi, xarray, netCDF4, pillow).
- Tests: history export (one value per day, values from the table) and the reanalysis processing on a synthetic
  NetCDF file (UTC days, incomplete day reported, crop, colours, Mercator rows, agreement, index).

## 1.4.0 - 2026-12-04

- **Map colour = measured PM2.5.** Before, the panel map showed the verdict of the raw forecast and the website map
  the verdict of the corrected forecast (green for 26 of 27 cities), which read as "the air is clean". Now each point
  takes the colour of the latest measured daily mean PM2.5 at the station, in the bands of the EEA European Air
  Quality Index (2024 revision: Good 0–5, Fair 5–15, Moderate 15–50, Poor 50–90, Very poor 90–140, Extremely poor
  above 140 µg/m³). The EEA applies these bands to hourly values; the panel says that it uses them for the daily
  mean. A measurement older than 4 days (`FRESH_DAYS`) gives a grey "no measurement" point, never "Good".
- Bands in `config.PM25_BANDS`. New fields: `latest_obs_band` per station and `pm25_bands` (legend) in
  `aircheck_data.json`; `reading_band`, `reading_band_label`, `color` in `map_points.geojson` (additive; `status`
  and `raw_status` unchanged). The panel legend is generated from `pm25_bands`.
- Verdicts (better / similar / worse) stay in the table and the city card. Calculations unchanged.

## 1.3.0 - 2026-11-30

- **A day without a correction is no longer stored as corrected.** `correct.mos` has a new `fallback` flag. The
  pipeline uses `fallback=False`: when the station measurement needed by the regression is missing, the corrected
  value is empty instead of a copy of the raw forecast. Before, 22 of 459 saved day-ahead forecasts (about 5%) were
  raw values in the `pm25_corr` column; the live test of protocol A2 now skips them (recognised by equality with
  the raw value).
- **The correction for tomorrow is computed on the issue day only.** Older rows without a correction stay empty, so
  a station measurement that arrived later cannot be used for a forecast that was already issued.
- **Corrected and raw forecast compared on the same days** (hold-out year and live test H-A4). New fields
  `holdout.raw_same_days`, `holdout.days_without_correction` and, in the summary, `days_corrected`. The published
  hold-out results do not change: 9,320 station-days, none of them without a correction (a day without the previous
  day's measurement had already no pair for the rule "tomorrow = today").
- **Tests:** `pytest` runs the self-tests in CI (`tests/test_selftest.py`); the end-to-end test now computes the
  correction day by day, as the daily run does.

## 1.2.0 - 2026-11-30

- **No silent fallback in the corrected forecast:** the correction for tomorrow needs the station measurement from
  the day before the issue day. Without it the regression returns the raw forecast, which the panel and the map
  showed as "corrected" (7 of 27 cities on 2026-11-30). Now `tomorrow_corrected` is `null` on such days and
  the new field `forecast.correction_note` gives the reason; the panel shows the raw forecast labelled as raw.
  The archive and hold-out statistics are unchanged (decision of 2026-11-30). Self-test covers the case.
- **Panel map fix:** the station markers on the panel map were invisible. The page-wide rule `svg{width:100%}` for
  charts also applied to the Leaflet marker layer and gave it zero size. The rule now applies to charts only
  (`svg[role="img"]`). The next automatic run publishes the fixed panel.

## 1.1.0 — 2026-11-16

- **Corrected forecast (protocol A2):** a station-level regression (model output statistics): measurement =
  a + b · forecast + c · last known measurement, fitted on the previous 365 days, causal. Chosen among 12 variants
  of five literature methods on data up to 2025-11-15 (`notebooks/experiments/A2_wybor_korekty.py`), then fixed.
- **Hold-out year 2025-11-16 to 2026-11-15, computed once:** the corrected forecast beats persistence in 27 of 27
  cities and beats the raw forecast in 27 of 27 (raw forecast: 13 of 27). Results: `docs/evidence/A2_wyniki.md`.
- **Live:** the corrected day-ahead forecast is saved on the issue day next to the raw one (`pm25_corr`);
  live test window 2026-11-18 to 2027-02-15.
- **Panel:** raw and corrected forecast side by side; corrected forecast for tomorrow; hold-out table.
- **Registry cleanup:** `stations.csv` now holds only active stations (27). New rule: at least 75% of days in the
  last 90 days; Bergen removed for missing current data. Deviations from protocol A1: `docs/evidence/A1_odstepstwa.md`.
- **Robust schedule:** three scheduled attempts a day, patient retry on provider rate limits, the live forecast
  is saved before the archive refresh, the failure issue is closed automatically after a successful run.

## 1.0.0 — 2026-11-14

First version, built in the GeoWorldLook project standard (decision D-096).

- **Package `aircheck`:** `python -m aircheck run | backfill | render | publish | selftest | settings | stations`.
- **Sources:** station measurements from the EEA Air Quality Download Service (verified and up-to-date data);
  CAMS European air quality forecast through the Open-Meteo Air Quality API.
- **Station registry:** 28 cities in 7 countries chosen by a written rule (urban background station, PM2.5 in both
  EEA feeds, at least 75% of days in every year since 2022); 19 candidate cities excluded with reasons.
- **Reconstruction:** measurements since 2022-01-01, archived forecasts since 2023-11-01.
- **Scores:** RMSE, skill against persistence with a block-bootstrap interval, critical success index for days
  above 25 µg/m³; verdict per city.
- **Data quality gate** before publication; failed daily runs open an issue.
- **Published result:** panel (one HTML file), data JSON, map points (GeoJSON), run status in `docs/showcase/`.
- **Automation:** daily run in GitHub Actions; CI with linter, offline end-to-end test and container build.
- **Protocol A1** for the live confirmation test (2026-11-16 to 2027-02-13), registered before the first test day.
