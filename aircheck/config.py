"""All Air Check settings in one place; method values come from the pre-registered protocols A1 and A2.

Ustawienia Air Check w jednym miejscu. Wartości metod pochodzą z protokołu (zmiana = nowa wersja protokołu)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

START = "2022-01-01"            # początek rekonstrukcji pomiarów (D-097)
ARCHIVE_START = "2023-11-01"    # początek archiwum prognoz u dostawcy
THRESHOLD = 25.0                # µg/m³: doba z wysokim pyłem (średnia dobowa PM2.5)
MIN_PAIRS = 60                  # najmniej par dni, żeby liczyć stację w teście
MIN_EXCEEDANCES = 10            # najmniej dni powyżej progu, żeby liczyć stację w H-A2
LIVE_TEST_START = "2026-11-16"  # pierwszy dzień docelowy testu potwierdzającego (protokół A1)
LIVE_TEST_DAYS = 90
GATE_MIN_FRESH_SHARE = 0.5      # bramka jakości: udział stacji ze świeżym pomiarem
FRESH_DAYS = 4                  # świeży = pomiar z ostatnich 4 dni
# Kolor punktu na mapie = ostatni zmierzony średni dobowy PM2.5 (µg/m³) w przedziałach Europejskiego Indeksu Jakości
# Powietrza EEA (rewizja 2024, ETC HE Report 2024/17; airindex.eea.europa.eu). EEA stosuje je do stężeń
# godzinowych; tu do średniej dobowej, co panel mówi wprost. (górna granica włącznie, klucz, etykieta, kolor)
PM25_BANDS = ((5.0, "good", "Good", "#50f0e6"), (15.0, "fair", "Fair", "#50ccaa"),
              (50.0, "moderate", "Moderate", "#f0e641"), (90.0, "poor", "Poor", "#ff5050"),
              (140.0, "very_poor", "Very poor", "#960032"), (float("inf"), "extremely_poor", "Extremely poor", "#7d2181"))
PM25_NO_DATA = ("no_data", f"No measurement in the last {FRESH_DAYS} days", "#8a8f88")   # brak świeżego pomiaru (FRESH_DAYS)
BOOT_BLOCK, BOOT_REPS, BOOT_SEED = 7, 400, 20261114
CHART_DAYS = 120

PROTOCOL = Path("docs") / "evidence" / "A1_protokol_prognozy.md"
PROTOCOL_SHA256 = "8e2999e3ad8fac92973575ba5a234f4448dfbab378c05e4dc50ccd4bf3fee268"

# Protokół A2: skorygowana prognoza (regresja MOS), metoda zamrożona
MOS_WINDOW = 365                # dni wstecz do dopasowania regresji
HOLDOUT = ("2025-11-16", "2026-11-15")   # okres odłożony, oceniany raz
LIVE_TEST_A2_START = "2026-11-18"
PROTOCOL_A2 = Path("docs") / "evidence" / "A2_protokol_korekta.md"
PROTOCOL_A2_SHA256 = "45a8fce0a7aa5bee6b5a865996604b97d3b29dc81aa0461170a0d230ed8f9c90"

# Historia na mapie (suwak czasu): dzienne pomiary stacji od START do ostatniego pomiaru (aircheck_history.json).
# Tło mapy: reanaliza europejska CAMS (zbiór ADS cams-europe-air-quality-reanalyses, mediana zespołu modeli z
# asymilacją pomiarów EEA, 0,1°). To model, nie pomiar. Średnia dobowa z godzin UTC, jak dla stacji.
REANALYSIS_DATASET = "cams-europe-air-quality-reanalyses"
REANALYSIS_URL = "https://ads.atmosphere.copernicus.eu/api"
REANALYSIS_DOI = "10.24381/7cc0465a"
# Rodzaj reanalizy dla roku: validated (pomiary zweryfikowane) albo interim (pomiary wstępne, rok po roku).
# Stan do sprawdzenia w ADS przy pierwszym pobraniu: zła wartość = błąd żądania, nie cicha zamiana.
REANALYSIS_TYPE = {2022: "validated_reanalysis", 2023: "validated_reanalysis",
                   2024: "interim_reanalysis", 2025: "interim_reanalysis"}
REANALYSIS_BBOX = (-6.0, 36.0, 32.0, 68.0)   # lon_min, lat_min, lon_max, lat_max: stacje Air Check z zapasem
REANALYSIS_COARSEN = 2                       # 0,1° -> 0,2°: lżejsze obrazki (ok. 10 KB na dobę)
REANALYSIS_ALPHA = 150                       # przezroczystość tła 0–255, żeby kropki stacji były na wierzchu
REANALYSIS_MIN_HOURS = 24                    # doba z mniejszą liczbą godzin = brak obrazka (jawnie w indeksie)


@dataclass(frozen=True)
class Paths:
    root: Path

    @property
    def obs(self) -> Path:
        return self.root / "data" / "obs"

    @property
    def forecast(self) -> Path:
        return self.root / "data" / "forecast"

    @property
    def logs(self) -> Path:
        return self.root / "data" / "logs"

    @property
    def showcase(self) -> Path:
        return self.root / "docs" / "showcase"

    @property
    def reanalysis(self) -> Path:
        return self.root / "docs" / "showcase" / "reanalysis"

    def ensure(self) -> "Paths":
        for p in (self.obs, self.forecast, self.logs, self.showcase):
            p.mkdir(parents=True, exist_ok=True)
        return self


def paths(root: str | os.PathLike | None = None) -> Paths:
    """Katalog roboczy: argument, zmienna AIRCHECK_ROOT albo katalog repozytorium."""
    return Paths(Path(root or os.environ.get("AIRCHECK_ROOT") or ROOT)).ensure()
