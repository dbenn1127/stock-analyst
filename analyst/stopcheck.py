"""Stop check: did the stop-loss help or hurt?

For every trade the portfolio closed at its stop, compare the price it was sold at with
the price it would have fetched if it had been held instead. Two alternatives are shown:

* held to the planned exit (the end of the holding period), and
* held to the typical actual exit: the median days held of trades that ended for any other
  reason. Most trades are swapped out early, so this is the more realistic alternative.

    difference = (price if held - price at the stop) / entry price

Positive means the stop cost money: the stock recovered after it was sold. The verdict
uses the market-adjusted version, which subtracts what the market did between the two
sale dates, because a raw difference over extra days picks up the market's drift.

Each stop-out is averaged per exit day, then across days, and the interval is a block
bootstrap over days, the same way every other result here is measured.

This is a diagnostic of the current rule, not a new strategy, so it isn't counted in the
run log. The stop rules it may lead you to try (`portfolio --vary stop_atr=...`) are.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from analyst.diagnostics import Prices, md_table, save_report, simulate_experiment
from analyst.metrics import block_bootstrap, pct


def stop_outcomes(panel, trades: pd.DataFrame, hold_to: int, px: Prices | None = None) -> pd.DataFrame:
    """One row per stop-out: what it fetched, and what holding until `hold_to` days after entry
    would have fetched (sold at that day's open, as the simulator sells)."""
    if trades.empty:
        return pd.DataFrame()
    px = px or Prices(panel)
    dates = panel.dates
    sells = trades[(trades["side"] == "sell") & (trades["reason"] == "stop")]
    buys = trades[trades["side"] == "buy"]
    entry_px = {(t, pd.Timestamp(d)): p for t, d, p in zip(buys["ticker"], buys["date"], buys["price"])}

    rows = []
    for _, s in sells.iterrows():
        j = px.col(s["ticker"])
        sell_di = px.row(s["date"])
        entry_di = sell_di - int(s["days_held"])
        alt_di = entry_di + hold_to
        entry = entry_px.get((s["ticker"], dates[entry_di]))
        if entry is None or alt_di <= sell_di or alt_di >= px.n:
            continue  # stopped on or after the alternative exit, or it's past the end of the data
        if px.broken(j, sell_di, alt_di):
            continue  # a data break in the window: the "held" price can't be trusted
        held_px, held_di, how = px.sale(j, alt_di)
        stop_px = float(s["price"])
        market = px.market(sell_di, held_di)
        rows.append({"ticker": s["ticker"], "entry_date": dates[entry_di].date(), "stop_date": dates[sell_di].date(),
                     "held_exit": dates[held_di].date(), "entry": round(entry, 4), "stop_price": round(stop_px, 4),
                     "held_price": round(float(held_px), 4), "shares": int(s["shares"]),
                     "stop_return": stop_px / entry - 1, "held_return": held_px / entry - 1,
                     "difference": (held_px - stop_px) / entry,
                     "difference_vs_market": (held_px / stop_px - 1 - market) * stop_px / entry,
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


def typical_exit_days(trades: pd.DataFrame) -> int | None:
    """Median days held of trades that did not end at the stop."""
    other = trades[(trades["side"] == "sell") & (trades["reason"] != "stop")]["days_held"]
    return int(round(other.median())) if len(other) else None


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
    """Decided on the market-adjusted difference."""
    if not m.get("stopouts"):
        return "No trades hit their stop, so there is nothing to compare."
    lo, hi = m.get("lo_vs_market", np.nan), m.get("hi_vs_market", np.nan)
    if not np.isfinite(lo):
        return "Too few stop-outs to judge."
    if lo > 0:
        return ("The stop has been costing money: after allowing for the market, stopped-out stocks usually "
                "recovered. Test a wider stop or no stop next.")
    if hi < 0:
        return ("The stop has been saving money: after allowing for the market, stopped-out stocks usually "
                "kept falling. Keep it.")
    return ("Can't tell: after allowing for the market, the 90% range includes zero, so the stop neither "
            "clearly helps nor clearly hurts. Simpler is better here, which favours a wide stop that only "
            "fires on big drops.")


def _block(title: str, m: dict) -> list[str]:
    if not m.get("stopouts"):
        return [f"## {title}", "", "Nothing to compare.", ""]
    return [f"## {title}", "",
            f"**{verdict(m)}**", "",
            f"- Stop-outs compared: {m['stopouts']:,} on {m['days']:,} days",
            f"- After taking out what the market did between the two dates (the verdict): "
            f"{pct(m['mean_vs_market'])} (90% range {pct(m['lo_vs_market'])} to {pct(m['hi_vs_market'])})",
            f"- Raw, held minus stopped, as a share of the position: {pct(m['mean'])} "
            f"(90% range {pct(m['lo'])} to {pct(m['hi'])}; median {pct(m['median'])})",
            f"- Holding would have done better {m['held_better_share']:.0%} of the time",
            f"- In dollars, across every stop-out: {m['dollars']:+,.0f}", ""]


def report(exp_name: str, overrides: dict, settings: dict, results: list, exits: pd.DataFrame,
           out: pd.DataFrame, hold_days: int, sim_metrics: dict) -> str:
    stop_atr = overrides.get("stop_atr", settings["portfolio"]["stop_atr"])
    stop_text = "No stop" if stop_atr is None else f"Stop {stop_atr} ATR below entry"
    lines = [f"# Stop check: {exp_name}", "",
             f"{stop_text}, planned hold {hold_days} days, "
             f"{sim_metrics.get('start')} to {sim_metrics.get('end')}. Not counted as a test in the run log.", "",
             "Positive numbers mean the stop cost money; negative mean it saved money.", ""]
    for title, m in results:
        lines += _block(title, m)
    if not out.empty:
        yearly = out.assign(year=pd.to_datetime(out["stop_date"]).dt.year).groupby("year").agg(
            stopouts=("difference", "size"), vs_market=("difference_vs_market", "mean"),
            raw=("difference", "mean"), held_better=("held_better", "mean"), dollars=("dollars", "sum"))
        yearly = yearly.rename(columns={"vs_market": "vs market", "held_better": "held did better"})
        lines += [f"## By year (held to the planned exit)", "",
                  md_table(yearly, {"vs market": pct, "raw": pct, "held did better": "{:.0%}".format,
                                    "dollars": "{:+,.0f}".format}), ""]
    if not exits.empty:
        lines += ["## Every exit, by reason", "",
                  "Why trades ended. Stops and swaps both cut trades short of the planned hold.", "",
                  md_table(exits, {"avg days held": "{:.1f}".format, "avg return": pct, "win rate": "{:.0%}".format,
                                   "total pnl": "{:+,.0f}".format, "share of exits": "{:.0%}".format}), ""]
    return "\n".join(lines)


def run(settings: dict, path: str, overrides: list[str] | None = None) -> dict:
    exp, panel, labels, pred, sim, ov, hold_days = simulate_experiment(settings, path, overrides, "stopcheck")
    px = Prices(panel)
    out = stop_outcomes(panel, sim.trades, hold_days + 1, px)  # hold-period exits fill the next open
    results = [(f"Held to the planned exit (day {hold_days})", summarize(out, hold_days))]
    typical = typical_exit_days(sim.trades)
    if typical and typical < hold_days + 1:
        alt = stop_outcomes(panel, sim.trades, typical, px)
        results.append((f"Held to the typical actual exit (day {typical}, the median for non-stop exits)",
                        summarize(alt, hold_days)))
    text = report(exp["name"], ov, settings, results, exits_table(sim.trades), out, hold_days, sim.metrics)
    save_report(settings, "stopcheck", exp["name"], text, {"stopouts.csv": out})
    return results[0][1]
