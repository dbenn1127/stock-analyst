"""Insider purchases since the last quarterly table, read from each day's Form 4s (R9-1 forward record).

The model's insider inputs come from the SEC's quarterly tables (`insiders.py`), which arrive weeks
to months after the filings. In the test the model knew every purchase filed up to the day before;
run live on the tables alone it would see no insider buying for the last two to four months. This
module reads the same filings as they are filed, by the same rules, so the live inputs are as fresh
as the tested ones:

* one row per transaction (date, shares, price), like the tables, not one per filing;
* Form 4 only (4/A amendments out), transaction code P, acquired;
* a filing counts for its first eligible reporting owner (a director or officer) in company-id
  order, with that owner's officer flag;
* kept when the filing's purchases come to at least $10,000 in all;
* the filing date is the Date Filed that EDGAR's daily index gives for the filing.

`edgar_daily.py` keeps one row per filing with the acceptance time for the fast-event log; that is
not enough here (the routine-trader rule and the bad-date rule need transaction dates, and
insider_officer_share needs the officer flag).

Stored one file per index day in data/raw/reference/form4_tx/ (an empty file for a day with an
index and no purchases, or with no index at all: a federal holiday). A day is stored only when it
was read completely, so a stored day is a finished day and a run that stops can simply be started
again. All days together are kept as data/raw/reference/insider_buys_live, which gives the panel a
new data version. `insiders.load` adds the rows filed after the tables' last quarter; rows from
before that are only used by the agreement check (`check`).

No key is needed. The SEC asks only for a name and email in the request header, read from
sec.user_agent in the local config/settings.yaml (never written anywhere else).
"""
from __future__ import annotations

import os
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from analyst import store
from analyst.data import edgar_daily, http, insiders

COLUMNS = insiders.COLUMNS + ["symbol_taken", "accepted"]
MAX_FAILED = 0.01          # a day (or a refresh) with more than 1 in 100 requests unread is not complete
MIN_PER_DAY = 2.5          # minutes to read one day's Form 4s at 8 requests a second (about 1,200 filings)
NOT_POSTED_DAYS = 2        # a missing index this recent may still appear; older than this it was a holiday
MAX_CLOSED = 3             # weekdays in a row with no index: more than EDGAR is ever closed, so stop
AGREE, EXTRA = 0.95, 0.05  # the agreement check's two limits (testing lead, 2026-12-04)
FEATURE_LOOKBACK = 330     # trading days of history the insider inputs look back over (252 + 63, with slack)


class Incomplete(RuntimeError):
    """A day could not be read completely; nothing was stored for it."""


def _day_dir(settings: dict) -> Path:
    p = Path(settings["data_dir"]) / "raw" / "reference" / "form4_tx"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _merged_path(settings: dict) -> Path:
    return Path(settings["data_dir"]) / "raw" / "reference" / "insider_buys_live"


def _num(text: str | None) -> float:
    try:
        return float((text or "").strip())
    except ValueError:
        return float("nan")


def parse(text: str, filed=None) -> list[dict]:
    """The officer/director purchases in one Form 4, one row per transaction, by `insiders.parse_zip`'s
    rules. `filed` is the filing date from the daily index (the header's own date otherwise)."""
    head = edgar_daily.header(text)
    m = re.search(r"<XML>\s*(.*?)\s*</XML>", text, re.DOTALL)
    if not m:
        return []
    try:
        doc = ET.fromstring(m.group(1).strip())
    except ET.ParseError:
        return []
    if (doc.findtext("documentType") or "").strip() != "4":
        return []
    owners = []
    for o in doc.findall("reportingOwner"):
        rel = o.find("reportingOwnerRelationship")
        director = rel is not None and edgar_daily._flag(rel, "isDirector")
        officer = rel is not None and edgar_daily._flag(rel, "isOfficer")
        cik = (o.findtext("reportingOwnerId/rptOwnerCik") or "").strip()
        owners.append((cik.zfill(10), director or officer, officer))  # the tables sort the padded id
    eligible = [o for o in sorted(owners) if o[1]]
    if not eligible:
        return []
    owner, _, officer = eligible[0]
    if filed is None:
        stamp = re.search(r"FILED AS OF DATE:\s*(\d{8})", text.split("</SEC-HEADER>")[0])
        filed = pd.to_datetime(stamp.group(1), format="%Y%m%d") if stamp else pd.NaT
    filed = pd.Timestamp(filed).normalize() if pd.notna(filed) else pd.NaT
    ticker = (doc.findtext("issuer/issuerTradingSymbol") or "").strip().upper().replace(".", "-")
    cik = (doc.findtext("issuer/issuerCik") or "").strip().lstrip("0")
    rows, total = [], 0.0
    for t in doc.findall("nonDerivativeTable/nonDerivativeTransaction"):
        code = (t.findtext("transactionCoding/transactionCode") or "").strip().upper()
        ad = (t.findtext("transactionAmounts/transactionAcquiredDisposedCode/value") or "").strip().upper()
        if code != "P" or ad != "A":
            continue
        shares = _num(t.findtext("transactionAmounts/transactionShares/value"))
        price = _num(t.findtext("transactionAmounts/transactionPricePerShare/value"))
        value = shares * price
        if value == value:
            total += value  # like the tables: the filing's total counts every row that has a value
        day = pd.to_datetime((t.findtext("transactionDate/value") or "").strip()[:10], errors="coerce")
        rows.append({"accession": head["accession"], "owner": owner.lstrip("0"), "cik": cik, "ticker": ticker,
                     "sec_ticker": "", "trans_date": day, "filing_date": filed, "shares": shares, "price": price,
                     "value": value, "officer": bool(officer), "accepted": head["accepted"]})
    if total < insiders.MIN_VALUE or not ticker or pd.isna(filed):
        return []
    return [r for r in rows if r["value"] > 0 and pd.notna(r["trans_date"])]


def listed_day(date_filed: str, index_day) -> pd.Timestamp:
    """The filing date an index row gives (its Date Filed column, which is what the quarterly tables
    carry); the index's own day when that can't be read. The two differ only for the odd filing
    sent out a day or more after it was filed."""
    d = pd.to_datetime(str(date_filed).strip(), errors="coerce", format="mixed")
    return pd.Timestamp(index_day).normalize() if pd.isna(d) else pd.Timestamp(d).normalize()


def frame(rows: list[dict], settings: dict | None = None) -> pd.DataFrame:
    """One day's rows as stored: the SEC's current ticker for the company and whether the filed
    symbol belongs to another company today (as `insiders.fetch` adds them), duplicates dropped."""
    df = pd.DataFrame(rows, columns=[c for c in COLUMNS if c != "symbol_taken"])
    for c in ("trans_date", "filing_date", "accepted"):
        df[c] = pd.to_datetime(df[c])
    for c in ("shares", "price", "value"):
        df[c] = df[c].astype("float64")
    df["officer"] = df["officer"].astype(bool)
    current = {}
    if settings is not None and len(df):
        from analyst.data.xbrl import sec_current_map
        current = sec_current_map(settings)  # ticker -> company id
    now = {str(c): t for t, c in current.items()}
    df["sec_ticker"] = df["cik"].astype(str).map(now).fillna("")
    owner_of = pd.Series(current, dtype=object)
    df["symbol_taken"] = (df["ticker"].map(owner_of).fillna(df["cik"]).astype(str) != df["cik"].astype(str)
                          ) if len(df) else pd.Series(dtype=bool)
    df = df.drop_duplicates(["accession", "owner", "trans_date", "shares", "price"])
    return df[COLUMNS].reset_index(drop=True)


def save_day(settings: dict, day, rows: list[dict]) -> Path:
    """Store one finished day (never rewritten once it exists) and return its file."""
    f = _day_dir(settings) / f"{pd.Timestamp(day):%Y-%m-%d}.parquet"
    if f.exists():
        return f
    tmp = f.with_name(f.name + ".tmp")
    frame(rows, settings).to_parquet(tmp, index=False)
    os.replace(tmp, f)
    return f


def covered(settings: dict) -> pd.DatetimeIndex:
    """The index days stored so far."""
    return pd.DatetimeIndex(sorted(pd.Timestamp(f.stem) for f in _day_dir(settings).glob("*.parquet")))


def load_days(settings: dict) -> pd.DataFrame:
    files = sorted(_day_dir(settings).glob("*.parquet"))
    parts = [pd.read_parquet(f) for f in files]
    parts = [p for p in parts if len(p)]
    return pd.concat(parts, ignore_index=True) if parts else frame([])


def merge(settings: dict) -> int:
    """All stored days as one file next to the tables' purchases (a new data version for the panel)."""
    df = load_days(settings)
    store.save(df, _merged_path(settings))
    return len(df)


def cut(tables: pd.DataFrame) -> pd.Timestamp:
    """The last day the quarterly tables cover: the end of the quarter of their latest filing."""
    return (pd.Timestamp(tables["filing_date"].max()) + pd.offsets.QuarterEnd(0)).normalize()


def extend(settings: dict, tables: pd.DataFrame) -> pd.DataFrame:
    """The tables' purchases plus the nightly ones filed after the tables' last quarter. Without
    nightly files (made-up data, or before the first fill) the tables come back unchanged."""
    live = store.load(_merged_path(settings))
    if live is None or not len(live) or not len(tables):
        return tables
    live = live[live["filing_date"] > cut(tables)]
    live = live[~insiders.bad_dates(live)]
    if not len(live):
        return tables
    return pd.concat([tables, live[[c for c in tables.columns if c in live.columns]]], ignore_index=True)


def latest(settings: dict, tables: pd.DataFrame | None) -> pd.Timestamp | None:
    """The last filing day the insider inputs are complete through: the tables' last day, carried on
    over every weekday that has a nightly file, and no further than the first weekday without one."""
    if tables is None or not len(tables):
        return None
    have, day = set(covered(settings)), cut(tables)
    while True:
        nxt = day + pd.offsets.BDay(1)
        if nxt not in have:
            return day
        day = nxt


def _session(settings: dict):
    agent = (settings.get("sec") or {}).get("user_agent", "").strip()
    if not agent or "@" not in agent:
        raise SystemExit("Set sec.user_agent in config/settings.yaml to your name and email (the SEC requires it). "
                         "No key is needed.")
    return requests.Session(), http.RateLimiter(480), {"User-Agent": agent, "Accept-Encoding": "gzip, deflate"}


def today_ny() -> pd.Timestamp:
    return pd.Timestamp.now(tz="America/New_York").tz_localize(None).normalize()


def fetch_day(settings: dict, day, conn=None, today: pd.Timestamp | None = None, mark_holiday: bool = True) -> dict | None:
    """Read every Form 4 listed in one day's index and store the day. Returns the counts, or None
    when the index is not posted yet. Raises Incomplete when too many filings could not be read.
    A past weekday with no index is a holiday: stored as an empty day unless `mark_holiday` is off."""
    session, limiter, headers = conn or _session(settings)
    d = pd.Timestamp(day).normalize()
    r = http.get(session, edgar_daily.INDEX_URL.format(y=d.year, q=(d.month - 1) // 3 + 1, d=f"{d:%Y%m%d}"),
                 headers=headers, limiter=limiter, quiet=True)
    if r.status_code == 404:
        if ((today or today_ny()) - d).days < NOT_POSTED_DAYS:
            return None  # the index appears late in the evening
        if mark_holiday:
            save_day(settings, d, [])  # no index for a past weekday: EDGAR was closed (a federal holiday)
        return {"filings": 0, "failed": 0, "purchases": 0, "holiday": True}
    http.check(r)
    idx = edgar_daily.parse_index(r.text)
    idx = idx[idx["form"] == "4"]
    rows, failed = [], 0
    for i, row in enumerate(idx.itertuples(), 1):
        resp = http.get(session, edgar_daily.ARCHIVE + row.filename, headers=headers, limiter=limiter, quiet=True)
        if resp.status_code != 200:
            failed += 1
            continue
        rows += parse(resp.text, listed_day(row.date, d))
        if i % 500 == 0:
            print(f"    {i:,}/{len(idx):,}", flush=True)
    if failed > MAX_FAILED * max(1, len(idx)):
        raise Incomplete(f"{d.date()}: {failed:,} of {len(idx):,} Form 4s could not be read; the day is not stored")
    save_day(settings, d, rows)
    return {"filings": len(idx), "failed": failed, "purchases": len(rows), "holiday": False}


def fill(settings: dict, overlap: bool = False, today: pd.Timestamp | None = None, conn=None) -> dict:
    """Read every weekday not stored yet, from the day after the tables' last quarter up to today
    (`overlap`: from the first day of that last quarter, so the agreement check has a full quarter
    that both sources cover). Days are stored one at a time; a rerun picks up where this stopped."""
    tables = store.load(insiders._path(settings))
    if tables is None or not len(tables):
        raise SystemExit("The quarterly insider tables come first: python -m analyst fetch-insiders")
    today = today or today_ny()
    end = cut(tables)
    start = pd.Timestamp(year=end.year, month=end.month - 2, day=1) if overlap else end + pd.Timedelta(days=1)
    have = set(covered(settings))
    todo = [d for d in pd.bdate_range(start, today) if d not in have]
    print(f"Insider filings: the tables end {end.date()}; {len(have):,} nightly days stored, {len(todo):,} to read"
          + (f" (about {len(todo) * MIN_PER_DAY / 60:.1f} hours at 8 requests a second)" if len(todo) > 5 else "") + ".")
    if (today - end).days > 135 and len(todo) > 5:
        print("  The tables end more than a quarter ago, so a newer quarterly table is probably out. Running "
              "`python -m analyst fetch-insiders` first would shorten this (Ctrl-C now loses nothing).")
    conn = conn or (_session(settings) if todo else None)
    done, waiting, closed, t0 = 0, [], [], time.time()
    try:
        for d in todo:
            got = fetch_day(settings, d, conn, today, mark_holiday=False)
            if got is None:
                waiting.append(d)
                continue
            if got["holiday"]:  # believed (and stored) only once a later day's index has been read
                closed.append(d)
                if len(closed) >= MAX_CLOSED:
                    raise Incomplete(f"no index for {MAX_CLOSED} weekdays in a row ({closed[0].date()} to {d.date()}): "
                                     "EDGAR is never closed that long, so the index address may have changed")
                continue
            for h in closed:
                save_day(settings, h, [])
                done += 1
                print(f"  {h.date()}: no index (EDGAR closed, a holiday)", flush=True)
            closed = []
            done += 1
            print(f"  {d.date()}: Form 4s read: {got['filings']:,}; purchases kept: {got['purchases']:,}"
                  + (f", {got['failed']:,} unread" if got["failed"] else ""), flush=True)
    finally:
        if done:
            merge(settings)
    through = latest(settings, tables)
    print(f"Insider inputs complete through {through.date()} ({done:,} days read in {(time.time() - t0) / 60:.0f} min"
          + (f"; no index yet: {', '.join(str(d.date()) for d in waiting + closed)}" if waiting + closed else "") + ").")
    return {"read": done, "waiting": waiting + closed, "latest": through, "cut": end}


# --- the agreement check (no returns anywhere in it) ---------------------------------------------
KEY = ["accession", "trans_date", "shares"]
FIELDS = {"price": "price", "cik": "company", "owner": "insider", "filing_date": "filing date"}
NOT_THERE = "the filing is not in the nightly files"
NO_ROW = "the filing is there, without a purchase of that transaction date and number of shares"


def _keyed(df: pd.DataFrame) -> pd.DataFrame:
    out = df[["accession", "cik", "owner", "trans_date", "filing_date", "shares", "price"]].copy()
    out["accession"] = out["accession"].astype(str).str.strip()
    for c in ("cik", "owner"):
        out[c] = out[c].astype(str).str.strip().str.lstrip("0")
    out["trans_date"] = pd.to_datetime(out["trans_date"]).dt.normalize()
    out["filing_date"] = pd.to_datetime(out["filing_date"]).dt.normalize()
    out["shares"], out["price"] = out["shares"].astype(float), out["price"].astype(float)
    return out.drop_duplicates(["accession", "trans_date", "shares", "price"]).reset_index(drop=True)


def _decimals(x: float) -> int:
    """Decimal places a stored price shows (at least cents, at most 6)."""
    text = repr(float(x))
    return 6 if "e" in text or "." not in text else min(6, max(2, len(text.split(".")[1])))


def same_price(table: float, nightly: float) -> bool:
    """The nightly price equals the table's at the precision the table stores."""
    return bool(abs(round(float(nightly), _decimals(table)) - float(table)) < 1e-9)


def full_quarters(days: pd.DatetimeIndex) -> list[str]:
    """The calendar quarters whose every weekday is among `days`."""
    have, out = set(days), []
    for q in sorted({pd.Timestamp(d).to_period("Q") for d in days}):
        if all(d in have for d in pd.bdate_range(q.start_time.normalize(), q.end_time.normalize())):
            out.append(f"{q.year}q{q.quarter}")
    return out


def compare(tables: pd.DataFrame, live: pd.DataFrame, days: pd.DatetimeIndex) -> dict:
    """Purchases filed on `days` in each source. A table purchase is "in both" when the nightly files
    hold one with the same filing number, transaction date and shares (exactly), the same price (to
    the precision the tables store), and the same company, insider and filing date. Counts how many
    are, how many nightly purchases the tables lack, and which field differed where one did."""
    t, n = _keyed(tables), _keyed(live)
    t = t[t["filing_date"].isin(days)].reset_index(drop=True)
    n = n[n["filing_date"].isin(days) | n["accession"].isin(t["accession"])].reset_index(drop=True)
    pairs = t.reset_index().merge(n.reset_index(), on=KEY, suffixes=("", "_n"))
    for col in FIELDS:
        pairs[f"{col}_ok"] = ([same_price(a, b) for a, b in zip(pairs["price"], pairs["price_n"])] if col == "price"
                              else (pairs[col] == pairs[f"{col}_n"]).to_numpy())
    oks = [f"{c}_ok" for c in FIELDS]
    pairs["n_ok"] = pairs[oks].sum(axis=1) if len(pairs) else 0
    best = pairs.sort_values("n_ok", ascending=False).drop_duplicates("index")  # each table row's closest nightly row
    same = best[best["n_ok"] == len(FIELDS)]
    why = pd.Series(np.where(t["accession"].isin(n["accession"]), NO_ROW, NOT_THERE), index=t.index)
    why[best["index"].to_numpy()] = ["" if r.n_ok == len(FIELDS) else "a different " + ", ".join(
        label for c, label in FIELDS.items() if not getattr(r, f"{c}_ok")) for r in best.itertuples()]
    by_field = {NOT_THERE: int((why == NOT_THERE).sum()), NO_ROW: int((why == NO_ROW).sum())}
    for c, label in FIELDS.items():
        by_field[f"a different {label}"] = int((~best[f"{c}_ok"].astype(bool)).sum()) if len(best) else 0
    on_days = n["filing_date"].isin(days)
    extra = int(on_days.sum()) - int(on_days[same["index_n"].unique()].sum())
    return {"tables": len(t), "nightly": int(on_days.sum()), "both": len(same),
            "share": len(same) / len(t) if len(t) else float("nan"),
            "extra": extra, "extra_share": extra / int(on_days.sum()) if on_days.any() else float("nan"),
            "by_field": by_field, "unmatched": t[why != ""].assign(why=why[why != ""])}


def input_differences(dates: pd.DatetimeIndex, tickers: pd.Index, close: np.ndarray, uni: np.ndarray, adv: np.ndarray,
                      a: pd.DataFrame, b: pd.DataFrame, days: pd.DatetimeIndex, cik_cols: dict | None = None) -> dict:
    """Share of stock-days (universe members, and the liquid half, on the trading days from the first
    of `days` to the day after the last) where any of the model's insider inputs differs between
    purchase lists `a` and `b`. Each input is built over the stretch plus its own lookback only."""
    from analyst import neutral

    first = int(dates.searchsorted(days.min(), side="right"))  # a filing is knowable the next trading day
    last = min(len(dates) - 1, int(dates.searchsorted(days.max(), side="right")))
    if first > last:
        return {"days": 0}
    lo = max(0, first - FEATURE_LOOKBACK)
    d, c = dates[lo:last + 1], close[lo:last + 1]
    builders = {"buyers, 21 days (and the cluster flag)": lambda x: insiders.knowable_buyers(d, tickers, c, x, 21, cik_cols),
                "buyers, 63 days": lambda x: insiders.knowable_buyers(d, tickers, c, x, 63, cik_cols),
                "dollars bought, 21 days": lambda x: insiders.buy_dollars(d, tickers, c, x, 21, cik_cols),
                "days since the last purchase": lambda x: insiders.days_since_buy(d, tickers, c, x, 252, cik_cols),
                "officer share, 63 days": lambda x: insiders.officer_share(d, tickers, c, x, 63, cik_cols)}
    rows = slice(first - lo, last - lo + 1)
    member = np.asarray(uni[first:last + 1], dtype=bool) & np.isfinite(close[first:last + 1])
    liquid = np.array([neutral.liquid_half(adv[i], uni[i]) for i in range(first, last + 1)]) & member
    any_diff, each = np.zeros(member.shape, dtype=bool), {}
    for name, build in builders.items():
        xa, xb = build(a)[rows], build(b)[rows]
        diff = ~np.isclose(xa, xb, rtol=1e-5, atol=1e-6, equal_nan=True)
        each[name] = float(diff[member].mean()) if member.any() else float("nan")
        any_diff |= diff
        del xa, xb
    return {"days": last - first + 1, "from": dates[first], "to": dates[last], "stock_days": int(member.sum()),
            "differ": float(any_diff[member].mean()) if member.any() else float("nan"),
            "liquid_stock_days": int(liquid.sum()),
            "liquid_differ": float(any_diff[liquid].mean()) if liquid.any() else float("nan"), "each": each}


def read_check(cmp: dict, quarters: list[str]) -> tuple[bool, str]:
    if not quarters:
        return False, ("**NOT READ**: the nightly files do not yet cover one full quarter that the tables also cover. "
                       "Run `python -m analyst refresh-inputs --fill` first.")
    ok = cmp["share"] >= AGREE and cmp["extra_share"] <= EXTRA
    line = (f"{cmp['share']:.1%} of the tables' purchases are in the nightly files (at least {AGREE:.0%} needed); "
            f"{cmp['extra_share']:.1%} of the nightly files' purchases are not in the tables (at most {EXTRA:.0%} allowed).")
    return ok, ("**AGREES.** " if ok else "**MISSED: this goes to the testing lead before the record starts.** ") + line


def check(settings: dict, panel=None) -> dict:
    """The agreement check before the forward record starts: the two insider sources over the stretch
    both cover. Purchases and the model's insider inputs only; no price change is read."""
    from analyst.diagnostics import md_table, save_report

    tables = store.load(insiders._path(settings))
    if tables is None or not len(tables):
        text = "# Insider sources: do they agree?\n\nNo quarterly insider tables here (made-up data): nothing to compare."
        save_report(settings, "diagnostic", "insider_agreement", text, None)
        return {"skipped": True, "text": text}
    tables = tables[~insiders.bad_dates(tables)].reset_index(drop=True)
    live = load_days(settings)
    live = live[~insiders.bad_dates(live)].reset_index(drop=True)
    end = cut(tables)
    days = covered(settings)
    days = days[days <= end]
    quarters = full_quarters(days)
    cmp = compare(tables, live, days)
    ok, verdict = read_check(cmp, quarters)
    L = ["# Insider sources: do they agree?", "",
         "The model's insider inputs will come from the SEC's quarterly tables plus, for the days after the last "
         "table, the filings read each night. This compares the two over days both cover. No returns are read.", "",
         f"- Quarterly tables end: {end.date()}",
         f"- Days covered by both: {len(days):,}" + (f" ({days.min().date()} to {days.max().date()})" if len(days) else ""),
         f"- Full quarters among them: {', '.join(quarters) if quarters else 'none'}",
         f"- Purchases filed on those days: {cmp['tables']:,} in the tables, {cmp['nightly']:,} in the nightly files, "
         f"{cmp['both']:,} in both with the same filing number, company, insider, transaction date, filing date and "
         "shares, and the same price to the precision the tables store", "", verdict, ""]
    if len(cmp["unmatched"]):
        L += [f"The tables' {len(cmp['unmatched']):,} unmatched purchases, by what differed (one purchase can differ in "
              "more than one field):", ""]
        L += [f"- {why}: {n:,}" for why, n in cmp["by_field"].items()] + [""]
    diff = None
    if len(days):
        if panel is None:
            from analyst.data.panel import load_panel
            panel = load_panel(settings, verbose=False)
        in_days = tables["filing_date"].dt.normalize().isin(days)
        live_days = live[live["filing_date"].dt.normalize().isin(days)]
        swapped = pd.concat([tables[~in_days], live_days[[c for c in tables.columns if c in live_days.columns]]],
                            ignore_index=True)
        diff = input_differences(panel.dates, panel.tickers, panel.close.to_numpy(), panel.universe.to_numpy(),
                                 panel.avg_dollar_volume.to_numpy(), tables, swapped, days,
                                 insiders.company_columns(panel))
    if diff and diff["days"]:
        L += [f"**Stock-days where the model's insider inputs differ** (the tables' purchases against the nightly "
              f"files' for those days, {diff['from'].date()} to {diff['to'].date()}): {diff['differ']:.3%} of "
              f"{diff['stock_days']:,} universe stock-days; {diff['liquid_differ']:.3%} of {diff['liquid_stock_days']:,} "
              "in the liquid half, where the model is used.", "",
              md_table(pd.DataFrame({"share of universe stock-days that differ": diff["each"]}).rename_axis("input"),
                       {"share of universe stock-days that differ": lambda v: f"{v:.3%}"}), ""]
    L += ["A stock-day differs when any of the insider inputs is not the same number from both sources. The cluster "
          "flag follows from the 21-day buyer count, and dollars bought over dollar volume from dollars bought."]
    text = "\n".join(L)
    save_report(settings, "diagnostic", "insider_agreement", text,
                {"unmatched.csv": cmp["unmatched"]} if len(cmp["unmatched"]) else None)
    return {"passed": ok, "quarters": quarters, "compare": cmp, "differences": diff, "text": text}
