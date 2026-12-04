"""Sleeve A2 (research R14-3): selling covered calls on the S&P 500, judged as a risk tool.

Everything here is fixed in research/plans/r14-multi-strategy.md ("Sleeve A2: the details") and
testing/LEDGER.md ("Risk-tool rule corrected") before any A2 number was printed:

- The series judged is BXM, Cboe's S&P 500 BuyWrite index, daily, less 0.5% a year for trading
  costs taken off evenly every day. SPY with dividends is the comparison and gets no haircut.
- Window 2006-01-03 to 2024-11-29 (the day before the holdout starts), halves split at 2016.
- It passes as "consistent with the published evidence, and it cut risk in our data" when its
  Sharpe minus SPY's is -0.10 or better over the whole window and -0.25 or better in each half,
  its worst drawdown is no more than two thirds of SPY's, and its worst month is better than
  SPY's. The yearly return given up is reported; more than 2 points a year is flagged for Derek.
- Sharpe is measured above the cash rate (testing lead's ruling for sleeves A, A2 and B, made with
  no sleeve number seen): each day's FRED DFF / 100 / 252, last value carried forward, is taken
  off both the sleeve and SPY for the Sharpe only. The plain ratio rewards dilution (SPY half in
  T-bills scores above SPY), which a "no worse than SPY" rule must not allow. Yearly return,
  drawdown and worst month are unchanged. Only this Sharpe is printed.
- PUT (the put-write index) is shown from 2007-01-03 as description only and gets no verdict.
- The fund PBP, from 2007-12-20, checks the haircut: if it trails BXM-less-haircut by more than a
  point a year the report says the haircut was too small and shows the fund's own verdict.

One trial, one run: `sleeve-a2 --log` records it (in the risk-tool family's own count, not the
alpha tests) and refuses a second run. `sleeve-a2 --rows` prints row counts only, no returns.
Another index, window or haircut is not a rerun of A2; it would be a new idea.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

NAME = "a2_bxm"
JUDGED, SHOWN = "BXM", "PUT"
START, END, SPLIT = "2006-01-03", "2024-11-29", "2016-01-01"
SHOWN_FROM = "2007-01-03"            # PUT's daily values begin here (Cboe's factsheet)
FUND, FUND_FROM = "PBP", "2007-12-20"
HAIRCUT = 0.005                      # a year, taken off the index's return evenly every day
GAP_ALL, GAP_HALF = -0.10, -0.25     # Sharpe minus SPY's: whole window, each half
DRAWDOWN_SHARE = 2 / 3               # worst drawdown no more than this share of SPY's
GIVE_UP_FLAG = 0.02                  # yearly return given up beyond this is flagged for Derek
FUND_GAP = 0.01                      # the fund trailing the haircut index by more than this: haircut too small
EDGE_DAYS = 7                        # the data must start and end within this many days of the window
CASH = "DFF"                         # FRED's effective Fed funds rate, percent a year: the cash rate for the Sharpe


def load_index(settings: dict, symbol: str) -> pd.Series:
    """A Cboe index's daily levels from the file `cboe-check` saved."""
    from analyst.data import cboe

    path = Path(settings["data_dir"]) / "raw" / "reference" / "cboe" / f"{symbol}.csv"
    if not path.exists():
        raise SystemExit(f"No Cboe history for {symbol} at {path}. Run `python -m analyst cboe-check` first.")
    df = cboe.read_history(path.read_text())
    if df is None:
        raise SystemExit(f"{path} isn't a Cboe history file. Run `python -m analyst cboe-check` again.")
    named = [c for c in df.columns[1:] if str(c).strip().upper() in (symbol.upper(), "CLOSE")]
    col = named[0] if named else df.columns[-1]
    s = pd.Series(pd.to_numeric(df[col], errors="coerce").to_numpy(), index=pd.DatetimeIndex(df["date"]), name=symbol)
    s = s[s > 0].dropna()
    return s[~s.index.duplicated(keep="last")].sort_index()


def _spy(settings: dict):
    from analyst.data.panel import load_panel

    panel = load_panel(settings, verbose=False)
    name = settings["portfolio"].get("second_benchmark", "SPY")
    if name not in panel.close.columns:
        raise SystemExit(f"{name} isn't in the data; A2 is compared with it.")
    return panel, name, panel.close[name].dropna()


def _dff(settings: dict) -> pd.Series:
    """FRED's daily effective Fed funds rate as downloaded (percent a year, by observation date)."""
    from analyst import store
    from analyst.data.panel import _raw_dirs

    _, macro_dir = _raw_dirs(settings)
    files = [f for f in store.data_files(macro_dir) if f.stem == CASH]
    if not files:
        raise SystemExit(f"A2 is not run: no cash rate. FRED {CASH} isn't in the macro data; run `python -m analyst fetch-macro`.")
    df = store.load(files[0].with_suffix(""))
    s = pd.Series(pd.to_numeric(df["value"], errors="coerce").to_numpy(), index=pd.DatetimeIndex(df["date"]), name=CASH)
    s = s.dropna()
    return s[~s.index.duplicated(keep="last")].sort_index()


def cash_rate(settings: dict, days: pd.DatetimeIndex) -> pd.Series:
    """What cash earned on each of `days`: that day's rate / 100 / 252, the last value carried
    forward. Refuses when the rate doesn't cover the days."""
    raw = _dff(settings)
    days = pd.DatetimeIndex(days)
    if not len(days) or not len(raw) or raw.index[0] > days[0] or raw.index[-1] < days[-1] - pd.Timedelta(days=EDGE_DAYS):
        raise SystemExit(f"A2 is not run: the cash rate (FRED {CASH}) covers "
                         f"{raw.index[0].date() if len(raw) else 'nothing'} to {raw.index[-1].date() if len(raw) else 'nothing'}, "
                         f"not {days[0].date() if len(days) else START} to {days[-1].date() if len(days) else END}. "
                         f"Run `python -m analyst fetch-macro` and try again.")
    inside = raw[days[0] - pd.Timedelta(days=EDGE_DAYS):days[-1]].index
    gap = int(pd.Series(inside).diff().dt.days.max()) if len(inside) > 1 else 0
    if gap > EDGE_DAYS:
        raise SystemExit(f"A2 is not run: the cash rate (FRED {CASH}) has a gap of {gap} days inside the window. "
                         f"Run `python -m analyst fetch-macro` and try again.")
    return (raw.reindex(raw.index.union(days)).ffill().reindex(days) / 100 / 252).rename("cash")


def rows(settings: dict) -> pd.DataFrame:
    """`sleeve-a2 --rows`: how many daily rows each file has per year beside SPY's trading days.
    Counts only; no return is computed."""
    from analyst.diagnostics import md_table, save_report

    _, name, spy = _spy(settings)
    series = {JUDGED: load_index(settings, JUDGED), SHOWN: load_index(settings, SHOWN), name: spy}
    table = pd.DataFrame({k: v.groupby(v.index.year).size() for k, v in series.items()}).fillna(0).astype(int)
    table.index.name = "year"
    days = spy[START:END].index
    lines = []
    for sym, since in ((JUDGED, START), (SHOWN, SHOWN_FROM)):
        want = days[days >= since]
        gone = want.difference(series[sym].index)
        lines.append(f"- {sym}: {len(series[sym]):,} rows, {series[sym].index[0].date()} to "
                     f"{series[sym].index[-1].date()}. Of {name}'s {len(want):,} trading days from {since} to {END}, "
                     f"{len(gone):,} have no {sym} value" + (f" (first: {', '.join(str(d.date()) for d in gone[:5])})" if len(gone) else "") + ".")
    try:
        dff = _dff(settings)
        covers = len(dff) and dff.index[0] <= days[0] and dff.index[-1] >= days[-1] - pd.Timedelta(days=EDGE_DAYS)
        lines.append(f"- {CASH} (the cash rate for the Sharpe, from FRED): {len(dff):,} rows, {dff.index[0].date()} to "
                     f"{dff.index[-1].date()}. Covers the window: {'yes' if covers else 'NO; run `python -m analyst fetch-macro`'}.")
    except SystemExit:
        lines.append(f"- {CASH} (the cash rate for the Sharpe, from FRED): not in the macro data; run "
                     f"`python -m analyst fetch-macro`.")
    text = "\n".join(["# Sleeve A2: rows in the Cboe files (counts only, no returns)", "", *lines, "",
                      "A full year of daily data has about 252 rows. Far fewer means the file is weekly or monthly "
                      "in that year.", "", md_table(table, {c: "{:,.0f}".format for c in table.columns}), ""])
    save_report(settings, "diagnostic", "sleeve_a2_rows", text, None)
    return table


def above_cash(r: pd.Series, cash: pd.Series) -> pd.Series:
    """Daily returns less what cash earned that day. Every day must have a cash rate."""
    c = cash.reindex(r.index)
    if c.isna().any():
        raise SystemExit(f"A2 is not run: no cash rate (FRED {CASH}) on {int(c.isna().sum()):,} of the days measured.")
    return r - c


def measures(r: pd.Series, cash: pd.Series) -> dict:
    """Yearly return, Sharpe above the cash rate, worst drawdown and worst calendar month of a
    series of daily returns. Only the Sharpe uses `cash` (what cash earned each day)."""
    r = r.dropna()
    if len(r) < 2:
        return {"days": len(r), "per yr": np.nan, "Sharpe": np.nan, "worst drawdown": np.nan, "worst month": np.nan}
    level = (1 + r).cumprod()
    peak = np.maximum(level.cummax(), 1.0)
    month = (1 + r).groupby([r.index.year, r.index.month]).prod() - 1
    x = above_cash(r, cash)
    return {"days": int(len(r)), "per yr": float(level.iloc[-1] ** (252 / len(r)) - 1),
            "Sharpe": float(x.mean() / x.std() * np.sqrt(252)) if x.std() > 0 else np.nan,
            "worst drawdown": float((level / peak - 1).min()), "worst month": float(month.min())}


def gap_range(a: pd.Series, b: pd.Series, block: int = 21, n: int = 1000, seed: int = 0) -> tuple[float, float]:
    """A 90% block-bootstrap range for (Sharpe of a) minus (Sharpe of b), the two resampled together.
    Give it returns above the cash rate."""
    x, y = a.to_numpy(dtype=float), b.to_numpy(dtype=float)
    T = len(x)
    if T < 4 * block:
        return np.nan, np.nan
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, T - block + 1, (n, int(np.ceil(T / block))))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(n, -1)[:, :T]
    sharpe = lambda v: v.mean(axis=1) / v.std(axis=1) * np.sqrt(252)  # noqa: E731
    gaps = sharpe(x[idx]) - sharpe(y[idx])
    return float(np.quantile(gaps, 0.05)), float(np.quantile(gaps, 0.95))


def judge(sleeve: pd.Series, spy: pd.Series, split: str, cash: pd.Series) -> dict:
    """The risk-tool rule on two aligned series of daily returns; Sharpe is above the cash rate."""
    both = pd.concat([sleeve.rename("s"), spy.rename("b")], axis=1).dropna()
    parts = {"whole": both, "first half": both[both.index < split], "second half": both[both.index >= split]}
    m = {k: (measures(v["s"], cash), measures(v["b"], cash)) for k, v in parts.items()}
    gap = {k: m[k][0]["Sharpe"] - m[k][1]["Sharpe"] for k in parts}
    s, b = m["whole"]
    checks = [
        (f"Sharpe above cash minus SPY's, whole window, {GAP_ALL:+.2f} or better", bool(gap["whole"] >= GAP_ALL), f"{gap['whole']:+.2f}"),
        (f"Sharpe above cash minus SPY's, first half, {GAP_HALF:+.2f} or better", bool(gap["first half"] >= GAP_HALF),
         f"{gap['first half']:+.2f}"),
        (f"Sharpe above cash minus SPY's, second half, {GAP_HALF:+.2f} or better", bool(gap["second half"] >= GAP_HALF),
         f"{gap['second half']:+.2f}"),
        ("Worst drawdown no more than two thirds of SPY's",
         bool(abs(s["worst drawdown"]) <= DRAWDOWN_SHARE * abs(b["worst drawdown"])),
         f"{s['worst drawdown']:.1%} vs {b['worst drawdown']:.1%} "
         f"({abs(s['worst drawdown']) / abs(b['worst drawdown']):.0%} of SPY's)" if b["worst drawdown"] else "n/a"),
        ("Worst month better than SPY's", bool(s["worst month"] > b["worst month"]),
         f"{s['worst month']:.1%} vs {b['worst month']:.1%}"),
    ]
    give_up = s["per yr"] - b["per yr"]
    return {"measures": m, "gap": gap, "checks": checks, "passed": all(ok for _, ok, _ in checks),
            "give_up": give_up, "flag": bool(give_up < -GIVE_UP_FLAG),
            "range": gap_range(above_cash(both["s"], cash), above_cash(both["b"], cash)),
            "first": both.index[0], "last": both.index[-1], "days": len(both)}


def _returns(level: pd.Series, days: pd.DatetimeIndex, haircut: float = 0.0) -> pd.Series:
    """Daily returns on the days both series have, less a yearly haircut spread evenly over the days."""
    return level.reindex(days).dropna().pct_change().dropna() - haircut / 252


def _table(j: dict, name: str, bench: str) -> pd.DataFrame:
    out = {}
    for part, (s, b) in j["measures"].items():
        out[f"{name}, {part}"] = s
        out[f"{bench}, {part}"] = b
    return pd.DataFrame(out).T.rename_axis("")


def run(settings: dict, log: bool = False, note: str = "") -> dict:
    from analyst import runlog
    from analyst.data.panel import data_stamp
    from analyst.diagnostics import md_table, save_report

    if not log:
        raise SystemExit("A2 is one trial, run once: `sleeve-a2 --log`. There's no unlogged look at its result "
                         "(`sleeve-a2 --rows` shows row counts only).")
    prior = runlog.read(settings)
    if len(prior) and (prior["name"] == NAME).any():
        raise SystemExit(f"A2 is not run: {NAME} is already in the run log. Another index, window or haircut "
                         f"would be a new idea, not a rerun.")
    panel, bench, spy = _spy(settings)
    if pd.Timestamp(END) >= runlog.holdout_start(settings, panel.dates):
        raise SystemExit("A2 is not run: its window would reach into the holdout.")
    bxm = load_index(settings, JUDGED)
    days = spy[START:END].index.intersection(bxm.index)
    edge = pd.Timedelta(days=EDGE_DAYS)
    if not len(days) or days[0] > pd.Timestamp(START) + edge or days[-1] < pd.Timestamp(END) - edge:
        raise SystemExit(f"A2 is not run: {JUDGED} and {bench} together cover "
                         f"{days[0].date() if len(days) else 'nothing'} to {days[-1].date() if len(days) else 'nothing'}, "
                         f"not the rule's window {START} to {END}.")
    missing = spy[START:END].index.difference(bxm.index)
    cash = cash_rate(settings, spy[START:END].index)        # refuses when DFF doesn't cover the window
    spy_r = _returns(spy, days)
    j = judge(_returns(bxm, days, HAIRCUT), spy_r, SPLIT, cash)
    raw = measures(_returns(bxm, days), cash)
    pct = "{:.2%}".format
    fmt = {"days": "{:,.0f}".format, "per yr": pct, "Sharpe above cash": "{:.2f}".format, "worst drawdown": pct,
           "worst month": pct}
    named = lambda table: table.rename(columns={"Sharpe": "Sharpe above cash"})  # noqa: E731
    cash_yr = float(cash.reindex(spy_r.index).mean() * 252)
    verdict = ("PASSED the risk-tool rule: consistent with the published evidence, and it cut risk in our data"
               if j["passed"] else "DID NOT MEET the risk-tool rule")
    s, b = j["measures"]["whole"]
    headline = (f"Sleeve A2 ({JUDGED} less {HAIRCUT:.1%} a year, {j['first'].date()} to {j['last'].date()}): {verdict}. "
                f"Sharpe above cash {s['Sharpe']:.2f} vs {bench} {b['Sharpe']:.2f} (gap {j['gap']['whole']:+.2f}); worst drawdown "
                f"{s['worst drawdown']:.1%} vs {b['worst drawdown']:.1%}; worst month {s['worst month']:.1%} vs "
                f"{b['worst month']:.1%}; {s['per yr']:.1%} a year vs {b['per yr']:.1%} ({j['give_up']:+.1%} a year"
                + (", more than 2 points given up: flagged for Derek" if j["flag"] else "") + ")")
    lines = [f"# Sleeve A2: covered calls on the S&P 500 ({JUDGED}), judged as a risk tool", "", headline, "",
             "A pass never reads \"proven\": this sleeve rests on long published histories, and our data is only "
             "asked whether it contradicts them. One trial in the risk-tool family (its own count of three), run "
             "once.", "",
             f"Sharpe here is return per unit of risk above what cash earned: each day's Fed funds rate (FRED "
             f"{CASH}, {cash_yr:.2%} a year on average over the window) is taken off both the sleeve and {bench} "
             f"before the ratio. Without that, a holding watered down with cash would score better than {bench} "
             f"for doing nothing. Yearly return, drawdown and worst month are plain, with nothing taken off.", "",
             "## The rule, part by part", ""]
    lines += [f"- [{'x' if ok else ' '}] {label}: {detail}" for label, ok, detail in j["checks"]]
    lines += [f"- Yearly return minus {bench}'s: {j['give_up']:+.2%} "
              + ("(more than 2 points given up: flagged for Derek to decide; a price, not a failure)" if j["flag"]
                 else "(within 2 points)"),
              f"- 90% range of the Sharpe gap from resampling (shown so nobody reads the gap as proof): "
              f"{j['range'][0]:+.2f} to {j['range'][1]:+.2f}", "",
              f"## {JUDGED} less the haircut against {bench}", "", md_table(named(_table(j, f"{JUDGED} less {HAIRCUT:.1%}", bench)), fmt), "",
              f"Before the haircut {JUDGED} earned {raw['per yr']:.2%} a year with a Sharpe above cash of "
              f"{raw['Sharpe']:.2f}. "
              f"{len(missing):,} of {bench}'s trading days in the window have no {JUDGED} value and are skipped."]

    shown = None
    try:
        put = load_index(settings, SHOWN)
    except SystemExit:
        put = None
    lines += ["", f"## {SHOWN} (the put-write index) from {SHOWN_FROM}: description only, no verdict", ""]
    if put is not None and len(spy[SHOWN_FROM:END].index.intersection(put.index)) > 252:
        pdays = spy[SHOWN_FROM:END].index.intersection(put.index)
        shown = {f"{SHOWN} less {HAIRCUT:.1%}": measures(_returns(put, pdays, HAIRCUT), cash),
                 f"{JUDGED} less {HAIRCUT:.1%}, same days":
                     measures(_returns(bxm, pdays.intersection(bxm.index), HAIRCUT), cash),
                 f"{bench}, same days": measures(_returns(spy, pdays), cash)}
        lines += [md_table(named(pd.DataFrame(shown).T.rename_axis("")), fmt), "",
                  f"If {JUDGED} fails, {SHOWN} is not a second try."]
    else:
        lines += [f"No daily {SHOWN} history from {SHOWN_FROM}; nothing shown."]

    fund = None
    lines += ["", f"## The fund check: {FUND} from {FUND_FROM}", ""]
    if FUND in panel.close.columns and panel.close[FUND][FUND_FROM:END].notna().sum() > 252:
        px = panel.close[FUND][FUND_FROM:END].dropna()
        fdays = px.index.intersection(days)
        fr, ir = _returns(px, fdays), _returns(bxm, fdays, HAIRCUT)
        fm, im = measures(fr, cash), measures(ir, cash)
        gap = fm["per yr"] - im["per yr"]
        fund = {"gap": gap, "fund": fm, "index": im}
        lines += [f"Over the same {len(fr):,} days, {FUND} with dividends earned {fm['per yr']:.2%} a year and "
                  f"{JUDGED} less the haircut {im['per yr']:.2%}: the fund is {gap:+.2%} a year against the haircut "
                  f"index. It is a check on the haircut, not a second judge."]
        if gap < -FUND_GAP:
            fj = judge(fr, _returns(spy, fdays), SPLIT, cash)
            fund["own"] = fj
            lines += ["", f"**The fund trails by more than a point a year, so the {HAIRCUT:.1%} haircut was too small.** "
                      f"On the fund's own returns the rule would read: "
                      + ("passed" if fj["passed"] else "not met") + ".", ""]
            lines += [f"- [{'x' if ok else ' '}] {label}: {detail}" for label, ok, detail in fj["checks"]]
    else:
        lines += [f"{FUND} isn't in the data from {FUND_FROM}; the haircut couldn't be checked against a fund."]
    lines += ["", data_stamp(panel), ""]
    text = "\n".join(lines)
    folder = save_report(settings, "sleeve", NAME, text, None)
    clean = lambda v: None if isinstance(v, float) and not np.isfinite(v) else v  # noqa: E731
    metrics = {"passed": j["passed"], "sharpe_gap": j["gap"]["whole"], "sharpe_gap_first_half": j["gap"]["first half"],
               "sharpe_gap_second_half": j["gap"]["second half"], "drawdown": s["worst drawdown"],
               "spy_drawdown": b["worst drawdown"], "worst_month": s["worst month"], "spy_worst_month": b["worst month"],
               "per_yr": s["per yr"], "spy_per_yr": b["per yr"], "give_up": j["give_up"], "flag": j["flag"],
               "sharpe_above_cash": s["Sharpe"], "spy_sharpe_above_cash": b["Sharpe"], "cash_rate": CASH,
               "cash_per_yr": cash_yr,
               "haircut": HAIRCUT, "window": [START, END], "fund_gap": fund["gap"] if fund else None}
    runlog.append(settings, {
        "run_id": folder.name, "time": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"), "kind": "sleeve", "name": NAME,
        "test_no": "", "headline": headline, "p_value": "", "bar": "",
        "gates_passed": sum(ok for _, ok, _ in j["checks"]), "gates_total": len(j["checks"]), "features": "",
        "data_version": panel.version, "code_hash": runlog.code_hash(), "feature_code": "", "note": note,
        "metrics": json.dumps({k: clean(v) for k, v in metrics.items()}, default=str)})
    return {"headline": headline, "judge": j, "shown": shown, "fund": fund, "text": text, "passed": j["passed"]}
