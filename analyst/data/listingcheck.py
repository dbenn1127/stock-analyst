"""Are any non-US listings in the US universe? A free diagnostic (testing's universe check).

The news probe's "most traded delisted" list included HSBA and SBER, which look like London and
Moscow listings. A series priced in pounds or roubles would make dollar volume, the liquidity
filter and returns wrong. This lists every stock or fund that was ever in the universe whose
EODHD exchange isn't a US exchange, or whose currency isn't USD, with its peak dollar volume
and years in the universe. Not a test; nothing is logged. Costs 4 EODHD calls (the symbol lists,
for currency, country and ISIN); without an API key it uses the stored exchange only.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import requests

from analyst import store

US_EXCHANGES = {"NYSE", "NASDAQ", "NYSE ARCA", "NYSE MKT", "AMEX", "BATS", "NYSE AMERICAN", "CBOE BZX", "US"}


def _symbol_meta(settings: dict) -> pd.DataFrame | None:
    """Currency, country and ISIN per ticker from EODHD's symbol lists (active and delisted)."""
    from analyst.data import eodhd

    try:
        cfg, key = eodhd._cfg(settings)
    except SystemExit:
        print("No EODHD key in the environment: checking the stored exchange only.")
        return None
    session, rows = requests.Session(), []
    for delisted in (0, 1):
        for kind in ("common_stock", "etf"):
            for r in eodhd._call(session, cfg, key, f"/exchange-symbol-list/{cfg['exchange']}",
                                 {"delisted": delisted, "type": kind}) or []:
                rows.append({"ticker": str(r.get("Code") or "").strip(), "currency": r.get("Currency") or "",
                             "country": r.get("Country") or "", "isin": r.get("Isin") or "",
                             "list_exchange": (r.get("Exchange") or "").upper(), "active": delisted == 0})
    if not rows:
        return None
    df = pd.DataFrame(rows)
    return df.sort_values("active").drop_duplicates("ticker", keep="last").set_index("ticker")


def flag(members: pd.DataFrame) -> pd.Series:
    """True for rows whose exchange isn't a US one or whose currency is known and isn't USD."""
    ex = members["exchange"].fillna("").astype(str).str.upper()
    cur = members.get("currency", pd.Series("", index=members.index)).fillna("").astype(str).str.upper()
    return (~ex.isin(US_EXCHANGES) & (ex != "")) | ((cur != "") & (cur != "USD"))


def run(settings: dict, panel=None) -> pd.DataFrame:
    from analyst.data.panel import load_panel
    from analyst.diagnostics import md_table, save_report

    panel = panel if panel is not None else load_panel(settings, verbose=False)
    uni = panel.universe
    ever = uni.any(axis=0)
    tickers = ever[ever].index
    days = uni[tickers].sum(axis=0)
    dv = panel.dollar_volume[tickers].where(uni[tickers])
    assets = store.load(Path(settings["data_dir"]) / "raw" / "reference" / "assets")
    members = pd.DataFrame(index=pd.Index(tickers, name="ticker"))
    if assets is not None:
        a = assets.drop_duplicates("ticker").set_index("ticker")
        for c in ("name", "type", "exchange", "active"):
            if c in a:
                members[c] = a[c].reindex(members.index)
    if "exchange" not in members:
        members["exchange"] = ""
    meta = _symbol_meta(settings) if settings.get("source") != "synthetic" else None
    if meta is not None:
        for c in ("currency", "country", "isin", "list_exchange"):
            members[c] = meta[c].reindex(members.index)
        members["exchange"] = members["exchange"].where(members["exchange"].fillna("") != "",
                                                        members["list_exchange"])
    members["years in universe"] = (days / 252).round(1)
    members["first in universe"] = uni[tickers].idxmax().dt.date
    members["last in universe"] = uni[tickers][::-1].idxmax().dt.date
    members["peak $ volume (M)"] = (dv.max() / 1e6).round(1)
    members["median $ volume (M)"] = (dv.median() / 1e6).round(1)
    bad = members[flag(members)].sort_values("peak $ volume (M)", ascending=False)
    by_ex = members.groupby(members["exchange"].fillna("").replace("", "(blank)")).agg(
        names=("years in universe", "size"), years=("years in universe", "sum")).sort_values("names", ascending=False)
    by_ex.index.name = "exchange"
    lines = ["# Non-US listings in the universe (diagnostic)", "",
             f"{len(members):,} tickers were in the universe at some point. US exchanges counted: "
             f"{', '.join(sorted(US_EXCHANGES))}. Not a test; nothing is logged.", "",
             f"**Flagged: {len(bad):,}** (exchange outside that list, or a currency other than USD)"
             + ("" if meta is not None else "; currency not checked (no EODHD key)") + ".", "",
             "## Universe members by exchange", "", md_table(by_ex), ""]
    if len(bad):
        cols = [c for c in ("name", "exchange", "currency", "country", "isin", "active", "years in universe",
                            "first in universe", "last in universe", "peak $ volume (M)", "median $ volume (M)")
                if c in bad]
        lines += ["## Flagged tickers (largest dollar volume first, up to 100)", "", md_table(bad[cols].head(100)), ""]
    named = members.reindex([t for t in ("HSBA", "SBER") if t in members.index])
    if len(named):
        lines += ["## Tickers named in the news probe", "",
                  md_table(named[[c for c in ("name", "exchange", "currency", "isin", "years in universe",
                                              "peak $ volume (M)") if c in named]]), ""]
    if meta is not None:
        non_us_isin = members[members["isin"].fillna("").str[:2].isin(["GB", "RU", "DE", "FR", "JP", "HK", "CN"])
                              & ~flag(members)]
        lines += [f"US-listed members with a foreign ISIN from a main overseas market (ADRs and similar; usually "
                  f"fine, listed for a look): {len(non_us_isin):,}.", ""]
        if len(non_us_isin):
            lines += [md_table(non_us_isin[["name", "exchange", "currency", "isin", "peak $ volume (M)"]]
                               .sort_values("peak $ volume (M)", ascending=False).head(30)), ""]
    save_report(settings, "diagnostic", "listing_check", "\n".join(lines),
                {"universe_members.csv": members.reset_index(), "flagged.csv": bad.reset_index()})
    return bad
