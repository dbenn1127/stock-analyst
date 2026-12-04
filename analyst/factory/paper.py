"""Paper trading and the risk layer for strategies that passed all four gates.

The promotion path (nothing moves to real money without Derek's decision):

    PAPER       the strategy's nightly target is logged for `paper_days` trading days (~2 weeks).
                This is an implementation check (do live signals and fills match what the
                backtest assumed?). Ten days say nothing about whether the edge is real.
    MATCH       its paper result sits inside the range the walk-forward test saw for stretches
                of the same length (5th to 95th percentile)
    LIVE SMALL  Derek places the orders himself at a fraction of the planned size
    FULL SIZE   only after weeks of clean results that keep matching

This module does PAPER and MATCH, and keeps checking the limits afterwards. There is no broker
connection: LIVE SMALL and FULL SIZE are stages Derek sets by hand (`factory stage ID live_small`),
and the nightly orders in the brief are what he would place at the next open.

Risk limits (settings `factory.risk`), checked every night:
* max risk per trade: a position is sized so a bad day (2.33 x its recent daily volatility,
  roughly the worst day in a hundred) costs at most `max_risk_per_trade` of the account,
  and never more than the strategy's sleeve (`sleeve_pct`);
* max open positions across all factory strategies: extra positions are not opened;
* max daily loss: if the factory strategies together lose more than `max_daily_loss` of the
  account in one day, the kill switch trips;
* drift: if a strategy's paper result falls below the walk-forward's `drift_percentile` for
  the same number of days, that strategy is stopped.
Kill switch: the file runs/factory/KILL. While it exists every target is cash. It is written
automatically on a breach, or by hand (`touch runs/factory/KILL`). Only Derek removes it.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from analyst.factory import engine, gates, registry
from analyst.factory.rules import RULES

STAGES = ("paper", "match", "live_small", "full_size", "stopped")


def _dir(settings: dict) -> Path:
    p = registry.folder(settings) / "paper"
    p.mkdir(parents=True, exist_ok=True)
    return p


def kill_path(settings: dict) -> Path:
    return registry.folder(settings) / "KILL"


def load_stages(settings: dict) -> dict:
    p = registry.folder(settings) / "stages.json"
    return json.loads(p.read_text()) if p.exists() else {}


def save_stages(settings: dict, stages: dict) -> None:
    (registry.folder(settings) / "stages.json").write_text(json.dumps(stages, indent=1))


def set_stage(settings: dict, spec_id: str, stage: str) -> None:
    if stage not in STAGES:
        raise SystemExit(f"stage must be one of: {', '.join(STAGES)}")
    stages = load_stages(settings)
    if spec_id not in stages:
        raise SystemExit(f"{spec_id} has not passed the gates, so it has no stage")
    stages[spec_id].update(stage=stage, note="set by hand")
    save_stages(settings, stages)


def wf_band(returns: list[float], days: int, lo: float, hi: float = 95) -> tuple[float, float]:
    """Range of `days`-day results the walk-forward test produced (overlapping stretches)."""
    r = np.asarray(returns)
    if days < 1 or len(r) <= days:
        return float("nan"), float("nan")
    c = np.concatenate([[0.0], np.cumsum(r)])
    sums = c[days:] - c[:-days]
    return float(np.percentile(sums, lo)), float(np.percentile(sums, hi))


def update(settings: dict, panel) -> dict:
    """Nightly: mark yesterday's paper positions, apply the limits, write tonight's targets."""
    risk = settings["factory"]["risk"]
    stages = load_stages(settings)
    passed = [r for r in gates.all_results(settings) if r["verdict"] == "passed all 4 gates"]
    for r in passed:
        stages.setdefault(r["id"], {"stage": "paper", "since": str(panel.dates[-1].date()), "note": ""})
    killed = kill_path(settings).exists()
    alerts, rows, total_pnl, open_positions = [], [], 0.0, 0
    cost = settings["factory"]["cost_bps"] / 1e4
    for r in passed:
        sid, st = r["id"], stages[r["id"]]
        spec = r["spec"]
        bars = registry.load_bars(settings, panel, spec["tickers"])       # full history: targets need today
        params = dict(spec.get("fixed") or {}, **r["final_setting"])
        w = np.nan_to_num(RULES[spec["rule"]](bars, **params))
        opens = np.log(bars.o)
        path = _dir(settings) / f"{sid}.csv"
        log = pd.read_csv(path) if path.exists() else pd.DataFrame(
            columns=["date", "ticker", "target_weight", "dollars", "filled_open", "next_open", "pnl", "stage"])
        # 1. mark: a target logged on day d was bought at open d+1 and is valued at open d+2
        for i, row in log[log["pnl"].isna()].iterrows():
            d = bars.dates.get_indexer([pd.Timestamp(row["date"])])[0]
            a = spec["tickers"].index(row["ticker"])
            if d >= 0 and d + 2 < len(bars):
                prev = log[(log["ticker"] == row["ticker"]) & (log.index < i)]
                traded = abs(row["dollars"] - (prev["dollars"].iloc[-1] if len(prev) else 0.0))
                log.loc[i, ["filled_open", "next_open"]] = [bars.o[d + 1, a], bars.o[d + 2, a]]
                log.loc[i, "pnl"] = row["dollars"] * np.expm1(opens[d + 2, a] - opens[d + 1, a]) - traded * cost
        done = log.dropna(subset=["pnl"])
        by_day = done.groupby("date")["pnl"].sum()
        sleeve = risk["account"] * risk["sleeve_pct"]
        days = len(by_day)
        paper_ret = float(by_day.sum() / sleeve) if days else 0.0
        if days:
            total_pnl += float(by_day.iloc[-1]) if by_day.index[-1] == done["date"].max() else 0.0
        lo, hi = wf_band(r["walk_forward"]["returns_tail"], days, risk["drift_percentile"])
        # 2. stage changes
        if st["stage"] in ("paper", "match", "live_small", "full_size") and days >= 5 and paper_ret < lo:
            st.update(stage="stopped", note=f"drift: {paper_ret:+.2%} over {days} days is below the walk-forward's "
                                            f"{risk['drift_percentile']}th percentile ({lo:+.2%})")
            alerts.append(f"STOPPED {sid}: {st['note']}")
        elif st["stage"] == "paper" and days >= risk["paper_days"]:
            if lo <= paper_ret <= hi:
                st.update(stage="match", note=f"paper {paper_ret:+.2%} over {days} days, inside the walk-forward "
                                              f"range {lo:+.2%} to {hi:+.2%}")
            else:
                st["note"] = f"paper {paper_ret:+.2%} over {days} days is above the walk-forward range; keep watching"
        # 3. tonight's target, sized by the limits
        active = st["stage"] != "stopped" and not killed
        today = bars.dates[-1]
        if not (log["date"] == str(today.date())).any():
            vol = pd.DataFrame(np.diff(np.log(bars.c), axis=0)).rolling(20).std().iloc[-1].to_numpy()
            for a, t in enumerate(spec["tickers"]):
                dollars = sleeve * w[-1, a] if active else 0.0
                bad_day = 2.33 * vol[a] * dollars
                cap = risk["max_risk_per_trade"] * risk["account"]
                if bad_day > cap:
                    dollars *= cap / bad_day
                if dollars > 0 and open_positions >= risk["max_open_positions"]:
                    dollars = 0.0
                    alerts.append(f"{sid}: {t} not opened, max open positions ({risk['max_open_positions']}) reached")
                open_positions += dollars > 0
                log.loc[len(log)] = [str(today.date()), t, float(w[-1, a]), round(dollars, 2), np.nan, np.nan, np.nan,
                                     st["stage"]]
        log.to_csv(path, index=False)
        tonight = log[log["date"] == str(today.date())]
        rows.append({"id": sid, "title": spec["title"], "stage": st["stage"], "note": st["note"], "days": days,
                     "paper_return": paper_ret, "wf_low": lo, "wf_high": hi,
                     "targets": {t: float(d) for t, d in zip(tonight["ticker"], tonight["dollars"])}})
    if total_pnl < -risk["max_daily_loss"] * risk["account"] and not killed:
        kill_path(settings).write_text(f"Daily loss ${-total_pnl:,.0f} exceeded the limit "
                                       f"(${risk['max_daily_loss'] * risk['account']:,.0f}) on {panel.dates[-1].date()}\n")
        alerts.append(f"KILL SWITCH TRIPPED: {kill_path(settings).read_text().strip()}. All targets go to cash at the "
                      f"next run. Delete runs/factory/KILL to resume.")
        killed = True
    save_stages(settings, stages)
    return {"killed": killed, "alerts": alerts, "strategies": rows}
