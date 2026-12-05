"""Two volatility-targeted SPY sleeves, one rule: sleeve A (ceiling 100%) and R23-2 (ceiling 150%).

Everything here is fixed in research/rounds/round-20.md ("Leverage in calm markets (R23-2)" and
"As ruled by the testing lead") and testing/LEDGER.md before any number was printed:

- After each close, SPY's volatility is the exponentially weighted average of its squared daily
  total returns (a day 20 trading days back counts half as much as today), times the square root
  of 252. At least 252 trading days of prices come before the window's first day.
- Target share of the money in SPY = 15% divided by that volatility, no lower than 0 and no
  higher than the ceiling: 100% for sleeve A, 150% for R23-2.
- Decided at the close of day t with returns through t. Traded at the open of t+1, to the target,
  and only if the target is more than 10 points from the share actually held at that close.
- Money not in SPY earns the cash rate (FRED DFF / 100 / 252 a day). Money borrowed above 100%
  pays that plus 1% a year. SPY trades pay the cost model, as the R9-1 book's SPY trades did.
- Window 2006-01-03 to 2024-11-29, halves split at 2016, against SPY with dividends. Sharpe is
  measured above the cash rate, with sleeve A2's own measures and judge.
- Sleeve A is judged by the frozen risk-tool rule (the same five parts as A2). R23-2 has its own
  rule: yearly return above SPY's; Sharpe gap -0.10 or better overall and -0.25 or better in each
  half; worst fall no deeper than SPY's; worst month no worse than SPY's. A pass for R23-2 reads
  "more return for more risk without a deeper fall in this history", never "edge".

One command runs both: `sleeve-vol --log`. Each is logged once as kind "sleeve" and refuses a
second run; both are worked out and logged before either is shown, so neither is decided on
after seeing the other. Every setting is a constant here; there are no switches and no unlogged
look at a result. Another ceiling, target, half-life or band is not a rerun; it would be a new idea.
"""
from __future__ import annotations

import contextlib
import io
import json

import numpy as np
import pandas as pd

from analyst import sleeve_a2

TARGET = 0.15                        # yearly volatility aimed at
HALF_LIFE = 20                       # trading days: a day this far back counts half as much as today
MIN_HISTORY = 252                    # trading days of prices needed before the window's first day
BAND = 0.10                          # trade only when the target is more than this from the share held
FLOOR = 0.0
BORROW_SPREAD = 0.01                 # a year, on top of the cash rate, on money borrowed above 100%
START, END, SPLIT = "2006-01-03", "2024-11-29", "2016-01-01"
DESCRIBED_FROM = "2012-01-01"        # the calmer years, shown as description
EDGE_DAYS = 7
# name in the run log, what it is called, ceiling, which rule judges it
SLEEVES = (("a_voltarget", "Sleeve A", 1.00, "risk tool"),
           ("r23_2_voltarget", "R23-2", 1.50, "more return"))


def volatility(close: pd.Series) -> pd.Series:
    """Yearly volatility known at each close: the exponentially weighted average of squared daily
    returns through that day, times sqrt(252). Blank until MIN_HISTORY days of prices exist."""
    r = close.pct_change()
    var = r.pow(2).ewm(halflife=HALF_LIFE, adjust=True, ignore_na=True).mean()
    vol = np.sqrt(var * 252)
    vol[close.notna().cumsum() < MIN_HISTORY] = np.nan
    return vol


def target_share(vol: pd.Series, ceiling: float) -> pd.Series:
    """TARGET / volatility, between the floor and the ceiling. With no volatility at all, the ceiling."""
    with np.errstate(divide="ignore"):
        raw = TARGET / vol
    return raw.clip(lower=FLOOR, upper=ceiling).where(vol.notna())


def simulate(open_: pd.Series, close: pd.Series, cost: pd.Series, cash: pd.Series, ceiling: float,
             start: str) -> pd.DataFrame:
    """One sleeve, day by day, from the first trading day on or after `start`.

    `cost` is what one side of a SPY trade costs as a share of the dollars traded; `cash` is what
    cash earned each day. The order placed at a close is filled at the next open, sized so that
    the share held is the target once the trading cost is paid. Starts with everything in cash:
    the first order was decided at the close before `start`.
    """
    c = close.dropna()
    days = c.index
    o = open_.reindex(days).where(lambda x: x > 0).fillna(c).to_numpy(dtype=float)   # no opening price: the close
    rate = cost.reindex(days).ffill().fillna(0.0).to_numpy(dtype=float)
    tgt = target_share(volatility(c), ceiling).to_numpy(dtype=float)
    c = c.to_numpy(dtype=float)
    first = int(np.searchsorted(days, pd.Timestamp(start)))
    if first == 0 or first >= len(days) or not np.isfinite(tgt[first - 1]):
        raise SystemExit(f"The volatility sleeves are not run: fewer than {MIN_HISTORY} trading days of prices "
                         f"before {start}.")
    earns = cash.reindex(days[first:])
    if earns.isna().any():
        raise SystemExit(f"The volatility sleeves are not run: no cash rate on {int(earns.isna().sum()):,} of the days.")
    earns = earns.to_numpy(dtype=float)
    shares, money = 0.0, 1.0
    order = tgt[first - 1] if abs(tgt[first - 1]) > BAND else None
    rows = []
    for i in range(first, len(days)):
        traded = fee = 0.0
        if order is not None:                                   # yesterday's decision, filled at today's open
            held, equity, r = shares * o[i], money + shares * o[i], rate[i - 1]
            want = order * equity - held
            x = want / (1 + order * r) if want >= 0 else want / (1 - order * r)   # the target holds after the cost
            fee = abs(x) * r
            shares += x / o[i]
            money -= x + fee
            traded = x
            if abs(money) < 1e-12 * equity:                     # fully invested: nothing left over, nothing borrowed
                money = 0.0
        today = earns[i - first]
        borrowed = max(-money, 0.0)
        earned = max(money, 0.0) * today                        # cash earns the cash rate
        spread = borrowed * BORROW_SPREAD / 252                 # borrowed money pays it plus the spread
        paid = borrowed * today + spread
        money += earned - paid
        equity = money + shares * c[i]
        share = shares * c[i] / equity
        order = tgt[i] if abs(tgt[i] - share) > BAND else None  # decided at this close, with returns through today
        rows.append((equity, share, tgt[i], traded, fee, earned, paid, spread))
    return pd.DataFrame(rows, index=days[first:], columns=["equity", "share", "target", "traded", "fee",
                                                           "interest earned", "interest paid", "spread paid"])


def judge_more_return(j: dict) -> list[tuple[str, bool, str]]:
    """R23-2's own rule, from the same measures the risk-tool rule uses."""
    s, b = j["measures"]["whole"]
    gap = j["gap"]
    return [
        ("Yearly return above SPY's", bool(s["per yr"] > b["per yr"]), f"{s['per yr']:.2%} vs {b['per yr']:.2%}"),
        (f"Sharpe above cash minus SPY's, whole window, {sleeve_a2.GAP_ALL:+.2f} or better",
         bool(gap["whole"] >= sleeve_a2.GAP_ALL), f"{gap['whole']:+.2f}"),
        (f"Sharpe above cash minus SPY's, first half, {sleeve_a2.GAP_HALF:+.2f} or better",
         bool(gap["first half"] >= sleeve_a2.GAP_HALF), f"{gap['first half']:+.2f}"),
        (f"Sharpe above cash minus SPY's, second half, {sleeve_a2.GAP_HALF:+.2f} or better",
         bool(gap["second half"] >= sleeve_a2.GAP_HALF), f"{gap['second half']:+.2f}"),
        ("Worst fall no deeper than SPY's", bool(abs(s["worst drawdown"]) <= abs(b["worst drawdown"])),
         f"{s['worst drawdown']:.1%} vs {b['worst drawdown']:.1%}"),
        ("Worst month no worse than SPY's", bool(s["worst month"] >= b["worst month"]),
         f"{s['worst month']:.1%} vs {b['worst month']:.1%}"),
    ]


def describe(daily: pd.DataFrame) -> dict:
    """Description only: how much was held, how often it traded, and what trading and borrowing cost."""
    d = daily.iloc[1:]                                        # the days the judged returns cover
    years = len(d) / 252
    base = d["equity"].shift(1).fillna(daily["equity"].iloc[0])
    r = daily["equity"].pct_change().dropna()
    return {"average share": float(d["share"].mean()), "lowest share": float(d["share"].min()),
            "highest share": float(d["share"].max()),
            "days above 100%": float((d["share"] > 1 + 1e-9).mean()),
            "trades a year": float((d["traded"] != 0).sum() / years),
            "worst day": float(r.min()), "worst day date": r.idxmin(),
            "trading cost a year": float((d["fee"] / base).sum() / years),
            "borrowing cost a year": float((d["interest paid"] / base).sum() / years),
            "of which the 1% spread": float((d["spread paid"] / base).sum() / years),
            "interest earned a year": float((d["interest earned"] / base).sum() / years)}


def _inputs(settings: dict):
    """SPY's prices, its trading cost, the cash rate and the window's days; refuses when any is short."""
    from analyst import runlog
    from analyst.labels import _cost_frame

    panel, bench, close = sleeve_a2._spy(settings)
    if pd.Timestamp(END) >= runlog.holdout_start(settings, panel.dates):
        raise SystemExit("The volatility sleeves are not run: their window would reach into the holdout.")
    days = close[START:END].index
    edge = pd.Timedelta(days=EDGE_DAYS)
    if not len(days) or days[0] > pd.Timestamp(START) + edge or days[-1] < pd.Timestamp(END) - edge:
        raise SystemExit(f"The volatility sleeves are not run: {bench} covers "
                         f"{days[0].date() if len(days) else 'nothing'} to {days[-1].date() if len(days) else 'nothing'}, "
                         f"not the rule's window {START} to {END}.")
    before = int((close.index < days[0]).sum())
    if before < MIN_HISTORY:
        raise SystemExit(f"The volatility sleeves are not run: {bench} has {before} trading days of prices before "
                         f"{days[0].date()}, and the volatility estimate needs {MIN_HISTORY}.")
    try:
        cash = sleeve_a2.cash_rate(settings, days)          # refuses when DFF doesn't cover the window
    except SystemExit as e:
        raise SystemExit(str(e).replace("A2 is not run", "The volatility sleeves are not run")) from None
    cost = _cost_frame(panel)[bench].astype(float).ffill() / 2   # one side of the round trip, as the book charged
    return panel, bench, close[:END], panel.open[bench][:END], cost, cash, days


def run(settings: dict, log: bool = False, note: str = "") -> dict:
    from analyst import runlog
    from analyst.data.panel import data_stamp
    from analyst.diagnostics import md_table, save_report

    if not log:
        raise SystemExit("The volatility sleeves are two trials, each run once: `sleeve-vol --log`. There's no "
                         "unlogged look at their results.")
    prior = runlog.read(settings)
    done = [name for name, *_ in SLEEVES if len(prior) and (prior["name"] == name).any()]
    todo = [spec for spec in SLEEVES if spec[0] not in done]
    if not todo:
        raise SystemExit(f"The volatility sleeves are not run: {' and '.join(done)} are already in the run log. "
                         f"Another ceiling, target, half-life or band would be a new idea, not a rerun.")
    panel, bench, close, open_, cost, cash, days = _inputs(settings)
    spy_r = sleeve_a2._returns(close, days)
    pct, p1 = "{:.2%}".format, "{:.1%}".format
    fmt = {"days": "{:,.0f}".format, "per yr": pct, "Sharpe above cash": "{:.2f}".format, "worst drawdown": pct,
           "worst month": pct}
    named = lambda t: t.rename(columns={"Sharpe": "Sharpe above cash"})  # noqa: E731
    cash_yr = float(cash.reindex(spy_r.index).mean() * 252)
    spy_worst = spy_r.idxmin()

    results = {}
    for name, title, ceiling, rule in todo:                 # both worked out before either is saved or shown
        daily = simulate(open_, close, cost, cash, ceiling, START).reindex(days)
        r = daily["equity"].pct_change().dropna()
        j = sleeve_a2.judge(r, spy_r, SPLIT, cash)
        checks = j["checks"] if rule == "risk tool" else judge_more_return(j)
        passed = all(ok for _, ok, _ in checks)
        d = describe(daily)
        late = {f"{title}, from {DESCRIBED_FROM[:4]}": sleeve_a2.measures(r[DESCRIBED_FROM:], cash),
                f"{bench}, from {DESCRIBED_FROM[:4]}": sleeve_a2.measures(spy_r[DESCRIBED_FROM:], cash)}
        s, b = j["measures"]["whole"]
        if rule == "risk tool":
            verdict = ("PASSED the risk-tool rule: consistent with the published evidence, and it cut risk in our data"
                       if passed else "DID NOT MEET the risk-tool rule")
        else:
            verdict = ("MET its rule: more return for more risk without a deeper fall in this history (not an edge)"
                       if passed else "DID NOT MEET its rule")
        headline = (f"{title} ({bench} sized to {TARGET:.0%} volatility, at most {ceiling:.0%}, {j['first'].date()} to "
                    f"{j['last'].date()}): {verdict}. {s['per yr']:.1%} a year vs {bench} {b['per yr']:.1%} "
                    f"({j['give_up']:+.1%}); Sharpe above cash {s['Sharpe']:.2f} vs {b['Sharpe']:.2f} (gap "
                    f"{j['gap']['whole']:+.2f}); worst drawdown {s['worst drawdown']:.1%} vs {b['worst drawdown']:.1%}; "
                    f"worst month {s['worst month']:.1%} vs {b['worst month']:.1%}; held {d['average share']:.0%} of "
                    f"the money in {bench} on average"
                    + (", more than 2 points given up: flagged for Derek" if rule == "risk tool" and j["flag"] else ""))
        lines = [f"# {title}: {bench} sized by its own recent volatility, at most {ceiling:.0%}", "", headline, "",
                 f"The rule: after each close, measure how much {bench} has been swinging lately (a day {HALF_LIFE} "
                 f"trading days back counts half as much as today). Hold {TARGET:.0%} divided by that, never more "
                 f"than {ceiling:.0%} of the money. Trade at the next open, and only when the target is more than "
                 f"{BAND:.0%} of the money away from what is held. Money not in {bench} earns the cash rate; money "
                 f"borrowed above 100% pays the cash rate plus {BORROW_SPREAD:.0%} a year; trades pay the cost model.", ""]
        if rule == "risk tool":
            lines += ["A pass never reads \"proven\": this sleeve rests on long published histories, and our data is "
                      "only asked whether it contradicts them. One trial in the risk-tool family, run once.", ""]
        else:
            lines += ["Return above SPY's means little alone: borrowing to hold more of a rising market raises the "
                      "return with no skill involved. A pass reads \"more return for more risk without a deeper fall "
                      "in this history\", never \"edge\". A one-day crash from a calm market while holding "
                      f"{ceiling:.0%} is not in this window and cannot be tested here. One trial, run once.", ""]
        if done:
            lines += [f"Note: {' and '.join(done)} was already in the run log when this ran, so this one was not "
                      f"worked out blind to it.", ""]
        lines += [f"Sharpe here is return per unit of risk above what cash earned (FRED {sleeve_a2.CASH}, "
                  f"{cash_yr:.2%} a year on average over the window), taken off both the sleeve and {bench}. Yearly "
                  f"return, drawdown and worst month are plain.", "", "## The rule, part by part", ""]
        lines += [f"- [{'x' if ok else ' '}] {label}: {detail}" for label, ok, detail in checks]
        if rule == "risk tool":
            lines += [f"- Yearly return minus {bench}'s: {j['give_up']:+.2%} "
                      + ("(more than 2 points given up: flagged for Derek to decide; a price, not a failure)"
                         if j["flag"] else "(within 2 points)")]
        lines += [f"- 90% range of the Sharpe gap from resampling (shown so nobody reads the gap as proof): "
                  f"{j['range'][0]:+.2f} to {j['range'][1]:+.2f}", "",
                  f"## {title} against {bench}", "", md_table(named(sleeve_a2._table(j, title, bench)), fmt), "",
                  "## Description (no verdict follows from any of this)", "",
                  f"- Share of the money in {bench}: {d['average share']:.0%} on average, lowest "
                  f"{d['lowest share']:.0%}, highest {d['highest share']:.0%}.",
                  f"- Days holding more than 100% (borrowing): {d['days above 100%']:.0%} of days.",
                  f"- Trades: {d['trades a year']:.1f} a year.",
                  f"- Worst single day: {d['worst day']:.1%} ({d['worst day date'].date()}); {bench}'s worst was "
                  f"{spy_r.min():.1%} ({spy_worst.date()}), when this sleeve made {r.get(spy_worst, np.nan):.1%}.",
                  f"- Trading costs: {d['trading cost a year']:.2%} of the money a year.",
                  f"- Interest paid on borrowed money: {d['borrowing cost a year']:.2%} of the money a year, of which "
                  f"the {BORROW_SPREAD:.0%} spread over the cash rate was {d['of which the 1% spread']:.2%}. Interest "
                  f"earned on money kept in cash: {d['interest earned a year']:.2%} a year.", "",
                  f"### From {DESCRIBED_FROM[:4]} on (the calmer years)", "",
                  md_table(named(pd.DataFrame(late).T.rename_axis("")), fmt), "", data_stamp(panel), ""]
        results[name] = {"title": title, "ceiling": ceiling, "rule": rule, "headline": headline, "judge": j,
                         "checks": checks, "passed": passed, "describe": d, "late": late, "daily": daily,
                         "returns": r, "text": "\n".join(lines)}

    clean = lambda v: None if isinstance(v, float) and not np.isfinite(v) else v  # noqa: E731
    shown = io.StringIO()
    for name, res in results.items():                       # both saved and logged, then both shown
        j, d = res["judge"], res["describe"]
        s, b = j["measures"]["whole"]
        out = res["daily"].reset_index(names="date")
        with contextlib.redirect_stdout(shown):
            folder = save_report(settings, "sleeve", name, res["text"], {"daily.csv": out})
        metrics = {"passed": res["passed"], "rule": res["rule"], "ceiling": res["ceiling"], "target": TARGET,
                   "half_life": HALF_LIFE, "band": BAND, "borrow_spread": BORROW_SPREAD, "window": [START, END],
                   "sharpe_gap": j["gap"]["whole"], "sharpe_gap_first_half": j["gap"]["first half"],
                   "sharpe_gap_second_half": j["gap"]["second half"], "sharpe_above_cash": s["Sharpe"],
                   "spy_sharpe_above_cash": b["Sharpe"], "per_yr": s["per yr"], "spy_per_yr": b["per yr"],
                   "give_up": j["give_up"], "drawdown": s["worst drawdown"], "spy_drawdown": b["worst drawdown"],
                   "worst_month": s["worst month"], "spy_worst_month": b["worst month"],
                   **{k.replace(" ", "_").replace("%", "pct"): v for k, v in d.items()}}
        runlog.append(settings, {
            "run_id": folder.name, "time": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"), "kind": "sleeve",
            "name": name, "test_no": "", "headline": res["headline"], "p_value": "", "bar": "",
            "gates_passed": sum(ok for _, ok, _ in res["checks"]), "gates_total": len(res["checks"]), "features": "",
            "data_version": panel.version, "code_hash": runlog.code_hash(), "feature_code": "", "note": note,
            "metrics": json.dumps({k: clean(v) for k, v in metrics.items()}, default=str)})
        res["run_id"] = folder.name
    print(shown.getvalue())
    return results
