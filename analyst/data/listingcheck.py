"""Are any non-US listings in the US universe? A free diagnostic (testing's universe check).

The news probe's "most traded delisted" list included HSBA and SBER, which look like London and
Moscow listings. A series priced in pounds or roubles would make dollar volume, the liquidity
filter and returns wrong. This lists every stock or fund that was ever in the universe whose
EODHD exchange isn't a US exchange, or whose currency isn't USD, with its peak dollar volume
and years in the universe. Not a test; nothing is logged. Costs 4 EODHD calls (the symbol lists,
for currency, country and ISIN); without an API key it uses the stored exchange only.

The vendor's labels can be wrong too (HSBA, HSBC's London ticker, sits in the US list as NYSE and
USD), so the check also looks at the numbers: a stock whose median daily dollar volume is beyond
any real US stock or above SPY's, one with no ISIN and no SEC company id that still trades like
a blue chip, or one priced many times above a namesake (pence quotes), is listed as a suggested
exclusion for the testing lead to review. Confirmed names go in config/universe_exclusions.yaml.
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
TWIN_PRICE_RATIO = 8.0        # same company name as another member, price level this many times apart
# Lines that aren't a company's shares (warrants, units, rights, baby bonds), recognised by the ticker's
# suffix or by the security's name. The vendor files them as common stock. Switched on 2026-12-04 (approved
# by the testing lead): the panel gives them the asset type "not shares", which is never in the universe.
NOT_SHARES_SUFFIX = r"-(?:WS|WT|W|U|UN|R|RT)(?:-[A-Z])?$"
NOT_SHARES_NAME = (r"\bwarrants?\b|\bunits\b|\bunit$|\brights?$|\bnotes?\b.*\bdue\b|\bsenior notes\b"
                   r"|\bdebentures?\b|\bsubordinated\b|\bequity units?\b")
NAME_NOISE = {"adr", "ads", "plc", "inc", "corp", "corporation", "ltd", "limited", "sa", "ag", "nv", "holdings",
              "holding", "group", "co", "company", "the", "class", "a", "b", "c", "common", "stock", "ordinary",
              "shares", "share", "sponsored", "new", "de", "se", "spa", "ab", "asa", "oyj"}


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
    df = df.sort_values("active").drop_duplicates("ticker", keep="last")
    store.save(df.reset_index(drop=True), _meta_path(settings))  # kept so other checks can read it without a call
    return df.set_index("ticker")


def _meta_path(settings: dict) -> Path:
    from analyst.data import eodhd

    return eodhd._root(settings) / "symbol_meta"  # outside raw/reference, so saving it doesn't change the data version


def stored_meta(settings: dict) -> pd.DataFrame | None:
    """The symbol list the last listing check downloaded (currency, country, ISIN), or None."""
    df = store.load(_meta_path(settings)) if store.exists(_meta_path(settings)) else None
    return None if df is None else df.set_index("ticker")


def funds_without_isin(panel, meta: pd.DataFrame | None) -> np.ndarray | None:
    """Per ticker: True for a fund-labelled member of the universe (at any time) that has no ISIN.
    A US fund has one; a fund-labelled line without it is most likely a foreign line under a US
    label. None when there's no symbol list to read ISINs from."""
    if meta is None or "isin" not in meta:
        return None
    fund = (panel.assets["type"].reindex(panel.tickers).astype(str) == "etf").to_numpy()
    isin = meta["isin"].reindex(panel.tickers).fillna("").astype(str).str.strip().to_numpy()
    return fund & (isin == "") & panel.universe.any(axis=0).to_numpy()


def looks_like_not_shares(ticker: pd.Series, name: pd.Series) -> pd.Series:
    """True where the ticker's suffix or the security's name says warrant, unit, right or baby bond."""
    return (ticker.astype(str).str.contains(NOT_SHARES_SUFFIX, regex=True)
            | name.fillna("").astype(str).str.contains(NOT_SHARES_NAME, case=False, regex=True))


def not_shares(members: pd.DataFrame) -> pd.Series:
    """True for members that look like warrants, units, rights or baby bonds rather than shares."""
    ticker = pd.Series(members.index.astype(str), index=members.index)
    name = members["name"] if "name" in members else pd.Series("", index=members.index)
    return looks_like_not_shares(ticker, name)


def flag(members: pd.DataFrame) -> pd.Series:
    """True for rows whose exchange isn't a US one or whose currency is known and isn't USD."""
    ex = members["exchange"].fillna("").astype(str).str.upper()
    cur = members.get("currency", pd.Series("", index=members.index)).fillna("").astype(str).str.upper()
    return (~ex.isin(US_EXCHANGES) & (ex != "")) | ((cur != "") & (cur != "USD"))


def name_key(name) -> str:
    """A company name stripped to its distinctive words, to pair listings of the same company."""
    import re

    words = [w for w in re.sub(r"[^a-z0-9 ]", " ", str(name or "").lower()).split() if w not in NAME_NOISE]
    key = " ".join(words)
    return key if len(key) >= 4 else ""


def price_twins(members: pd.DataFrame, price: pd.DataFrame, inside: pd.DataFrame, min_days: int = 60) -> pd.Series:
    """For each member that shares a company name with another member: "TWIN (Nx)" when, on the
    days both were in the universe, its price level was at least TWIN_PRICE_RATIO times the
    twin's. London quotes are in pence, so a London line filed as a US one sits far above the
    company's real US line (HSBA against HSBC). "" otherwise."""
    out = pd.Series("", index=members.index)
    if "name" not in members:
        return out
    keys = members["name"].map(name_key)
    for key, group in members.groupby(keys):
        if not key or len(group) < 2 or len(group) > 6:
            continue
        ts = list(group.index)
        for a in ts:
            for b in ts:
                if a == b:
                    continue
                both = inside[a] & inside[b]
                if both.sum() < min_days:
                    continue
                ratio = float(price[a][both].median() / price[b][both].median())
                if ratio >= TWIN_PRICE_RATIO and ratio > _ratio(out[a]):
                    out[a] = f"{b} ({ratio:,.0f}x)"
    return out


def _ratio(text: str) -> float:
    try:
        return float(text.split("(")[1].split("x")[0].replace(",", ""))
    except (IndexError, ValueError):
        return 0.0


def suspects(members: pd.DataFrame) -> pd.Series:
    """The reason a stock's numbers don't fit its US label ("" when they do). Needs the columns
    `median $ volume (M)` and, when known, `isin` and `sec id`."""
    med = members["median $ volume (M)"].astype(float) * 1e6
    stock = members["type"].astype(str).eq("stock") if "type" in members else pd.Series(True, index=members.index)
    out = pd.Series("", index=members.index)
    if "isin" in members and "sec id" in members:
        nameless = members["isin"].fillna("").astype(str).eq("") & ~members["sec id"].fillna(False).astype(bool)
        out[stock & nameless & (med > FOREIGN_LOOKING_MEDIAN)] = "no ISIN, no SEC company id, median volume over $1B a day"
    unnamed = (members["isin"].fillna("").astype(str).eq("") if "isin" in members else True) | \
              (~members["sec id"].fillna(False).astype(bool) if "sec id" in members else True)
    if "price twin" in members:  # share classes (BRK-A, BRK-B) have an ISIN and an SEC id, so they pass
        twin = members["price twin"].fillna("").astype(str)
        hit = stock & twin.ne("") & unnamed
        out[hit] = "priced far above its namesake " + twin[hit] + ": likely pence or another currency"
    if "volume vs SPY" in members:
        out[stock & (members["volume vs SPY"].astype(float) > 1)] = "trades more dollars than SPY on a typical day"
    out[stock & (med > IMPLAUSIBLE_MEDIAN)] = ("median volume over $15B a day: beyond any US stock (a wrong series, "
                                               "or price and volume on different split bases)")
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
    px = (panel.close_raw if panel.close_raw is not None else panel.close)[tickers]
    members["price twin"] = price_twins(members, px, uni[tickers])
    del px
    if "SPY" in panel.close.columns:  # dollar volume against SPY's on the same days (SPY sets the US ceiling)
        spy = panel.dollar_volume["SPY"]
        members["volume vs SPY"] = dv.div(spy.where(spy > 0), axis=0).median().round(2)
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
              f"**{len(odd):,} stocks.** Four catches: a median daily dollar volume over $15B; more dollars traded "
              "than SPY on a typical day; no ISIN and no SEC company id while trading over $1B a day; or a price "
              f"level {TWIN_PRICE_RATIO:.0f}x or more above another member with the same company name while "
              "lacking an ISIN or an SEC company id (London quotes are in pence). The last three usually mean a "
              "foreign listing priced in another currency. An impossible dollar volume on its own usually means "
              "the price and the volume were on different split bases (a real US company with a huge later "
              "reverse split), which `python -m analyst volume-check` covers; such a company is not a wrong "
              "series and isn't excluded. Nothing is excluded automatically: the testing lead reviews this list, "
              "then confirmed wrong series go in config/universe_exclusions.yaml."
              + ("" if "isin" in members and "sec id" in members else
                 " Only the volume rule was checked (no ISIN or no SEC company ids available)."), ""]
    if len(odd):
        cols = [c for c in ("name", "exchange", "isin", "sec id", "active", "years in universe", "first in universe",
                            "last in universe", "median $ volume (M)", "peak $ volume (M)", "volume vs SPY",
                            "price twin", "suspect") if c in odd]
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
    if "isin" in members and "type" in members:
        funds = members[members["type"].astype(str).eq("etf") & members["isin"].fillna("").astype(str).str.strip().eq("")]
        lines += ["## Fund-labelled members with no ISIN", "",
                  f"**{len(funds):,} fund-labelled tickers with no ISIN were in the universe at some point.** A US "
                  f"fund has an ISIN, so these are most likely foreign lines under a US label. Rule set before this "
                  f"count was seen: above 25, all of them leave the R9-1 model's rows; at 25 or fewer the testing "
                  f"lead reads the names and the foreign ones go in the exclusions file. The 40 most traded:", "",
                  md_table(funds.sort_values("median $ volume (M)", ascending=False).head(40)[
                      [c for c in ("name", "exchange", "currency", "country", "active", "years in universe",
                                   "first in universe", "last in universe", "median $ volume (M)",
                                   "peak $ volume (M)") if c in funds]]), ""]
    from analyst.data.panel import NOT_SHARES

    odd_kind = members[not_shares(members)]
    ruled_out = panel.assets[panel.assets["type"].astype(str) == NOT_SHARES]
    lines += ["## Warrants, units, rights and baby bonds", "",
              f"A rule keeps these out of the universe (approved by the testing lead 2026-12-04): a ticker ending "
              f"in -WS, -WT, -W, -U, -UN, -R or -RT (with or without a series letter), or a name that says "
              f"warrant, units, rights, notes due, senior notes, debentures, subordinated or equity units. The "
              f"vendor files them as common stock. **{len(ruled_out):,} tickers with prices are kept out by it; "
              f"{len(odd_kind):,} that match are still in the universe** (only ones put back by hand in "
              f"config/asset_overrides.yaml should be).", ""]
    if len(odd_kind):
        lines += [md_table(odd_kind.sort_values("median $ volume (M)", ascending=False).head(40)[
            [c for c in ("name", "type", "exchange", "years in universe", "first in universe",
                         "last in universe", "median $ volume (M)") if c in odd_kind]]), ""]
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
                 "suggested_exclusions.csv": odd.reset_index(), "not_shares.csv": odd_kind.reset_index()})
    return bad
