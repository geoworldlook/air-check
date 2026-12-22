"""Offline self-test with synthetic data: whole pipeline on consecutive days, quality gate and unit tests.

Test bez sieci i bez kluczy: dane syntetyczne, cały potok dwa razy (dwa kolejne dni), bramka jakości,
testy jednostkowe modułów. To samo uruchamia CI przy każdej zmianie kodu.

    python -m aircheck selftest
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from . import config, core, correct, pipeline, publish, registry
from .sources import cams, eea

TODAY = dt.date(2026, 11, 14)
STATIONS = pd.DataFrame([
    dict(id="XX0001A", country="PL", city="Dobre", name="Test good", lat=52.0, lon=21.0, status="accepted"),
    dict(id="XX0002A", country="IT", city="Zle", name="Test bad", lat=45.0, lon=9.0, status="accepted"),
    dict(id="XX0003A", country="FR", city="Srednie", name="Test noisy", lat=48.0, lon=2.0, status="accepted"),
    dict(id="XX0004A", country="SE", city="Czyste", name="Test clean", lat=59.0, lon=18.0, status="accepted"),
])
FC_NOISE = {"XX0001A": 2.0, "XX0002A": 30.0, "XX0003A": 3.0, "XX0004A": 1.0}   # błąd reguły to ok. 4,4 µg/m³


def _truth(sid: str, days: pd.DatetimeIndex) -> np.ndarray:
    """Syntetyczny pył: sezon zimowy + powolne epizody + szum. Stały dla danej stacji i dnia."""
    k = int(sid[2:6])
    doy = days.dayofyear.to_numpy()
    base = (18 if k < 4 else 4) + (12 if k < 4 else 1) * np.cos(2 * np.pi * (doy - 15) / 365.25)
    n = days.to_julian_date().to_numpy().astype(int)
    slow = 6 * np.sin(n / 5.0 + k) + 4 * np.sin(n / 13.0 + 2 * k)
    noise = np.array([np.random.default_rng(1000 * k + int(v)).normal(0, 3) for v in n])
    return np.clip(base + slow + noise, 0.5, None)


def _fc(sid: str, days: pd.DatetimeIndex, salt: int) -> np.ndarray:
    n = days.to_julian_date().to_numpy().astype(int)
    k = int(sid[2:6])
    err = np.array([np.random.default_rng(7919 * k + 31 * salt + int(v)).normal(0, FC_NOISE[sid]) for v in n])
    return np.clip(_truth(sid, days) + err, 0.1, None)


class FakeSources(pipeline.Sources):
    """Atrapa źródeł: te same metody co Sources, bez sieci. `today` przesuwa się między przebiegami."""

    def __init__(self, today: dt.date, stale: bool = False, late: tuple = (), scale: float = 1.0):
        self.today, self.stale, self.late = today, stale, late      # late: stacje z pomiarami opóźnionymi o 3 dni
        self.scale = scale                                          # mnożnik prognozy na żywo (0 = same zera)

    def _obs(self, sid: str, a: str, b: str) -> pd.DataFrame:
        days = pd.date_range(a, b)
        d = pd.DataFrame({"pm25": _truth(sid, days), "n": 24, "stuck": False}, index=days)
        d.index.name = "date"
        if len(d) > 40:
            d.iloc[40, d.columns.get_loc("stuck")] = True       # jeden dzień z zaciętym czujnikiem
        return d

    def obs_verified(self, st):
        return self._obs(st["id"], "2022-01-01", "2025-12-31")

    def obs_utd(self, st):
        last = self.today - dt.timedelta(days=30 if self.stale else 3 if st["id"] in self.late else 1)
        return self._obs(st["id"], "2026-01-01", last.isoformat())

    def fc_archive(self, stations, start, end):
        days = pd.date_range(start, end)
        return pd.concat([pd.DataFrame({"date": days, "station": s, "pm25": _fc(s, days, 0)}) for s in stations["id"]],
                         ignore_index=True)

    def fc_live(self, stations):
        days = pd.date_range(self.today, periods=4)
        return pd.concat([pd.DataFrame({"date": days, "station": s, "pm25": self.scale * _fc(s, days, 1)}) for s in stations["id"]],
                         ignore_index=True)

    def model_run(self):
        return f"{self.today}T00:00Z"


def check(cond: bool, what: str) -> None:
    if not cond:
        raise AssertionError(what)
    print("  ok:", what)


def unit_tests() -> None:
    print("testy jednostkowe")
    # EEA: godziny w UTC+1 -> doba UTC; doba z 18 godzinami wchodzi, z 17 nie; zacięty czujnik oznaczony
    t = pd.date_range("2026-01-01 01:00", periods=24 * 4, freq="h")          # UTC+1, czyli doby UTC 1-4 stycznia
    v = np.r_[np.full(24, 10.0), np.arange(24) + 1.0, np.full(24, 7.0), np.arange(24) + 5.0]
    f = pd.DataFrame({"Start": t, "Value": v, "Validity": 1, "AggType": "hour"})
    f.loc[30:36, "Validity"] = -1                                            # doba 2: 17 ważnych godzin
    d = eea.daily_from_frame(f)
    check(list(d.index.strftime("%Y-%m-%d")) == ["2026-01-01", "2026-01-03", "2026-01-04"], "EEA: doby UTC i próg 18 godzin")
    check(bool(d.loc["2026-01-01", "stuck"]) and not bool(d.loc["2026-01-04", "stuck"]), "EEA: zacięty czujnik oznaczony")
    check(abs(d.loc["2026-01-04", "pm25"] - 16.5) < 1e-9, "EEA: średnia dobowa")
    dd = pd.DataFrame({"Start": pd.to_datetime(["2025-03-01", "2025-03-02"]), "Value": [12.0, -5.0], "Validity": [1, 1],
                       "AggType": "day"})
    check(len(eea.daily_from_frame(dd)) == 1, "EEA: wartości dobowe, ujemne odrzucone")
    check(eea.norm_id("SPO.IT1692A_6001_BETA") == "SPOIT1692A6001BETA", "EEA: normalizacja identyfikatora")
    # CAMS: średnia dobowa z godzin
    times = [f"2026-05-01T{h:02d}:00" for h in range(24)] + [f"2026-05-02T{h:02d}:00" for h in range(10)]
    m = cams.daily_mean(times, [float(h) for h in range(24)] + [1.0] * 10)
    check(len(m) == 1 and abs(m.iloc[0] - 11.5) < 1e-9, "CAMS: średnia dobowa i niepełna doba pominięta")
    check(list(cams._year_chunks("2023-11-01", "2025-02-01")) ==
          [("2023-11-01", "2023-12-31"), ("2024-01-01", "2024-12-31"), ("2025-01-01", "2025-02-01")], "CAMS: podział na lata")
    # miary
    days = pd.date_range("2026-01-01", periods=6)
    o = pd.Series([10, 30, 20, 40, 10, 30.0], index=days)
    x = core.paired(o, pd.Series([12, 28, 26, 30, 12, 20.0], index=days))
    check(len(x) == 5 and list(x["p"]) == [10, 30, 20, 40, 10], "pary: reguła „jutro jak dziś” to pomiar z dnia D-1")
    s = core.scores(x, 25.0)
    check(s["exceed_days"] == 3 and s["hits"] == 2 and s["misses"] == 1 and s["false_alarms"] == 1, "trafienia i fałszywe alarmy")
    check(abs(s["rmse_fc"] - (244 / 5) ** 0.5) < 0.01 and abs(s["skill"] - (1 - 244 / 2200)) < 0.001, "RMSE i skill")
    check(core.wilson(8, 10) == (0.49, 0.943), "przedział Wilsona")
    big = core.paired(pd.Series(_truth("XX0001A", pd.date_range("2025-01-01", periods=300)), index=pd.date_range("2025-01-01", periods=300)),
                      pd.Series(_fc("XX0001A", pd.date_range("2025-01-01", periods=300), 0), index=pd.date_range("2025-01-01", periods=300)))
    a, b = core.skill_ci(big, 7, 200, 1), core.skill_ci(big, 7, 200, 1)
    check(a == b and a[0] < a[1], "bootstrap blokowy powtarzalny")
    check(registry.coverage(pd.date_range("2022-01-01", "2022-12-31"), dt.date(2023, 7, 1)) == {2022: 100, 2023: 0},
          "kompletność roczna")
    # korekta prognozy: stały błąd +10 znika, a korekta nie zagląda w przyszłość
    idx = pd.date_range("2025-01-01", periods=200)
    truth = pd.Series(_truth("XX0001A", idx), index=idx)
    fc = truth + 10.0
    for name, fn in (("bias", correct.bias), ("kalman", correct.kalman), ("mos", correct.mos)):
        c = fn(truth, fc, 1)
        err_raw, err_cor = float((fc - truth).iloc[60:].abs().mean()), float((c - truth).iloc[60:].abs().mean())
        check(err_cor < 0.2 * err_raw, f"korekta {name}: stały błąd prognozy usunięty")
    a = correct.mos(truth, fc, 1)
    changed = truth.copy()
    changed.iloc[150:] += 50.0                               # zmiana przyszłych pomiarów nie może zmienić przeszłych korekt
    b = correct.mos(changed, fc, 1)
    check(np.allclose(a.iloc[:150], b.iloc[:150]), "korekta jest przyczynowa: przeszłość nie zależy od przyszłości")
    c2 = correct.mos(truth, fc, 2)
    changed2 = truth.copy()
    changed2.iloc[149] += 50.0
    check(np.isclose(c2.iloc[150], correct.mos(changed2, fc, 2).iloc[150]), "lag = 2: pomiar z wczoraj nie wpływa na dzisiejszą korektę")
    def band(v, d="2026-12-02"):
        return publish.pm25_band({"pm25": v, "date": d}, "2026-12-03")["key"]

    check([band(v) for v in (0.0, 5.0, 5.1, 15.0, 41.4, 50.0, 90.0, 140.0, 300.0)] ==
          ["good", "good", "fair", "fair", "moderate", "moderate", "poor", "very_poor", "extremely_poor"],
          "mapa: przedziały PM2.5 według indeksu EEA, granice włącznie")
    check(band(12.0, "2026-11-28") == "no_data" and band(None) == "no_data" and band(float("nan")) == "no_data"
          and publish.pm25_band(None, "2026-12-03")["key"] == "no_data", "mapa: brak świeżego pomiaru = szary, nie „good”")
    check(band(12.0, "2026-11-29") == "fair", "mapa: pomiar sprzed 4 dni jeszcze świeży (jak bramka)")


def repo_checks() -> None:
    print("pliki repozytorium")
    st = pd.read_csv(registry.STATIONS_CSV, encoding="utf-8")
    acc = st[st["status"] == "accepted"]
    check(len(acc) >= 20 and acc["id"].is_unique, f"rejestr: {len(acc)} stacji przyjętych, identyfikatory unikalne")
    check(acc["lat"].between(35, 72).all() and acc["lon"].between(-11, 32).all(), "rejestr: współrzędne w Europie")
    check(acc["url_verified"].str.startswith("https://").all() and acc["url_utd"].str.startswith("https://").all(),
          "rejestr: adresy plików")
    check((acc["min_cov"] >= registry.MIN_COVERAGE).all(), "rejestr: kompletność według reguły")
    proto = config.ROOT / config.PROTOCOL
    sha = hashlib.sha256(proto.read_bytes()).hexdigest()
    check(sha == config.PROTOCOL_SHA256, "protokół A1 niezmieniony od zapisania (SHA-256)")
    sha2 = hashlib.sha256((config.ROOT / config.PROTOCOL_A2).read_bytes()).hexdigest()
    check(sha2 == config.PROTOCOL_A2_SHA256, "protokół A2 niezmieniony od zapisania (SHA-256)")


def pipeline_test(work: Path) -> None:
    print("potok na danych syntetycznych:", work)
    quiet = lambda *_: None  # noqa: E731
    rc = pipeline.run(work, TODAY, backfill=True, sources=FakeSources(TODAY), stations=STATIONS, log=quiet)
    check(rc == 0, "przebieg 1 (rekonstrukcja): kod 0")
    day2 = TODAY + dt.timedelta(days=1)
    rc = pipeline.run(work, day2, sources=FakeSources(day2, late=("XX0004A",)), stations=STATIONS, log=quiet)
    check(rc == 0, "przebieg 2 (kolejny dzień): kod 0")
    P = config.paths(work)
    for name in ("aircheck_panel.html", "aircheck_data.json", "map_points.geojson", "status.json"):
        check((P.showcase / name).exists(), f"plik {name}")
    data = json.loads((P.showcase / "aircheck_data.json").read_text(encoding="utf-8"))
    by = {s["id"]: s for s in data["stations"]}
    check(len(by) == 4 and data["gate"]["passed"], "4 stacje, bramka przeszła")
    check(by["XX0001A"]["archive_365"]["verdict"] == "better", "dobra prognoza -> better")
    check(by["XX0002A"]["archive_365"]["verdict"] == "worse", "zła prognoza -> worse")
    check(by["XX0001A"]["forecast"]["tomorrow"] is not None and by["XX0001A"]["forecast"]["issued"] == day2.isoformat(),
          "prognoza na jutro z dzisiejszego wydania")
    check(by["XX0001A"]["live"]["n"] == 0 and data["test"]["H-A1"]["status"] == "in progress", "test na żywo w toku")
    check(by["XX0001A"]["qc"]["stuck_days"] == 2 and by["XX0001A"]["years"][0]["year"] == 2022, "kontrola jakości i lata od 2022")
    bad = by["XX0002A"]["holdout"]
    check(bad["corrected"]["rmse_fc"] < bad["raw"]["rmse_fc"] and data["summary"]["holdout"]["stations"] == 4,
          "okres odłożony: korekta zmniejsza błąd złej prognozy")
    check(by["XX0001A"]["forecast"]["tomorrow_corrected"] is not None, "skorygowana prognoza na jutro zapisana w dniu wydania")
    late = by["XX0004A"]["forecast"]
    check(late["tomorrow_corrected"] is None and late["tomorrow"] is not None
          and late["correction_note"] == f"no correction today: no station measurement for {TODAY.isoformat()}",
          "brak pomiaru z dnia D-2: korekta jawnie pominięta (null + powód), nie prognoza surowa")
    live = pipeline.read_table(P.forecast, "live", ["issue_date", "date"])
    check(len(live) == 2 * 4 * 4 and set(live["lead"]) == {0, 1, 2, 3}, "prognozy na żywo: 2 wydania, wyprzedzenie 0-3 dni")
    l1 = live[(live["lead"] == 1) & (live["issue_date"] == live["issue_date"].max())]
    check(l1.loc[l1["station"] != "XX0004A", "pm25_corr"].notna().all() and live.loc[live["lead"] != 1, "pm25_corr"].isna().all(),
          "korekta zapisana tylko dla prognozy na jutro")
    check(l1.loc[l1["station"] == "XX0004A", "pm25_corr"].isna().all(),
          "brak korekty zapisany jako brak (NaN), nie jako prognoza surowa")
    check(bad["corrected_lag2"]["n"] > 300 and data["summary"]["holdout"]["corrected_lag2_beats_persistence"] <= 4,
          "okres odłożony: wariant opisowy z pomiarem sprzed dwóch dni policzony")
    check(bad["raw_same_days"]["n"] == bad["corrected"]["n"] and bad["days_without_correction"] >= 0,
          "okres odłożony: surowa i skorygowana porównane na tych samych dniach")
    obs = pipeline.read_table(P.obs, "obs", ["date"])
    check(not obs.duplicated(["date", "station"]).any() and set(obs["src"]) == {"verified", "utd"}, "pomiary bez duplikatów")
    html = (P.showcase / "aircheck_panel.html").read_text(encoding="utf-8")
    check("XX0001A" in html and "/*DATA*/" not in html and "leaflet" in html.lower(), "panel zawiera dane i mapę")
    geo = json.loads((P.showcase / "map_points.geojson").read_text(encoding="utf-8"))
    check(len(geo["features"]) == 4 and geo["features"][0]["properties"]["title"].startswith("Air Check"), "punkty mapy")
    keys = {b["key"] for b in data["pm25_bands"]}
    check(all(f["properties"]["reading_band"] in keys and f["properties"]["color"].startswith("#") for f in geo["features"]),
          "punkty mapy: kolor według zmierzonego PM2.5")
    check(all(s["latest_obs_band"]["key"] in keys for s in data["stations"]) and "maplegend" in html, "panel: legenda PM2.5")
    hist = json.loads((P.showcase / "aircheck_history.json").read_text(encoding="utf-8"))
    n_days = (dt.date.fromisoformat(hist["end"]) - dt.date.fromisoformat(hist["start"])).days + 1
    check(hist["start"] == config.START and set(hist["stations"]) == set(by) and
          all(len(v) == n_days for v in hist["stations"].values()) and "history" not in data,
          "historia: jedna wartość na dobę dla każdej stacji, osobny plik")
    o1 = obs[(obs["station"] == "XX0001A") & (obs["stuck"] == 0)].set_index("date")["pm25"]
    d0 = o1.index[5]
    check(hist["stations"]["XX0001A"][(d0.date() - dt.date.fromisoformat(hist["start"])).days] == round(float(o1.iloc[5]), 1),
          "historia: wartość z tabeli pomiarów w dobrym dniu")
    check('id="history"' in html and "/*HISTORY*/" not in html and "/*REANALYSIS*/" not in html, "panel: historia wbudowana")
    # trzeci przebieg po 80 dniach na żywo: prognoza D+1 dobrej stacji ma werdykt, test ma policzone stacje
    src = FakeSources(TODAY)
    for i in range(2, 100):
        d = TODAY + dt.timedelta(days=i)
        src.today = d
        lv = pipeline.update_live(STATIONS, P, src, d, quiet)
        # korekta liczona w dniu wydania, jak w codziennym przebiegu (pomiary znane do tego dnia)
        ob = pipeline.update_obs(STATIONS, P, src, False, quiet, d)
        pipeline.add_live_correction(STATIONS, P, ob, pipeline.read_table(P.forecast, "archive", ["date"]), lv, quiet)
    end = TODAY + dt.timedelta(days=99)
    rc = pipeline.run(work, end, sources=FakeSources(end), stations=STATIONS, log=quiet)
    data = json.loads((P.showcase / "aircheck_data.json").read_text(encoding="utf-8"))
    by = {s["id"]: s for s in data["stations"]}
    check(rc == 0 and by["XX0001A"]["live"]["n"] >= 90, "po 100 dniach: pary prognozy na jutro policzone")
    check(data["test"]["final"] and data["test"]["H-A1"]["stations"] == 4 and data["test"]["H-A1"]["better"] == 3,
          "test potwierdzający zamknięty: 3 z 4 stacji lepsze")
    check(data["test"]["H-A1"]["status"] == "confirmed", "H-A1 potwierdzona na danych syntetycznych (3/4 >= 2/3)")
    check(data["test_a2"]["H-A3"]["stations"] == 4 and data["test_a2"]["H-A3"]["better"] >= 3, "test A2 na żywo policzony dla 4 stacji")
    # awaria archiwum prognoz (np. limit zapytań) nie zatrzymuje przebiegu: prognoza na żywo jest zapisana

    class NoArchive(FakeSources):
        def fc_archive(self, stations, start, end):
            raise RuntimeError("limit zapytań (429)")

    day3 = end + dt.timedelta(days=1)
    rc = pipeline.run(work, day3, sources=NoArchive(day3), stations=STATIONS, log=quiet)
    last = json.loads((P.logs / "last_run.json").read_text(encoding="utf-8"))
    live = pipeline.read_table(P.forecast, "live", ["issue_date", "date"])
    check(rc == 0 and last.get("warnings") and (live["issue_date"] == pd.Timestamp(day3)).any(),
          "awaria archiwum prognoz: przebieg trwa, prognoza na żywo zapisana, ostrzeżenie w stanie")
    # drugi przebieg tego samego dnia: nowsza prognoza dostaje nową korektę, a ta sama prognoza zachowuje zapisaną
    def tomorrow() -> pd.DataFrame:
        d = pipeline.read_table(P.forecast, "live", ["issue_date", "date"])
        return d[(d["lead"] == 1) & (d["issue_date"] == pd.Timestamp(day3))].set_index("station")

    first = tomorrow()
    pipeline.run(work, day3, sources=FakeSources(day3), stations=STATIONS, log=quiet)
    check(tomorrow()["pm25_corr"].equals(first["pm25_corr"]), "ponowny przebieg bez zmiany prognozy: korekta bez zmian")
    pipeline.run(work, day3, sources=FakeSources(day3, scale=2.0), stations=STATIONS, log=quiet)
    newer = tomorrow()
    check((newer["pm25"] > first["pm25"]).all() and newer["pm25_corr"].notna().all()
          and newer.loc["XX0001A", "pm25_corr"] > first.loc["XX0001A", "pm25_corr"] + 1, "nowsza prognoza tego samego dnia: korekta policzona od nowa")
    # same zera od dostawcy: przebieg kończy się błędem, wcześniejsza prognoza z tego dnia i panel zostają
    stamp = (P.showcase / "aircheck_data.json").read_bytes()
    rc = pipeline.run(work, day3, sources=FakeSources(day3, scale=0.0), stations=STATIONS, log=quiet)
    check(rc == 1 and tomorrow().equals(newer) and (P.showcase / "aircheck_data.json").read_bytes() == stamp,
          "prognoza równa zeru odrzucona: tabela i panel bez zmian")
    check(len(pipeline.drop_invalid(pd.DataFrame({"pm25": [0.0, -1.0, float("nan"), 0.95]}), "test", quiet)) == 1,
          "prognoza: zero, wartość ujemna i brak odrzucone")
    # bramka jakości: nieświeże pomiary zatrzymują publikację i nie ruszają panelu
    before = (P.showcase / "aircheck_data.json").read_bytes()
    late = end + dt.timedelta(days=40)
    rc = pipeline.run(work, late, sources=FakeSources(late, stale=True), stations=STATIONS, log=quiet)
    check(rc == 2 and (P.showcase / "aircheck_data.json").read_bytes() == before, "bramka jakości zatrzymała publikację")
    last = json.loads((P.logs / "last_run.json").read_text(encoding="utf-8"))
    check(last["status"] == "gate_failed", "stan przebiegu: gate_failed")
    check(pipeline.render(work, end, stations=STATIONS, log=quiet) == 0, "render z zapisanych tabel")


def main() -> int:
    try:
        unit_tests()
        repo_checks()
        with tempfile.TemporaryDirectory(prefix="aircheck_selftest_") as tmp:
            pipeline_test(Path(tmp))
    except AssertionError as e:
        print("SELFTEST: BŁĄD:", e)
        return 1
    print("SELFTEST: OK")
    return 0
