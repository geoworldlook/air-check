"""Writes the panel (single HTML file with embedded data), JSON data, map points and run status to docs/showcase/.

Publikacja wyniku do docs/showcase/: panel (jeden plik HTML z danymi w środku), dane JSON, punkty mapy, stan.

Panel działa bez serwera (dane są wbudowane). Leaflet 1.9.4: skrypt z unpkg, arkusz stylów wbudowany
(aircheck/assets/), tak samo jak w AgriScreen.
"""

from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path
from typing import Dict

from . import config

ASSETS = Path(__file__).resolve().parent / "assets"
PANEL_URL = "https://geoworldlook.github.io/air-check/showcase/aircheck_panel.html"
WORDS = {"better": "forecast beats the rule 'tomorrow = today'", "worse": "the rule 'tomorrow = today' beats the forecast",
         "similar": "forecast and the rule 'tomorrow = today' are about equal", "insufficient": "too few days for a verdict"}


def pm25_band(latest_obs: Dict, run_date: str) -> Dict:
    """Przedział indeksu EEA dla ostatniego zmierzonego PM2.5 (kolor punktu na mapie).

    Pomiar starszy niż config.FRESH_DAYS od dnia przebiegu albo brak pomiaru daje jawne "no_data" (szary), nigdy
    przedział "good".
    """
    value, date = (latest_obs or {}).get("pm25"), (latest_obs or {}).get("date")
    fresh = (value is not None and date is not None and not math.isnan(value) and
             dt.date.fromisoformat(date) >= dt.date.fromisoformat(run_date) - dt.timedelta(days=config.FRESH_DAYS))
    if not fresh:
        key, label, color = config.PM25_NO_DATA
        return {"key": key, "label": label, "color": color}
    if value < 0:
        raise ValueError(f"ujemny średni dobowy PM2.5: {value}")
    for upper, key, label, color in config.PM25_BANDS:
        if value <= upper:
            return {"key": key, "label": label, "color": color}
    raise ValueError(f"PM2.5 {value} poza przedziałami config.PM25_BANDS")


def band_legend() -> list:
    """Legenda mapy: przedziały EEA i kolor braku świeżego pomiaru."""
    out, lower = [], 0.0
    for upper, key, label, color in config.PM25_BANDS:
        rng = f"> {lower:g}" if math.isinf(upper) else f"{lower:g}–{upper:g}"
        out.append({"key": key, "label": label, "color": color, "range": rng,
                    "upper": None if math.isinf(upper) else upper})
        lower = upper
    key, label, color = config.PM25_NO_DATA
    return out + [{"key": key, "label": label, "color": color, "range": "", "upper": None}]


def forecast_attribution(run_date: str) -> str:
    """Uznanie autorstwa prognoz CAMS według licencji Copernicus: średnie dobowe w punktach stacji = dane zmienione."""
    return (f"Forecast: contains modified Copernicus Atmosphere Monitoring Service information "
            f"{config.ARCHIVE_START[:4]}–{run_date[:4]}: CAMS European air quality forecasts, retrieved through Open-Meteo, "
            "daily means at the station locations computed by Air Check (the corrected forecast is Air Check's own "
            "regression on top of them). Neither the European Commission nor ECMWF is responsible for any use that may "
            "be made of the Copernicus information or data it contains.")


def with_bands(result: Dict) -> Dict:
    """Kopia wyniku z przedziałem PM2.5 przy każdej stacji (latest_obs_band) i legendą (pm25_bands)."""
    out = dict(result)
    out["pm25_bands"] = band_legend()
    out["attribution"] = forecast_attribution(result["run_date"])
    out["stations"] = [{**s, "latest_obs_band": pm25_band(s.get("latest_obs"), result["run_date"])}
                       for s in result["stations"]]
    return out


def _embed(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def panel_html(result: Dict, hist: Dict, reanalysis: Dict | None) -> str:
    """Panel z wbudowanymi danymi: wynik, historia pomiarów (suwak) i indeks tła z reanalizy (null, gdy brak)."""
    tpl = (ASSETS / "panel_template.html").read_text(encoding="utf-8")
    css = (ASSETS / "leaflet-1.9.4.css").read_text(encoding="utf-8") if (ASSETS / "leaflet-1.9.4.css").exists() else ""
    return (tpl.replace("/*LEAFLET_CSS*/", css).replace("/*DATA*/", _embed(result))
            .replace("/*HISTORY*/", _embed(hist)).replace("/*REANALYSIS*/", _embed(reanalysis)))


def map_points(result: Dict) -> Dict:
    """Punkty dla mapy monitorowania na stronie (GeoJSON; title i description trafiają do dymka)."""
    feats = []
    for s in result["stations"]:
        a = s["archive_365"]
        tom = s["forecast"]["tomorrow"]
        last = s.get("latest_obs") or {}
        band = s["latest_obs_band"]
        corr = s["forecast"].get("tomorrow_corrected")
        hr, hc = s["holdout"].get("raw_same_days", s["holdout"]["raw"]), s["holdout"]["corrected"]
        desc = (f"Measured at the station on {last['date']}: {last['pm25']} µg/m³ PM2.5"
                f"{' (' + band['label'] + ', EEA index bands)' if band['key'] != config.PM25_NO_DATA[0] else ''}. "
                if last.get("pm25") is not None else "")
        if corr is not None:
            desc += f"Corrected forecast for tomorrow: {corr} µg/m³ (raw Copernicus forecast: {tom if tom is not None else 'n/a'}). "
        else:
            note = s["forecast"].get("correction_note")
            desc += (f"Raw Copernicus forecast for tomorrow: {tom if tom is not None else 'n/a'} µg/m³"
                     + (f" ({note}). " if note else ". "))
        if hc.get("n"):
            desc += (f"Typical error in the hold-out year: corrected {hc['rmse_fc']}, raw {hr['rmse_fc']}, "
                     f"rule 'tomorrow = today' {hc['rmse_pers']} µg/m³.")
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [s["lon"], s["lat"]]},
                      "properties": {"project": "air-check", "id": s["id"], "title": f"Air Check · {s['city']}",
                                     "description": desc, "status": s["corrected_365"]["verdict"],
                                     "raw_status": a["verdict"], "updated": result["run_date"],
                                     "reading": last.get("pm25"), "reading_unit": "µg/m³ PM2.5",
                                     "reading_date": last.get("date"), "reading_band": band["key"],
                                     "reading_band_label": band["label"], "color": band["color"],
                                     "forecast_tomorrow": tom,
                                     "forecast_tomorrow_corrected": corr, "url": PANEL_URL}})
    return {"type": "FeatureCollection", "features": feats}


def status(result: Dict) -> Dict:
    return {"project": "air-check", "updated": result["updated"], "run_date": result["run_date"],
            "gate": result["gate"], "summary": result["summary"], "test": result["test"],
            "test_a2": result["test_a2"]}


def write_all(P: config.Paths, result: Dict) -> None:
    P.showcase.mkdir(parents=True, exist_ok=True)

    def dump(name: str, obj: Dict, indent=None) -> None:
        (P.showcase / name).write_text(json.dumps(obj, ensure_ascii=False, indent=indent), encoding="utf-8")

    result = with_bands(result)
    hist = {**result.pop("history"), "bands": result["pm25_bands"]}
    idx_path = P.reanalysis / "index.json"
    reanalysis = json.loads(idx_path.read_text(encoding="utf-8")) if idx_path.exists() else None
    dump("aircheck_data.json", result)
    dump("aircheck_history.json", hist)
    dump("map_points.geojson", map_points(result), indent=1)
    dump("status.json", status(result), indent=1)
    (P.showcase / "aircheck_panel.html").write_text(panel_html(result, hist, reanalysis), encoding="utf-8")
