"""Are any non-US listings in the US universe? A free diagnostic (testing's universe check).

The news probe's "most traded delisted" list included HSBA and SBER, which look like London and
Moscow listings. A series priced in pounds or roubles would make dollar volume, the liquidity
filter and returns wrong. This lists every stock or fund that was ever in the universe whose
EODHD exchange isn't a US exchange, or whose currency isn't USD, with its peak dollar volume
and years in the universe. Not a test; nothing is logged. Costs 4 EODHD calls (the symbol lists,
for currency, country and ISIN); without an API key it uses the stored exchange only.

The vendor's labels can be wrong too (HSBA, HSBC's London ticker, sits in the US list as NYSE and
USD), so the check also looks at the numbers: a stock whose median daily dollar volume is beyond
any real US stock, or one with no ISIN and no SEC company id that still trades like a blue chip,
is listed as a suggested exclusion. Confirmed names go in config/universe_exclusions.yaml.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import requests

from analyst import store

US_EXCHANGES = {"NYSE", "NASDAQ", "NYSE ARCA", "NYSE MKT", "AMEX", "BATS", "NYSE AMERICAN", "CBOE BZX", "US",
                "TXSE"}  # TXSE: the Texas Stock Exchange
IMPLAUSIBLE_MEDIAN = 15e9   # no US stock has a median daily dollar volume this high over its life
FOREIGN_LOOKING_MEDIAN = 1e9  # no ISIN, no SEC company id, yet trades like a blue chip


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


def suspects(members: pd.DataFrame) -> pd.Series:
    """The reason a stock's numbers don't fit its US label ("" when they do). Needs the columns
    `median $ volume (M)` and, when known, `isin` and `sec id`."""
    med = members["median $ volume (M)"].astype(float) * 1e6
    stock = members["type"].astype(str).eq("stock") if "type" in members else pd.Series(True, index=members.index)
    out = pd.Series("", index=members.index)
    if "isin" in members and "sec id" in members:
        nameless = members["isin"].fillna("").astype(str).eq("") & ~members["sec id"].fillna(False).astype(bool)
        out[stock & nameless & (med > FOREIGN_LOOKING_MEDIAN)] = "no ISIN, no SEC company id, median volume over $1B a day"
    out[stock & (med > IMPLAUSIBLE_MEDIAN)] = "median volume over $15B a day: beyond any US stock"
    return out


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
    from analyst.data import insiders
    from analyst.data.panel import universe_exclusions

    ids = insiders.company_columns(panel) if settings.get("source") != "synthetic" else {}
    if ids:
        has_id = np.zeros(len(panel.tickers), dtype=bool)
        for cols in ids.values():
            has_id[cols] = True
        members["sec id"] = pd.Series(has_id, index=panel.tickers).reindex(members.index)
    members["suspect"] = suspects(members)
    odd = members[members["suspect"] != ""].sort_values("median $ volume (M)", ascending=False)
    excluded = universe_exclusions(settings)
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
    lines += ["## Numbers that don't fit a US label (suggested exclusions)", "",
              f"**{len(odd):,} stocks.** A median daily dollar volume beyond any real US stock, or no ISIN and no "
              "SEC company id while trading over $1B a day, usually means a foreign listing priced in another "
              "currency. Confirm, then add to config/universe_exclusions.yaml."
              + ("" if "isin" in members and "sec id" in members else
                 " Only the volume rule was checked (no ISIN or no SEC company ids available)."), ""]
    if len(odd):
        cols = [c for c in ("name", "exchange", "isin", "sec id", "active", "years in universe", "first in universe",
                            "last in universe", "median $ volume (M)", "peak $ volume (M)", "suspect") if c in odd]
        lines += [md_table(odd[cols].head(100)), ""]
    lines += ["Already excluded (config/universe_exclusions.yaml): "
              + (", ".join(f"{t} ({why})" for t, why in excluded.items()) or "none"), ""]
    if "isin" in members and "sec id" in members:
        blank = members[members["isin"].fillna("").astype(str).eq("") & ~members["sec id"].fillna(False).astype(bool)
                        & (members["suspect"] == "")]
        lines += [f"Other members with no ISIN and no SEC company id: {len(blank):,}. The 40 most traded, for a look:", "",
                  md_table(blank.sort_values("median $ volume (M)", ascending=False).head(40)[
                      [c for c in ("name", "type", "exchange", "active", "years in universe", "last in universe",
                                   "median $ volume (M)", "peak $ volume (M)") if c in blank]]), ""]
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
                {"universe_members.csv": members.reset_index(), "flagged.csv": bad.reset_index(),
                 "suggested_exclusions.csv": odd.reset_index()})
    return bad
