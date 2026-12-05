"""Sleeve B: trend-following across five asset-class funds, judged as a risk tool.

Everything here is fixed in research/plans/r14-multi-strategy.md ("Sleeve B ... the details")
before any B number was printed:

- Funds: SPY (US stocks), EFA (foreign stocks), IEF (Treasury bonds), GLD (gold), VNQ (real
  estate), one fifth of the money each.
- Rule (Faber 2007, the published setting): on the last trading day of each month, after the
  close, compare each fund's price including dividends with the average of its last 10 month-end
  prices, this one included. Above: that fifth is held for the next month. At or below: that
  fifth sits in cash. Trades at the next open. Held fifths are reset to equal size each month.
- A fund needs 10 month-ends of history before its first signal; its fifth is in cash until then.
- Cash earns FRED DFF / 100 / 252 a day. Trades pay the cost model. It never borrows.
- Window 2006-01-03 to 2024-11-29, halves at 2016, against SPY with dividends, Sharpe above the
  cash rate, with sleeve A2's own measures and the frozen risk-tool rule.
- Two rules are printed, each with its own checklist (testing lead, ledger PR 33; Derek chooses
  which one gives the verdict, and VERDICT below is set once to his choice):
  stand-alone: the frozen risk-tool rule, the sleeve alone against SPY;
  slice: 70% SPY and 30% sleeve B, daily returns, reset to 70/30 at each month-end. It passes
  when the mix's Sharpe above cash is at least SPY's over the whole window and no more than 0.075
  below it in each half, and the mix's worst fall is no deeper than that of 70% SPY and 30% cash
  built the same way. The yearly return given up against SPY is reported, flagged past 2 points.

One trial, one run: `sleeve-b --log` records it as kind "sleeve" and refuses a second run. Every
setting is a constant here; there is no unlogged look at its result. Another average length,
fund list or schedule is not a rerun; it would be a new idea.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from analyst import sleeve_a2

NAME = "b_trend"
FUNDS = ("SPY", "EFA", "IEF", "GLD", "VNQ")
MONTHS = 10                          # month-end prices in the average, the current one included
START, END, SPLIT = "2006-01-03", "2024-11-29", "2016-01-01"
MIX = 0.30                           # the slice rule: this share in sleeve B, the rest in SPY
SLICE_ALL, SLICE_HALF = 0.0, -0.075  # the mix's Sharpe above cash minus SPY's: whole window, each half
GIVE_UP_FLAG = 0.02                  # yearly return given up beyond this is flagged for Derek
VERDICT = "stand-alone"              # which rule gives the verdict: "stand-alone" or "slice". Set once, before the run.
EDGE_DAYS = 7


def month_ends(dates: pd.DatetimeIndex) -> np.ndarray:
    """True on the last trading day of each month. The calendar's own last day is not counted
    unless the month really ends there."""
    month = dates.year * 12 + dates.month
    last = np.append(month[1:] != month[:-1], False)
    if len(dates) and (dates[-1] + pd.tseries.offsets.BDay(1)).month != dates[-1].month:
        last[-1] = True
    return last


def signals(close: pd.DataFrame, ends: np.ndarray) -> pd.DataFrame:
    """On each month-end: is the fund's price above the average of its last MONTHS month-end
    prices (this one included)? False until it has that many."""
    monthly = close.ffill()[ends]
    average = monthly.rolling(MONTHS, min_periods=MONTHS).mean()
    return (monthly > average) & average.notna()


def simulate(open_: pd.DataFrame, close: pd.DataFrame, cost: pd.DataFrame, cash: pd.Series, start: str,
             ends: np.ndarray | None = None) -> pd.DataFrame:
    """The sleeve day by day from the first trading day on or after `start`, on `close`'s days.

    `cost` is what one side of a trade costs as a share of the dollars traded; `cash` is what cash
    earned each day. Each month-end's decision is filled at the next open: funds in an uptrend are
    set to an equal 1/len(funds) of the money each (after the trading cost), the rest is cash. It
    starts in cash; the first order is the last month-end decision before `start`.
    """
    days, funds = close.index, list(close.columns)
    n = len(funds)
    ends = month_ends(days) if ends is None else np.asarray(ends, dtype=bool)
    up = signals(close, ends)
    C = close.ffill().to_numpy(dtype=float)
    O = open_.reindex(index=days, columns=funds).to_numpy(dtype=float)
    O = np.where(np.isfinite(O) & (O > 0), O, np.vstack([C[:1], C[:-1]]))    # no opening price: the last close
    rate = cost.reindex(index=days, columns=funds).ffill().fillna(0.0).to_numpy(dtype=float)
    first = int(np.searchsorted(days, pd.Timestamp(start)))
    if first == 0 or first >= len(days):
        raise SystemExit(f"Sleeve B is not run: no prices before {start}.")
    earns = cash.reindex(days[first:])
    if earns.isna().any():
        raise SystemExit(f"Sleeve B is not run: no cash rate on {int(earns.isna().sum()):,} of the days.")
    earns = earns.to_numpy(dtype=float)
    before = up[up.index < days[first]]
    order = before.iloc[-1].to_numpy() if len(before) else None
    decided = {d: up.loc[d].to_numpy() for d in up.index}
    shares, money = np.zeros(n), 1.0
    rows = []
    for i in range(first, len(days)):
        traded = fee = 0.0
        if order is not None:                                   # the month-end decision, filled at today's open
            held = np.where(shares > 0, shares * O[i], 0.0)
            equity = money + held.sum()
            r = rate[i - 1]
            want = np.zeros(n)
            for _ in range(6):                                  # an equal share each of what is left after the cost
                fee = float((np.abs(want - held) * r).sum())
                want = np.where(order & np.isfinite(O[i]) & (O[i] > 0), (equity - fee) / n, 0.0)
            fee = float((np.abs(want - held) * r).sum())
            traded = float(np.abs(want - held).sum())
            with np.errstate(invalid="ignore", divide="ignore"):
                shares = np.where(want > 0, want / O[i], 0.0)
            money = equity - fee - want.sum()
            if abs(money) < 1e-12 * equity:                     # all five held: nothing left over, nothing borrowed
                money = 0.0
            order = None
        earned = money * earns[i - first]
        money += earned
        value = np.where(shares > 0, shares * C[i], 0.0)
        equity = money + value.sum()
        rows.append((equity, money / equity, int((shares > 0).sum()), traded, fee, earned, *(value / equity)))
        if days[i] in decided:
            order = decided[days[i]]
    return pd.DataFrame(rows, index=days[first:],
                        columns=["equity", "cash share", "funds held", "traded", "fee", "interest earned", *funds])


def mix(sleeve: pd.Series, spy: pd.Series, share: float = MIX) -> pd.Series:
    """Daily returns of `share` in the sleeve and the rest in SPY, reset to those shares at each
    month-end (so each month starts there and drifts). The resets are not charged."""
    both = pd.concat([sleeve.rename("s"), spy.rename("b")], axis=1).dropna()
    out = []
    for _, m in both.groupby([both.index.year, both.index.month]):
        level = share * (1 + m["s"]).cumprod() + (1 - share) * (1 + m["b"]).cumprod()
        out.append(level / level.shift(1).fillna(1.0) - 1)
    return pd.concat(out)


def judge_slice(sleeve: pd.Series, spy: pd.Series, split: str, cash: pd.Series) -> dict:
    """The slice rule: does a MIX share in the sleeve make a SPY holding better than the same
    share left in cash would? `cash` is what cash earned each day."""
    blend = mix(sleeve, spy)
    idle = mix(cash.reindex(spy.index), spy)               # the same share earning exactly the cash rate
    parts = {"whole": slice(None), "first half": blend.index < split, "second half": blend.index >= split}
    m = {k: (sleeve_a2.measures(blend[w], cash), sleeve_a2.measures(spy.reindex(blend.index)[w], cash))
         for k, w in parts.items()}
    gap = {k: m[k][0]["Sharpe"] - m[k][1]["Sharpe"] for k in parts}
    s, b, c = m["whole"][0], m["whole"][1], sleeve_a2.measures(idle, cash)
    name = f"{1 - MIX:.0%} SPY and {MIX:.0%} cash"
    checks = [
        (f"The mix's Sharpe above cash at least SPY's, whole window", bool(gap["whole"] >= SLICE_ALL),
         f"{s['Sharpe']:.2f} vs {b['Sharpe']:.2f} ({gap['whole']:+.3f})"),
        (f"The mix's Sharpe above cash no more than {-SLICE_HALF:.3f} below SPY's, first half",
         bool(gap["first half"] >= SLICE_HALF), f"{gap['first half']:+.3f}"),
        (f"The mix's Sharpe above cash no more than {-SLICE_HALF:.3f} below SPY's, second half",
         bool(gap["second half"] >= SLICE_HALF), f"{gap['second half']:+.3f}"),
        (f"The mix's worst fall no deeper than that of {name}",
         bool(abs(s["worst drawdown"]) <= abs(c["worst drawdown"])),
         f"{s['worst drawdown']:.1%} vs {c['worst drawdown']:.1%} (SPY alone {b['worst drawdown']:.1%})"),
    ]
    give_up = s["per yr"] - b["per yr"]
    return {"measures": m, "gap": gap, "checks": checks, "passed": all(ok for _, ok, _ in checks),
            "give_up": give_up, "flag": bool(give_up < -GIVE_UP_FLAG), "mix": s, "spy": b, "cash mix": c,
            "returns": blend}


def describe(daily: pd.DataFrame, funds: list[str]) -> dict:
    d = daily.iloc[1:]
    years = len(d) / 252
    base = d["equity"].shift(1).fillna(daily["equity"].iloc[0])
    r = daily["equity"].pct_change().dropna()
    return {"average funds held": float(d["funds held"].mean()), "average cash share": float(d["cash share"].mean()),
            "days all in cash": float((d["funds held"] == 0).mean()),
            "days all five held": float((d["funds held"] == len(funds)).mean()),
            "share of days held": {f: float((d[f] > 0).mean()) for f in funds},
            "trades a year": float((d["traded"] != 0).sum() / years),
            "turnover a year": float((d["traded"] / base).sum() / years),
            "trading cost a year": float((d["fee"] / base).sum() / years),
            "interest earned a year": float((d["interest earned"] / base).sum() / years),
            "worst day": float(r.min()), "worst day date": r.idxmin()}


def _inputs(settings: dict):
    from analyst import runlog
    from analyst.labels import _cost_frame

    panel, bench, spy = sleeve_a2._spy(settings)
    if pd.Timestamp(END) >= runlog.holdout_start(settings, panel.dates):
        raise SystemExit("Sleeve B is not run: its window would reach into the holdout.")
    funds = list(FUNDS)
    missing = [f for f in funds if f not in panel.close.columns]
    if missing:
        raise SystemExit(f"Sleeve B is not run: {', '.join(missing)} not in the data. All five funds are the rule.")
    days = spy[START:END].index
    edge = pd.Timedelta(days=EDGE_DAYS)
    if not len(days) or days[0] > pd.Timestamp(START) + edge or days[-1] < pd.Timestamp(END) - edge:
        raise SystemExit(f"Sleeve B is not run: {bench} covers {days[0].date() if len(days) else 'nothing'} to "
                         f"{days[-1].date() if len(days) else 'nothing'}, not the rule's window {START} to {END}.")
    close = panel.close[funds].reindex(spy.index)
    short = [f for f in funds if close[f][START:END].notna().sum() < 0.98 * len(days)
             or close[f].last_valid_index() < days[-1] - edge]
    if short:
        raise SystemExit(f"Sleeve B is not run: {', '.join(short)} lack prices for part of the window {START} to {END}.")
    try:
        cash = sleeve_a2.cash_rate(settings, days)          # refuses when DFF doesn't cover the window
    except SystemExit as e:
        raise SystemExit(str(e).replace("A2 is not run", "Sleeve B is not run")) from None
    cost = _cost_frame(panel)[funds].astype(float).reindex(spy.index).ffill() / 2   # one side of the round trip
    ends = pd.Series(month_ends(panel.dates), index=panel.dates).reindex(spy.index).fillna(False).to_numpy()
    cut = spy.index <= days[-1]
    return (panel, bench, spy, close[cut], panel.open[funds].reindex(spy.index)[cut], cost[cut], cash, days, ends[cut])


def run(settings: dict, log: bool = False, note: str = "") -> dict:
    from analyst import runlog
    from analyst.data.panel import data_stamp
    from analyst.diagnostics import md_table, save_report

    if not log:
        raise SystemExit("Sleeve B is one trial, run once: `sleeve-b --log`. There's no unlogged look at its result.")
    prior = runlog.read(settings)
    if len(prior) and (prior["name"] == NAME).any():
        raise SystemExit(f"Sleeve B is not run: {NAME} is already in the run log. Another average length, fund list "
                         f"or schedule would be a new idea, not a rerun.")
    panel, bench, spy, close, open_, cost, cash, days, ends = _inputs(settings)
    funds = list(close.columns)
    daily = simulate(open_, close, cost, cash, START, ends).reindex(days)
    r = daily["equity"].pct_change().dropna()
    spy_r = sleeve_a2._returns(spy, days)
    j = sleeve_a2.judge(r, spy_r, SPLIT, cash)
    d = describe(daily, funds)
    if VERDICT not in ("stand-alone", "slice"):
        raise SystemExit(f"Sleeve B is not run: VERDICT is {VERDICT!r}; it must be \"stand-alone\" or \"slice\".")
    k = judge_slice(r, spy_r, SPLIT, cash)
    mixed = {f"{1 - MIX:.0%} {bench} and {MIX:.0%} sleeve B": k["mix"], f"{1 - MIX:.0%} {bench} and {MIX:.0%} cash": k["cash mix"],
             f"{bench} alone": k["spy"]}
    for part in ("first half", "second half"):
        mixed[f"{1 - MIX:.0%} {bench} and {MIX:.0%} sleeve B, {part}"] = k["measures"][part][0]
        mixed[f"{bench} alone, {part}"] = k["measures"][part][1]
    ruled = j if VERDICT == "stand-alone" else k
    other = k if VERDICT == "stand-alone" else j
    first_signal = signals(close, ends).pipe(lambda u: {f: (u.index[u[f].to_numpy().argmax()] if u[f].any() else None)
                                                        for f in funds})
    pct = "{:.2%}".format
    fmt = {"days": "{:,.0f}".format, "per yr": pct, "Sharpe above cash": "{:.2f}".format, "worst drawdown": pct,
           "worst month": pct}
    named = lambda t: t.rename(columns={"Sharpe": "Sharpe above cash"})  # noqa: E731
    cash_yr = float(cash.reindex(spy_r.index).mean() * 252)
    alone = ("PASSED the risk-tool rule: consistent with the published evidence, and it cut risk in our data"
             if j["passed"] else "DID NOT MEET the risk-tool rule")
    sliced = (f"MET the slice rule: {MIX:.0%} of it beside {bench} did at least as well per unit of risk, with a "
              f"shallower worst fall than cash would have given" if k["passed"] else "DID NOT MEET the slice rule")
    verdict = alone if VERDICT == "stand-alone" else sliced
    aside = (f"By the other rule, which is not the verdict ({'the slice rule' if VERDICT == 'stand-alone' else 'stand-alone'}): "
             f"{'met' if other['passed'] else 'not met'}.")
    s, b = j["measures"]["whole"]
    headline = (f"Sleeve B (trend-following across {', '.join(funds)}, {j['first'].date()} to {j['last'].date()}): "
                f"{verdict}. {aside} Alone: Sharpe above cash {s['Sharpe']:.2f} vs {bench} {b['Sharpe']:.2f} (gap "
                f"{j['gap']['whole']:+.2f}); worst drawdown {s['worst drawdown']:.1%} vs {b['worst drawdown']:.1%}; "
                f"worst month {s['worst month']:.1%} vs {b['worst month']:.1%}; {s['per yr']:.1%} a year vs "
                f"{b['per yr']:.1%} ({j['give_up']:+.1%} a year"
                + (", more than 2 points given up: flagged for Derek" if j["flag"] else "") + f"). As {MIX:.0%} beside "
                f"{bench}: Sharpe above cash {k['mix']['Sharpe']:.2f} vs {k['spy']['Sharpe']:.2f}, worst drawdown "
                f"{k['mix']['worst drawdown']:.1%} vs {k['cash mix']['worst drawdown']:.1%} with cash instead, "
                f"{k['give_up']:+.1%} a year against {bench}")
    spy_worst = spy_r.idxmin()
    lines = [f"# Sleeve B: trend-following across {len(funds)} funds, judged as a risk tool", "", headline, "",
             f"The rule: on the last trading day of each month, each fund ({', '.join(funds)}) is compared with the "
             f"average of its last {MONTHS} month-end prices. A fund above its average gets a fifth of the money "
             f"for the next month; a fund at or below it has its fifth in cash. Trades happen at the next open and "
             f"pay the cost model; cash earns the cash rate.", "",
             "A pass never reads \"proven\": this sleeve rests on long published histories, and our data is only "
             "asked whether it contradicts them. One trial in the risk-tool family, run once.", "",
             f"Sharpe here is return per unit of risk above what cash earned (FRED {sleeve_a2.CASH}, {cash_yr:.2%} a "
             f"year on average over the window), taken off both the sleeve and {bench}. Yearly return, drawdown and "
             f"worst month are plain.", "",
             f"Two rules are printed. The verdict is the **{VERDICT}** rule, fixed before the run; the other is "
             f"shown beside it and decides nothing.", "",
             f"## Rule 1, stand-alone (the risk-tool rule): the sleeve alone against {bench}"
             + (" · THE VERDICT" if VERDICT == "stand-alone" else " · not the verdict"), "",
             f"**{alone}.**", ""]
    lines += [f"- [{'x' if ok else ' '}] {label}: {detail}" for label, ok, detail in j["checks"]]
    lines += [f"- Yearly return minus {bench}'s: {j['give_up']:+.2%} "
              + ("(more than 2 points given up: flagged for Derek to decide; a price, not a failure)" if j["flag"]
                 else "(within 2 points)"),
              f"- 90% range of the Sharpe gap from resampling (shown so nobody reads the gap as proof): "
              f"{j['range'][0]:+.2f} to {j['range'][1]:+.2f}", "",
              md_table(named(sleeve_a2._table(j, "Sleeve B", bench)), fmt), "",
              f"## Rule 2, as a slice: {1 - MIX:.0%} {bench} and {MIX:.0%} sleeve B, reset to those shares at each month-end"
              + (" · THE VERDICT" if VERDICT == "slice" else " · not the verdict"), "",
              f"**{sliced}.**", "",
              f"A diversifier's job is to make a portfolio that already holds {bench} steadier. This rule asks "
              f"whether {MIX:.0%} in the sleeve did that better than {MIX:.0%} left in cash would have. The monthly "
              f"resets are not charged.", ""]
    lines += [f"- [{'x' if ok else ' '}] {label}: {detail}" for label, ok, detail in k["checks"]]
    lines += [f"- The mix's yearly return minus {bench}'s: {k['give_up']:+.2%} "
              + ("(more than 2 points given up: flagged for Derek to decide)" if k["flag"] else "(within 2 points)"), "",
              md_table(named(pd.DataFrame(mixed).T.rename_axis("")), fmt), "",
              "## Description (no verdict follows from any of this)", "",
              f"- Funds held: {d['average funds held']:.1f} of {len(funds)} on average; {d['average cash share']:.0%} "
              f"of the money in cash on average; all in cash on {d['days all in cash']:.0%} of days, all "
              f"{len(funds)} held on {d['days all five held']:.0%}.",
              "- Share of days each fund was held: "
              + ", ".join(f"{f} {v:.0%}" for f, v in d["share of days held"].items()) + ".",
              "- First month-end each fund was above its average: "
              + ", ".join(f"{f} {v.date() if v is not None else 'never'}" for f, v in first_signal.items()) + ".",
              f"- Trading mornings: {d['trades a year']:.1f} a year; {d['turnover a year']:.1f}x the money traded a "
              f"year; trading costs {d['trading cost a year']:.2%} of the money a year; interest earned on cash "
              f"{d['interest earned a year']:.2%} a year.",
              f"- Worst single day: {d['worst day']:.1%} ({d['worst day date'].date()}); {bench}'s worst was "
              f"{spy_r.min():.1%} ({spy_worst.date()}), when this sleeve made {r.get(spy_worst, np.nan):.1%}.", "",
              data_stamp(panel), ""]
    text = "\n".join(lines)
    folder = save_report(settings, "sleeve", NAME, text, {"daily.csv": daily.reset_index(names="date")})
    clean = lambda v: None if isinstance(v, float) and not np.isfinite(v) else v  # noqa: E731
    metrics = {"passed": ruled["passed"], "verdict_rule": VERDICT, "passed_stand_alone": j["passed"],
               "passed_slice": k["passed"], "slice_gap": k["gap"]["whole"], "slice_gap_first_half": k["gap"]["first half"],
               "slice_gap_second_half": k["gap"]["second half"], "slice_give_up": k["give_up"],
               "cash_mix_drawdown": k["cash mix"]["worst drawdown"], "sharpe_gap": j["gap"]["whole"], "sharpe_gap_first_half": j["gap"]["first half"],
               "sharpe_gap_second_half": j["gap"]["second half"], "sharpe_above_cash": s["Sharpe"],
               "spy_sharpe_above_cash": b["Sharpe"], "drawdown": s["worst drawdown"], "spy_drawdown": b["worst drawdown"],
               "worst_month": s["worst month"], "spy_worst_month": b["worst month"], "per_yr": s["per yr"],
               "spy_per_yr": b["per yr"], "give_up": j["give_up"], "flag": j["flag"], "funds": funds, "months": MONTHS,
               "window": [START, END], "average_funds_held": d["average funds held"],
               "trading_cost_a_year": d["trading cost a year"],
               "mix_per_yr": k["mix"]["per yr"], "mix_sharpe_above_cash": k["mix"]["Sharpe"],
               "mix_drawdown": k["mix"]["worst drawdown"]}
    runlog.append(settings, {
        "run_id": folder.name, "time": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"), "kind": "sleeve", "name": NAME,
        "test_no": "", "headline": headline, "p_value": "", "bar": "",
        "gates_passed": sum(ok for _, ok, _ in ruled["checks"]), "gates_total": len(ruled["checks"]), "features": "",
        "data_version": panel.version, "code_hash": runlog.code_hash(), "feature_code": "", "note": note,
        "metrics": json.dumps({k: clean(v) for k, v in metrics.items()}, default=str)})
    return {"headline": headline, "judge": j, "slice": k, "daily": daily, "returns": r, "describe": d, "mix": mixed,
            "text": text, "passed": ruled["passed"], "verdict_rule": VERDICT}
