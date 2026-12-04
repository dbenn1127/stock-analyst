"""Live fast-event log (research R10-1): what happens to the price after news, 8-Ks and insider buys,
and how much of it we could still catch at our next-open fill.

Derek's standing rule: an idea whose price move happens within about a day is never backtested.
It goes into this forward log instead. Each night `events update`:

1. appends new events (append-only, one file per run), each with its real timestamp, from the
   log's start date on (nothing before it, so the log is forward-only):
   - news: articles scored by R7-4 (type, direction, surprise)
   - 8-K: read nightly from EDGAR with acceptance time and items (`edgar-daily`); earnings 8-Ks
     carry Claude's score of the press release (same prompt as news)
   - insider purchases: Form 4 open-market buys read nightly from EDGAR, timed by acceptance
     (the quarterly SEC tables stay the R8-1 backtest source; they arrive months late)
   - first Schedule 13Ds (a holder discloses 5% or more) and late-filing notices (NT 10-K,
     NT 10-Q), timed by acceptance: description only, in none of the trials (research round 18)
2. fills in market-adjusted returns as prices arrive (recomputed each run; the market is the
   equal-weight universe over the same window):
   - before_close: last close before the event -> the close of the first session that ends after it
   - to_fill: last close before the event -> the next open (our fill: we act after a close)
   - fill_1d / fill_5d / fill_21d: our fill -> 1, 5 and 21 trading days later (closes)

`events report` (monthly) shows, by event type, how much of the move came before our fill and how
much after. The log stays descriptive for 6 months; then any event type that still moves after
the open gets one pre-registered paper trial.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

COLUMNS = ["event_id", "kind", "type", "ticker", "time", "time_known", "direction", "surprise", "detail", "logged_at"]
WINDOWS = ["before_close", "to_fill", "fill_1d", "fill_5d", "fill_21d"]
NY = "America/New_York"


def _dir(settings: dict, *parts) -> Path:
    p = Path(settings["data_dir"]).joinpath("events", *parts)
    p.mkdir(parents=True, exist_ok=True)
    return p


def load_log(settings: dict) -> pd.DataFrame:
    files = sorted(_dir(settings, "log").glob("*.parquet"))
    if not files:
        return pd.DataFrame(columns=COLUMNS)
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True).drop_duplicates("event_id")


def _start(settings: dict, log: pd.DataFrame) -> pd.Timestamp:
    """The log's first day (forward-only: set on the first run, kept after that)."""
    f = _dir(settings) / "start.txt"
    if not f.exists():
        f.write_text(str(datetime.now(timezone.utc).date()))
    return pd.Timestamp(f.read_text().strip()).tz_localize(NY)


# --- collecting events ---------------------------------------------------------------------------
def news_events(settings: dict) -> pd.DataFrame:
    from analyst import news

    s = news.load_scores(settings)
    s = s[(s["model"] == news.LIVE_MODEL) & (s["purpose"] == "live")].drop_duplicates(["article_id", "ticker"])
    return pd.DataFrame({"event_id": "news:" + s["article_id"].astype(str) + ":" + s["ticker"].astype(str),
                         "kind": "news", "type": "news:" + s["type"].astype(str), "ticker": s["ticker"].astype(str),
                         "time": pd.to_datetime(s["published"], utc=True).dt.tz_convert(NY), "time_known": True,
                         "direction": s["direction"].astype(float), "surprise": s["surprise"].astype(float),
                         "detail": s["horizon"].astype(str)})


def _ny(ts: pd.Series) -> pd.Series:
    return pd.to_datetime(ts).dt.tz_localize(NY, ambiguous="NaT", nonexistent="shift_forward")


def filing_events(settings: dict) -> pd.DataFrame:
    """8-Ks read nightly from EDGAR (edgar-daily), timed by acceptance. Earnings 8-Ks carry the
    Claude score of their press release (T2) once it's collected."""
    from analyst import news
    from analyst.data.edgar_daily import load_8k

    f = load_8k(settings)
    if f is None or not len(f):
        return pd.DataFrame(columns=COLUMNS[:-1])
    f = f[(f["ticker"] != "") & f["type"].isin(["8-K"])]
    s = news.load_scores(settings)
    s = s[(s["purpose"] == "press") & (s["model"] == news.LIVE_MODEL)].drop_duplicates("article_id")
    sc = s.set_index(s["article_id"].str.slice(3))  # "8k-<accession>"
    acc = f["accession"].astype(str)
    return pd.DataFrame({"event_id": "8k:" + acc + ":" + f["ticker"].astype(str), "kind": "8-K",
                         "type": np.where(f["earnings"], "8-K:earnings", "8-K:other"), "ticker": f["ticker"].astype(str),
                         "time": _ny(f["accepted"]), "time_known": True,
                         "direction": acc.map(sc["direction"]).astype(float).to_numpy(),
                         "surprise": acc.map(sc["surprise"]).astype(float).to_numpy(), "detail": f["items"].astype(str)})


def insider_events(settings: dict) -> pd.DataFrame:
    """Form 4 purchases read nightly from EDGAR (edgar-daily), timed by acceptance (T3)."""
    from analyst.data.edgar_daily import load_form4

    b = load_form4(settings)
    if b is None or not len(b):
        return pd.DataFrame(columns=COLUMNS[:-1])
    b = b[b["ticker"] != ""]
    return pd.DataFrame({"event_id": "f4:" + b["accession"].astype(str) + ":" + b["ticker"].astype(str),
                         "kind": "Form 4", "type": "Form 4:purchase", "ticker": b["ticker"].astype(str),
                         "time": _ny(b["accepted"]), "time_known": True, "direction": 1.0, "surprise": np.nan,
                         "detail": b["value"].round(0).astype("int64").astype(str)})


def notice_events(settings: dict) -> pd.DataFrame:
    """First Schedule 13Ds and late-filing notices read nightly from EDGAR, timed by acceptance.
    Description only. A 13D counts as +1 and a late-filing notice as -1 in the signed columns (the
    direction the studies report), so the report shows what is left of each move after our fill."""
    from analyst.data.edgar_daily import load_notices

    n = load_notices(settings)
    if n is None or not len(n):
        return pd.DataFrame(columns=COLUMNS[:-1])
    n = n[n["ticker"] != ""]
    stake = (n["kind"] == "13D").to_numpy()
    form = n["type"].astype(str).str.replace("NT ", "", regex=False)
    return pd.DataFrame({"event_id": "nt:" + n["accession"].astype(str) + ":" + n["ticker"].astype(str),
                         "kind": np.where(stake, "13D", "NT"), "type": np.where(stake, "13D:first", "NT:" + form),
                         "ticker": n["ticker"].astype(str), "time": _ny(n["accepted"]), "time_known": True,
                         "direction": np.where(stake, 1.0, -1.0), "surprise": np.nan,
                         "detail": np.where(stake, n["by"].astype(str), n["type"].astype(str))})


def append_new(settings: dict) -> pd.DataFrame:
    log = load_log(settings)
    start = _start(settings, log)
    parts = [news_events(settings), filing_events(settings), insider_events(settings), notice_events(settings)]
    new = pd.concat([p for p in parts if len(p)] or parts[:1], ignore_index=True)
    new = new.dropna(subset=["time"])
    new = new[(new["time"] >= start - pd.Timedelta(days=1)) & ~new["event_id"].isin(log["event_id"])]
    if len(new):
        new = new.assign(logged_at=pd.Timestamp.now(tz="UTC"))
        new[COLUMNS].to_parquet(_dir(settings, "log") / f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.parquet",
                                index=False)  # append-only
    print(f"Event log: {len(new):,} new events ({', '.join(f'{k} {v}' for k, v in new['kind'].value_counts().items()) or 'none'}); "
          f"{len(log) + len(new):,} in all since {start.date()}.")
    return pd.concat([log, new[COLUMNS]], ignore_index=True) if len(new) else log


# --- returns ------------------------------------------------------------------------------------------
def anchors(dates: pd.DatetimeIndex, times: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    """(k, prev) day positions: k = the first session whose 4 pm close is at or after the event,
    prev = the session before k. Our fill is the open of k + 1."""
    t = pd.to_datetime(times)
    day = t.dt.tz_localize(None).dt.normalize().to_numpy()
    after_close = (t.dt.hour >= 16).to_numpy()
    k = dates.searchsorted(day)
    same = (k < len(dates)) & (dates[np.minimum(k, len(dates) - 1)] == day)
    k = k + (same & after_close).astype(int)
    return k, k - 1


def compute_returns(panel, log: pd.DataFrame) -> pd.DataFrame:
    """Market-adjusted returns for each window (NaN until the prices exist)."""
    O, C = panel.open.to_numpy(), panel.close.to_numpy()
    members = panel.benchmark_members.to_numpy()
    n = len(panel.dates)
    import warnings

    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        mc = np.where(members, C, np.nan)
        mo = np.where(members, O, np.nan)
        cc = np.r_[np.nan, np.nanmean(mc[1:] / mc[:-1] - 1, axis=1)]          # close d-1 -> close d
        gap = np.r_[np.nan, np.nanmean(mo[1:] / mc[:-1] - 1, axis=1)]         # close d-1 -> open d
        intra = np.nanmean(mc / mo - 1, axis=1)                               # open d -> close d
    col = pd.Series(np.arange(len(panel.tickers)), index=panel.tickers.astype(str))
    ok = log["ticker"].isin(col.index).to_numpy()
    out = pd.DataFrame(np.nan, index=log.index, columns=WINDOWS)
    if not ok.any():
        return out
    lg = log[ok]
    j = col[lg["ticker"]].to_numpy()
    k, prev = anchors(panel.dates, lg["time"])

    def px(a, d):
        good = (d >= 0) & (d < n)
        v = np.full(len(d), np.nan)
        v[good] = a[d[good], j[good]]
        return v

    def mkt(d0, d1, start_open):  # market return from (open|close of d0) to close of d1, compounded
        v = np.full(len(d0), np.nan)
        for i, (a, b) in enumerate(zip(d0, d1)):
            if a < 0 or b >= n or b < a:
                continue
            r = (1 + intra[a]) if start_open else 1.0
            r *= np.prod(1 + cc[a + 1:b + 1]) if b > a else 1.0
            v[i] = r - 1
        return v

    p_prev, c_k = px(C, prev), px(C, k)
    fill = px(O, k + 1)
    out.loc[lg.index, "before_close"] = c_k / p_prev - 1 - mkt(prev, k, False)
    m_to_fill = np.full(len(k), np.nan)
    for i, (a, b) in enumerate(zip(prev, k)):
        if a >= 0 and b + 1 < n:
            m_to_fill[i] = np.prod(1 + cc[a + 1:b + 1]) * (1 + gap[b + 1]) - 1
    out.loc[lg.index, "to_fill"] = fill / p_prev - 1 - m_to_fill
    for name, h in (("fill_1d", 1), ("fill_5d", 5), ("fill_21d", 21)):
        out.loc[lg.index, name] = px(C, k + h) / fill - 1 - mkt(k + 1, k + h, True)
    return out


def update(settings: dict) -> pd.DataFrame:
    from analyst.data.panel import load_panel

    log = append_new(settings)
    panel = load_panel(settings, verbose=False)
    rets = compute_returns(panel, log)
    full = pd.concat([log.reset_index(drop=True), rets.reset_index(drop=True)], axis=1)
    full.to_parquet(_dir(settings) / "returns.parquet", index=False)  # derived; rebuilt every run
    done = full["fill_21d"].notna().sum()
    print(f"Returns filled: {full['to_fill'].notna().sum():,} up to our fill, {done:,} through 21 days.")
    return full


MIN_WEEKLY = 10  # fewer qualifying names in a week counts as zero exposure (research/plans/r10-1-live-event-trials.md)


def trial_counts(settings: dict, panel, log: pd.DataFrame) -> pd.DataFrame:
    """Qualifying names per weekly decision date (every 5 trading days from the log's start), liquid half:
    T1 news: 5-day sum of direction x surprise in the top quintile of names with news, and at least one
       article with surprise >= 1
    T2 earnings 8-K: press release scored direction +1, surprise >= 1, accepted in the last 5 days
    T3 insider purchase: Form 4 accepted in the last 5 days"""
    from analyst.indicators.library import _liquid_half

    start = _start(settings, log)
    first = int(panel.dates.searchsorted(start.tz_localize(None).normalize()))
    days = np.arange(first, len(panel.dates), 5)
    if not len(days) or log.empty:
        return pd.DataFrame(columns=["date", "T1", "T2", "T3"])
    liquid = _liquid_half(panel).to_numpy()
    col = pd.Series(np.arange(len(panel.tickers)), index=panel.tickers.astype(str))
    lg = log[log["ticker"].isin(col.index)].copy()
    k, _ = anchors(panel.dates, lg["time"])  # the event is known at the close of day k
    lg["k"], lg["j"] = k, col[lg["ticker"]].to_numpy()
    rows = []
    for d in days:
        win = lg[(lg["k"] <= d) & (lg["k"] > d - 5)]
        live = liquid[d]
        n = win[win["kind"] == "news"]
        t1 = 0
        if len(n):
            g = n.assign(tone=n["direction"] * n["surprise"]).groupby("j").agg(tone=("tone", "sum"),
                                                                              big=("surprise", "max"))
            g = g[live[g.index.to_numpy()]]
            if len(g):
                cut = g["tone"].quantile(0.8)
                t1 = int(((g["tone"] >= cut) & (g["tone"] > 0) & (g["big"] >= 1)).sum())
        e = win[(win["type"] == "8-K:earnings") & (win["direction"] == 1) & (win["surprise"] >= 1)]
        f4 = win[win["kind"] == "Form 4"]
        rows.append({"date": panel.dates[d], "T1": t1,
                     "T2": int(live[e["j"].unique()].sum()) if len(e) else 0,
                     "T3": int(live[f4["j"].unique()].sum()) if len(f4) else 0})
    return pd.DataFrame(rows)


def report(settings: dict, month: str | None = None) -> pd.DataFrame:
    """By event type: how much of the move came before our next-open fill and how much after.
    Signed for news (by its direction) and insider buys; size (absolute) for everything."""
    from analyst.diagnostics import md_table, save_report
    from analyst.metrics import pct

    f = _dir(settings) / "returns.parquet"
    if not f.exists():
        raise SystemExit("Run `python -m analyst events update` first.")
    df = pd.read_parquet(f)
    if month:
        df = df[pd.to_datetime(df["time"], utc=True).dt.strftime("%Y-%m") <= month]
    sign = df["direction"].fillna(0).where(df["kind"] != "8-K", np.nan)
    rows = []
    for typ, g in df.groupby("type"):
        sg = sign.loc[g.index]
        signed = g[WINDOWS].mul(sg, axis=0)
        r = {"type": typ, "events": len(g), "with 21 days": int(g["fill_21d"].notna().sum()),
             "size before fill": g["to_fill"].abs().mean(), "size fill->21d": g["fill_21d"].abs().mean()}
        if sg.notna().any() and (sg != 0).any():
            r |= {"signed to fill": signed["to_fill"].mean(), "signed fill->1d": signed["fill_1d"].mean(),
                  "signed fill->5d": signed["fill_5d"].mean(), "signed fill->21d": signed["fill_21d"].mean()}
        rows.append(r)
    table = pd.DataFrame(rows).set_index("type")
    fmt = {c: pct for c in table.columns if c not in ("events", "with 21 days")}
    counts = pd.DataFrame()
    try:
        from analyst.data.panel import load_panel
        counts = trial_counts(settings, load_panel(settings, verbose=False), df)
    except SystemExit:
        pass
    weekly = pd.DataFrame({t: {"weeks": len(counts), "median names": counts[t].median() if len(counts) else np.nan,
                               f"weeks under {MIN_WEEKLY} (zero exposure)": float((counts[t] < MIN_WEEKLY).mean())
                               if len(counts) else np.nan} for t in ("T1", "T2", "T3")}).T
    text = "\n".join([f"# Fast-event log (R10-1){' through ' + month if month else ''}", "",
                      "Market-adjusted returns (vs the equal-weight universe). 'Before fill' runs from the last "
                      "close before the event to our fill at the next open after a close; 'fill->Nd' runs from that "
                      "open. Signed columns flip each event by its direction (news), count insider buys and first "
                      "13Ds as +1 and late-filing notices as -1. "
                      "Descriptive only: no test.", "", md_table(table, fmt), "",
                      "## Qualifying names per weekly decision date (trials T1-T3, liquid half)", "",
                      md_table(weekly, {f"weeks under {MIN_WEEKLY} (zero exposure)": "{:.0%}".format,
                                        "median names": "{:.0f}".format, "weeks": "{:.0f}".format}), ""])
    save_report(settings, "events", f"fast_events_{month or 'all'}", text,
                {"by_type.csv": table.reset_index(), "weekly_counts.csv": counts})
    return table
