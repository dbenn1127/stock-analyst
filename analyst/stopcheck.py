"""Stop check: did the stop-loss help or hurt?

For every trade the portfolio closed at its stop, compare the price it was sold at with
the price it would have fetched if it had simply been held to the end of its planned
holding period (sold at the open the day after the period ends, as the simulator does).

    difference = (price if held - price at the stop) / entry price

Positive means the stop cost money: the stock recovered after it was sold. Negative means
the stop saved money. A second version subtracts what the market did between the two
sale dates, because cash freed by a stop doesn't sit idle forever.

Each stop-out is averaged per exit day, then across days, and the interval is a block
bootstrap over days, the same way every other result here is measured.

This is a diagnostic of the current rule, not a new strategy, so it isn't counted in the
run log. The stop rules it may lead you to try (`portfolio --vary stop_atr=...`) are.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from analyst.metrics import block_bootstrap, pct


def stop_outcomes(panel, trades: pd.DataFrame, hold_days: int) -> pd.DataFrame:
    """One row per stop-out: what it fetched, and what holding to the planned exit would have."""
    if trades.empty:
        return pd.DataFrame()
    dates = panel.dates
    pos = pd.Series(np.arange(len(dates)), index=dates)
    tj = pd.Series(np.arange(len(panel.tickers)), index=panel.tickers)
    O = panel.open.to_numpy()
    Cf = panel.close.ffill().to_numpy()
    last_di = panel.delisting["last"].to_numpy()
    distress = panel.delisting["distress"].to_numpy()
    keep = 1 - float(panel.settings["delisting"]["penalty"])
    B = panel.breaks.to_numpy() if panel.breaks is not None else None
    mkt = panel.market_index.to_numpy()
    n = len(dates)

    sells = trades[(trades["side"] == "sell") & (trades["reason"] == "stop")]
    buys = trades[trades["side"] == "buy"]
    entry_px = {(t, pd.Timestamp(d)): p for t, d, p in zip(buys["ticker"], buys["date"], buys["price"])}

    rows = []
    for _, s in sells.iterrows():
        j = int(tj[s["ticker"]])
        sell_di = int(pos[pd.Timestamp(s["date"])])
        entry_di = sell_di - int(s["days_held"])
        planned_di = entry_di + hold_days + 1  # hold-period exits fill at the next open
        entry = entry_px.get((s["ticker"], dates[entry_di]))
        if entry is None or planned_di <= sell_di:
            continue  # stopped on or after the planned exit day: nothing to compare
        if planned_di >= n:
            continue  # the planned exit is past the end of the data
        if B is not None and B[sell_di:planned_di + 1, j].any():
            continue  # a data break in the window: the "held" price can't be trusted
        if last_di[j] < planned_di:  # delisted before the planned exit
            held_px = Cf[last_di[j], j] * (keep if distress[j] else 1.0)
            held_di = last_di[j]
            how = "delisted (distress)" if distress[j] else "delisted"
        else:
            held_px = O[planned_di, j] if np.isfinite(O[planned_di, j]) else Cf[planned_di, j]
            held_di = planned_di
            how = "held to plan"
        stop_px = float(s["price"])
        market = mkt[held_di] / mkt[sell_di] - 1 if held_di > sell_di else 0.0
        diff = (held_px - stop_px) / entry
        rows.append({"ticker": s["ticker"], "entry_date": dates[entry_di].date(), "stop_date": dates[sell_di].date(),
                     "planned_exit": dates[held_di].date(), "entry": round(entry, 4), "stop_price": round(stop_px, 4),
                     "held_price": round(float(held_px), 4), "shares": int(s["shares"]),
                     "stop_return": stop_px / entry - 1, "held_return": held_px / entry - 1,
                     "difference": diff, "difference_vs_market": (held_px / stop_px - 1 - market) * stop_px / entry,
                     "dollars": float(s["shares"]) * (held_px - stop_px), "held_better": bool(held_px > stop_px),
                     "how": how, "conviction": s.get("conviction", np.nan)})
    return pd.DataFrame(rows)


def exits_table(trades: pd.DataFrame) -> pd.DataFrame:
    """Every sell by reason: how many, how long held, and what it made."""
    sells = trades[trades["side"] == "sell"].copy()
    if sells.empty:
        return pd.DataFrame()
    basis = sells["value"] - sells["cost"] - sells["pnl"]
    sells["return"] = sells["pnl"] / basis
    t = sells.groupby("reason").agg(trades=("pnl", "size"), avg_days_held=("days_held", "mean"),
                                    avg_return=("return", "mean"), win_rate=("pnl", lambda x: (x > 0).mean()),
                                    total_pnl=("pnl", "sum"))
    t["share_of_exits"] = t["trades"] / t["trades"].sum()
    return t.sort_values("trades", ascending=False).rename(columns=lambda c: c.replace("_", " "))


def summarize(out: pd.DataFrame, hold_days: int) -> dict:
    if out.empty:
        return {"stopouts": 0}
    by_day = out.groupby("stop_date")
    raw = block_bootstrap(by_day["difference"].mean(), hold_days, two_sided=True)
    rel = block_bootstrap(by_day["difference_vs_market"].mean(), hold_days, two_sided=True)
    return {"stopouts": len(out), "days": raw["days"], "held_better_share": float(out["held_better"].mean()),
            "mean": raw["mean"], "lo": raw["lo"], "hi": raw["hi"], "p": raw["p"],
            "mean_vs_market": rel["mean"], "lo_vs_market": rel["lo"], "hi_vs_market": rel["hi"],
            "p_vs_market": rel["p"], "dollars": float(out["dollars"].sum()),
            "median": float(out["difference"].median())}


def verdict(m: dict) -> str:
    if not m.get("stopouts"):
        return "No trades hit their stop, so there is nothing to compare."
    if not np.isfinite(m.get("lo", np.nan)):
        return "Too few stop-outs to judge."
    if m["lo"] > 0:
        return ("The stop has been costing money: stopped-out stocks usually recovered by the planned exit. "
                "Test a wider stop or no stop next.")
    if m["hi"] < 0:
        return "The stop has been saving money: stopped-out stocks usually kept falling. Keep it."
    return ("Can't tell yet: the 90% range includes zero, so the stop neither clearly helps nor clearly hurts. "
            "Simpler is better here, which favours a wide stop that only fires on big drops.")


def report(exp_name: str, overrides: dict, settings: dict, m: dict, exits: pd.DataFrame, out: pd.DataFrame,
           hold_days: int, sim_metrics: dict) -> str:
    stop_atr = overrides.get("stop_atr", settings["portfolio"]["stop_atr"])
    stop_text = "No stop" if stop_atr is None else f"Stop {stop_atr} ATR below entry"
    lines = [f"# Stop check: {exp_name}", "",
             f"{stop_text}, planned hold {hold_days} days, "
             f"{sim_metrics.get('start')} to {sim_metrics.get('end')}. Not counted as a test in the run log.", "",
             f"**{verdict(m)}**", ""]
    if m.get("stopouts"):
        lines += [
            f"- Stop-outs compared: {m['stopouts']:,} on {m['days']:,} days",
            f"- Holding to the planned exit would have done better {m['held_better_share']:.0%} of the time",
            f"- Average difference, held minus stopped, as a share of the position: {pct(m['mean'])} "
            f"(90% range {pct(m['lo'])} to {pct(m['hi'])}; median {pct(m['median'])})",
            f"- After taking out what the market did between the two dates: {pct(m['mean_vs_market'])} "
            f"(90% range {pct(m['lo_vs_market'])} to {pct(m['hi_vs_market'])})",
            f"- In dollars, across every stop-out: {m['dollars']:+,.0f}",
            "", "Positive numbers mean the stop cost money; negative mean it saved money.", ""]
        yearly = out.assign(year=pd.to_datetime(out["stop_date"]).dt.year).groupby("year").agg(
            stopouts=("difference", "size"), avg_difference=("difference", "mean"),
            held_better=("held_better", "mean"), dollars=("dollars", "sum"))
        yearly = yearly.rename(columns={"avg_difference": "avg difference", "held_better": "held did better"})
        lines += ["## By year", "", _md(yearly, {"avg difference": pct, "held did better": "{:.0%}".format,
                                                 "dollars": "{:+,.0f}".format}), ""]
    if not exits.empty:
        lines += ["## Every exit, by reason", "",
                  "Why trades ended. Stops and swaps both cut trades short of the planned hold.", "",
                  _md(exits, {"avg days held": "{:.1f}".format, "avg return": pct, "win rate": "{:.0%}".format,
                              "total pnl": "{:+,.0f}".format, "share of exits": "{:.0%}".format}), ""]
    return "\n".join(lines)


def _md(df: pd.DataFrame, fmt: dict) -> str:
    df = df.copy()
    for col, f in fmt.items():
        if col in df:
            df[col] = df[col].map(lambda v, f=f: f(v) if pd.notna(v) else "")
    head = "| " + " | ".join([df.index.name or ""] + list(df.columns)) + " |"
    sep = "| " + " | ".join(["---"] * (len(df.columns) + 1)) + " |"
    body = ["| " + " | ".join([str(i)] + [str(v) for v in row]) + " |" for i, row in zip(df.index, df.values)]
    return "\n".join([head, sep, *body])


def run(settings: dict, path: str, overrides: list[str] | None = None) -> dict:
    from analyst import portfolio
    from analyst.experiments import _context, _parse_vary, load_experiment, walk_forward

    exp = load_experiment(path)
    if exp["type"] != "model":
        raise SystemExit("stopcheck needs a model experiment (it trades on conviction scores).")
    variants = _parse_vary(overrides)
    if len(variants) != 1:
        raise SystemExit("stopcheck takes one setting per key, e.g. --set stop_atr=3")
    ov = {**portfolio.plan_overrides(exp), **variants[0]}
    panel, labels, hstart = _context(settings)
    print("Scoring every test day (walk-forward)...")
    pred = walk_forward(panel, labels, hstart, exp)
    sim = portfolio.simulate(panel, labels, pred, settings, ov)
    hold_days = int(sim.params.get("hold_days") or labels.horizon)
    out = stop_outcomes(panel, sim.trades, hold_days)
    m = summarize(out, hold_days)
    exits = exits_table(sim.trades)

    folder = Path(settings["runs_dir"]) / "stopcheck" / f"{datetime.now():%Y%m%d-%H%M%S}-{exp['name']}"
    folder.mkdir(parents=True, exist_ok=True)
    text = report(exp["name"], ov, settings, m, exits, out, hold_days, sim.metrics)
    (folder / "report.md").write_text(text)
    out.to_csv(folder / "stopouts.csv", index=False)
    print(text)
    print(f"\nReport: {folder / 'report.md'}")
    return m
