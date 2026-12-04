"""How deep does EODHD's news archive go? Research R7-1, a diagnostic (not a test, nothing logged).

For about 20 liquid stocks, 10 still trading and 10 delisted, it asks EODHD for:

* /news: the articles tagged with the ticker, one request per ticker per year 2008-2024
  (up to `max_pages` pages of 1,000; a count at the cap is shown with a "+"), and the share
  of those articles that carry a sentiment score
* /sentiments: EODHD's daily sentiment series for the ticker, summed by year

Output: ticker x year tables of article counts, sentiment coverage and sentiment-series
article counts, plus a summary of the first year with any news for each ticker. If old years
or delisted names come back thin, a news signal would test survivors only.

About 20 x 17 = 340 news requests (EODHD charges 5 calls each, so about 1,700 calls) plus
20 sentiment requests. The API key comes from the environment (~/.bashrc), never a file.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import requests

from analyst.data import http
from analyst.data.eodhd import _call, _cfg

YEARS = range(2008, 2025)


def pick_tickers(settings: dict, n: int = 10) -> tuple[list[str], list[str]]:
    """The n most traded stocks still trading, and the n most traded delisted ones (delisted
    2010-2023, at most 2 per year, so the old years are covered)."""
    from analyst.data.panel import load_panel

    panel = load_panel(settings, verbose=False)
    adv = panel.avg_dollar_volume
    last = panel.close.apply(lambda c: c.last_valid_index())
    med = adv.median()
    del adv
    assets = panel.assets
    is_stock = (assets["type"].reindex(panel.tickers) == "stock") if assets is not None and "type" in assets \
        else pd.Series(True, index=panel.tickers)
    end = panel.dates[-1]
    df = pd.DataFrame({"adv": med, "last": last, "stock": is_stock}).dropna(subset=["adv", "last"])
    df = df[df["stock"] & ~df.index.astype(str).str.contains("_")]  # renamed reused symbols (X_old) aren't EODHD codes
    current = df[df["last"] >= end - pd.Timedelta(days=10)].nlargest(n, "adv").index.tolist()
    gone = df[(df["last"] < end - pd.Timedelta(days=250)) & (df["last"].dt.year.between(2010, 2023))]
    gone = gone.sort_values("adv", ascending=False)
    gone = gone.groupby(gone["last"].dt.year, group_keys=False).head(2).nlargest(n, "adv")
    return current, gone.index.tolist()


def _news_year(session, cfg, key, limiter, ticker: str, year: int, max_pages: int) -> dict:
    count, scored, capped = 0, 0, False
    for page in range(max_pages):
        data = _call(session, cfg, key, "/news", {"s": f"{ticker}.US", "from": f"{year}-01-01",
                                                   "to": f"{year}-12-31", "limit": 1000,
                                                   "offset": page * 1000}, limiter=limiter) or []
        if not isinstance(data, list):
            break
        count += len(data)
        scored += sum(1 for a in data if isinstance(a, dict) and isinstance(a.get("sentiment"), dict)
                      and a["sentiment"].get("polarity") is not None)
        if len(data) < 1000:
            break
        capped = page == max_pages - 1
    return {"articles": count, "with_sentiment": scored, "capped": capped}


def _sentiments(session, cfg, key, limiter, ticker: str) -> pd.Series:
    data = _call(session, cfg, key, "/sentiments", {"s": f"{ticker}.US", "from": f"{YEARS[0]}-01-01",
                                                     "to": f"{YEARS[-1]}-12-31"}, limiter=limiter) or {}
    rows = next(iter(data.values()), []) if isinstance(data, dict) and data else []
    df = pd.DataFrame(rows)
    if df.empty or "date" not in df:
        return pd.Series(0, index=list(YEARS), dtype=float)
    df["year"] = pd.to_datetime(df["date"]).dt.year
    return df.groupby("year")["count"].sum().reindex(list(YEARS), fill_value=0) if "count" in df \
        else df.groupby("year").size().reindex(list(YEARS), fill_value=0)


def run(settings: dict, tickers: list[str] | None = None, max_pages: int = 3) -> dict:
    from analyst.diagnostics import md_table, save_report

    cfg, key = _cfg(settings)
    if tickers:
        groups = {t: "given" for t in tickers}
    else:
        print("Picking the most traded current and delisted stocks from the panel...")
        current, gone = pick_tickers(settings)
        groups = {**{t: "current" for t in current}, **{t: "delisted" for t in gone}}
    session = requests.Session()
    limiter = http.RateLimiter(min(cfg["requests_per_minute"], 300))
    counts, coverage, senti, failed = {}, {}, {}, {}
    for i, t in enumerate(groups, 1):
        print(f"  {i}/{len(groups)} {t} ({groups[t]})")
        try:
            per = {y: _news_year(session, cfg, key, limiter, t, y, max_pages) for y in YEARS}
            sen = _sentiments(session, cfg, key, limiter, t)
        except http.RequestFailed as e:  # one bad symbol shouldn't stop the probe
            print(f"    skipped: {e}")
            failed[t] = str(e)[:150]
            continue
        counts[t] = {y: f"{v['articles']}{'+' if v['capped'] else ''}" for y, v in per.items()}
        coverage[t] = {y: (v["with_sentiment"] / v["articles"] if v["articles"] else np.nan) for y, v in per.items()}
        senti[t] = sen
    groups = {t: g for t, g in groups.items() if t not in failed}
    if not groups:
        raise SystemExit("Every ticker failed; see the messages above.")
    idx = pd.Index(list(groups), name="ticker")
    group = pd.Series(groups).reindex(idx)
    count_t = pd.DataFrame(counts).T.reindex(idx)
    num = count_t.apply(lambda c: c.str.rstrip("+").astype(int))
    cov_t = pd.DataFrame(coverage).T.reindex(idx)
    sen_t = pd.DataFrame(senti).T.reindex(idx).fillna(0).astype(int)
    first = num.apply(lambda r: next((y for y in YEARS if r[y] > 0), None), axis=1)
    summary = pd.DataFrame({"group": group, "first year with news": first,
                            "articles 2008-2012": num[[y for y in YEARS if y <= 2012]].sum(axis=1),
                            "articles 2013-2018": num[[y for y in YEARS if 2013 <= y <= 2018]].sum(axis=1),
                            "articles 2019-2024": num[[y for y in YEARS if y >= 2019]].sum(axis=1),
                            "share with sentiment": (cov_t * num).sum(axis=1) / num.sum(axis=1).replace(0, np.nan)})
    by_group = summary.groupby("group")[["articles 2008-2012", "articles 2013-2018", "articles 2019-2024"]].median()
    for frame in (count_t, num, cov_t, sen_t):
        frame.insert(0, "group", group)
    lines = ["# EODHD news depth (R7-1, diagnostic)", "",
             f"{len(groups)} tickers, news per calendar year {YEARS[0]}-{YEARS[-1]}. A '+' means the count hit "
             f"the {max_pages * 1000:,}-article cap. Not a test; nothing is logged.", "",
             *([f"Skipped (EODHD refused the symbol): " + "; ".join(f"{t}: {m}" for t, m in failed.items()), ""]
               if failed else []),
             "## Summary", "", md_table(summary.reset_index().set_index("ticker"), {
                 "share with sentiment": "{:.0%}".format}), "",
             "## Median articles per ticker, by group", "", md_table(by_group), "",
             "## Articles per year (/news)", "", md_table(count_t), "",
             "## Share of articles with a sentiment score", "",
             md_table(cov_t, {y: "{:.0%}".format for y in YEARS}), "",
             "## Articles counted by the daily sentiment series (/sentiments)", "", md_table(sen_t), ""]
    save_report(settings, "diagnostic", "news_depth", "\n".join(lines),
                {"articles.csv": num.reset_index(), "sentiment_coverage.csv": cov_t.reset_index(),
                 "sentiment_series.csv": sen_t.reset_index(), "summary.csv": summary.reset_index()})
    return {"summary": summary, "articles": num}
