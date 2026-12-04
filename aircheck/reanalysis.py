"""Background layer for the history map: daily PM2.5 from the CAMS European air quality reanalysis.

Air Check - tło mapy historii: dobowy PM2.5 z europejskiej reanalizy CAMS.

Metoda:
1. Pobranie z Atmosphere Data Store (ADS) miesięcznych plików NetCDF ze stężeniami godzinowymi PM2.5 przy powierzchni
   (mediana zespołu modeli, siatka 0,1°). Reanaliza łączy model z pomiarami EEA przez asymilację danych; to nadal
   model, nie pomiar. Rok N jest dostępny jako „interim” (pomiary wstępne) w roku N+1, jako „validated” rok później.
2. Średnia dobowa z godzin UTC (tak jak średnie stacji); doba z mniej niż config.REANALYSIS_MIN_HOURS godzinami nie
   dostaje obrazka, a powód trafia do indeksu.
3. Przycięcie do config.REANALYSIS_BBOX, uśrednienie bloków config.REANALYSIS_COARSEN × COARSEN, przeliczenie wierszy
   na odwzorowanie Mercatora (Leaflet rozciąga obrazek liniowo w tym odwzorowaniu) i kolor według przedziałów
   indeksu EEA (config.PM25_BANDS), te same co dla kropek stacji.
4. Kontrola względem rzeczywistości: wartość reanalizy w komórce stacji (0,1°) kontra zmierzona średnia dobowa;
   błąd średni, mediana różnicy i korelacja w indeksie. Reanaliza asymiluje pomiary EEA (zapewne także tych stacji),
   więc zgodność nie jest niezależnym sprawdzianem.

Wynik: docs/showcase/reanalysis/RRRR/RRRR-MM-DD.png i docs/showcase/reanalysis/index.json.

Literatura i źródło: CAMS European air quality reanalyses, Atmosphere Data Store, DOI 10.24381/7cc0465a (licencja
CC-BY). Polecenie: python -m aircheck reanalysis --year RRRR (wymaga klucza ADS w zmiennej ADS_KEY i pakietów
z grupy [reanalysis]: cdsapi, xarray, netCDF4, pillow).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from . import config

LABEL = ("CAMS European reanalysis: a model ensemble with EEA station measurements assimilated, about 10 km, "
         "daily mean of hourly values. A model estimate, not a measurement.")
DISCLAIMER = ("Neither the European Commission nor ECMWF is responsible for any use that may be made of the Copernicus "
              "information or data it contains.")


def attribution(years) -> str:
    """Uznanie autorstwa według licencji Copernicus (pkt 1.3 / 5.1): dane zmienione, więc „Contains modified …”."""
    ys = sorted(int(y) for y in years)
    span = f"{ys[0]}" if ys[0] == ys[-1] else f"{ys[0]}–{ys[-1]}"
    return (f"Background contains modified Copernicus Atmosphere Monitoring Service information {span}: CAMS European "
            f"air quality reanalyses (Atmosphere Data Store, doi:{config.REANALYSIS_DOI}), daily means computed, "
            f"cropped, averaged to {0.1 * config.REANALYSIS_COARSEN:.1f}° and drawn as coloured images by Air Check. "
            + DISCLAIMER)


# ---------------------------------------------------------------- pobranie

def request(year: int, month: int) -> Dict:
    """Żądanie do ADS na jeden miesiąc. Nazwy pól według formularza zbioru; błąd ADS = wyjątek, bez zgadywania."""
    if year not in config.REANALYSIS_TYPE:
        raise KeyError(f"reanaliza: rok {year} nie ma rodzaju w config.REANALYSIS_TYPE")
    return {"variable": ["particulate_matter_2.5um"], "model": ["ensemble"], "level": ["0"],
            "type": [config.REANALYSIS_TYPE[year]], "year": [str(year)], "month": [f"{month:02d}"]}


def download(year: int, month: int, target: Path) -> Path:
    """Pobiera miesiąc do pliku target (ZIP albo NetCDF, zależnie od ADS). Klucz tylko ze zmiennej ADS_KEY."""
    key = os.environ.get("ADS_KEY")
    if not key:
        raise RuntimeError("reanaliza: brak klucza ADS w zmiennej środowiska ADS_KEY")
    import cdsapi                                        # grupa [reanalysis]
    client = cdsapi.Client(url=os.environ.get("ADS_URL", config.REANALYSIS_URL), key=key, quiet=True, progress=False)
    client.retrieve(config.REANALYSIS_DATASET, request(year, month), str(target))
    return target


def netcdf_files(path: Path, workdir: Path) -> List[Path]:
    """Pliki NetCDF z pobranego pliku: rozpakowanie ZIP albo sam plik."""
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.endswith(".nc")]
            if not names:
                raise ValueError(f"reanaliza: w {path.name} nie ma plików .nc ({z.namelist()})")
            z.extractall(workdir, members=names)
        return [workdir / n for n in names]
    return [path]


# ---------------------------------------------------------------- przetwarzanie

def hourly(files: List[Path]):
    """Godzinowy PM2.5 (µg/m³) jako DataArray (time, lat, lon); długości w zakresie -180..180, szerokości rosnąco."""
    import xarray as xr
    das = []
    for f in files:
        ds = xr.open_dataset(f)
        names = [v for v in ds.data_vars if "pm2p5" in v.lower() or "pm25" in v.lower()]
        if len(names) != 1:
            raise ValueError(f"reanaliza: {f.name}: oczekiwano jednej zmiennej PM2.5, są {list(ds.data_vars)}")
        da = ds[names[0]]
        ren = {d: n for d, n in (("latitude", "lat"), ("longitude", "lon")) if d in da.dims}
        da = da.rename(ren)
        extra = [d for d in da.dims if d not in ("time", "lat", "lon")]
        for d in extra:
            if da.sizes[d] != 1:
                raise ValueError(f"reanaliza: {f.name}: wymiar {d} ma {da.sizes[d]} wartości, oczekiwano 1 (powierzchnia)")
        da = da.squeeze(extra, drop=True)
        if not np.issubdtype(da["time"].dtype, np.datetime64):
            raise ValueError(f"reanaliza: {f.name}: czas nie jest datą ({da['time'].dtype}); sprawdź atrybut units")
        units = str(da.attrs.get("units", "")).replace(" ", "")
        if units and units not in ("µgm-3", "ugm-3", "microgm-3", "µg/m3", "ug/m3", "µgm**-3", "ugm**-3"):
            raise ValueError(f"reanaliza: {f.name}: nieoczekiwane jednostki PM2.5: {da.attrs.get('units')}")
        da = da.assign_coords(lon=((da["lon"] + 180) % 360) - 180).sortby("lon").sortby("lat")
        das.append(da.load())
    out = xr.concat(das, "time").sortby("time")
    return out.isel(time=~pd.Index(out["time"].values).duplicated())


def daily(da) -> tuple:
    """Średnie dobowe (doby UTC) i doby pominięte z powodem (za mało godzin)."""
    days = pd.DatetimeIndex(da["time"].values).floor("D")
    da = da.assign_coords(day=("time", days))
    counts = da["time"].groupby("day").count()
    mean = da.groupby("day").mean("time", skipna=False)
    keep = counts.values >= config.REANALYSIS_MIN_HOURS
    missing = {pd.Timestamp(d).strftime("%Y-%m-%d"): f"{int(n)} of 24 hours in the file"
               for d, n in zip(counts["day"].values[~keep], counts.values[~keep])}
    return mean.isel(day=keep), missing


def crop_coarsen(day_grid):
    """Przycięcie do BBOX i uśrednienie bloków; zwraca (wartości [lat rosnąco, lon], środki lat, środki lon)."""
    lo0, la0, lo1, la1 = config.REANALYSIS_BBOX
    g = day_grid.sel(lat=slice(la0, la1), lon=slice(lo0, lo1))
    if g.sizes["lat"] < 2 or g.sizes["lon"] < 2:
        raise ValueError(f"reanaliza: obszar {config.REANALYSIS_BBOX} poza siatką pliku")
    k = config.REANALYSIS_COARSEN
    if k > 1:
        g = g.coarsen(lat=k, lon=k, boundary="trim").mean()
    return g.values, g["lat"].values, g["lon"].values


def bounds(lat: np.ndarray, lon: np.ndarray) -> List[List[float]]:
    """Granice obrazka (krawędzie komórek) dla Leaflet: [[lat_min, lon_min], [lat_max, lon_max]]."""
    dlat, dlon = float(lat[1] - lat[0]), float(lon[1] - lon[0])
    return [[round(float(lat[0]) - dlat / 2, 4), round(float(lon[0]) - dlon / 2, 4)],
            [round(float(lat[-1]) + dlat / 2, 4), round(float(lon[-1]) + dlon / 2, 4)]]


def _merc(lat):
    return np.log(np.tan(np.pi / 4 + np.radians(lat) / 2))


def to_mercator_rows(values: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """Wiersze od północy, równo rozłożone w odwzorowaniu Mercatora (najbliższy wiersz siatki)."""
    (la0, _), (la1, _) = bounds(lat, np.array([0.0, 1.0]))
    rows = values.shape[0]
    y = np.linspace(_merc(la1), _merc(la0), rows, endpoint=False) - (_merc(la1) - _merc(la0)) / rows / 2
    lat_t = np.degrees(2 * np.arctan(np.exp(y)) - np.pi / 2)
    src = np.clip(np.rint((lat_t - lat[0]) / (lat[1] - lat[0])).astype(int), 0, len(lat) - 1)
    return values[src, :]


def colorize(values: np.ndarray) -> np.ndarray:
    """RGBA według przedziałów EEA (górna granica włącznie); brak wartości = przezroczysty."""
    rgba = np.zeros(values.shape + (4,), dtype=np.uint8)
    lower = -np.inf
    for upper, _key, _label, color in config.PM25_BANDS:
        m = (values > lower) & (values <= upper)
        rgba[m] = [int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16), config.REANALYSIS_ALPHA]
        lower = upper
    if np.nanmin(values) < 0:
        raise ValueError(f"reanaliza: ujemny PM2.5 ({np.nanmin(values)})")
    return rgba


def write_png(values: np.ndarray, lat: np.ndarray, path: Path) -> None:
    from PIL import Image                                # grupa [reanalysis]
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(colorize(to_mercator_rows(values, lat)), "RGBA").save(path, optimize=True)


def at_stations(day_mean, stations: pd.DataFrame) -> pd.DataFrame:
    """Wartość reanalizy (0,1°) w komórce każdej stacji: kolumny date, station, rean."""
    rows = []
    for _, s in stations.iterrows():
        v = day_mean.sel(lat=s["lat"], lon=s["lon"], method="nearest")
        for d, x in zip(v["day"].values, v.values):
            rows.append({"date": pd.Timestamp(d), "station": s["id"], "rean": float(x)})
    return pd.DataFrame(rows)


def agreement(pairs: pd.DataFrame) -> Dict:
    """Reanaliza kontra pomiar w komórce stacji (dni z obiema wartościami)."""
    x = pairs.dropna(subset=["rean", "pm25"])
    if not len(x):
        return {"n": 0}
    d = x["rean"] - x["pm25"]
    return {"n": int(len(x)), "stations": int(x["station"].nunique()), "bias": round(float(d.mean()), 2),
            "median_diff": round(float(d.median()), 2), "mae": round(float(d.abs().mean()), 2),
            "r": round(float(np.corrcoef(x["rean"], x["pm25"])[0, 1]), 3)}


# ---------------------------------------------------------------- przebieg

def process_month(files: List[Path], out_dir: Path, stations: pd.DataFrame, obs: pd.DataFrame) -> Dict:
    """Obrazki dób z plików jednego miesiąca; zwraca daty, pominięte doby, granice i pary ze stacjami."""
    da = hourly(files)
    mean, missing = daily(da)
    days, bnd = [], None
    for i in range(mean.sizes["day"]):
        g = mean.isel(day=i)
        if bool(np.isnan(g.values).all()):
            missing[pd.Timestamp(g["day"].values).strftime("%Y-%m-%d")] = "no values in the file"
            continue
        values, lat, lon = crop_coarsen(g)
        b = bounds(lat, lon)
        if bnd is not None and b != bnd:
            raise ValueError(f"reanaliza: zmiana siatki w pliku ({bnd} -> {b})")
        bnd = b
        day = pd.Timestamp(g["day"].values).strftime("%Y-%m-%d")
        write_png(values, lat, out_dir / day[:4] / f"{day}.png")
        days.append(day)
    good = obs[(obs["stuck"] == 0) & obs["pm25"].notna()][["date", "station", "pm25"]]
    pairs = at_stations(mean, stations).merge(good, on=["date", "station"], how="left")
    return {"days": days, "missing": missing, "bounds": bnd, "pairs": pairs}


def update_index(out_dir: Path, year: int, month_results: List[Dict]) -> Dict:
    """Dopisuje rok do docs/showcase/reanalysis/index.json (inne lata bez zmian)."""
    path = out_dir / "index.json"
    idx = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {
        "dataset": config.REANALYSIS_DATASET, "doi": config.REANALYSIS_DOI, "label": LABEL,
        "attribution": None, "path": "reanalysis/{year}/{date}.png", "bounds": None,
        "resolution_deg": round(0.1 * config.REANALYSIS_COARSEN, 2), "years": {}}
    bnds = {json.dumps(r["bounds"]) for r in month_results if r["bounds"]}
    if len(bnds) != 1:
        raise ValueError(f"reanaliza: rok {year}: różne albo brak granic siatki ({bnds})")
    b = json.loads(bnds.pop())
    if idx["bounds"] is not None and idx["bounds"] != b:
        raise ValueError(f"reanaliza: rok {year}: siatka inna niż w indeksie ({idx['bounds']} -> {b})")
    idx["bounds"] = b
    pairs = pd.concat([r["pairs"] for r in month_results], ignore_index=True)
    idx["years"][str(year)] = {
        "type": config.REANALYSIS_TYPE[year],
        "days": sorted(d for r in month_results for d in r["days"]),
        "missing": dict(sorted({k: v for r in month_results for k, v in r["missing"].items()}.items())),
        "vs_stations": agreement(pairs),
        "processed": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")}
    idx["years"] = dict(sorted(idx["years"].items()))
    idx["attribution"] = attribution(idx["years"])
    path.write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")
    return idx


def run(year: int, months: Optional[List[int]] = None, root: Optional[str] = None, quiet: bool = False) -> int:
    """Pobiera i przetwarza rok reanalizy; surowe pliki usuwa po każdym miesiącu.

    `months` (próba na kilku miesiącach) zapisuje wpis roku tylko z tych miesięcy; pełny rok nadpisuje go w całości.
    """
    from . import pipeline, registry
    P = config.paths(root)
    stations = registry.load()
    obs = pipeline.read_table(P.obs, "obs", ["date"])
    results = []
    for m in months or range(1, 13):
        work = Path(tempfile.mkdtemp(prefix=f"aircheck_rean_{year}{m:02d}_"))
        try:
            raw = download(year, m, work / "download")
            res = process_month(netcdf_files(raw, work), P.reanalysis, stations, obs)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        if not quiet:
            print(f"reanaliza {year}-{m:02d}: {len(res['days'])} dób, pominięte {len(res['missing'])}")
        results.append(res)
    idx = update_index(P.reanalysis, year, results)
    if not quiet:
        print(f"reanaliza {year}: zgodność ze stacjami {idx['years'][str(year)]['vs_stations']}")
    return 0
