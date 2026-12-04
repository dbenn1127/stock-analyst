"""Live fast-event log (research R10-1): what happens to the price after news, 8-Ks and insider buys,
and how much of it we could still catch at our next-open fill.

Derek's standing rule: an idea whose price move happens within about a day is never backtested.
It goes into this forward log instead. Each night `events update`:

1. appends new events (append-only, one file per run), each with its real timestamp, from the
   log's start date on (nothing before it, so the log is forward-only):
   - news: articles scored by R7-4 (type, direction, surprise)
   - 8-K: SEC filings with their acceptance time and items (from `fetch-filings`)
   - insider purchases: Form 4 open-market buys (from `fetch-insiders`; the SEC tables have the
     filing date but no time, and arrive each quarter, so these come in late and in bunches)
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


def filing_events(settings: dict) -> pd.DataFrame:
    from analyst.data.filings import FORMS, load_8k

    f = load_8k(settings)
    if f is None or not len(f):
        return pd.DataFrame(columns=COLUMNS[:-1])
    f = f[f["form"].isin(FORMS)]
    stamp = pd.to_datetime(f["accepted"].astype(str).str.slice(0, 19), errors="coerce")  # Eastern time (see filings)
    known = stamp.notna()
    stamp = stamp.fillna(pd.to_datetime(f["filing_date"], errors="coerce") + pd.Timedelta(hours=17))
    items = f["items"].astype(str)
    return pd.DataFrame({"event_id": "8k:" + f["accession"].astype(str) + ":" + f["ticker"].astype(str),
                         "kind": "8-K", "type": np.where(items.str.contains("2.02", regex=False), "8-K:earnings", "8-K:other"),
                         "ticker": f["ticker"].astype(str), "time": stamp.dt.tz_localize(NY, ambiguous="NaT",
                                                                                         nonexistent="shift_forward"),
                         "time_known": known.to_numpy(), "direction": np.nan, "surprise": np.nan, "detail": items})


def insider_events(settings: dict) -> pd.DataFrame:
    from analyst.data import insiders

    b = insiders.load(settings)
    if b is None or not len(b):
        return pd.DataFrame(columns=COLUMNS[:-1])
    b = b.groupby(["accession", "ticker"], as_index=False).agg(filing_date=("filing_date", "first"),
                                                              value=("value", "sum"))
    return pd.DataFrame({"event_id": "f4:" + b["accession"].astype(str) + ":" + b["ticker"].astype(str),
                         "kind": "Form 4", "type": "Form 4:purchase", "ticker": b["ticker"].astype(str),
                         # no time in the SEC tables: treated as after the close of the filing day
                         "time": (pd.to_datetime(b["filing_date"]) + pd.Timedelta(hours=17)).dt.tz_localize(NY),
                         "time_known": False, "direction": 1.0, "surprise": np.nan,
                         "detail": b["value"].round(0).astype("int64").astype(str)})


def append_new(settings: dict) -> pd.DataFrame:
    log = load_log(settings)
    start = _start(settings, log)
    new = pd.concat([news_events(settings), filing_events(settings), insider_events(settings)], ignore_index=True)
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
    text = "\n".join([f"# Fast-event log (R10-1){' through ' + month if month else ''}", "",
                      "Market-adjusted returns (vs the equal-weight universe). 'Before fill' runs from the last "
                      "close before the event to our fill at the next open after a close; 'fill->Nd' runs from that "
                      "open. Signed columns flip each event by its direction (news) or count insider buys as +1. "
                      "Descriptive only: no test.", "", md_table(table, fmt), ""])
    save_report(settings, "events", f"fast_events_{month or 'all'}", text, {"by_type.csv": table.reset_index()})
    return table
