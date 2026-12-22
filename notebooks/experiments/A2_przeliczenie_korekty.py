"""Recomputes the live corrected forecasts (protocol A2) from the repository history, issue day by issue day.

Przeliczenie korekty z testu na żywo (protokół A2) na podstawie historii repozytorium.

Do wersji 1.5.1 korekta zostawała z pierwszego przebiegu dnia, nawet gdy późniejszy przebieg zapisał nowszą prognozę
surową (opis: docs/evidence/A2_odstepstwa.md). Skrypt bierze dla każdego dnia wydania ostatni zapis tabel z tego dnia
(pomiary, archiwum, prognozy na żywo) i liczy korektę tym samym kodem, `correct.mos` z lag = 2. Używa więc tylko
tego, co było w repozytorium w dniu wydania. Tabel w data/ nie zmienia.

    python notebooks/experiments/A2_przeliczenie_korekty.py      (wymaga pełnej historii gita)

Wynik: docs/evidence/A2_korekta_przeliczona.csv
"""

from __future__ import annotations

import io
import subprocess
from pathlib import Path
from typing import Dict, List

import pandas as pd

from aircheck import config, correct

OUT = config.ROOT / "docs" / "evidence" / "A2_korekta_przeliczona.csv"
DAY = pd.Timedelta(days=1)


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(config.ROOT), *args], check=True, capture_output=True, encoding="utf-8").stdout


def table(sha: str, prefix: str, years: List[int], dates: List[str]) -> pd.DataFrame:
    folder = "obs" if prefix == "obs" else "forecast"
    parts = [pd.read_csv(io.StringIO(git("show", f"{sha}:data/{folder}/{prefix}_{y}.csv")), parse_dates=dates) for y in years]
    return pd.concat(parts, ignore_index=True)


def wide(d: pd.DataFrame) -> pd.DataFrame:
    return d.pivot_table(index="date", columns="station", values="pm25", aggfunc="first")


def history() -> Dict[pd.Timestamp, List[str]]:
    """Dzień wydania -> commity, w których był ostatnim wydaniem (od najstarszego)."""
    out: Dict[pd.Timestamp, List[str]] = {}
    for sha in git("log", "--reverse", "--format=%H", "--", "data/forecast/live_2026.csv").split():
        live = table(sha, "live", [2026], ["issue_date", "date"])
        out.setdefault(live["issue_date"].max(), []).append(sha)
    return out


def main() -> None:
    rows = []
    days = history()
    days.pop(max(days))                      # ostatni dzień wydania może mieć jeszcze kolejny przebieg
    for issue, shas in days.items():
        target = issue + DAY
        if target < pd.Timestamp(config.LIVE_TEST_A2_START):
            continue
        first = table(shas[0], "live", [2026], ["issue_date", "date"])
        first = first[(first["issue_date"] == issue) & (first["date"] == target)].set_index("station")["pm25"]
        sha = shas[-1]
        live = table(sha, "live", [2026], ["issue_date", "date"])
        obs = table(sha, "obs", [2024, 2025, 2026], ["date"])
        o = wide(obs[(obs["stuck"] == 0) & obs["pm25"].notna()])
        arch = wide(table(sha, "archive", [2024, 2025, 2026], ["date"]))
        l1 = wide(live[live["lead"] == 1])
        now = live[(live["issue_date"] == issue) & (live["lead"] == 1)].set_index("station")
        idx = pd.date_range(target - pd.Timedelta(days=config.MOS_WINDOW + 60), target)
        for sid, r in now.iterrows():
            f = l1[sid].reindex(idx).combine_first(arch[sid].reindex(idx))
            c = correct.mos(o[sid].reindex(idx), f, lag=2, window=config.MOS_WINDOW, fallback=False).iloc[-1]
            stored = r["pm25_corr"] if round(r["pm25_corr"], 2) != round(r["pm25"], 2) else float("nan")
            rows.append({"issue_date": issue.date(), "date": target.date(), "station": sid, "raw_first": first.get(sid),
                         "raw_last": r["pm25"], "corr_stored": stored, "corr_recomputed": round(float(c), 2)})
    d = pd.DataFrame(rows)
    d.to_csv(OUT, index=False, lineterminator="\n")
    both = d.dropna(subset=["corr_stored", "corr_recomputed"])
    changed = both["raw_first"] != both["raw_last"]
    diff = (both["corr_stored"] - both["corr_recomputed"]).abs()
    print(f"{Path(OUT).name}: {len(d)} wierszy, z korektą {len(both)}")
    for name, m in (("prognoza bez zmian w ciągu dnia", ~changed), ("prognoza zmieniona w ciągu dnia", changed)):
        print(f"  {name}: {int(m.sum())}; różnica > 1: {int((diff[m] > 1).sum())}, > 5: {int((diff[m] > 5).sum())}, "
              f"największa {diff[m].max():.1f} µg/m³")

    obs = pd.read_csv(config.ROOT / "data" / "obs" / "obs_2026.csv", parse_dates=["date"])
    o = obs[obs["stuck"] == 0].set_index(["station", "date"])["pm25"]
    x = both.assign(date=pd.to_datetime(both["date"]))
    x["o"] = o.reindex(pd.MultiIndex.from_frame(x[["station", "date"]])).to_numpy()
    x["p"] = o.reindex(pd.MultiIndex.from_arrays([x["station"], x["date"] - DAY])).to_numpy()
    x = x.dropna(subset=["o", "p"])
    rmse = {c: ((x[c] - x["o"]) ** 2).groupby(x["station"]).mean() ** 0.5 for c in ("corr_stored", "corr_recomputed", "raw_last", "p")}
    for c in ("corr_stored", "corr_recomputed"):
        print(f"  {c}: lepsza od reguły w {int((rmse[c] < rmse['p']).sum())}, od surowej w "
              f"{int((rmse[c] < rmse['raw_last']).sum())} z {len(rmse[c])} stacji; mediana RMSE {rmse[c].median():.2f} "
              f"(reguła {rmse['p'].median():.2f})")


if __name__ == "__main__":
    main()
