"""Why were there no buys in some years? Conviction, year by year.

    python testing/conviction_years.py config/experiments/combo_v1.yaml

Reruns the walk-forward scoring (about the same time as stopcheck) and shows, per test
year, how many stock-days passed each step on the way to a buy. Costs no test: it writes
nothing to the run log.

A stock-day can be bought only if
  1. expected value after costs is above zero,           -> "ev > 0"
  2. its calibrated chance of beating the market is above
     the training base rate,                             -> "prob > base"
  3. both of those,                                      -> "eligible"
  4. and conviction reaches 60.                          -> "conv >= 60"
Conviction ranks expected value and certainty against the late part of the training
window, so a year can have plenty of eligible stocks but almost none at 60 if that late
part was a very different market (for example a crash).
"""
from __future__ import annotations

import sys
from pathlib import Path
import pandas as pd


def year_table(pred: pd.DataFrame, medium: float) -> pd.DataFrame:
    p = pred.assign(year=pd.to_datetime(pred["date"]).dt.year)
    ev_ok = p["ev"] > 0
    prob_ok = p["prob"] > p["base_rate"]
    p = p.assign(ev_ok=ev_ok, prob_ok=prob_ok, eligible=ev_ok & prob_ok, buyable=p["conviction"] >= medium)
    g = p.groupby("year")
    out = pd.DataFrame({
        "stock-days": g.size(),
        "ev > 0": g["ev_ok"].mean(),
        "prob > base": g["prob_ok"].mean(),
        "eligible": g["eligible"].mean(),
        f"conv >= {medium:g}": g["buyable"].mean(),
        "days with any": p[p["buyable"]].groupby("year")["date"].nunique() / g["date"].nunique(),
        "top conviction": g["conviction"].max(),
        "median ev": g["ev"].median(),
        "base rate": g["base_rate"].mean(),
    })
    out["days with any"] = out["days with any"].fillna(0)
    for c in ["ev > 0", "prob > base", "eligible", f"conv >= {medium:g}", "days with any"]:
        out[c] = out[c].map("{:.1%}".format)
    out["top conviction"] = out["top conviction"].astype(float).round(1)
    out["median ev"] = (out["median ev"] * 100).map("{:+.2f}%".format)
    out["base rate"] = out["base rate"].map("{:.1%}".format)
    return out


def main(argv: list[str]) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run from anywhere
    from analyst.config import load_settings
    from analyst.experiments import _context, load_experiment, walk_forward

    if not argv:
        raise SystemExit(__doc__)
    settings = load_settings()
    exp = load_experiment(argv[0])
    panel, labels, hstart = _context(settings)
    print("Scoring every test day (walk-forward)...")
    pred = walk_forward(panel, labels, hstart, exp)
    medium = float(settings["conviction"]["medium"])
    with pd.option_context("display.width", 200, "display.max_columns", 30):
        print(year_table(pred, medium).to_string())


if __name__ == "__main__":
    main(sys.argv[1:])
