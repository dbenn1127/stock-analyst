"""Insider open-market purchases from the SEC's Insider Transactions Data Sets (free). Research R8-1.

Source: the SEC's quarterly Form 3/4/5 tables, 2006 Q1 onward, one zip per quarter
(https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets). Each zip
holds tab-separated tables; three are used:

* SUBMISSION: one row per filing (accession number, filing date, issuer ticker as filed)
* REPORTINGOWNER: who filed (owner id, relationship: director, officer, 10% owner, other)
* NONDERIV_TRANS: the stock transactions (date, code, shares, price, acquired or disposed)

Kept: Form 4 transactions with code P (an open-market or private purchase), acquired, by an
officer or director who is not also a 10% owner, worth at least $10,000 (shares x price). Form
4/A amendments are left out so a corrected filing isn't counted twice. A filing with several
reporting owners (joint filings, usually funds or families) counts once, for its first
eligible owner, so a joint filing can't fake a "cluster".

Dating: the tables carry the filing date but not the acceptance time, so every purchase is
counted on the first trading day *after* the filing date. That's a day late for filings
accepted before 4 pm, never early, so there's no lookahead.

Tickers: the issuer's trading symbol as written on the filing, so delisted companies are
included. A symbol counts for a panel stock only on days that stock has a price.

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
COLUMNS = ["accession", "owner", "ticker", "trans_date", "filing_date", "shares", "price", "value"]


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
    sub = _table(z, "SUBMISSION", ["ACCESSION_NUMBER", "FILING_DATE", "DOCUMENT_TYPE", "ISSUERTRADINGSYMBOL"])
    own = _table(z, "REPORTINGOWNER", ["ACCESSION_NUMBER", "RPTOWNERCIK", "RPTOWNER_RELATIONSHIP"])
    tr = _table(z, "NONDERIV_TRANS", ["ACCESSION_NUMBER", "TRANS_DATE", "TRANS_CODE", "TRANS_SHARES",
                                      "TRANS_PRICEPERSHARE", "TRANS_ACQUIRED_DISP_CD"])
    sub = sub[sub["DOCUMENT_TYPE"].str.strip() == "4"] if (sub["DOCUMENT_TYPE"].str.strip() == "4").any() \
        else sub[sub["DOCUMENT_TYPE"].str.strip().str.upper().isin(["FORM 4", "4"])]
    tr = tr[(tr["TRANS_CODE"].str.strip().str.upper() == "P") & (tr["TRANS_ACQUIRED_DISP_CD"].str.strip().str.upper() == "A")]
    rel = own["RPTOWNER_RELATIONSHIP"].str.upper().str.replace(" ", "", regex=False)
    own = own.assign(ok=(rel.str.contains("DIRECTOR") | rel.str.contains("OFFICER")) & ~rel.str.contains("TENPERCENT"))
    first = own.sort_values(["ACCESSION_NUMBER", "RPTOWNERCIK"]).groupby("ACCESSION_NUMBER", as_index=False).agg(
        owner=("RPTOWNERCIK", lambda c: c[own.loc[c.index, "ok"]].iloc[0] if own.loc[c.index, "ok"].any() else ""))
    first = first[first["owner"] != ""]
    df = tr.merge(sub, on="ACCESSION_NUMBER").merge(first, on="ACCESSION_NUMBER")
    shares = pd.to_numeric(df["TRANS_SHARES"], errors="coerce")
    price = pd.to_numeric(df["TRANS_PRICEPERSHARE"], errors="coerce")
    out = pd.DataFrame({
        "accession": df["ACCESSION_NUMBER"].str.strip(), "owner": df["owner"].astype(str).str.strip().str.lstrip("0"),
        "ticker": df["ISSUERTRADINGSYMBOL"].str.strip().str.upper().str.replace(".", "-", regex=False),
        "trans_date": _date(df["TRANS_DATE"]), "filing_date": _date(df["FILING_DATE"]),
        "shares": shares, "price": price, "value": shares * price})
    out = out[(out["value"] >= MIN_VALUE) & (out["ticker"] != "") & out["trans_date"].notna() & out["filing_date"].notna()]
    return out[COLUMNS].reset_index(drop=True)


def fetch(settings: dict) -> pd.DataFrame:
    agent = (settings.get("sec") or {}).get("user_agent", "").strip()
    if not agent or "@" not in agent:
        raise SystemExit("Set sec.user_agent in config/settings.yaml to your name and email (the SEC requires it).")
    headers = {"User-Agent": agent, "Accept-Encoding": "gzip, deflate"}
    session = requests.Session()
    limiter = http.RateLimiter(300)
    folder = _zip_dir(settings)
    folder.mkdir(parents=True, exist_ok=True)
    frames, missing = [], []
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
            part = parse_zip(f.read_bytes())
        except (zipfile.BadZipFile, ValueError, KeyError) as e:
            print(f"  {q}: skipped ({e})")
            missing.append(q)
            continue
        frames.append(part)
        print(f"  {i}/{len(qs)} {q}: {len(part):,} purchases")
    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)
    out = out.drop_duplicates(["accession", "owner", "trans_date", "shares", "price"]).sort_values(
        ["ticker", "trans_date"]).reset_index(drop=True)
    store.save(out, _path(settings))
    print(f"Insider purchases stored: {len(out):,} by {out['owner'].nunique():,} insiders in "
          f"{out['ticker'].nunique():,} tickers, {out['trans_date'].min():%Y-%m} to {out['trans_date'].max():%Y-%m}.")
    if missing:
        print(f"Quarters not available: {', '.join(missing)}")
    by_year = out.groupby(out["filing_date"].dt.year).size()
    print("Purchases by filing year: " + ", ".join(f"{y}: {n:,}" for y, n in by_year.items()))
    return out


def load(settings: dict) -> pd.DataFrame | None:
    return store.load(_path(settings))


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


def knowable_buyers(dates: pd.DatetimeIndex, tickers: pd.Index, close: np.ndarray, buys: pd.DataFrame | None,
                    window: int = 21) -> np.ndarray:
    """Number of distinct non-routine insiders whose purchase became knowable in the last `window`
    trading days, per day and stock. A purchase is knowable the trading day after its filing date."""
    n, m = len(dates), len(tickers)
    out = np.zeros((n, m), dtype=np.float32)
    if buys is None or not len(buys):
        return out
    b = buys[~routine_flags(buys)]
    col = pd.Series(np.arange(m), index=tickers)
    b = b[b["ticker"].isin(tickers)]
    if not len(b):
        return out
    di = dates.searchsorted(b["filing_date"].dt.normalize().to_numpy(), side="right")  # the next trading day
    tj = col[b["ticker"]].to_numpy()
    ok = (di < n) & (b["filing_date"] >= dates[0]).to_numpy()
    ok[ok] &= np.isfinite(close[di[ok], tj[ok]])  # the symbol must be trading then
    ev = pd.DataFrame({"di": di[ok], "tj": tj[ok], "owner": b["owner"].to_numpy()[ok]})
    first = ev.groupby(["tj", "owner"])["di"].apply(np.sort)  # each insider's knowable days, per stock
    for (j, _), days in first.items():
        mark = np.zeros(n + window, dtype=bool)
        for d in days:
            mark[d:d + window] = True
        out[:, j] += mark[:n]
    return out
