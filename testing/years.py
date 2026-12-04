"""Year-by-year activity of a portfolio run: a check for dead or frozen stretches.

    python testing/years.py                      # the newest portfolio run in runs/
    python testing/years.py runs/<run folder>    # a specific one

Reads trades.csv and daily.csv that `python -m analyst portfolio` saves. Costs no test:
it reruns nothing and writes nothing to the run log.

What to look for: a year with few trades of every kind means the book was empty (no
picks cleared the conviction bar) or frozen (holdings kept past the planned hold and
never swapped). "held 60+ days" tells the two apart: a frozen book shows long holds.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd


def latest_run(runs: Path) -> Path:
    found = sorted(p.parent for p in runs.glob("*/trades.csv"))
    if not found:
        raise SystemExit(f"No portfolio run with trades.csv under {runs}/")
    return found[-1]


def year_table(trades: pd.DataFrame, daily: pd.DataFrame) -> pd.DataFrame:
    t = trades.assign(year=pd.to_datetime(trades["date"]).dt.year)
    sells = t[t["side"] == "sell"]
    d = daily.assign(year=pd.to_datetime(daily.index).year)
    years = sorted(set(d["year"]) | set(t["year"]))
    out = pd.crosstab(sells["year"], sells["reason"]).reindex(years)
    out.insert(0, "buys", t[t["side"] == "buy"].groupby("year").size())
    out["longest hold"] = sells.groupby("year")["days_held"].max()
    out["sells held 60+ days"] = sells[sells["days_held"] >= 60].groupby("year").size()
    out["avg positions"] = d.groupby("year")["positions"].mean().round(1)
    out["avg invested"] = d.groupby("year")["invested"].mean().map("{:.0%}".format)
    if "stress" in d:
        out["stress days"] = d.groupby("year")["stress"].mean().map("{:.0%}".format)
    out.index.name, out.columns.name = "year", None
    num = [c for c in out.columns if c not in ("avg positions", "avg invested", "stress days")]
    out[num] = out[num].fillna(0).astype(int)
    return out


def main(argv: list[str]) -> None:
    folder = Path(argv[0]) if argv else latest_run(Path("runs"))
    trades = pd.read_csv(folder / "trades.csv")
    daily = pd.read_csv(folder / "daily.csv", index_col=0)
    print(f"Run: {folder}\n")
    with pd.option_context("display.width", 200, "display.max_columns", 30):
        print(year_table(trades, daily).to_string())


if __name__ == "__main__":
    main(sys.argv[1:])
