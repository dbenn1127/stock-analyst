"""Free sector labels from SEC EDGAR.

Each listed US company files with the SEC under an industry code (SIC). This maps
ticker -> SEC company id -> SIC code -> one of 11 market sectors. The mapping is an
approximation of the GICS sectors that sector ETFs use; fix any ticker in
config/asset_overrides.yaml. Companies that have since delisted aren't in the SEC's
current ticker list, so they stay unlabelled.

The SEC asks every automated client to identify itself with a name and email address
(set sec.user_agent in config/settings.yaml) and to stay under 10 requests a second.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import requests

from analyst import store
from analyst.data import http

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"

# The SPDR sector funds, so sector caps and sector-relative indicators work for ETFs too.
ETF_SECTORS = {
    "XLK": "Technology", "XLF": "Financials", "XLV": "Health Care", "XLI": "Industrials",
    "XLY": "Consumer Discretionary", "XLP": "Consumer Staples", "XLE": "Energy", "XLU": "Utilities",
    "XLB": "Materials", "XLC": "Communication Services", "XLRE": "Real Estate",
}


def sic_to_sector(sic) -> str | None:
    """Approximate GICS sector for a 4-digit SIC code."""
    try:
        s = int(sic)
    except (TypeError, ValueError):
        return None
    major = s // 100
    if 2830 <= s <= 2836 or 3841 <= s <= 3851 or 8000 <= s <= 8099 or s == 8731 or s == 5122:
        return "Health Care"
    if 2840 <= s <= 2844 or major in (20, 21, 54) or s == 5912 or s == 5141:
        return "Consumer Staples"
    if 3570 <= s <= 3579 or major == 36 or 3820 <= s <= 3829 or 3860 <= s <= 3869 or 7370 <= s <= 7379:
        return "Technology"
    if 3711 <= s <= 3716 or major in (22, 23, 25, 31, 39, 52, 53, 55, 56, 57, 58, 59, 70, 72, 75, 79, 82):
        return "Consumer Discretionary"
    if major in (12, 13, 29) or s in (4610, 4612, 4613, 4922, 4923):
        return "Energy"
    if major == 49:
        return "Utilities"
    if s == 6798 or major == 65:
        return "Real Estate"
    if 60 <= major <= 67:
        return "Financials"
    if major in (27, 48, 78) or 7810 <= s <= 7819:
        return "Communication Services"
    if major in (10, 14, 24, 26, 28, 30, 32, 33):
        return "Materials"
    if major in (15, 16, 17, 34, 35, 37, 38, 40, 41, 42, 44, 45, 47, 50, 51, 73, 76, 87) or 1 <= major <= 9:
        return "Industrials"
    return None


def fetch(settings: dict) -> pd.DataFrame:
    agent = (settings.get("sec") or {}).get("user_agent", "").strip()
    if not agent or "@" not in agent:
        raise SystemExit("Set sec.user_agent in config/settings.yaml to your name and email "
                         "(the SEC requires it), e.g. \"Derek Smith derek@example.com\".")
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
    cik = dict(zip(sec["ticker"], sec["cik_str"].astype(int)))

    stocks = assets.loc[assets["type"] == "stock", "ticker"].astype(str)
    wanted = [t for t in stocks if t.upper() in cik]
    existing = store.load(ref / "sectors")
    done = set(existing["ticker"]) if existing is not None else set()
    todo = [t for t in wanted if t not in done]
    print(f"{len(wanted):,} of {len(stocks):,} stocks are in the SEC's current list; "
          f"{len(todo):,} still need a sector (about {len(todo) / 8 / 60:.0f} min).")
    rows = [] if existing is None else existing.to_dict("records")
    by_cik: dict[int, dict] = {}
    try:
        for i, t in enumerate(todo, 1):
            c = cik[t.upper()]
            if c not in by_cik:
                r = http.get(session, SUBMISSIONS_URL.format(cik=c), headers=headers, limiter=limiter, quiet=True)
                by_cik[c] = r.json() if r.status_code == 200 else {}
            info = by_cik[c]
            sic = info.get("sic")
            rows.append({"ticker": t, "sic": sic, "sic_description": info.get("sicDescription"),
                         "sector": sic_to_sector(sic)})
            if i % 500 == 0:
                store.save(pd.DataFrame(rows), ref / "sectors")
                print(f"  {i:,}/{len(todo):,}")
    finally:
        out = pd.DataFrame(rows, columns=["ticker", "sic", "sic_description", "sector"])
        store.save(out, ref / "sectors")
    counts = out["sector"].value_counts().to_dict()
    print("Sectors: " + ", ".join(f"{k} {v}" for k, v in counts.items())
          + f"; {int(out['sector'].isna().sum())} unmapped.")
    return out
