# Published result

Files in this folder are written by the daily run (`python -m aircheck run`) and served by GitHub Pages.

| File | Content |
|---|---|
| `aircheck_panel.html` | the public panel (one file, data embedded; also opens from disk) |
| `aircheck_data.json` | the same data for notebooks |
| `map_points.geojson` | one point per city for the monitoring map on geoworldlook.vercel.app; `color`, `reading_band` and `reading_band_label` give the band of the latest measured PM2.5 (EEA index bands, grey `no_data` when the last measurement is older than 4 days) |
| `aircheck_history.json` | measured daily mean PM2.5 per station from 2022 for the time slider: `start`, `end`, `verified_until`, `bands`, `stations` (station id → one value per day from `start`, `null` = no valid measurement) |
| `reanalysis/index.json`, `reanalysis/YYYY/YYYY-MM-DD.png` | optional background for the history map: daily mean PM2.5 from the CAMS European air quality reanalysis (a model with EEA measurements assimilated, not a measurement), coloured with the same EEA bands, semi-transparent; `bounds` for an image overlay (rows in Web Mercator), `years.YYYY.type` (interim / validated), `days`, `missing`, `vs_stations`; written by the `reanalysis` workflow |
| `status.json` | last run, data quality gate, progress of the live confirmation test |

Live panel: https://geoworldlook.github.io/air-check/showcase/aircheck_panel.html

Do not edit these files by hand: the next run overwrites them.
