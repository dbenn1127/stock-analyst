"""R9-1 forward record, the live inputs: nightly Form 4s read by the tables' rules, the day store and
fill, the agreement check, freshness and stale nights. Everything here is made up; nothing online."""
from __future__ import annotations

import types

import numpy as np
import pandas as pd
import pytest

from analyst import store
from analyst.data import edgar_daily, insiders, insiders_live as live, liveinputs
from tests.test_insiders import _zip

SAME = ["accession", "owner", "cik", "ticker", "trans_date", "filing_date", "shares", "price", "value", "officer"]


def _form4(acc, owners, trans, doc="4", cik="0000001234", symbol="abc.b", filed="20150305") -> str:
    """A Form 4 as EDGAR serves it. owners: (id, relationship flags); trans: (date, code, shares, price, A/D)."""
    own = "".join(
        f"<reportingOwner><reportingOwnerId><rptOwnerCik>{i}</rptOwnerCik></reportingOwnerId><reportingOwnerRelationship>"
        + "".join(f"<{f}>1</{f}>" for f in flags) + "</reportingOwnerRelationship></reportingOwner>" for i, flags in owners)
    tr = "".join(
        f"<nonDerivativeTransaction><transactionDate><value>{d}</value></transactionDate>"
        f"<transactionCoding><transactionCode>{code}</transactionCode></transactionCoding><transactionAmounts>"
        f"<transactionShares><value>{sh}</value></transactionShares>"
        + (f"<transactionPricePerShare><value>{px}</value></transactionPricePerShare>" if px != "" else
           "<transactionPricePerShare><footnoteId id=\"F1\"/></transactionPricePerShare>")
        + f"<transactionAcquiredDisposedCode><value>{ad}</value></transactionAcquiredDisposedCode></transactionAmounts>"
        "</nonDerivativeTransaction>" for d, code, sh, px, ad in trans)
    return (f"<SEC-DOCUMENT>\n<SEC-HEADER>\n<ACCEPTANCE-DATETIME>{filed}163012\nACCESSION NUMBER:\t\t{acc}\n"
            f"CONFORMED SUBMISSION TYPE:\t{doc}\nFILED AS OF DATE:\t\t{filed}\n</SEC-HEADER>\n<DOCUMENT><TYPE>{doc}<TEXT><XML>\n"
            f"<ownershipDocument><documentType>{doc}</documentType><issuer><issuerCik>{cik}</issuerCik>"
            f"<issuerTradingSymbol>{symbol}</issuerTradingSymbol></issuer>{own}<nonDerivativeTable>{tr}</nonDerivativeTable>"
            "</ownershipDocument>\n</XML></TEXT></DOCUMENT></SEC-DOCUMENT>")


FLAGS = {"Director": ["isDirector"], "Officer": ["isOfficer"], "TenPercentOwner": ["isTenPercentOwner"]}
# filing number -> (form, owners as (id, relationship), transactions as (date, code, shares, price, A/D))
FILINGS = {
    "1": ("4", [("0000000009", "Director")], [("2015-03-03", "P", "2000", "10", "A"), ("2015-03-03", "S", "2000", "10", "D")]),
    "2": ("4", [("0000000008", "TenPercentOwner")], [("2015-03-03", "P", "2000", "10", "A")]),       # pure 10% owner
    "3": ("4/A", [("0000000007", "Officer")], [("2015-03-03", "P", "2000", "10", "A")]),              # amendment
    "4": ("4", [("0000000006", "Officer")], [("2015-03-03", "P", "500", "10", "A")]),                 # under $10,000
    "5": ("4", [("0000000005", "Officer"), ("0000000004", "Director")], [("2015-03-02", "P", "5000", "10.125", "A")]),
    "6": ("4", [("0000000003", "Director,TenPercentOwner")], [("2015-03-03", "P", "2000", "10", "A")]),
    "7": ("4", [("0000000002", "Officer")], [("2015-03-03", "P", "600", "10", "A"), ("2015-03-03", "P", "600", "10", "A")]),
    # joint filing whose lowest id is a pure 10% owner: counts for the next one, an officer and director
    "8": ("4", [("0000000001", "TenPercentOwner"), ("0000000090", "Director,Officer"), ("0000000100", "Director")],
          [("2015-03-01", "P", "100.5", "200", "A"), ("2015-03-02", "P", "50", "", "A"), ("2015-03-04", "P", "3", "7.5", "A")]),
    "9": ("4", [("0000000011", "Director")], [("2015-03-03", "P", "2000", "10", "D")]),               # disposed
}


def _as_tables() -> pd.DataFrame:
    sub = [{"ACCESSION_NUMBER": a, "FILING_DATE": "05-MAR-2015", "DOCUMENT_TYPE": doc, "ISSUERCIK": "0000001234",
            "ISSUERTRADINGSYMBOL": "abc.b"} for a, (doc, _, _) in FILINGS.items()]
    own = [{"ACCESSION_NUMBER": a, "RPTOWNERCIK": i, "RPTOWNER_RELATIONSHIP": rel}
           for a, (_, owners, _) in FILINGS.items() for i, rel in owners]
    tr = [{"ACCESSION_NUMBER": a, "TRANS_DATE": pd.Timestamp(d).strftime("%d-%b-%Y").upper(), "TRANS_CODE": code,
           "TRANS_SHARES": sh, "TRANS_PRICEPERSHARE": px, "TRANS_ACQUIRED_DISP_CD": ad}
          for a, (_, _, trans) in FILINGS.items() for d, code, sh, px, ad in trans]
    return insiders.parse_zip(_zip(sub, own, tr))


def _as_nightly() -> pd.DataFrame:
    rows = []
    for a, (doc, owners, trans) in FILINGS.items():
        flags = [(i, [f for part in rel.split(",") for f in FLAGS[part]]) for i, rel in owners]
        rows += live.parse(_form4(a, flags, trans, doc=doc))
    return live.frame(rows)


def test_the_nightly_reader_keeps_exactly_what_the_quarterly_tables_keep():
    key = ["accession", "trans_date", "shares", "price"]
    tables = _as_tables().drop_duplicates(key).sort_values(key).reset_index(drop=True)
    nightly = _as_nightly().sort_values(key).reset_index(drop=True)
    pd.testing.assert_frame_equal(tables[SAME], nightly[SAME], check_dtype=False)
    assert sorted(set(nightly["accession"])) == ["1", "5", "6", "7", "8"]
    by = nightly.set_index("accession")
    assert by.loc["5", "owner"] == "4" and not by.loc["5", "officer"]          # first eligible owner in id order
    assert set(by.loc["8", "owner"]) == {"90"} and by.loc["8", "officer"].all()  # the 10% owner is passed over
    assert len(by.loc["8"]) == 2                                              # the row with no price is left out
    assert by.loc["1", "filing_date"] == pd.Timestamp("2015-03-05") and by.loc["1", "ticker"] == "ABC-B"
    assert by.loc["1", "accepted"] == pd.Timestamp("2015-03-05 16:30:12")


# --- the day store and the fill -------------------------------------------------------------------
def _settings(tmp_path) -> dict:
    s = {"data_dir": str(tmp_path / "data"), "runs_dir": str(tmp_path / "runs"), "root": str(tmp_path),
         "source": "eodhd", "sec": {"user_agent": "Test Person test@example.com"}}
    store.save(pd.DataFrame({"ticker": ["AAA", "BBB"], "cik": ["11", "22"]}), tmp_path / "data/raw/reference/sec_tickers")
    return s


def _tables(rows) -> pd.DataFrame:
    """Stored quarterly purchases: (filing number, company id, ticker, insider, transaction day, filing day, shares, price)."""
    df = pd.DataFrame(rows, columns=["accession", "cik", "ticker", "owner", "trans_date", "filing_date", "shares", "price"])
    df["trans_date"], df["filing_date"] = pd.to_datetime(df["trans_date"]), pd.to_datetime(df["filing_date"])
    df["shares"], df["price"] = df["shares"].astype(float), df["price"].astype(float)
    return df.assign(value=df["shares"] * df["price"], officer=True, sec_ticker=df["ticker"], symbol_taken=False
                     )[insiders.COLUMNS + ["symbol_taken"]]


class Edgar:
    """A stand-in for EDGAR: an index per day and the filings it lists. `down` = filings that fail."""

    def __init__(self, days: dict):
        self.days, self.down, self.asked = days, set(), []

    def get(self, session, url, **kw):
        self.asked.append(url)
        r = types.SimpleNamespace(status_code=200, text="", url=url)
        if "daily-index" in url:
            day = pd.Timestamp(url.split("form.")[1][:8])
            if day not in self.days:
                r.status_code = 404
                return r
            lines = [f"4           ACME CORP                                                     1234567     "
                     f"{pd.Timestamp(v[5]) if len(v) > 5 else day:%Y%m%d}    edgar/data/1/{acc}.txt"
                     for acc, v in self.days[day].items()]
            r.text = "Form Type   Company Name   CIK   Date Filed  File Name\n" + "-" * 80 + "\n" + "\n".join(lines) + "\n"
            return r
        acc = url.rsplit("/", 1)[1][:-4]
        if acc in self.down:
            r.status_code = 503
            return r
        day = next(d for d, accs in self.days.items() if acc in accs)
        cik, symbol, owner, shares, price = self.days[day][acc][:5]
        r.text = _form4(acc, [(owner, ["isOfficer"])], [(f"{day - pd.Timedelta(days=1):%Y-%m-%d}", "P", shares, price, "A")],
                        cik=cik, symbol=symbol, filed=f"{day:%Y%m%d}")
        return r


@pytest.fixture
def edgar(monkeypatch):
    def make(days):
        e = Edgar({pd.Timestamp(d): v for d, v in days.items()})
        monkeypatch.setattr(live.http, "get", e.get)
        return e
    return make


def test_a_day_is_stored_only_when_complete_and_never_rewritten(tmp_path, edgar):
    s = _settings(tmp_path)
    day = pd.Timestamp("2026-10-05")
    e = edgar({day: {f"a{i}": ("0000000011", "AAA", "0000000500", "1000", "20") for i in range(150)}})
    e.down = {"a3", "a4"}  # 2 of 150 unread: more than 1 in 100
    with pytest.raises(live.Incomplete):
        live.fetch_day(s, day, today=pd.Timestamp("2026-10-20"))
    assert len(live.covered(s)) == 0
    e.down = {"a3"}  # 1 of 150: within the allowance, the day counts as read
    got = live.fetch_day(s, day, today=pd.Timestamp("2026-10-20"))
    assert got == {"filings": 150, "failed": 1, "purchases": 149, "holiday": False}
    stored = pd.read_parquet(live._day_dir(s) / "2026-10-05.parquet")
    assert len(stored) == 149 and set(stored["sec_ticker"]) == {"AAA"} and not stored["symbol_taken"].any()
    assert (stored["filing_date"] == day).all() and (stored["trans_date"] == pd.Timestamp("2026-10-04")).all()
    live.save_day(s, day, [])  # a stored day is never written again
    assert len(pd.read_parquet(live._day_dir(s) / "2026-10-05.parquet")) == 149


def test_the_fill_reads_missing_weekdays_marks_holidays_and_waits_for_tonights_index(tmp_path, edgar):
    s = _settings(tmp_path)
    store.save(_tables([("t1", "11", "AAA", "500", "2026-09-28", "2026-09-29", 1000, 20)]), insiders._path(s))
    buy = lambda acc: {acc: ("0000000011", "AAA", "0000000500", "1000", "20")}  # noqa: E731
    # Thursday 1 Oct to Wednesday 7 Oct: no index on Monday the 5th (a holiday); the 7th is tonight, not posted yet
    e = edgar({"2026-10-01": buy("n1"), "2026-10-02": {}, "2026-10-06": buy("n2")})
    got = live.fill(s, today=pd.Timestamp("2026-10-07"))
    assert got["cut"] == pd.Timestamp("2026-09-30") and got["read"] == 4 and got["waiting"] == [pd.Timestamp("2026-10-07")]
    assert list(live.covered(s)) == list(pd.to_datetime(["2026-10-01", "2026-10-02", "2026-10-05", "2026-10-06"]))
    assert got["latest"] == pd.Timestamp("2026-10-06")
    # the model's loader now sees the tables' purchase and the two nightly ones, and nothing twice
    assert list(insiders.load(s)["accession"]) == ["t1", "n1", "n2"]
    asked = len(e.asked)
    live.fill(s, today=pd.Timestamp("2026-10-07"))  # a rerun asks only for the day still missing
    assert len(e.asked) == asked + 1
    # with the overlap the fill starts at the first day of the tables' last quarter; and three weekdays
    # in a row with no index is not a holiday: it stops, and stores none of them as empty days
    e2 = edgar({})
    with pytest.raises(live.Incomplete):
        live.fill(s, overlap=True, today=pd.Timestamp("2026-10-07"))
    assert [pd.Timestamp(u.split("form.")[1][:8]) for u in e2.asked] == list(pd.bdate_range("2026-07-01", "2026-07-03"))
    assert len(live.covered(s)) == 4


def test_a_filing_sent_out_a_day_late_keeps_its_own_filing_date(tmp_path, edgar):
    s = _settings(tmp_path)
    store.save(_tables([("t1", "11", "AAA", "500", "2026-09-28", "2026-09-29", 1000, 20)]), insiders._path(s))
    # listed in the 1 October index but filed on 30 September: it belongs to the tables' quarter
    edgar({"2026-10-01": {"n1": ("0000000011", "AAA", "0000000500", "1000", "20", "2026-09-30"),
                          "n2": ("0000000011", "AAA", "0000000600", "1000", "20")}})
    live.fill(s, today=pd.Timestamp("2026-10-01"))
    stored = live.load_days(s).set_index("accession")["filing_date"]
    assert stored["n1"] == pd.Timestamp("2026-09-30") and stored["n2"] == pd.Timestamp("2026-10-01")
    assert list(insiders.load(s)["accession"]) == ["t1", "n2"]  # the tables will carry n1 themselves


def test_coverage_stops_at_the_first_weekday_without_a_file(tmp_path):
    s = _settings(tmp_path)
    tables = _tables([("t1", "11", "AAA", "500", "2026-09-28", "2026-09-29", 1000, 20)])
    assert live.latest(s, tables) == pd.Timestamp("2026-09-30") and live.latest(s, None) is None
    for d in ("2026-10-01", "2026-10-02", "2026-10-06"):  # Monday the 5th is missing
        live.save_day(s, d, [])
    assert live.latest(s, tables) == pd.Timestamp("2026-10-02")


def test_the_loader_adds_only_rows_after_the_tables_end_and_earlier_days_are_unchanged(tmp_path):
    s = _settings(tmp_path)
    tables = _tables([("t1", "11", "AAA", "500", "2026-06-01", "2026-06-02", 1000, 20),
                      ("t2", "11", "AAA", "600", "2026-09-10", "2026-09-11", 1000, 20)])
    store.save(tables, insiders._path(s))
    before = insiders.load(s)
    pd.testing.assert_frame_equal(before, tables)  # no nightly files: exactly the tables
    rows = live.parse(_form4("n0", [("0000000700", ["isOfficer"])], [("2026-09-14", "P", "1000", "20", "A")],
                             cik="0000000011", symbol="AAA", filed="20260915"))  # inside the tables' quarter: not used
    rows += live.parse(_form4("n1", [("0000000700", ["isDirector"])], [("2026-10-05", "P", "1000", "20", "A")],
                              cik="0000000011", symbol="AAA", filed="20261006"))
    rows += live.parse(_form4("n2", [("0000000800", ["isDirector"])], [("2020-10-05", "P", "1000", "20", "A")],
                              cik="0000000011", symbol="AAA", filed="20261006"))  # a typo date: dropped like the tables'
    live.save_day(s, "2026-09-15", rows[:1])
    live.save_day(s, "2026-10-06", rows[1:])
    live.merge(s)
    after = insiders.load(s)
    assert list(after["accession"]) == ["t1", "t2", "n1"] and list(after.columns) == list(tables.columns)
    dates, tickers = pd.bdate_range("2025-01-01", "2026-10-30"), pd.Index(["AAA", "BBB"])
    close = np.full((len(dates), 2), 10.0)
    upto = dates.searchsorted(pd.Timestamp("2026-10-06"), side="right")  # the nightly purchase is knowable the day after
    for build in (lambda b: insiders.knowable_buyers(dates, tickers, close, b, 63),
                  lambda b: insiders.buy_dollars(dates, tickers, close, b, 21),
                  lambda b: insiders.days_since_buy(dates, tickers, close, b),
                  lambda b: insiders.officer_share(dates, tickers, close, b)):
        old, new = build(before), build(after)
        np.testing.assert_array_equal(old[:upto], new[:upto])
        assert not np.array_equal(old[upto:], new[upto:], equal_nan=True)


# --- the agreement check --------------------------------------------------------------------------
def test_the_comparison_counts_matches_extras_and_which_field_differed():
    d = "2026-08-04"
    days = pd.DatetimeIndex([d])
    tables = _tables([("f1", "11", "AAA", "500", "2026-08-03", d, 1000, 20.12),     # same at the table's precision
                      ("f2", "11", "AAA", "500", "2026-08-03", d, 1000, 20),        # a different price
                      ("f3", "11", "AAA", "500", "2026-08-03", d, 1000, 20),        # a different insider
                      ("f4", "11", "AAA", "500", "2026-08-03", d, 1000, 20),        # the filing is missing
                      ("f5", "11", "AAA", "500", "2026-08-03", d, 1000, 20),        # shares differ: no such purchase
                      ("f6", "11", "AAA", "500", "2026-08-03", d, 1000, 20),        # listed under another filing day
                      ("f7", "11", "AAA", "500", "2026-08-03", d, 1000, 20),        # exact
                      ("f9", "11", "AAA", "500", "2026-08-03", "2026-08-05", 1000, 20)])  # filed on a day not compared
    nightly = _tables([("f1", "11", "AAA", "500", "2026-08-03", d, 1000, 20.1234),
                       ("f2", "11", "AAA", "500", "2026-08-03", d, 1000, 20.04),
                       ("f3", "11", "AAA", "777", "2026-08-03", d, 1000, 20),
                       ("f5", "11", "AAA", "500", "2026-08-03", d, 1000.5, 20),
                       ("f6", "11", "AAA", "500", "2026-08-03", "2026-08-06", 1000, 20),
                       ("f7", "11", "AAA", "500", "2026-08-03", d, 1000, 20),
                       ("x1", "22", "BBB", "900", "2026-08-03", d, 1000, 20)])      # only in the nightly files
    c = live.compare(tables, nightly, days)
    # 6 nightly purchases were filed that day; only the 2 that match in every field are "in both"
    assert (c["tables"], c["both"], c["nightly"], c["extra"]) == (7, 2, 6, 4)
    assert c["share"] == pytest.approx(2 / 7) and c["extra_share"] == pytest.approx(4 / 6)
    assert c["by_field"] == {live.NOT_THERE: 1, live.NO_ROW: 1, "a different price": 1, "a different company": 0,
                             "a different insider": 1, "a different filing date": 1}
    assert set(c["unmatched"]["accession"]) == {"f2", "f3", "f4", "f5", "f6"}
    assert live.same_price(20.0, 20.004) and not live.same_price(20.0, 20.04) and live.same_price(7.125, 7.1251)


def test_the_reading_needs_a_full_quarter_and_both_limits():
    ok = {"share": 0.95, "extra_share": 0.05}
    assert live.read_check(ok, ["2026q3"])[0] and "AGREES" in live.read_check(ok, ["2026q3"])[1]
    assert not live.read_check({"share": 0.949, "extra_share": 0.0}, ["2026q3"])[0]
    missed = live.read_check({"share": 1.0, "extra_share": 0.051}, ["2026q3"])
    assert not missed[0] and "testing lead" in missed[1]
    assert not live.read_check(ok, [])[0] and "NOT READ" in live.read_check(ok, [])[1]
    q3 = pd.bdate_range("2026-07-01", "2026-09-30")
    assert live.full_quarters(q3) == ["2026q3"] and live.full_quarters(q3[1:]) == [] and live.full_quarters(q3[:-1]) == []


def test_input_differences_count_the_stock_days_where_the_two_lists_disagree():
    dates, tickers = pd.bdate_range("2024-01-01", "2026-12-31"), pd.Index(["AAA"] + [f"T{i:02d}" for i in range(41)])
    n, m = len(dates), len(tickers)
    close, uni = np.full((n, m), 10.0), np.ones((n, m), dtype=bool)
    adv = np.tile(np.linspace(9e6, 1e6, m), (n, 1))  # AAA is the most traded: in the liquid half of 21
    days = pd.bdate_range("2026-08-03", "2026-08-07")  # filings of these days are knowable 4 Aug to 10 Aug
    a = _tables([("f1", "11", "AAA", "500", "2026-08-03", "2026-08-04", 1000, 20)])
    same = live.input_differences(dates, tickers, close, uni, adv, a, a.copy(), days)
    assert (same["days"], same["stock_days"], same["liquid_stock_days"]) == (5, 5 * m, 5 * 21)
    assert same["differ"] == 0 and same["liquid_differ"] == 0 and same["from"] == pd.Timestamp("2026-08-04")
    late = _tables([("f1", "11", "AAA", "500", "2026-08-03", "2026-08-05", 1000, 20)])  # the same buy, filed a day later
    d = live.input_differences(dates, tickers, close, uni, adv, a, late, days)
    # the buyer count differs on the one day only one list knows the purchase; the days-since count
    # stays a day apart from then on, so AAA differs on 4 of its 5 days and no other stock ever does
    assert d["each"]["buyers, 21 days (and the cluster flag)"] == pytest.approx(1 / (5 * m))
    assert d["each"]["days since the last purchase"] == pytest.approx(4 / (5 * m))
    assert d["differ"] == pytest.approx(4 / (5 * m)) and d["liquid_differ"] == pytest.approx(4 / (5 * 21))
    gone = live.input_differences(dates, tickers, close, uni, adv, a, a.iloc[:0], days)
    assert gone["differ"] == pytest.approx(4 / (5 * m))


def test_the_whole_check_on_a_made_up_market(tmp_path, edgar, monkeypatch):
    s = _settings(tmp_path)
    dates, tickers = pd.bdate_range("2024-01-01", "2026-12-04"), pd.Index(["AAA", "BBB"])
    panel = types.SimpleNamespace(
        settings=s, dates=dates, tickers=tickers, close=pd.DataFrame(10.0, index=dates, columns=tickers),
        universe=pd.DataFrame(True, index=dates, columns=tickers),
        avg_dollar_volume=pd.DataFrame([[2e6, 1e6]] * len(dates), index=dates, columns=tickers))
    q3 = pd.bdate_range("2026-07-01", "2026-09-30")
    filings = {d: {f"q{i}": ("0000000011" if i % 2 else "0000000022", "AAA" if i % 2 else "BBB", f"{500 + i:010d}", "1000", "20")}
               for i, d in enumerate(q3)}
    tables = _tables([(acc, cik.lstrip("0"), sym, owner.lstrip("0"), d - pd.Timedelta(days=1), d, 1000, 20)
                      for d, f in filings.items() for acc, (cik, sym, owner, _, _) in f.items()])
    store.save(tables, insiders._path(s))
    assert not live.check(s, panel)["passed"] and "NOT READ" in live.check(s, panel)["text"]  # nothing nightly yet
    edgar(filings)
    live.fill(s, overlap=True, today=pd.Timestamp("2026-10-01"))
    out = live.check(s, panel)
    assert out["passed"] and out["quarters"] == ["2026q3"] and out["compare"]["share"] == 1 and out["compare"]["extra"] == 0
    assert out["differences"]["differ"] == 0 and "AGREES" in out["text"]
    # the tables lose 6 of the quarter's 66 purchases the nightly files hold: 9% extra, a miss, and inputs differ
    store.save(tables.iloc[6:], insiders._path(s))
    out = live.check(s, panel)
    assert not out["passed"] and out["compare"]["extra"] == 6 and out["differences"]["differ"] > 0
    assert "MISSED" in out["text"] and "return" not in out["text"].replace("No returns are read", "")
    assert live.check({**s, "data_dir": str(tmp_path / "empty")})["skipped"]


# --- freshness, stale nights, refresh outcomes ----------------------------------------------------
def test_a_family_is_stale_past_five_trading_days_or_when_its_refresh_failed():
    dates = pd.bdate_range("2026-11-02", "2026-12-04")
    day = dates[-1]
    L = {liveinputs.PRICES: day, liveinputs.INSIDER: dates[-2], liveinputs.EIGHT_K: dates[-6], liveinputs.FINANCIALS: dates[-7]}
    f = liveinputs.freshness(L, dates, day)
    fam = f["families"]
    assert fam["insider"] == {"latest": f"{dates[-2]:%Y-%m-%d}", "behind": 1, "stale": False}
    assert fam["filings"]["behind"] == 5 and not fam["filings"]["stale"]           # 5 behind is still fresh
    assert fam["fundamental"]["behind"] == 6 and fam["fundamental"]["stale"]       # 6 is stale
    assert fam["sector"]["stale"] and not fam["price"]["stale"]                    # sector takes the older source
    assert f["stale"] and len(f["reasons"]) == 2 and "STALE" in liveinputs.describe(f)
    fresh = {**L, liveinputs.FINANCIALS: day}
    assert not liveinputs.freshness(fresh, dates, day)["stale"]
    assert liveinputs.freshness({**fresh, liveinputs.EIGHT_K: None}, dates, day)["families"]["filings"]["stale"]
    # a step that failed tonight marks its families stale whatever the dates say
    broke = liveinputs.freshness(fresh, dates, day, {liveinputs.EIGHT_K: {"ok": False}, liveinputs.INSIDER: {"ok": True}})
    assert broke["stale"] and [r.split(":")[0] for r in broke["reasons"]] == ["filings"]
    listed = liveinputs.freshness(fresh, dates, day, {liveinputs.COMPANIES: {"ok": False}})
    assert {k for k, v in listed["families"].items() if v["stale"]} == {"insider", "filings", "fundamental", "sector"}


def test_refresh_keeps_going_past_a_failed_step_and_records_each_outcome(tmp_path, monkeypatch):
    s = _settings(tmp_path)
    ran = []

    def fails(settings):
        ran.append("8k")
        raise liveinputs.RefreshFailed("300 of 9,000 companies could not be read")

    monkeypatch.setitem(liveinputs.RUN, liveinputs.COMPANIES, lambda st: ran.append("list") or "ok")
    monkeypatch.setitem(liveinputs.RUN, liveinputs.INSIDER, lambda st: ran.append("insider") or "ok")
    monkeypatch.setitem(liveinputs.RUN, liveinputs.EIGHT_K, fails)
    monkeypatch.setitem(liveinputs.RUN, liveinputs.FINANCIALS, lambda st: (_ for _ in ()).throw(SystemExit("no header")))
    out = liveinputs.refresh(s)
    assert ran == ["list", "insider", "8k"] and [e["ok"] for e in out.values()] == [True, True, False, False]
    assert "300 of 9,000" in out[liveinputs.EIGHT_K]["error"] and liveinputs.status(s) == out
    assert liveinputs._completed(s, liveinputs.EIGHT_K) is None and liveinputs._completed(s, liveinputs.INSIDER) is not None


def test_the_8k_step_fails_when_more_than_one_company_in_a_hundred_is_unread(tmp_path, monkeypatch):
    from analyst.data import filings

    def fetched(failed):
        df = pd.DataFrame({"cik": [1]})
        df.attrs.update(companies=1000, failed=failed)
        return lambda settings: df

    monkeypatch.setattr(filings, "fetch", fetched(10))
    assert "10 unread" in liveinputs._eight_k({})
    monkeypatch.setattr(filings, "fetch", fetched(11))
    with pytest.raises(liveinputs.RefreshFailed):
        liveinputs._eight_k({})


def test_latest_dates_take_the_older_of_the_refresh_day_and_the_newest_filing(tmp_path):
    from analyst.data import filings, xbrl

    s = _settings(tmp_path)
    store.save(_tables([("t1", "11", "AAA", "500", "2026-09-28", "2026-09-29", 1000, 20)]), insiders._path(s))
    store.save(pd.DataFrame({"ticker": ["AAA"], "cik": [11], "accession": ["k1"], "form": ["8-K"],
                             "filing_date": ["2026-12-01"], "accepted": [""], "items": [""]}), filings._path(s))
    store.save(pd.DataFrame({"cik": ["11"], "field": ["equity"], "end": [pd.Timestamp("2026-09-30")],
                             "filed": [pd.Timestamp("2026-12-03")], "value": [1.0]}), xbrl._paths(s)[1])
    got = liveinputs.latest_dates(s, "2026-12-04")
    assert got[liveinputs.EIGHT_K] is None and got[liveinputs.FINANCIALS] is None  # never refreshed completely
    assert got[liveinputs.INSIDER] == pd.Timestamp("2026-09-30") and got[liveinputs.PRICES] == pd.Timestamp("2026-12-04")
    liveinputs._record(s, liveinputs.EIGHT_K, {"ok": True, "finished": "2026-12-04 21:40"})
    liveinputs._record(s, liveinputs.FINANCIALS, {"ok": True, "finished": "2026-12-02 22:10"})
    got = liveinputs.latest_dates(s, "2026-12-04")
    assert got[liveinputs.EIGHT_K] == pd.Timestamp("2026-12-01")       # the newest stored filing is older
    assert got[liveinputs.FINANCIALS] == pd.Timestamp("2026-12-02")    # the refresh day is older
    assert liveinputs.tables_end(s) == pd.Timestamp("2026-09-30")


def test_a_save_that_stops_half_way_leaves_the_old_file_whole(tmp_path, monkeypatch):
    stem = tmp_path / "facts"
    store.save(pd.DataFrame({"a": [1, 2, 3]}), stem)

    def cut_off(self, path, *a, **k):
        open(path, "wb").write(b"half a file")
        raise OSError("disk full")

    monkeypatch.setattr(pd.DataFrame, "to_parquet", cut_off)
    with pytest.raises(OSError):
        store.save(pd.DataFrame({"a": [9]}), stem)
    monkeypatch.undo()
    assert list(store.load(stem)["a"]) == [1, 2, 3] and [p.name for p in tmp_path.iterdir()] == ["facts.parquet"]


def test_edgar_daily_stores_the_transaction_rows_in_the_same_pass(tmp_path, monkeypatch):
    s = _settings(tmp_path)
    day = pd.Timestamp("2026-12-03")
    e = Edgar({day: {"n1": ("0000000011", "AAA", "0000000500", "1000", "20")}})
    monkeypatch.setattr(edgar_daily.http, "get", e.get)
    edgar_daily.fetch_day(s, str(day.date()))
    stored = pd.read_parquet(live._day_dir(s) / "2026-12-03.parquet")
    assert list(stored["accession"]) == ["n1"] and stored["trans_date"].iloc[0] == pd.Timestamp("2026-12-02")
    assert len(edgar_daily.load_form4(s)) == 1 and len(store.load(live._merged_path(s))) == 1
