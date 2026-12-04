"""R8-2 XBRL: first-filed values, trailing 4 quarters, knowable dates, ticker mapping, splits."""
from __future__ import annotations

import numpy as np
import pandas as pd

from analyst.data import xbrl


def _f(start, end, val, filed, form="10-Q", accn="a"):
    r = {"end": end, "val": val, "filed": filed, "form": form, "accn": accn}
    if start:
        r["start"] = start
    return r


FACTS = {"us-gaap": {
    "Revenues": {"units": {"USD": [
        _f("2019-01-01", "2019-12-31", 400, "2020-02-20", "10-K"),
        _f("2019-01-01", "2019-06-30", 190, "2019-08-01"),
        _f("2020-01-01", "2020-06-30", 230, "2020-08-01"),
        _f("2020-01-01", "2020-06-30", 999, "2021-08-01"),  # a restatement filed later: ignored
    ]}},
    "CostOfRevenue": {"units": {"USD": [
        _f("2019-01-01", "2019-12-31", 100, "2020-02-20", "10-K"),
        _f("2019-01-01", "2019-06-30", 50, "2019-08-01"),
        _f("2020-01-01", "2020-06-30", 60, "2020-08-01"),
    ]}},
    "Assets": {"units": {"USD": [
        _f(None, "2019-06-30", 1000, "2019-08-01"),
        _f(None, "2020-06-30", 1100, "2020-08-01"),
    ]}},
    "NetIncomeLoss": {"units": {"USD": [
        _f("2019-01-01", "2019-12-31", 50, "2020-02-20", "10-K"),
        _f("2019-01-01", "2019-06-30", 20, "2019-08-01"), _f("2020-01-01", "2020-06-30", 30, "2020-08-01")]}},
    "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [
        _f("2019-01-01", "2019-12-31", 80, "2020-02-20", "10-K"),
        _f("2019-01-01", "2019-06-30", 35, "2019-08-01"), _f("2020-01-01", "2020-06-30", 40, "2020-08-01")]}},
}, "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
    _f(None, "2020-07-25", 60, "2020-08-01", accn="x"), _f(None, "2020-07-25", 40, "2020-08-01", accn="x")]}}}}


def test_company_rows_first_filed_and_trailing_year():
    rows = pd.DataFrame(xbrl.company_rows(FACTS))
    gp = rows[(rows["field"] == "gross_profit_ratio") & (rows["end"] == "2020-06-30")].iloc[0]
    # TTM revenue = 230 + 400 - 190 = 440; cost = 60 + 100 - 50 = 110; / assets 1100
    assert np.isclose(gp["value"], (440 - 110) / 1100) and gp["filed"] == pd.Timestamp("2020-08-01")
    ag = rows[rows["field"] == "asset_growth"].iloc[0]
    assert np.isclose(ag["value"], 0.1)
    acc = rows[rows["field"] == "accruals"].iloc[0]  # NI 60, OCF 85, avg assets 1050
    assert np.isclose(acc["value"], (60 - 85) / 1050)
    sh = rows[rows["field"] == "shares"]
    assert sh["value"].tolist() == [100.0]  # two share classes added up


class _P:
    def __init__(self, dates, tickers, close, settings=None, close_raw=None):
        self.dates, self.tickers = dates, pd.Index(tickers)
        self.close = pd.DataFrame(close, index=dates, columns=tickers)
        self.close_raw = None if close_raw is None else pd.DataFrame(close_raw, index=dates, columns=tickers)
        self.settings = settings or {}


def test_field_frame_knowable_next_day_and_ignores_late_old_periods():
    dates = pd.bdate_range("2020-07-27", "2020-12-31")
    p = _P(dates, ["AAA"], np.ones((len(dates), 1)))
    facts = pd.DataFrame({"cik": "1", "field": "x",
                          "end": pd.to_datetime(["2020-06-30", "2020-03-31", "2020-09-30"]),
                          "filed": pd.to_datetime(["2020-07-31", "2020-08-20", "2020-10-30"]),
                          "value": [1.0, 99.0, 2.0]})
    f = xbrl.field_frame(p, facts, "x", {"AAA": "1"})["AAA"]
    assert np.isnan(f["2020-07-31"]) and f["2020-08-03"] == 1.0  # Friday filing, known Monday
    assert f["2020-08-24"] == 1.0  # the late filing about an older quarter doesn't replace it
    assert f["2020-11-02"] == 2.0


def test_ticker_ciks_current_and_delisted():
    dates = pd.bdate_range("2010-01-01", "2012-12-31")
    close = np.ones((len(dates), 3))
    close[len(dates) // 2:, 1] = np.nan  # OLDCO delisted mid-way
    p = _P(dates, ["NEWCO", "OLDCO", "BBBY_old"], close)
    links = pd.DataFrame({"cik": ["7", "8", "9"], "symbol": ["OLDCO", "BBBY", "BBBY"],
                          "first": pd.to_datetime(["2008-01-01", "2006-01-01", "2023-06-01"]),
                          "last": pd.to_datetime(["2011-06-01", "2012-01-01", "2024-01-01"]),
                          "filings": [50, 80, 10]})
    m = xbrl.ticker_ciks(p, {"NEWCO": "5", "BBBY": "9"}, links)
    assert m == {"NEWCO": "5", "OLDCO": "7", "BBBY_old": "8"}


def test_split_factor_puts_old_counts_on_todays_basis():
    dates = pd.bdate_range("2020-01-01", periods=6)
    adj = np.full((6, 1), 50.0)
    raw = np.array([[100.0], [100], [100], [50], [50], [50]])  # 2-for-1 split on day 3
    p = _P(dates, ["S"], adj, close_raw=raw)
    p.close = pd.DataFrame(adj, index=dates, columns=["S"])
    f = xbrl.split_factor(p)[:, 0]
    assert np.allclose(f, [2, 2, 2, 1, 1, 1])


def test_gross_profit_fallback():
    facts = {"us-gaap": {
        "GrossProfit": {"units": {"USD": [_f("2019-01-01", "2019-12-31", 300, "2020-02-20", "10-K")]}},
        "Assets": {"units": {"USD": [_f(None, "2019-12-31", 1000, "2020-02-20", "10-K")]}}}}
    rows = pd.DataFrame(xbrl.company_rows(facts))
    assert np.isclose(rows.loc[rows["field"] == "gross_profit_ratio", "value"].item(), 0.3)


def test_value_quality_fields_and_seasonal_surprise():
    # equity, roe, leverage from the FACTS above plus a balance sheet
    facts = {"us-gaap": dict(FACTS["us-gaap"])}
    facts["us-gaap"]["StockholdersEquity"] = {"units": {"USD": [
        _f(None, "2020-06-30", 400, "2020-08-01"),
        _f(None, "2020-06-30", 999, "2021-08-01", accn="later")]}}  # restated a year later: never used
    facts["us-gaap"]["Liabilities"] = {"units": {"USD": [
        _f(None, "2020-06-30", 700, "2020-08-01"), _f(None, "2020-06-30", 111, "2021-08-01", accn="later")]}}
    rows = pd.DataFrame(xbrl.company_rows(facts))
    # point in time: every stored value is the first one filed for its period, dated by that filing
    assert not rows.duplicated(["field", "end"]).any() and (rows["filed"] > rows["end"]).all()
    assert rows.loc[rows["field"].isin(["equity", "leverage", "roe"]), "filed"].max() == pd.Timestamp("2020-08-01")
    get = lambda f: rows[(rows["field"] == f) & (rows["end"] == "2020-06-30")]["value"].iloc[0]  # noqa: E731
    assert get("equity") == 400 and np.isclose(get("leverage"), 700 / 1100)
    assert np.isclose(get("net_income_ttm"), 60) and np.isclose(get("roe"), 60 / 400)

    # quarterly EPS: six years, the 4th quarter from annual minus nine months
    eps, k = [], 0
    for y in range(2014, 2021):
        for qn, (s, e) in enumerate([("01-01", "03-31"), ("04-01", "06-30"), ("07-01", "09-30")]):
            k += 1
            eps.append(_f(f"{y}-{s}", f"{y}-{e}", 1.0 + 0.1 * (k % 3) + 0.05 * (y - 2014), f"{y}-{int(e[:2]) + 2:02d}-05",
                          accn=f"q{y}{qn}"))
        eps.append(_f(f"{y}-01-01", f"{y}-09-30", 3.3, f"{y}-11-05", accn=f"q{y}2"))
        eps.append(_f(f"{y}-01-01", f"{y}-12-31", 4.5 + 0.1 * (y % 2), f"{y + 1}-02-20", "10-K", accn=f"k{y}"))
    q = xbrl.quarterly(xbrl._entries({"us-gaap": {"EarningsPerShareDiluted": {"units": {"USD/shares": eps}}}},
                                     "us-gaap", "EarningsPerShareDiluted", "USD/shares", dedupe=False))
    q4 = q[q["end"] == "2019-12-31"].iloc[0]
    assert np.isclose(q4["val"], 4.6 - 3.3) and q4["filed"] == pd.Timestamp("2020-02-20")
    sue = pd.DataFrame(xbrl.sue_rows(q))
    assert len(sue) and sue["value"].abs().max() <= 10
    assert sue["end"].min() >= pd.Timestamp("2016-01-01")  # a year for the change, then 4 quarters of history
    first = sue.sort_values("end").iloc[0]
    assert first["filed"] > first["end"]

    # a 2-for-1 split: the filing prints last year's EPS restated, so the surprise isn't a fake -50%
    split = [r for r in eps]
    split.append(_f("2021-01-01", "2021-03-31", 0.60, "2021-05-05", accn="s1"))
    split.append(_f("2020-01-01", "2020-03-31", 0.55, "2021-05-05", accn="s1"))  # restated comparative
    q = xbrl.quarterly(xbrl._entries({"us-gaap": {"EarningsPerShareDiluted": {"units": {"USD/shares": split}}}},
                                     "us-gaap", "EarningsPerShareDiluted", "USD/shares", dedupe=False))
    last = pd.DataFrame(xbrl.sue_rows(q)).sort_values("end").iloc[-1]
    assert last["end"] == pd.Timestamp("2021-03-31") and last["value"] > 0
