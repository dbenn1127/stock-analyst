"""Insider open-market purchases from the SEC's Insider Transactions Data Sets (free). Research R8-1.

Source: the SEC's quarterly Form 3/4/5 tables, 2006 Q1 onward, one zip per quarter
(https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets). Each zip
holds tab-separated tables; three are used:

* SUBMISSION: one row per filing (accession number, filing date, issuer ticker as filed)
* REPORTINGOWNER: who filed (owner id, relationship: director, officer, 10% owner, other)
* NONDERIV_TRANS: the stock transactions (date, code, shares, price, acquired or disposed)

Kept: Form 4 transactions with code P (an open-market or private purchase), acquired, by an
officer or director (also when they are a 10% owner too; pure 10% owners are left out), from
filings where that insider bought at least $10,000 in all (large buys are often split over
several rows). Form
4/A amendments are left out so a corrected filing isn't counted twice. A filing with several
reporting owners (joint filings, usually funds or families) counts once, for its first
eligible owner, so a joint filing can't fake a "cluster".

Dating: the tables carry the filing date but not the acceptance time, so every purchase is
counted on the first trading day *after* the filing date. That's a day late for filings
accepted before 4 pm, never early, so there's no lookahead.

Tickers: by the issuer's SEC company id (CIK). Each panel ticker has one CIK (`company_columns`):
the SEC's current list for names trading today, and for delisted or renamed listings ("X_old")
the company whose insider filings used that symbol most while the ticker traded. A purchase goes
to the ticker of its CIK that has a price that day. Purchases whose CIK matches no ticker fall
back to the symbol written on the filing, unless the symbol was reused by another company (the
panel holds a renamed "X_old" listing, or the SEC lists the symbol under a different CIK
today), since it could then point to the wrong company.

Zips are kept in data/raw/sec/form345 (about 80 files, 1-2 GB in all) so a rerun only fetches
new quarters. The purchases are stored as data/raw/reference/insider_buys, which gives the
panel a new data version.
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from analyst import store
from analyst.data import http

URLS = ("https://www.sec.gov/files/structureddata/data/insider-transactions-data-sets/{q}_form345.zip",
        "https://www.sec.gov/files/datastandardsinnovation/data/insider-transactions-data-sets/{q}_form345.zip")
FIRST_QUARTER = (2006, 1)
MIN_VALUE = 10_000
COLUMNS = ["accession", "owner", "cik", "ticker", "sec_ticker", "trans_date", "filing_date", "shares", "price", "value",
           "officer"]


def _zip_dir(settings: dict) -> Path:
    return Path(settings["data_dir"]) / "raw" / "sec" / "form345"


def _path(settings: dict) -> Path:
    return Path(settings["data_dir"]) / "raw" / "reference" / "insider_buys"


def quarters(today: pd.Timestamp | None = None) -> list[str]:
    today = today or pd.Timestamp.today()
    out, (y, q) = [], FIRST_QUARTER
    while (y, q) < (today.year, (today.month - 1) // 3 + 1):  # only finished quarters
        out.append(f"{y}q{q}")
        y, q = (y, q + 1) if q < 4 else (y + 1, 1)
    return out


def _table(z: zipfile.ZipFile, name: str, cols: list[str]) -> pd.DataFrame:
    member = next((m for m in z.namelist() if Path(m).stem.upper() == name), None)
    if member is None:
        raise ValueError(f"{name} missing from the zip ({', '.join(z.namelist())})")
    with z.open(member) as fh:
        df = pd.read_csv(fh, sep="\t", dtype=str, keep_default_na=False, quoting=3, on_bad_lines="skip",
                         encoding="utf-8", encoding_errors="replace")
    df.columns = [c.strip().upper() for c in df.columns]
    return df[[c for c in cols if c in df.columns]]


def _date(s: pd.Series) -> pd.Series:
    d = pd.to_datetime(s.str.strip(), format="%d-%b-%Y", errors="coerce")
    return d.fillna(pd.to_datetime(s.str.strip(), errors="coerce", format="mixed"))


def parse_zip(data: bytes) -> pd.DataFrame:
    """Officer/director open-market purchases of $10k+ in one quarter's zip."""
    z = zipfile.ZipFile(io.BytesIO(data))
    sub = _table(z, "SUBMISSION", ["ACCESSION_NUMBER", "FILING_DATE", "DOCUMENT_TYPE", "ISSUERCIK",
                                   "ISSUERTRADINGSYMBOL"])
    own = _table(z, "REPORTINGOWNER", ["ACCESSION_NUMBER", "RPTOWNERCIK", "RPTOWNER_RELATIONSHIP"])
    tr = _table(z, "NONDERIV_TRANS", ["ACCESSION_NUMBER", "TRANS_DATE", "TRANS_CODE", "TRANS_SHARES",
                                      "TRANS_PRICEPERSHARE", "TRANS_ACQUIRED_DISP_CD"])
    sub = sub[sub["DOCUMENT_TYPE"].str.strip() == "4"] if (sub["DOCUMENT_TYPE"].str.strip() == "4").any() \
        else sub[sub["DOCUMENT_TYPE"].str.strip().str.upper().isin(["FORM 4", "4"])]
    tr = tr[(tr["TRANS_CODE"].str.strip().str.upper() == "P") & (tr["TRANS_ACQUIRED_DISP_CD"].str.strip().str.upper() == "A")]
    rel = own["RPTOWNER_RELATIONSHIP"].str.upper().str.replace(" ", "", regex=False)
    own = own.assign(ok=rel.str.contains("DIRECTOR") | rel.str.contains("OFFICER"), off=rel.str.contains("OFFICER"))
    first = own.sort_values(["ACCESSION_NUMBER", "RPTOWNERCIK"]).groupby("ACCESSION_NUMBER", as_index=False).agg(
        owner=("RPTOWNERCIK", lambda c: c[own.loc[c.index, "ok"]].iloc[0] if own.loc[c.index, "ok"].any() else ""),
        officer=("off", lambda c: bool(c[own.loc[c.index, "ok"]].iloc[0]) if own.loc[c.index, "ok"].any() else False))
    first = first[first["owner"] != ""]
    df = tr.merge(sub, on="ACCESSION_NUMBER").merge(first, on="ACCESSION_NUMBER")
    shares = pd.to_numeric(df["TRANS_SHARES"], errors="coerce")
    price = pd.to_numeric(df["TRANS_PRICEPERSHARE"], errors="coerce")
    out = pd.DataFrame({
        "accession": df["ACCESSION_NUMBER"].str.strip(), "owner": df["owner"].astype(str).str.strip().str.lstrip("0"),
        "cik": df["ISSUERCIK"].str.strip().str.lstrip("0") if "ISSUERCIK" in df else "", "sec_ticker": "",
        "ticker": df["ISSUERTRADINGSYMBOL"].str.strip().str.upper().str.replace(".", "-", regex=False),
        "trans_date": _date(df["TRANS_DATE"]), "filing_date": _date(df["FILING_DATE"]),
        "shares": shares, "price": price, "value": shares * price, "officer": df["officer"].astype(bool)})
    total = out.groupby("accession")["value"].transform("sum")  # one insider per filing (see above)
    out = out[(total >= MIN_VALUE) & (out["value"] > 0) & (out["ticker"] != "") & out["trans_date"].notna() & out["filing_date"].notna()]
    return out[COLUMNS].reset_index(drop=True)


def symbols_zip(data: bytes) -> pd.DataFrame:
    """Every filing's issuer id and the ticker written on it: (cik, symbol, first, last, filings)."""
    z = zipfile.ZipFile(io.BytesIO(data))
    sub = _table(z, "SUBMISSION", ["FILING_DATE", "ISSUERCIK", "ISSUERTRADINGSYMBOL"])
    df = pd.DataFrame({"cik": sub["ISSUERCIK"].str.strip().str.lstrip("0"),
                       "symbol": sub["ISSUERTRADINGSYMBOL"].str.strip().str.upper().str.replace(".", "-", regex=False),
                       "date": _date(sub["FILING_DATE"])})
    df = df[(df["cik"] != "") & (df["symbol"] != "") & df["date"].notna()]
    return df.groupby(["cik", "symbol"]).agg(first=("date", "min"), last=("date", "max"),
                                            filings=("date", "size")).reset_index()


def _symbols_path(settings: dict) -> Path:
    return Path(settings["data_dir"]) / "raw" / "reference" / "sec_symbols"


def load_symbols(settings: dict) -> pd.DataFrame | None:
    """Historical company id -> ticker links from every Form 3/4/5 since 2006 (see symbols_zip)."""
    return store.load(_symbols_path(settings))


def fetch(settings: dict) -> pd.DataFrame:
    agent = (settings.get("sec") or {}).get("user_agent", "").strip()
    if not agent or "@" not in agent:
        raise SystemExit("Set sec.user_agent in config/settings.yaml to your name and email (the SEC requires it).")
    headers = {"User-Agent": agent, "Accept-Encoding": "gzip, deflate"}
    session = requests.Session()
    limiter = http.RateLimiter(300)
    folder = _zip_dir(settings)
    folder.mkdir(parents=True, exist_ok=True)
    frames, links, missing = [], [], []
    qs = quarters()
    for i, q in enumerate(qs, 1):
        f = folder / f"{q}_form345.zip"
        if not f.exists():
            for url in URLS:
                r = http.get(session, url.format(q=q), headers=headers, limiter=limiter, quiet=True)
                if r.status_code == 200 and r.content[:2] == b"PK":
                    f.write_bytes(r.content)
                    break
        if not f.exists():
            missing.append(q)
            continue
        try:
            raw = f.read_bytes()
            part = parse_zip(raw)
            links.append(symbols_zip(raw))
            del raw
        except (zipfile.BadZipFile, ValueError, KeyError) as e:
            print(f"  {q}: skipped ({e})")
            missing.append(q)
            continue
        frames.append(part)
        print(f"  {i}/{len(qs)} {q}: {len(part):,} purchases")
    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)
    from analyst.data.sectors import TICKERS_URL
    resp = http.get(session, TICKERS_URL, headers=headers, limiter=limiter)
    http.check(resp)
    sec = pd.DataFrame(resp.json().values())
    now = dict(zip(sec["cik_str"].astype(str), sec["ticker"].astype(str).str.upper().str.replace(".", "-", regex=False)))
    out["sec_ticker"] = out["cik"].astype(str).map(now).fillna("")
    owner_of = sec.assign(t=sec["ticker"].astype(str).str.upper().str.replace(".", "-", regex=False)
                          ).drop_duplicates("t").set_index("t")["cik_str"].astype(str)
    out["symbol_taken"] = out["ticker"].map(owner_of).fillna(out["cik"]).astype(str) != out["cik"].astype(str)
    out = out.drop_duplicates(["accession", "owner", "trans_date", "shares", "price"]).sort_values(
        ["ticker", "trans_date"]).reset_index(drop=True)
    bad = bad_dates(out)
    print(f"Dropped {int(bad.sum()):,} purchases ({bad.mean():.2%}) whose transaction date is after the filing "
          f"date or more than 2 years before it (typos such as year 0013).")
    out = out[~bad].reset_index(drop=True)
    store.save(out, _path(settings))
    if links:
        sym = pd.concat(links, ignore_index=True).groupby(["cik", "symbol"]).agg(
            first=("first", "min"), last=("last", "max"), filings=("filings", "sum")).reset_index()
        store.save(sym, _symbols_path(settings))
        print(f"Company id -> ticker links saved: {len(sym):,} for {sym['cik'].nunique():,} companies.")
    print(f"Insider purchases stored: {len(out):,} by {out['owner'].nunique():,} insiders in "
          f"{out['ticker'].nunique():,} tickers, {out['trans_date'].min():%Y-%m} to {out['trans_date'].max():%Y-%m}.")
    if missing:
        print(f"Quarters not available: {', '.join(missing)}")
    by_year = out.groupby(out["filing_date"].dt.year).size()
    print("Purchases by filing year: " + ", ".join(f"{y}: {n:,}" for y, n in by_year.items()))
    return out


MAX_LAG_DAYS = 730  # a transaction dated more than 2 years before its filing is a typo (seen: year 0013)


def bad_dates(buys: pd.DataFrame) -> pd.Series:
    """True where the transaction date is after the filing date or more than 2 years before it.
    Filing date stays the signal date either way; these rows are dropped because the typo makes
    routine-trader checks and the 'last 21 days' windows unreliable."""
    lag = (buys["filing_date"] - buys["trans_date"]).dt.days
    return lag.isna() | (lag < 0) | (lag > MAX_LAG_DAYS)


def load(settings: dict) -> pd.DataFrame | None:
    """The stored purchases: the quarterly tables', plus, once nightly Form 4 files exist, the ones
    filed after the tables' last quarter (insiders_live.py; same rules, read as they are filed, so
    a live forecast knows the same insider buying the tested model knew). Every earlier day's
    inputs are unchanged by the added rows: they only look back."""
    df = store.load(_path(settings))
    if df is None:
        return None
    from analyst.data import insiders_live

    return insiders_live.extend(settings, df[~bad_dates(df)]).reset_index(drop=True)


def routine_flags(buys: pd.DataFrame) -> pd.Series:
    """True for a purchase by an insider who bought this stock in the same calendar month in each
    of the 3 prior years (Cohen, Malloy & Pomorski 2012). Uses only earlier years, so no lookahead."""
    if not len(buys):
        return pd.Series(dtype=bool)
    ym = pd.DataFrame({"owner": buys["owner"], "ticker": buys["ticker"],
                       "y": buys["trans_date"].dt.year, "m": buys["trans_date"].dt.month})
    seen = set(map(tuple, ym.drop_duplicates().to_numpy()))
    return pd.Series([all((o, t, y - k, m) in seen for k in (1, 2, 3))
                      for o, t, y, m in ym.to_numpy()], index=buys.index)


def company_columns(panel) -> dict[str, list[int]]:
    """CIK -> the panel columns (tickers) of that company, for matching purchases by issuer CIK.
    Empty when there's no insider data (synthetic data), so nothing is looked up online."""
    from analyst.data import xbrl

    if load(panel.settings) is None:
        return {}
    col = {str(t): j for j, t in enumerate(panel.tickers)}
    out: dict[str, list[int]] = {}
    for t, cik in xbrl.ticker_ciks(panel, xbrl.sec_current_map(panel.settings), load_symbols(panel.settings)).items():
        out.setdefault(str(cik).lstrip("0"), []).append(col[t])
    return out


def knowable_events(dates: pd.DatetimeIndex, tickers: pd.Index, close: np.ndarray, buys: pd.DataFrame | None,
                    cik_cols: dict[str, list[int]] | None = None) -> pd.DataFrame:
    """Non-routine purchases placed on the panel: one row each with di (the first trading day it is
    knowable: the day after its filing date), tj (ticker column), owner, value ($) and officer
    (True/False, or NaN when the stored data predates the role column).

    With `cik_cols` (see company_columns) a purchase goes to the ticker of its issuer CIK that has
    a price that day (the filed symbol first when the company has several listings). Purchases left
    unmatched use the symbol rules in the module notes."""
    cols = ["di", "tj", "owner", "value", "officer"]
    n, m = len(dates), len(tickers)
    if buys is None or not len(buys):
        return pd.DataFrame(columns=cols)
    b = buys[~routine_flags(buys)]
    col = pd.Series(np.arange(m), index=tickers)
    di = dates.searchsorted(b["filing_date"].dt.normalize().to_numpy(), side="right")  # the next trading day
    ok = (di < n) & (b["filing_date"] >= dates[0]).to_numpy()
    filed = b["ticker"].astype(str).to_numpy()
    tj = np.full(len(b), -1, dtype=int)
    if cik_cols and "cik" in b:
        names = [str(t) for t in tickers]
        ciks = b["cik"].astype(str).str.lstrip("0").to_numpy()
        for i in np.flatnonzero(ok):
            cand = [j for j in cik_cols.get(ciks[i], ()) if np.isfinite(close[di[i], j])]
            if cand:
                same = [j for j in cand if names[j] == filed[i]]
                tj[i] = same[0] if same else cand[0]
    left = ok & (tj < 0)
    trading = lambda t: np.array([left[i] and t[i] in col.index and np.isfinite(close[di[i], col[t[i]]])  # noqa: E731
                                  for i in range(len(t))], dtype=bool)
    sec_t = (b["sec_ticker"] if "sec_ticker" in b else pd.Series("", index=b.index)).fillna("").astype(str).to_numpy()
    reused = {str(t).split("_")[0] for t in tickers if "_" in str(t)}  # e.g. BBBY_old: the symbol now means another firm
    taken = (b["symbol_taken"] if "symbol_taken" in b else pd.Series(False, index=b.index)).fillna(False).to_numpy(bool)
    use_sec = trading(sec_t)
    use_filed = ~use_sec & trading(filed) & ~np.isin(filed, list(reused)) & ~taken
    by_symbol = use_sec | use_filed
    if by_symbol.any():
        chosen = np.where(use_sec, sec_t, filed)
        tj[by_symbol] = col[chosen[by_symbol]].to_numpy()
    ok = tj >= 0
    if not ok.any():
        return pd.DataFrame(columns=cols)
    officer = b["officer"].astype(float).to_numpy() if "officer" in b else np.full(len(b), np.nan)
    return pd.DataFrame({"di": di[ok], "tj": tj[ok], "owner": b["owner"].to_numpy()[ok],
                         "value": (b["value"].to_numpy(dtype=float) if "value" in b else np.full(len(b), np.nan))[ok],
                         "officer": officer[ok]})


def knowable_buyers(dates: pd.DatetimeIndex, tickers: pd.Index, close: np.ndarray, buys: pd.DataFrame | None,
                    window: int = 21, cik_cols: dict | None = None) -> np.ndarray:
    """Number of distinct non-routine insiders whose purchase became knowable in the last `window`
    trading days, per day and stock. A purchase is knowable the trading day after its filing date."""
    n, m = len(dates), len(tickers)
    out = np.zeros((n, m), dtype=np.float32)
    ev = knowable_events(dates, tickers, close, buys, cik_cols)
    if not len(ev):
        return out
    first = ev.groupby(["tj", "owner"])["di"].apply(np.sort)  # each insider's knowable days, per stock
    for (j, _), days in first.items():
        mark = np.zeros(n + window, dtype=bool)
        for d in days:
            mark[d:d + window] = True
        out[:, j] += mark[:n]
    return out


def _window_sum(n: int, m: int, di, tj, values, window: int) -> np.ndarray:
    """Sum of `values` over events in the last `window` days, per day and stock (events are few,
    so each one is written onto its own `window` days: no big running totals to lose precision)."""
    out = np.zeros((n, m), dtype=np.float32)
    for d, j, v in zip(np.asarray(di, dtype=int), np.asarray(tj, dtype=int), np.asarray(values, dtype=float)):
        if np.isfinite(v):
            out[d:d + window, j] += v
    return out


def buy_dollars(dates, tickers, close, buys, window: int = 21, cik_cols: dict | None = None) -> np.ndarray:
    """Dollars of non-routine purchases that became knowable in the last `window` trading days."""
    ev = knowable_events(dates, tickers, close, buys, cik_cols)
    return _window_sum(len(dates), len(tickers), ev["di"], ev["tj"], ev["value"], window)


def days_since_buy(dates, tickers, close, buys, cap: int = 252, cik_cols: dict | None = None) -> np.ndarray:
    """Trading days since the latest non-routine purchase became knowable (0 on the day itself);
    NaN when there was none in the last `cap` days."""
    n, m = len(dates), len(tickers)
    last = np.full((n, m), -1, dtype=np.int32)
    ev = knowable_events(dates, tickers, close, buys, cik_cols)
    if len(ev):
        last[ev["di"].to_numpy(int), ev["tj"].to_numpy(int)] = ev["di"].to_numpy(int)
    last = np.maximum.accumulate(last, axis=0)
    since = (np.arange(n, dtype=np.int32)[:, None] - last).astype(np.float32)
    since[(last < 0) | (since > cap)] = np.nan
    return since


def officer_share(dates, tickers, close, buys, window: int = 63, cik_cols: dict | None = None) -> np.ndarray:
    """Share of the non-routine purchases knowable in the last `window` days made by an officer
    (the rest are directors who aren't officers). NaN with no purchases, or without role data."""
    n, m = len(dates), len(tickers)
    ev = knowable_events(dates, tickers, close, buys, cik_cols)
    ev = ev[ev["officer"].notna()] if len(ev) else ev
    if not len(ev):
        return np.full((n, m), np.nan, dtype=np.float32)
    cnt = _window_sum(n, m, ev["di"], ev["tj"], np.ones(len(ev)), window)
    off = _window_sum(n, m, ev["di"], ev["tj"], ev["officer"].astype(float), window)
    with np.errstate(all="ignore"):
        np.divide(off, cnt, out=off)
    off[cnt == 0] = np.nan
    return off
