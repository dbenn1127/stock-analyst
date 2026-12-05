"""Company financials from SEC XBRL (free), point in time. Research R8-2 (a feature family, not a test).

Source: the SEC's companyfacts bulk file (every XBRL fact of every filer, about 1-1.5 GB zipped,
one JSON file per company). Each fact carries the date it was filed, so values are used
**as first filed**: for each period only the earliest filing counts, and later restatements
never change history. A value is knowable from the trading day after its filing date.

Stored per company (data/raw/reference/xbrl_facts): one row per (field, period end) with the
filing date that made it knowable:

  gross_profit_ratio  (revenue - cost of revenue) over assets, trailing 4 quarters  (Novy-Marx 2013)
  accruals            (net income - operating cash flow) over average assets, trailing 4 quarters (Sloan 1996)
  asset_growth        assets over assets a year earlier, minus 1  (Cooper, Gulen & Schill 2008)
  shares              shares outstanding from the cover page (all classes added up)
  equity              stockholders' equity at the period end, in dollars (for book-to-market)
  net_income_ttm      net income, trailing 4 quarters, in dollars (for earnings yield)
  roe                 trailing-4-quarter net income over equity (positive equity only)
  leverage            total liabilities over assets (assets minus equity when liabilities aren't tagged)
  sue                 seasonal earnings surprise: quarterly EPS minus the same quarter a year before,
                      over the standard deviation of that change in the 8 quarters before (4 at least).
                      The year-ago EPS is the one printed in the same filing when there is one, so a
                      stock split in between doesn't fake a surprise.

Trailing 4 quarters: a 10-K's annual number; for a 10-Q, year-to-date + last annual - the
year-to-date a year before. Each tag has fallbacks (first that reports the period wins).

Tickers: companyfacts knows only the SEC company id (CIK). A ticker gets the CIK the SEC lists
for it today when it's still trading under its own name; otherwise (delisted names, renamed
"X_old" listings) the CIK whose insider filings used that symbol most while the ticker traded
(links saved by `fetch-insiders`). Today's list alone would drop delisted firms.
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from analyst import store
from analyst.data import http

URL = "https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip"
FORMS = {"10-K", "10-Q", "10-K/A", "10-Q/A", "10-KT", "20-F", "40-F"}
TAGS = {
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"],
    "cost": ["CostOfRevenue", "CostOfGoodsAndServicesSold"],
    "ocf": ["NetCashProvidedByUsedInOperatingActivities"],
    "net_income": ["NetIncomeLoss"],
    "gross_profit": ["GrossProfit"],  # fallback when revenue or cost of revenue is missing
}
EQUITY_TAGS = ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"]
EPS_TAGS = ["EarningsPerShareDiluted", "EarningsPerShareBasic"]
FIELDS_V2 = ("equity", "net_income_ttm", "roe", "leverage", "sue")  # added for R9-1 (round 13); need a re-read
STALE_DAYS = 300  # trading days a feature's value is carried without a newer filing of that feature (~14 months)


def _paths(settings: dict) -> tuple[Path, Path]:
    d = Path(settings["data_dir"]) / "raw"
    return d / "sec" / "companyfacts.zip", d / "reference" / "xbrl_facts"


# --- parsing one company ------------------------------------------------------------------------
def _entries(facts: dict, taxonomy: str, tag: str, unit: str, dedupe: bool = True) -> pd.DataFrame:
    rows = (((facts.get(taxonomy) or {}).get(tag) or {}).get("units") or {}).get(unit) or []
    df = pd.DataFrame([r for r in rows if r.get("form") in FORMS and r.get("filed") and r.get("end")])
    if df.empty:
        return pd.DataFrame(columns=["start", "end", "val", "filed", "accn"])
    for c in ("start", "end", "filed"):
        df[c] = pd.to_datetime(df[c], errors="coerce") if c in df else pd.NaT
    df = df.dropna(subset=["end", "filed", "val"])
    df = df.sort_values("filed")
    return df.drop_duplicates(["start", "end"], keep="first") if dedupe else df  # first filed wins


def _first(frames: list[pd.DataFrame], keys: list[str]) -> pd.DataFrame:
    """Combine tag fallbacks: for each period, the first tag in the list that reports it."""
    out = pd.concat([f.assign(_rank=i) for i, f in enumerate(frames) if len(f)], ignore_index=True) \
        if any(len(f) for f in frames) else pd.DataFrame(columns=["start", "end", "val", "filed", "_rank"])
    return out.sort_values(["_rank", "filed"]).drop_duplicates(keys, keep="first").drop(columns="_rank")


def ttm(flow: pd.DataFrame) -> pd.DataFrame:
    """Trailing-4-quarter values: (end, value, filed). Annual as is; year-to-date + last annual -
    the year-to-date a year before, knowable once all three were filed."""
    if flow.empty:
        return pd.DataFrame(columns=["end", "val", "filed"])
    f = flow.dropna(subset=["start"])
    day = lambda c: f[c].to_numpy("datetime64[D]").astype(np.int64)  # noqa: E731
    st, en, fi, val = day("start"), day("end"), day("filed"), f["val"].to_numpy(dtype=float)
    dur = en - st
    is_a = (dur >= 350) & (dur <= 380)
    is_y = ((dur >= 80) & (dur <= 100)) | ((dur >= 170) & (dur <= 195)) | ((dur >= 260) & (dur <= 285))
    ends, vals, fils = list(en[is_a]), list(val[is_a]), list(fi[is_a])
    ai = np.flatnonzero(is_a)
    for i in np.flatnonzero(is_y) if len(ai) else []:
        a = ai[np.abs(en[ai] - (st[i] - 1)) <= 7]
        pr = np.flatnonzero((np.abs(st - (st[i] - 365)) <= 10) & (np.abs(en - (en[i] - 365)) <= 10)
                            & (np.abs(dur - dur[i]) <= 10))
        if len(a) and len(pr):
            ends.append(en[i])
            vals.append(val[i] + val[a[0]] - val[pr[0]])
            fils.append(max(fi[i], fi[a[0]], fi[pr[0]]))
    res = pd.DataFrame({"end": np.array(ends, dtype="datetime64[D]").astype("datetime64[ns]"), "val": vals,
                        "filed": np.array(fils, dtype="datetime64[D]").astype("datetime64[ns]")})
    return res.sort_values("filed").drop_duplicates("end", keep="first")


def quarterly(flow: pd.DataFrame) -> pd.DataFrame:
    """Single-quarter values from all filings of one per-share or flow tag: columns end, val, filed,
    accn. A 3-month figure as reported; the fourth quarter as the annual figure minus the 9-month
    year-to-date in the same fiscal year (knowable when the annual report was filed). Every filing's
    copy of a quarter is kept, so a later filing's restated comparative can be looked up by accn."""
    cols = ["end", "val", "filed", "accn"]
    if flow.empty or "accn" not in flow:
        return pd.DataFrame(columns=cols)
    f = flow.dropna(subset=["start"])
    if f.empty:
        return pd.DataFrame(columns=cols)
    dur = (f["end"] - f["start"]).dt.days
    q = f[(dur >= 80) & (dur <= 100)][cols]
    annual = f[(dur >= 350) & (dur <= 380)].sort_values("filed").drop_duplicates(["start", "end"])
    nine = f[(dur >= 260) & (dur <= 285)].sort_values("filed").drop_duplicates(["start", "end"])
    if len(annual) and len(nine):  # the 9-month figure sits in the earlier 10-Q
        m = annual.assign(key=1).merge(nine.assign(key=1), on="key", suffixes=("", "_9"))
        m = m[((m["start"] - m["start_9"]).dt.days.abs() <= 10) & ((m["end"] - m["end_9"]).dt.days.between(80, 100))]
        if len(m):
            q4 = pd.DataFrame({"end": m["end"], "val": m["val"] - m["val_9"],
                               "filed": np.maximum(m["filed"].to_numpy(), m["filed_9"].to_numpy()), "accn": m["accn"]})
            q = pd.concat([q, q4], ignore_index=True)
    return q.sort_values("filed").reset_index(drop=True)


def sue_rows(q: pd.DataFrame, lookback: int = 8, min_quarters: int = 4) -> list[dict]:
    """Seasonal earnings surprise per quarter end, knowable at the first filing of that quarter."""
    if q.empty:
        return []
    first = q.drop_duplicates("end", keep="first").sort_values("end").reset_index(drop=True)  # as first filed
    ends = first["end"].to_numpy("datetime64[D]").astype(np.int64)
    all_end = q["end"].to_numpy("datetime64[D]").astype(np.int64)
    all_accn, all_val = q["accn"].to_numpy(), q["val"].to_numpy(dtype=float)
    changes, out = [], []
    for i, r in enumerate(first.itertuples()):
        same = np.flatnonzero((all_accn == r.accn) & (np.abs(all_end - (ends[i] - 365)) <= 10))
        if len(same):  # the comparative printed in this filing (already split-adjusted)
            prior, filed = all_val[same[0]], r.filed
        else:
            near = np.flatnonzero(np.abs(ends - (ends[i] - 365)) <= 10)
            if not len(near):
                continue
            prior, filed = float(first["val"].iloc[near[0]]), max(r.filed, first["filed"].iloc[near[0]])
        change = float(r.val) - float(prior)
        past = [c for e, c in changes if e < ends[i]][-lookback:]
        if len(past) >= min_quarters:
            sd = float(np.std(past, ddof=1))
            if sd > 0 and np.isfinite(change):
                out.append({"field": "sue", "end": r.end, "filed": filed, "value": float(np.clip(change / sd, -10, 10))})
        changes.append((ends[i], change))
    return out


def company_rows(facts: dict) -> list[dict]:
    """The stored fields for one company's companyfacts JSON (its "facts" object)."""
    flows = {}
    for k, tags in TAGS.items():
        t = ttm(_first([_entries(facts, "us-gaap", tag, "USD") for tag in tags], ["start", "end"]))
        flows[k] = dict(zip(t["end"], zip(t["val"], t["filed"])))
    assets = _entries(facts, "us-gaap", "Assets", "USD")
    a_end = assets["end"].to_numpy("datetime64[D]").astype(np.int64)
    a_val, a_fil, ends = assets["val"].to_numpy(dtype=float), assets["filed"].to_list(), assets["end"].to_list()
    rows = []
    eq = _first([_entries(facts, "us-gaap", tag, "USD") for tag in EQUITY_TAGS], ["end"])
    eq = {e: (float(v), f) for e, v, f in zip(eq["end"], eq["val"], eq["filed"])}
    liab = _entries(facts, "us-gaap", "Liabilities", "USD")
    liab = {e: (float(v), f) for e, v, f in zip(liab["end"], liab["val"], liab["filed"])}
    for e, (v, f) in eq.items():
        rows.append({"field": "equity", "end": e, "filed": f, "value": v})
        ni = flows["net_income"].get(e)
        if ni and v > 0:
            rows.append({"field": "roe", "end": e, "filed": max(f, ni[1]), "value": ni[0] / v})
    for e, (v, f) in flows["net_income"].items():
        rows.append({"field": "net_income_ttm", "end": e, "filed": f, "value": float(v)})
    eps = _entries(facts, "us-gaap", EPS_TAGS[0], "USD/shares", dedupe=False)
    if eps.empty:
        eps = _entries(facts, "us-gaap", EPS_TAGS[1], "USD/shares", dedupe=False)
    rows += sue_rows(quarterly(eps))
    for i, e in enumerate(ends):
        if a_val[i] > 0:
            if e in liab:
                rows.append({"field": "leverage", "end": e, "filed": max(a_fil[i], liab[e][1]),
                             "value": liab[e][0] / a_val[i]})
            elif e in eq:
                rows.append({"field": "leverage", "end": e, "filed": max(a_fil[i], eq[e][1]),
                             "value": (a_val[i] - eq[e][0]) / a_val[i]})
        near = np.flatnonzero(np.abs(a_end - (a_end[i] - 365)) <= 20)
        prev = (a_val[near[0]], a_fil[near[0]]) if len(near) else None
        val, fil = a_val[i], a_fil[i]
        if prev is not None and prev[0] > 0:
            rows.append({"field": "asset_growth", "end": e, "filed": max(fil, prev[1]), "value": val / prev[0] - 1})
        rev, cost, gp = flows["revenue"].get(e), flows["cost"].get(e), flows["gross_profit"].get(e)
        if rev and cost and val > 0:
            rows.append({"field": "gross_profit_ratio", "end": e, "filed": max(fil, rev[1], cost[1]),
                         "value": (rev[0] - cost[0]) / val})
        elif gp and val > 0:
            rows.append({"field": "gross_profit_ratio", "end": e, "filed": max(fil, gp[1]), "value": gp[0] / val})
        ni, ocf = flows["net_income"].get(e), flows["ocf"].get(e)
        if ni and ocf and prev is not None and val + prev[0] > 0:
            rows.append({"field": "accruals", "end": e, "filed": max(fil, prev[1], ni[1], ocf[1]),
                         "value": (ni[0] - ocf[0]) / ((val + prev[0]) / 2)})
    sh = _entries(facts, "dei", "EntityCommonStockSharesOutstanding", "shares", dedupe=False)
    if sh.empty:
        sh = _entries(facts, "us-gaap", "CommonStockSharesOutstanding", "shares", dedupe=False)
    if len(sh):
        if "accn" in sh:  # several share classes on one cover page: add them up
            sh = sh.drop_duplicates(["accn", "end", "val"]).groupby(["accn", "end"], as_index=False).agg(
                val=("val", "sum"), filed=("filed", "min"))
        for r in sh.sort_values("filed").drop_duplicates("end").itertuples():
            if r.val > 0:
                rows.append({"field": "shares", "end": r.end, "filed": r.filed, "value": float(r.val)})
    return rows


# --- download and parse -------------------------------------------------------------------------
def fetch(settings: dict, refresh: bool = False) -> pd.DataFrame:
    """Download the bulk file (once, or again with `refresh`: the SEC rebuilds it every night) and
    re-read every company. The old download stays in place until the new one is complete."""
    agent = (settings.get("sec") or {}).get("user_agent", "").strip()
    if not agent or "@" not in agent:
        raise SystemExit("Set sec.user_agent in config/settings.yaml to your name and email (the SEC requires it).")
    zpath, out_path = _paths(settings)
    zpath.parent.mkdir(parents=True, exist_ok=True)
    if refresh or not zpath.exists():
        print("Downloading companyfacts.zip from the SEC (about 1-1.5 GB)...")
        tmp = zpath.with_suffix(".part")
        with requests.get(URL, headers={"User-Agent": agent}, stream=True, timeout=120) as r:
            http.check(r)
            with open(tmp, "wb") as fh:
                for chunk in r.iter_content(1 << 20):
                    fh.write(chunk)
        tmp.rename(zpath)
    parts = []
    with zipfile.ZipFile(zpath) as z:
        names = [n for n in z.namelist() if n.endswith(".json")]
        print(f"Reading {len(names):,} companies (30-60 min)...")
        for i, name in enumerate(names, 1):
            try:
                data = json.loads(z.read(name))
            except (ValueError, KeyError):
                continue
            cik = str(data.get("cik") or Path(name).stem.replace("CIK", "")).lstrip("0")
            rows = company_rows(data.get("facts") or {})
            if rows:
                parts.append(pd.DataFrame(rows).assign(cik=cik))
            del data
            if i % 2000 == 0:
                print(f"  {i:,}/{len(names):,}")
    df = pd.concat(parts, ignore_index=True)[["cik", "field", "end", "filed", "value"]] if parts else \
        pd.DataFrame(columns=["cik", "field", "end", "filed", "value"])
    del parts
    df["value"] = df["value"].astype("float64")
    store.save(df, out_path)
    yr = df.groupby([df["filed"].dt.year, "field"])["cik"].nunique().unstack(fill_value=0)
    print(f"XBRL fields stored: {len(df):,} rows for {df['cik'].nunique():,} companies.")
    print("Companies with each field, by filing year:\n" + yr.to_string())
    return df


def load(settings: dict) -> pd.DataFrame | None:
    return store.load(_paths(settings)[1])


# --- onto the panel ------------------------------------------------------------------------------
def ticker_ciks(panel, sec_current: dict[str, str] | None, links: pd.DataFrame | None) -> dict[str, str]:
    """CIK for each panel ticker (see the module notes)."""
    out = {}
    close = panel.close
    span = {t: (close[t].first_valid_index(), close[t].last_valid_index()) for t in panel.tickers}
    by_symbol = {s: g for s, g in links.groupby("symbol")} if links is not None and len(links) else {}
    for t in panel.tickers:
        t = str(t)
        base = t.split("_")[0]
        if "_" not in t and sec_current and base in sec_current:
            out[t] = sec_current[base]
            continue
        g = by_symbol.get(base)
        lo, hi = span[t]
        if g is None or lo is None:
            continue
        g = g[(g["last"] >= lo) & (g["first"] <= hi)]
        if len(g):
            out[t] = str(g.sort_values("filings", ascending=False)["cik"].iloc[0])
    return out


def sec_current_map(settings: dict, refresh: bool = False) -> dict[str, str]:
    """Today's SEC ticker -> CIK list (cached next to the facts; `refresh` fetches it again, so
    companies listed since the first fetch get their id)."""
    path = Path(settings["data_dir"]) / "raw" / "reference" / "sec_tickers"
    df = None if refresh else store.load(path)
    if df is None:
        from analyst.data.sectors import TICKERS_URL
        agent = (settings.get("sec") or {}).get("user_agent", "")
        resp = http.get(requests.Session(), TICKERS_URL, headers={"User-Agent": agent})
        http.check(resp)
        df = pd.DataFrame(resp.json().values())
        df = pd.DataFrame({"ticker": df["ticker"].astype(str).str.upper().str.replace(".", "-", regex=False),
                           "cik": df["cik_str"].astype(str)}).drop_duplicates("ticker")
        store.save(df, path)
    return dict(zip(df["ticker"], df["cik"]))


def field_frame(panel, facts: pd.DataFrame, field: str, ciks: dict[str, str], carry: bool = True) -> pd.DataFrame:
    """Date x ticker values of one field, each from the trading day after its filing, carried
    until a newer period is filed (at most STALE_DAYS). A late filing about an older period never
    replaces a newer one."""
    n, m = len(panel.dates), len(panel.tickers)
    out = np.full((n, m), np.nan, dtype=np.float32)
    f = facts[facts["field"] == field]
    groups = {c: g for c, g in f.groupby("cik")}
    for j, t in enumerate(panel.tickers):
        g = groups.get(ciks.get(str(t)))
        if g is None:
            continue
        g = g.sort_values(["filed", "end"])
        g = g[g["end"] >= g["end"].cummax()]  # only news about the latest period
        di = panel.dates.searchsorted(g["filed"].to_numpy(), side="right")
        keep = di < n
        col = np.full(n, np.nan)
        col[di[keep]] = g["value"].to_numpy()[keep]  # same day: the later row wins
        out[:, j] = col if not carry else pd.Series(col).ffill(limit=STALE_DAYS).to_numpy()
    return pd.DataFrame(out, index=panel.dates, columns=panel.tickers)


def split_factor(panel) -> np.ndarray:
    """Multiply a share count reported on day t by this to put it on today's (split-adjusted) basis.
    Splits are read from steps of more than 20% in adjusted close / raw close; dividends are ignored
    (analyst/data/splits.py)."""
    from analyst.data import splits

    if panel.close_raw is None:
        return np.ones(panel.close.shape, dtype=np.float32)
    out = np.empty(panel.close.shape, dtype=np.float32)
    for a in range(0, out.shape[1], 500):  # a block of tickers at a time keeps memory flat
        cols = slice(a, a + 500)
        step = splits.steps(panel.close.iloc[:, cols].to_numpy(), panel.close_raw.iloc[:, cols].to_numpy())
        out[:, cols] = np.exp(splits.later(step))
    return out


def load_for_panel(panel) -> tuple[pd.DataFrame | None, dict]:
    from analyst.data import insiders
    facts = load(panel.settings)
    if facts is None:
        return None, {}
    return facts, ticker_ciks(panel, sec_current_map(panel.settings), insiders.load_symbols(panel.settings))


FEATURES = ["gross_profitability", "accruals", "asset_growth", "share_issuance", "market_cap", "turnover",
            "book_to_market", "earnings_yield", "roe", "leverage", "sue"]


def coverage(settings: dict) -> pd.DataFrame:
    """Share of the liquid half with each feature, by year (the plan's coverage check)."""
    from analyst.data.panel import load_panel
    from analyst.features import feature
    from analyst.indicators.library import _liquid_half

    panel = load_panel(settings, verbose=False)
    liquid = _liquid_half(panel)
    year = panel.dates.year
    _, ciks = load_for_panel(panel)
    matched = np.array([str(t) in ciks for t in panel.tickers])
    out = {"no CIK match": (liquid & ~matched).sum(axis=1).groupby(year).sum() / liquid.sum(axis=1).groupby(year).sum()}
    for name in FEATURES:
        has = feature(panel, name).notna() & liquid
        out[name] = has.sum(axis=1).groupby(year).sum() / liquid.sum(axis=1).groupby(year).sum()
        del has
    table = pd.DataFrame(out)
    print("Share of the liquid half with each feature, by year (and with no SEC company id matched):")
    print(table.map("{:.0%}".format).to_string())
    return table
