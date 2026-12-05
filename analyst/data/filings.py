"""Form 8-K filing dates from SEC EDGAR (free), as a "news happened" flag.

A company must file an 8-K within four business days of a material event. Its acceptance
time says when the market could first know about it: before 4 pm Eastern counts that
trading day, at or after 4 pm counts the next one.

Source: each company's submissions file on data.sec.gov (recent filings plus older pages),
which carries the form type, acceptance time and the 8-K item numbers (Item 2.02 = results
of operations, i.e. earnings). One request per company plus one per older page, 8 a second.

Limits worth knowing:
* Tickers are matched to SEC company ids (CIKs) through the SEC's current ticker list, and, for
  names that have since delisted or been renamed, through the symbol each company wrote on its
  insider filings while the ticker traded (the links saved by `fetch-insiders`). Without those
  links only today's companies are covered, which would let a model learn "no 8-K data = this
  stock disappears later". A stock with no CIK reads as "no 8-K known". `fetch-filings` prints
  the coverage, and `filing_coverage` marks covered stocks.
* EDGAR's acceptanceDateTime ends in "Z" and is UTC: on real data the hours peak at 20-21h,
  which is just after 4 pm Eastern. `eastern()` converts it to New York time (daylight saving
  included). The fetch prints the spread of Eastern hours so this can be checked (earnings
  cluster just after 4 pm and before 9:30 am). A stamp of exactly midnight UTC has no real time
  and counts as after the close on its filing date, the safe side for lookahead.

Stored as data/raw/reference/filings_8k, so refreshing it gives the panel a new data
version and every cached feature is recomputed once.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import requests

from analyst import store
from analyst.data import http
from analyst.data.sectors import SUBMISSIONS_URL, TICKERS_URL

PAGE_URL = "https://data.sec.gov/submissions/{name}"
FORMS = ("8-K", "8-K/A")
CLOSE_ET = 16  # filings accepted at or after 4 pm Eastern are knowable the next trading day


def eastern(accepted: pd.Series, filing_date: pd.Series | None = None) -> tuple[pd.Series, pd.Series]:
    """(timestamp in New York time, known-time flag) from EDGAR's UTC acceptanceDateTime. Missing or
    midnight-UTC stamps fall back to the filing date with the flag False (treat as after the close)."""
    utc = pd.to_datetime(accepted.astype(str).str.slice(0, 19), errors="coerce").dt.tz_localize("UTC")
    known = utc.notna() & ((utc.dt.hour + utc.dt.minute + utc.dt.second) > 0)
    ny = utc.dt.tz_convert("America/New_York").dt.tz_localize(None).where(known)
    if filing_date is not None:
        ny = ny.fillna(pd.to_datetime(filing_date, errors="coerce"))
    return ny, known


def _path(settings: dict) -> Path:
    return Path(settings["data_dir"]) / "raw" / "reference" / "filings_8k"


def _rows(block: dict, cik: int) -> list[dict]:
    forms = block.get("form", [])
    out = []
    for i, form in enumerate(forms):
        if form in FORMS:
            out.append({"cik": cik, "accession": block["accessionNumber"][i], "form": form,
                        "filing_date": block["filingDate"][i], "accepted": block.get("acceptanceDateTime", [""] * len(forms))[i],
                        "items": block.get("items", [""] * len(forms))[i] or ""})
    return out


def company_ids(settings: dict, stocks: pd.Series, cik_of: dict) -> dict[int, list]:
    """CIK -> tickers: today's SEC list first, then delisted and renamed panel tickers through the
    insider-filing symbol links (xbrl.ticker_ciks picks the company that used the symbol most
    while the ticker traded)."""
    tickers_of: dict[int, list] = {}
    done = set()
    for t in stocks:
        if t.upper() in cik_of:
            tickers_of.setdefault(int(cik_of[t.upper()]), []).append(t)
            done.add(t)
    from analyst.data import insiders, xbrl

    links = insiders.load_symbols(settings)
    if links is None or not len(links):
        print("No insider-filing symbol links yet (run fetch-insiders first): delisted companies stay uncovered.")
        return tickers_of
    from analyst.data.panel import load_panel

    panel = load_panel(settings, verbose=False)
    current = {t: str(c) for t, c in cik_of.items()}
    added = 0
    for t, cik in xbrl.ticker_ciks(panel, current, links).items():
        if t not in done and str(cik).isdigit():
            tickers_of.setdefault(int(cik), []).append(t)
            done.add(t)
            added += 1
    print(f"{added:,} delisted or renamed tickers matched to a company through insider-filing symbols.")
    return tickers_of


def fetch(settings: dict, since: str = "2004-01-01") -> pd.DataFrame:
    agent = (settings.get("sec") or {}).get("user_agent", "").strip()
    if not agent or "@" not in agent:
        raise SystemExit("Set sec.user_agent in config/settings.yaml to your name and email (the SEC requires it).")
    ref = Path(settings["data_dir"]) / "raw" / "reference"
    assets = store.load(ref / "assets")
    if assets is None:
        raise SystemExit("Fetch the ticker list first: python -m analyst fetch-reference")
    headers = {"User-Agent": agent, "Accept-Encoding": "gzip, deflate"}
    session = requests.Session()
    limiter = http.RateLimiter(480)  # 8 a second, under the SEC's limit of 10
    resp = http.get(session, TICKERS_URL, headers=headers, limiter=limiter)
    http.check(resp)
    sec = pd.DataFrame(resp.json().values())
    sec["ticker"] = sec["ticker"].astype(str).str.upper().str.replace(".", "-", regex=False)
    cik_of = dict(zip(sec["ticker"], sec["cik_str"].astype(int)))

    stocks = assets.loc[assets["type"] == "stock", "ticker"].astype(str)
    tickers_of = company_ids(settings, stocks, cik_of)
    existing = store.load(_path(settings))
    old_ciks = set(existing["cik"].unique()) if existing is not None and len(existing) else set()
    new = sum(1 for c in tickers_of if c not in old_ciks)
    print(f"{sum(len(v) for v in tickers_of.values()):,} of {len(stocks):,} stocks matched to "
          f"{len(tickers_of):,} SEC companies ({new:,} not fetched before). Companies fetched before only get "
          "their recent filings refreshed.")
    print(f"About {(len(tickers_of) + 0.2 * new) / 8 / 60:.0f} min at 8 requests a second.")

    rows = [] if existing is None else existing.drop(columns=["ticker"], errors="ignore").to_dict("records")
    failed = 0
    try:
        for i, (cik, _) in enumerate(tickers_of.items(), 1):
            r = http.get(session, SUBMISSIONS_URL.format(cik=cik), headers=headers, limiter=limiter, quiet=True)
            if r.status_code != 200:
                failed += 1
                continue
            data = r.json()
            filings = data.get("filings", {})
            rows += _rows(filings.get("recent", {}), cik)
            if cik not in old_ciks:  # older pages only once; they don't change
                for page in filings.get("files", []):
                    if str(page.get("filingTo", "9999")) < since:
                        continue
                    pr = http.get(session, PAGE_URL.format(name=page["name"]), headers=headers, limiter=limiter,
                                  quiet=True)
                    if pr.status_code == 200:
                        rows += _rows(pr.json(), cik)
            if i % 500 == 0:
                _save(settings, rows, tickers_of)
                print(f"  {i:,}/{len(tickers_of):,} companies")
    finally:
        out = _save(settings, rows, tickers_of)
    _report(out, tickers_of, stocks)
    if failed:
        print(f"{failed:,} of {len(tickers_of):,} companies could not be read this time; they keep what was stored before.")
    out.attrs.update(companies=len(tickers_of), failed=failed)  # read by the live-input refresh (analyst/data/liveinputs.py)
    return out


def _save(settings: dict, rows: list, tickers_of: dict) -> pd.DataFrame:
    base = pd.DataFrame(rows, columns=["cik", "accession", "form", "filing_date", "accepted", "items"])
    base = base.drop_duplicates("accession", keep="last")
    links = pd.DataFrame([(c, t) for c, ts in tickers_of.items() for t in ts], columns=["cik", "ticker"])
    out = base.merge(links, on="cik", how="inner").sort_values(["ticker", "filing_date"]).reset_index(drop=True)
    covered = pd.DataFrame({"ticker": links["ticker"], "cik": links["cik"], "accession": "", "form": "covered",
                            "filing_date": "", "accepted": "", "items": ""})
    out = pd.concat([out, covered], ignore_index=True)  # marks which tickers were looked up at all
    store.save(out, _path(settings))
    return out


def _report(out: pd.DataFrame, tickers_of: dict, stocks: pd.Series) -> None:
    f = out[out["form"].isin(FORMS)]
    ny, known = eastern(f["accepted"])
    hours = ny[known].dt.hour
    share = hours.value_counts(normalize=True).sort_index()
    after = float(share[share.index >= CLOSE_ET].sum())
    print(f"8-Ks stored: {len(f):,} for {f['ticker'].nunique():,} tickers; "
          f"{(f['items'].str.contains('2.02', regex=False)).mean():.0%} include Item 2.02 (earnings).")
    print("Acceptance hour (should look like Eastern time: busy 6-9 and 16-17, quiet 20-23): "
          + ", ".join(f"{h:02d}h {v:.0%}" for h, v in share.items() if v >= 0.02))
    print(f"Accepted at or after 4 pm (counted the next trading day): {after:.0%}")


def load_8k(settings: dict) -> pd.DataFrame | None:
    return store.load(_path(settings))


def knowable_table(dates: pd.DatetimeIndex, tickers: pd.Index, filings: pd.DataFrame | None,
                   item: str | None = None) -> tuple[np.ndarray, np.ndarray]:
    """(events, covered): events[d, j] = number of 8-Ks first knowable on trading day d;
    covered[j] = True if ticker j was looked up on EDGAR. `item` = e.g. "2.02" keeps only those."""
    n, m = len(dates), len(tickers)
    events = np.zeros((n, m), dtype=np.float32)
    covered = np.zeros(m, dtype=bool)
    if filings is None or not len(filings):
        return events, covered
    col = pd.Series(np.arange(m), index=tickers)
    look = filings[filings["ticker"].isin(tickers)]
    covered[col[look["ticker"].unique()].to_numpy()] = True
    f = look[look["form"].isin(FORMS)]
    if item:
        f = f[f["items"].astype(str).str.contains(item, regex=False)]
    if not len(f):
        return events, covered
    stamp, known = eastern(f["accepted"], f["filing_date"])
    day = stamp.dt.normalize()
    late = (stamp.dt.hour >= CLOSE_ET) | ~known  # no real time: assume after the close
    # first trading day on or after the filing day; one later when accepted after the close
    di = dates.searchsorted(day.to_numpy()) + late.to_numpy().astype(int)
    ok = (di < n) & stamp.notna().to_numpy() & (day >= dates[0]).to_numpy()
    np.add.at(events, (di[ok], col[f["ticker"]].to_numpy()[ok]), 1)
    return events, covered
