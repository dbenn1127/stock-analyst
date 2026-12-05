"""Scoring the desk's record by the testing lead's written rule (testing/LEDGER.md, record D1).

    python -m analyst desk judge           # how far the record is, the halt count, the stop check
    python -m analyst desk judge --read    # one of the record's two reads (months 12 and 24; logged)

The rule fixes when figures may be looked at, so this command is strict about it:

    before month 6    it prints only how long the record has run and how many halts there were;
    from month 6      it also checks the stop rule at each month-end (more than 10 points behind
                      SPY) and says only whether that line was crossed;
    the two reads     `--read` works only in the month after the 12-month mark and in the month after
                      the 24-month mark, once each, and is refused at any other time. Each read is
                      appended to runs/desk/reads.csv. The 12-month read applies the 12-month stop;
                      the 24-month read applies the pass rule.

The measures:
    M1   the account against SPY since the start, after costs, and each one's worst fall.
    M2   picking judgment. For each night a new stock was bought: the average return of the stocks
         bought minus the average of the eligible stock candidates in that night's packet that
         were passed over (not held, not bought, not the agent's own look-ups), each from the
         next open to the open 21 trading days later, before costs. Nights with fewer than 5
         passed-over names are skipped. Night figures are averaged within each calendar month;
         the read is the mean of the monthly figures and its t.
    Description only: the candidates book against SPY, and SPY held at the account's own daily
    share not in cash (the rest earning the cash rate).

Stop (the record ends and the account goes to SPY): more than 10 points behind SPY at a
month-end from month 6; or behind SPY with M2 at or below zero at the 12-month read; or two
halts within 12 months. Pass, at 24 months only: ahead of SPY, worst fall no deeper than SPY's,
M2 above zero with t of 2.0 or more on at least 12 monthly figures. A pass reads "worth a small
real-money pilot if Derek wants one", never "proven".
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from analyst.desk import account, book
from analyst.factory import registry

HORIZON = 21          # trading days a pick is followed
MIN_PASSED_OVER = 5   # a night needs this many passed-over candidates to count
STOP_GAP = -0.10      # points behind SPY at a month-end, from month 6
READ_MARKS = (12, 24)  # the record's only two reads: in the month after each of these marks
READ_COLUMNS = ["read_on", "record_days", "months", "account", "spy", "m2_mean", "m2_t", "m2_months", "verdict"]


def months_between(start, end) -> int:
    s, e = pd.Timestamp(start), pd.Timestamp(end)
    return (e.year - s.year) * 12 + e.month - s.month - (1 if e.day < s.day else 0)


def worst_fall(values: np.ndarray) -> float:
    v = np.asarray(values, float)
    return float((v / np.maximum.accumulate(v) - 1).min())


def halts(acct: dict) -> list[pd.Timestamp]:
    return [pd.Timestamp(e[5:15]) for e in acct["events"] if e.startswith("HALT ")]


def month_end_gaps(equity: pd.DataFrame) -> pd.Series:
    """Account minus SPY, both since the start, at the last trading day of each finished month from month 6."""
    eq = equity.assign(date=pd.to_datetime(equity["date"]))
    start = eq["date"].iloc[0]
    gap = (eq["equity"] / eq["equity"].iloc[0] - eq["benchmark"] / eq["benchmark"].iloc[0]).to_numpy()
    last = eq.groupby(eq["date"].dt.to_period("M"))["date"].max()
    out = {}
    for period, day in last.items():
        finished = period < eq["date"].iloc[-1].to_period("M")
        if finished and months_between(start, day + pd.offsets.MonthEnd(0)) >= 6:
            out[day] = float(gap[eq["date"].to_numpy() == np.datetime64(day)][0])
    return pd.Series(out, dtype=float)


def exposure_yardstick(settings: dict, panel, equity: pd.DataFrame) -> float:
    """SPY at the account's own daily share not in cash (as of the previous close), the rest at the cash rate."""
    c = settings["desk"]
    share = ((equity["stocks"] + equity["funds"] + equity["core"]) / equity["equity"]).shift(1).fillna(0.0).to_numpy()
    days = pd.to_datetime(equity["date"])
    rate = np.zeros(len(days))
    if c.get("cash_rate") and panel.macro is not None and c["cash_rate"] in panel.macro.columns:
        r = panel.macro[c["cash_rate"]].ffill().reindex(days.shift(1)).to_numpy() / 100 / 252
        rate = np.nan_to_num(r)
    daily = share * equity["benchmark_return"].to_numpy() + (1 - share) * rate
    daily[0] = 0.0
    return float(np.prod(1 + daily) - 1)


def _packet_for(settings: dict, day: str, orders: dict) -> dict | None:
    folder = account.folder(settings) / "packets"
    want = orders.get("packet")
    for path in sorted(folder.glob(f"{day}*.json")):
        p = json.loads(path.read_text())
        if want is None or p.get("sha") == want:
            return p
    return None


def pick_nights(settings: dict, panel) -> pd.DataFrame:
    """One row per night with a new stock bought and enough passed-over candidates (M2's night figures)."""
    fills = account.read_table(settings, "fills")
    holdings = account.read_table(settings, "holdings")
    dates = panel.dates
    opens, carried = panel.open, None
    rows = []
    buys = fills[(fills["side"] == "buy") & (fills["dollars"] > 0)]
    for day, night in buys.groupby("decision_date"):
        i = dates.get_indexer([pd.Timestamp(day)])[0]
        if i < 0 or i + 1 + HORIZON >= len(dates):
            continue                                          # not yet 21 trading days old
        orders = account.load_orders(settings, day) or {}
        packet = _packet_for(settings, day, orders)
        if packet is None:
            continue
        held = set(holdings[holdings["date"] == day]["ticker"])
        bought_any = set(night["ticker"])
        new = [t for t in bought_any if t not in held and account.kind(settings, panel, t) == "stock"]
        passed = [c["ticker"] for c in packet["candidates"]
                  if c.get("eligible_stock") and c["ticker"] not in held and c["ticker"] not in bought_any]

        def ret(t):
            nonlocal carried
            s = registry.resolve(settings, panel, t)
            if s not in opens.columns:
                return np.nan
            a, b = opens[s].iloc[i + 1], opens[s].iloc[i + 1 + HORIZON]
            if not np.isfinite(b):                            # stopped trading: last value, cut if it left in distress
                carried = panel.exit_prices() if carried is None else carried
                b = carried[s].iloc[i + HORIZON]
            return b / a - 1 if np.isfinite(a) and a > 0 else np.nan

        r_new = [x for x in map(ret, new) if np.isfinite(x)]
        r_passed = [x for x in map(ret, passed) if np.isfinite(x)]
        if r_new and len(r_passed) >= MIN_PASSED_OVER:
            rows.append({"night": day, "month": str(pd.Timestamp(day).to_period("M")), "bought": len(r_new),
                         "passed_over": len(r_passed), "bought_return": float(np.mean(r_new)),
                         "passed_return": float(np.mean(r_passed)),
                         "difference": float(np.mean(r_new) - np.mean(r_passed))})
    return pd.DataFrame(rows, columns=["night", "month", "bought", "passed_over", "bought_return", "passed_return",
                                       "difference"])


def m2(nights: pd.DataFrame) -> dict:
    monthly = nights.groupby("month")["difference"].mean()
    n = len(monthly)
    mean = float(monthly.mean()) if n else float("nan")
    sd = float(monthly.std(ddof=1)) if n > 1 else float("nan")
    t = mean / (sd / np.sqrt(n)) if n > 1 and sd > 0 else float("nan")
    return {"months": n, "nights": len(nights), "mean": mean, "t": t}


def judge(settings: dict, panel, read: bool = False) -> dict:
    acct = account.load(settings)
    if acct is None:
        raise SystemExit("The desk has no account yet.")
    equity = account.read_table(settings, "equity")
    start, today = acct["started"], acct["settled_through"]
    months = months_between(start, today)
    hs = halts(acct)
    two_halts = any((b - a).days <= 365 for a, b in zip(hs, hs[1:]))
    out = {"started": start, "through": today, "days": len(equity) - 1, "months": months, "halts": len(hs),
           "stop": [], "lines": []}
    say = out["lines"].append
    say(f"Record D1: started {start}, settled through {today} ({out['days']} trading days, {months} full months). "
        f"Halts so far: {len(hs)}.")
    if two_halts:
        out["stop"].append("the loss halt tripped twice within 12 months")
    if months < 6:
        say("Nothing is read as evidence before 6 months. No figures are shown.")
    else:
        gaps = month_end_gaps(equity)
        crossed = gaps[gaps < STOP_GAP]
        if len(crossed):
            out["stop"].append(f"more than 10 points behind SPY at the month-end of {crossed.index[0].date()}")
        say(f"Month-end stop check ({len(gaps)} month-ends from month 6): "
            + ("CROSSED" if len(crossed) else "not crossed") + ".")
    if read:
        reads_path = account.folder(settings) / "reads.csv"
        done = set(pd.read_csv(reads_path)["months"]) if reads_path.exists() else set()
        if months not in READ_MARKS:
            say(f"The record has two reads, in the month after the 12-month mark and in the month after the "
                f"24-month mark, and no others. It is at {months} full months. Nothing was computed.")
        elif months in done:
            say(f"The {months}-month read was already taken (runs/desk/reads.csv). Nothing was computed.")
        else:
            e, b = equity["equity"].to_numpy(float), equity["benchmark"].to_numpy(float)
            m1 = {"account": float(e[-1] / e[0] - 1), "spy": float(b[-1] / b[0] - 1),
                  "account_worst_fall": worst_fall(e), "spy_worst_fall": worst_fall(b)}
            nights = pick_nights(settings, panel)
            pick = m2(nights)
            bk = account.read_table(book.book_settings(settings), "equity")
            out.update(m1=m1, m2=pick, nights=nights,
                       candidates_book=float(bk["equity"].iloc[-1] / bk["equity"].iloc[0] - 1) if len(bk) else None,
                       exposure_yardstick=exposure_yardstick(settings, panel, equity))
            behind = m1["account"] < m1["spy"]
            if months == 12 and behind and not pick["mean"] > 0:
                out["stop"].append("behind SPY with M2 at or below zero at the 12-month read")
            passed = (months >= 24 and not behind and m1["account_worst_fall"] >= m1["spy_worst_fall"]
                      and pick["mean"] > 0 and pick["t"] >= 2.0 and pick["months"] >= 12)
            out["verdict"] = "stop" if out["stop"] else ("worth a small real-money pilot if Derek wants one"
                                                         if passed else "continues as paper, no conclusion")
            say(f"M1: account {m1['account']:+.2%} vs SPY {m1['spy']:+.2%} since the start, after costs. Worst fall: "
                f"account {m1['account_worst_fall']:.1%}, SPY {m1['spy_worst_fall']:.1%}.")
            say(f"M2 (stocks bought minus candidates passed over, next {HORIZON} trading days): "
                f"{pick['mean']:+.2%} a pick-night, t {pick['t']:.2f}, on {pick['months']} monthly figures "
                f"({pick['nights']} nights).")
            if out["candidates_book"] is not None:
                say(f"Description only: candidates book {out['candidates_book']:+.2%}; SPY at the account's own "
                    f"exposure {out['exposure_yardstick']:+.2%}.")
            say(f"Read: {out['verdict']}." + ("" if months >= 24 else " (A pass is only possible at 24 months.)"))
            account._append(reads_path,
                            [{"read_on": today, "record_days": out["days"], "months": months, "account": m1["account"],
                              "spy": m1["spy"], "m2_mean": pick["mean"], "m2_t": pick["t"], "m2_months": pick["months"],
                              "verdict": out["verdict"]}], READ_COLUMNS)
    if out["stop"]:
        say("STOP RULE MET: " + "; ".join(out["stop"]) + ". By the written rule the record ends and the account "
            "goes to SPY. Tell the testing lead; the result is written in the ledger.")
    return out
