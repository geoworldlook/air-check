"""Offline test of the CAMS reanalysis background layer on a synthetic NetCDF file (no network, no ADS key).

Test tła z reanalizy CAMS na syntetycznym pliku NetCDF: doby UTC, doba niepełna pominięta jawnie, przycięcie,
kolory przedziałów EEA, wiersze w odwzorowaniu Mercatora, zgodność ze stacją i indeks.
"""

import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

xr = pytest.importorskip("xarray")
Image = pytest.importorskip("PIL.Image")

from aircheck import config, reanalysis  # noqa: E402


def _month_file(path: Path) -> Path:
    """Dwie pełne doby i jedna niepełna (12 godzin); długości 335..44,9 jak w plikach CAMS, szerokości malejąco."""
    time = pd.date_range("2025-07-01", periods=60, freq="h")
    lat = np.round(np.arange(71.95, 29.99, -0.1), 2)
    lon = np.round(np.concatenate([np.arange(335.05, 360, 0.1), np.arange(0.05, 45, 0.1)]), 2)
    base = np.where(np.arange(len(time)) < 24, 4.0, 30.0)                # doba 1: Good, doba 2: Moderate
    data = np.broadcast_to(base[:, None, None, None], (len(time), 1, len(lat), len(lon))).astype("float32").copy()
    data[:, 0, (lat > 49) & (lat < 51), :] = 120.0                       # pas Very poor
    ds = xr.Dataset({"pm2p5_conc": (("time", "level", "latitude", "longitude"), data, {"units": "µg m-3"})},
                    coords={"time": time, "level": [0.0], "latitude": lat, "longitude": lon})
    nc = path.with_suffix(".nc")
    ds.to_netcdf(nc)
    with zipfile.ZipFile(path, "w") as z:                                 # ADS zwraca ZIP
        z.write(nc, "cams_pm25_202507.nc")
    return path


def test_reanalysis_month(tmp_path: Path) -> None:
    raw = _month_file(tmp_path / "download")
    files = reanalysis.netcdf_files(raw, tmp_path)
    stations = pd.DataFrame([{"id": "XX0001A", "lat": 52.2, "lon": 21.0}])
    obs = pd.DataFrame({"date": pd.to_datetime(["2025-07-01", "2025-07-02"]), "station": "XX0001A",
                        "pm25": [5.0, 26.0], "stuck": 0})
    out = tmp_path / "reanalysis"
    res = reanalysis.process_month(files, out, stations, obs)
    assert res["days"] == ["2025-07-01", "2025-07-02"]
    assert res["missing"] == {"2025-07-03": "12 of 24 hours in the file"}
    lo0, la0, lo1, la1 = config.REANALYSIS_BBOX
    (b_la0, b_lo0), (b_la1, b_lo1) = res["bounds"]
    assert abs(b_lo0 - lo0) < 0.11 and abs(b_lo1 - lo1) < 0.11 and abs(b_la0 - la0) < 0.11 and abs(b_la1 - la1) < 0.11

    img = np.asarray(Image.open(out / "2025" / "2025-07-02.png"))
    colors = {tuple(c) for c in img.reshape(-1, 4)}
    hexes = {f"#{r:02x}{g:02x}{b:02x}" for r, g, b, _ in colors}
    band = {k: c for _, k, _, c in config.PM25_BANDS}
    assert hexes == {band["moderate"], band["very_poor"]}
    assert {a for *_, a in colors} == {config.REANALYSIS_ALPHA}
    # pas 49–51°N w odwzorowaniu Mercatora: wiersz z obrazka odpowiada szerokości 50°N
    rows = np.where((img[:, 0, :3] == [int(band["very_poor"][i:i + 2], 16) for i in (1, 3, 5)]).all(axis=1))[0]
    merc = lambda la: np.log(np.tan(np.pi / 4 + np.radians(la) / 2))  # noqa: E731
    y_mid = merc(b_la1) - (rows.mean() + 0.5) / img.shape[0] * (merc(b_la1) - merc(b_la0))
    assert abs(np.degrees(2 * np.arctan(np.exp(y_mid)) - np.pi / 2) - 50.0) < 0.3

    idx = reanalysis.update_index(out, 2025, [res])
    y = idx["years"]["2025"]
    assert y["type"] == config.REANALYSIS_TYPE[2025] and y["days"] == res["days"] and y["missing"] == res["missing"]
    assert y["vs_stations"]["n"] == 2 and abs(y["vs_stations"]["bias"] - 1.5) < 1e-6
    saved = json.loads((out / "index.json").read_text(encoding="utf-8"))
    assert saved["path"] == "reanalysis/{year}/{date}.png"
    assert saved["attribution"].startswith("Background contains modified Copernicus Atmosphere Monitoring Service "
                                           "information 2025:") and "Neither the European Commission nor ECMWF" in saved["attribution"]


def test_reanalysis_needs_key(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("ADS_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ADS_KEY"):
        reanalysis.download(2025, 7, tmp_path / "x")
    with pytest.raises(KeyError):
        reanalysis.request(2019, 1)
