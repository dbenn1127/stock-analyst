"""8-K filings: when each one becomes knowable, and how the fetch reads EDGAR's files."""
from __future__ import annotations

import numpy as np
import pandas as pd

from analyst.data import filings
from analyst.indicators import library


def _utc(day, hhmm: str) -> str:
    """EDGAR's form: an Eastern wall-clock time written in UTC with a Z."""
    t = pd.Timestamp(f"{pd.Timestamp(day).date()} {hhmm}").tz_localize("America/New_York").tz_convert("UTC")
    return f"{t:%Y-%m-%dT%H:%M:%S}.000Z"


def _fake(panel, rows):
    t = panel.tickers[0]
    df = pd.DataFrame([{"cik": 1, "accession": f"a{i}", "form": form, "filing_date": acc[:10], "accepted": acc,
                        "items": items, "ticker": t} for i, (form, acc, items) in enumerate(rows)])
    marker = pd.DataFrame([{"cik": 1, "accession": "", "form": "covered", "filing_date": "", "accepted": "",
                            "items": "", "ticker": t}])
    return pd.concat([df, marker], ignore_index=True), t


def test_after_the_close_counts_the_next_trading_day(panel):
    d = panel.dates
    day = d[300]
    rows = [("8-K", _utc(day, "15:59"), "8.01"),                  # before the close: that day
            ("8-K", _utc(d[310], "16:00"), "2.02,9.01"),           # at the close: next day
            ("10-Q", _utc(d[320], "10:00"), ""),                    # not an 8-K
            ("8-K/A", "1990-01-02T15:00:00.000Z", ""),             # before the data starts: dropped
            ("8-K", f"{d[330].date()}T00:00:00.000Z", "8.01")]     # no real time: next day, to be safe
    f, t = _fake(panel, rows)
    events, covered = filings.knowable_table(d, panel.tickers, f)
    j = 0
    assert covered[j] and not covered[1:].any()
    assert events[300, j] == 1 and events[311, j] == 1 and events[310, j] == 0
    assert events[331, j] == 1 and events[330, j] == 0
    assert events.sum() == 3
    earn, _ = filings.knowable_table(d, panel.tickers, f, "2.02")
    assert earn.sum() == 1 and earn[311, j] == 1


def test_flag_covers_the_window_and_the_day_before(panel, monkeypatch):
    d = panel.dates
    f, t = _fake(panel, [("8-K", _utc(d[300], "09:00"), "8.01")])
    monkeypatch.setattr(filings, "load_8k", lambda settings: f)
    flag = library.filing_8k(panel, window=5, before=1)[t]
    live = flag.iloc[295:310].to_numpy()
    # knowable on day 300: flagged on days 300..305 (window 5 + 1 day before), not before 300
    assert np.nan_to_num(live[:5]).sum() == 0
    assert (flag.iloc[300:306].dropna() == 1).all() and flag.iloc[306:310].dropna().eq(0).all()
    other = library.filing_8k(panel)[panel.tickers[1]]
    assert other.dropna().eq(0).all()  # not covered: reads as no 8-K known


def test_fetch_reads_recent_and_older_pages(settings, monkeypatch, tmp_path):
    from analyst import store
    s = {**settings, "data_dir": str(tmp_path), "sec": {"user_agent": "Test test@example.com"}}
    store.save(pd.DataFrame({"ticker": ["AAA", "BBB"], "type": ["stock", "stock"]}),
               tmp_path / "raw" / "reference" / "assets")
    recent = {"accessionNumber": ["1", "2"], "filingDate": ["2020-01-02", "2020-01-03"],
              "acceptanceDateTime": ["2020-01-02T17:00:00.000Z", "2020-01-03T08:00:00.000Z"],
              "form": ["8-K", "4"], "items": ["2.02", ""]}
    older = {"accessionNumber": ["0"], "filingDate": ["2010-05-05"], "acceptanceDateTime": ["2010-05-05T12:00:00.000Z"],
             "form": ["8-K"], "items": ["5.02"]}

    class R:
        def __init__(self, data):
            self.status_code, self._d, self.url, self.text = 200, data, "", ""

        def json(self):
            return self._d

    def fake_get(session, url, **kw):
        if url == filings.TICKERS_URL:
            return R({"0": {"cik_str": 7, "ticker": "AAA", "title": "A"}})
        if url.endswith("page1.json"):
            return R(older)
        return R({"filings": {"recent": recent, "files": [{"name": "page1.json", "filingTo": "2015-01-01"}]}})

    monkeypatch.setattr(filings.http, "get", fake_get)
    out = filings.fetch(s)
    got = out[out["form"].isin(filings.FORMS)]
    assert sorted(got["accession"]) == ["0", "1"] and set(got["ticker"]) == {"AAA"}
    assert set(out.loc[out["form"] == "covered", "ticker"]) == {"AAA"}


def test_edgar_utc_stamps_become_eastern_with_daylight_saving():
    ny, known = filings.eastern(pd.Series(["2024-01-10T21:05:00.000Z", "2024-07-10T20:05:00.000Z",
                                           "2024-07-10T00:00:00.000Z", ""]),
                                pd.Series(["2024-01-10", "2024-07-10", "2024-07-09", "2024-07-08"]))
    assert ny[0] == pd.Timestamp("2024-01-10 16:05") and ny[1] == pd.Timestamp("2024-07-10 16:05")
    assert known.tolist() == [True, True, False, False]
    assert ny[2] == pd.Timestamp("2024-07-09") and ny[3] == pd.Timestamp("2024-07-08")


def test_days_to_expected_earnings_uses_last_years_report(panel, monkeypatch):
    d = panel.dates
    f, t = _fake(panel, [("8-K", _utc(d[1000], "09:00"), "2.02,9.01")])  # the first ticker lists in 2019
    monkeypatch.setattr(filings, "load_8k", lambda settings: f)
    gap = library.days_to_earnings(panel, cap=126)[t]
    assert gap.iloc[1252] == 0 and gap.iloc[1242] == 10 and gap.iloc[1126] == 126
    assert np.isnan(gap.iloc[1125]) and np.isnan(gap.iloc[1253]) and np.isnan(gap.iloc[1000])
    other = library.days_to_earnings(panel, cap=126)[panel.tickers[1]]
    assert other.isna().all()  # not looked up on EDGAR: blank, not "no earnings"


def test_delisted_tickers_get_a_company_through_insider_filing_symbols(panel, settings, monkeypatch):
    from analyst.data import insiders
    gone = [t for t in panel.tickers if panel.close[t].last_valid_index() < panel.dates[-1]][0]
    alive = [t for t in panel.tickers if t != gone][0]
    span = panel.close[gone].dropna().index
    links = pd.DataFrame({"cik": ["55", "66"], "symbol": [gone, gone], "filings": [9, 2],
                          "first": [span[0], span[0] - pd.Timedelta(days=4000)],
                          "last": [span[-1], span[0] - pd.Timedelta(days=3000)]})  # 66 used the symbol long before
    monkeypatch.setattr(insiders, "load_symbols", lambda s: links)
    ids = filings.company_ids(settings, pd.Series([alive, gone]), {alive: 7})
    assert ids == {7: [alive], 55: [gone]}
    monkeypatch.setattr(insiders, "load_symbols", lambda s: None)
    assert filings.company_ids(settings, pd.Series([alive, gone]), {alive: 7}) == {7: [alive]}
