"""R8-1 insider purchases: parsing the SEC tables, the routine rule, knowable dates, matched spread."""
from __future__ import annotations

import io
import zipfile

import numpy as np
import pandas as pd

from analyst import neutral
from analyst.data import insiders


def _zip(sub, own, tr) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, rows in (("SUBMISSION", sub), ("REPORTINGOWNER", own), ("NONDERIV_TRANS", tr)):
            z.writestr(f"{name}.tsv", pd.DataFrame(rows).to_csv(sep="\t", index=False))
    return buf.getvalue()


def test_parse_keeps_officer_and_director_purchases_only():
    sub = [{"ACCESSION_NUMBER": a, "FILING_DATE": "05-MAR-2015", "DOCUMENT_TYPE": d,
            "ISSUERTRADINGSYMBOL": "abc.b"} for a, d in [("1", "4"), ("2", "4"), ("3", "4/A"), ("4", "4"), ("5", "4"), ("6", "4"),
                                                      ("7", "4")]]
    own = [{"ACCESSION_NUMBER": "1", "RPTOWNERCIK": "0009", "RPTOWNER_RELATIONSHIP": "Director"},
           {"ACCESSION_NUMBER": "2", "RPTOWNERCIK": "0008", "RPTOWNER_RELATIONSHIP": "TenPercentOwner"},
           {"ACCESSION_NUMBER": "3", "RPTOWNERCIK": "0007", "RPTOWNER_RELATIONSHIP": "Officer"},
           {"ACCESSION_NUMBER": "4", "RPTOWNERCIK": "0006", "RPTOWNER_RELATIONSHIP": "Officer"},
           {"ACCESSION_NUMBER": "5", "RPTOWNERCIK": "0005", "RPTOWNER_RELATIONSHIP": "Officer"},
           {"ACCESSION_NUMBER": "5", "RPTOWNERCIK": "0004", "RPTOWNER_RELATIONSHIP": "Director"},
           {"ACCESSION_NUMBER": "6", "RPTOWNERCIK": "0003", "RPTOWNER_RELATIONSHIP": "Director,TenPercentOwner"},
           {"ACCESSION_NUMBER": "7", "RPTOWNERCIK": "0002", "RPTOWNER_RELATIONSHIP": "Officer"}]
    tr = [{"ACCESSION_NUMBER": a, "TRANS_DATE": "03-MAR-2015", "TRANS_CODE": c, "TRANS_SHARES": sh,
           "TRANS_PRICEPERSHARE": "10", "TRANS_ACQUIRED_DISP_CD": "A"}
          for a, c, sh in [("1", "P", "2000"), ("2", "P", "2000"), ("3", "P", "2000"), ("4", "P", "500"),
                           ("5", "P", "5000"), ("1", "S", "2000"), ("6", "P", "2000"),
                           ("7", "P", "600"), ("7", "P", "600")]]
    out = insiders.parse_zip(_zip(sub, own, tr))
    # 1: director kept; 2: pure 10% owner dropped; 3: amendment dropped; 4: under $10k; 5: joint filing
    # once; 6: director who is also a 10% owner kept; 7: two $6k rows make $12k in one filing, kept
    assert sorted(out["accession"]) == ["1", "5", "6", "7", "7"]
    assert set(out["ticker"]) == {"ABC-B"} and out.loc[out["accession"] == "5", "owner"].item() == "4"
    assert out["trans_date"].iloc[0] == pd.Timestamp("2015-03-03")


def test_routine_insiders_and_knowable_days():
    buys = pd.DataFrame({
        "owner": ["r"] * 4 + ["a", "b"], "ticker": ["X"] * 6,
        "trans_date": pd.to_datetime(["2010-06-03", "2011-06-08", "2012-06-01", "2013-06-05", "2013-06-04", "2013-06-06"]),
        "filing_date": pd.to_datetime(["2010-06-04", "2011-06-09", "2012-06-04", "2013-06-07", "2013-06-05", "2013-06-07"])})
    assert insiders.routine_flags(buys).tolist() == [False, False, False, True, False, False]
    dates = pd.bdate_range("2013-05-01", "2013-08-30")
    close = np.ones((len(dates), 1))
    n = insiders.knowable_buyers(dates, pd.Index(["X"]), close, buys, window=21)[:, 0]
    first = dates.get_loc(pd.Timestamp("2013-06-06"))  # the day after a's filing
    # b filed Friday 06-07, so it is known Monday 06-10, two trading days later
    assert n[first - 1] == 0 and n[first] == 1 and n[first + 1] == 1 and n[first + 2] == 2
    assert n[first + 20] == 2 and n[first + 21] == 1 and n[first + 22] == 1 and n[first + 23] == 0
    assert n.max() == 2  # the routine buyer never counts


def test_matched_row_and_zero_exposure(monkeypatch):
    monkeypatch.setattr(neutral, "MIN_MATCHED", 2)
    bucket = np.array([0, 0, 0, 1, 1, 1, -1])
    x = np.array([0.03, 0.0, 0.0, 0.05, 0.02, 0.02, 0.9])
    flag = np.array([1, 0, 0, 1, 0, 0, 1.0])
    spread, n = neutral.matched_row(flag, x, bucket)
    assert n == 2 and np.isclose(spread, ((0.03 - 0.01) + (0.05 - 0.03)) / 2)
    assert neutral.matched_row(np.array([1, 0, 0, 0, 0, 0, 0.0]), x, bucket) == (0.0, 1)
    assert np.isnan(neutral.matched_row(np.full(7, np.nan), x, bucket)[0])


def test_tickers_by_company_id_and_reused_symbols():
    dates = pd.bdate_range("2013-05-01", "2013-07-30")
    tickers = pd.Index(["NEWNAME", "OLDSYM", "BBBY", "BBBY_old"])
    close = np.ones((len(dates), 4))
    d = pd.Timestamp("2013-06-04")
    buys = pd.DataFrame({
        "owner": ["a", "b", "c", "d"], "cik": ["1", "2", "3", "4"],
        "ticker": ["OLDNAME", "OLDSYM", "BBBY", "TAKEN"], "sec_ticker": ["NEWNAME", "", "", ""],
        "symbol_taken": [False, False, False, True],
        "trans_date": [d] * 4, "filing_date": [d] * 4})
    n = insiders.knowable_buyers(dates, tickers, close, buys, window=5)
    day = dates.get_loc(pd.Timestamp("2013-06-05"))
    # by CIK to today's ticker; filed symbol as fallback; a reused symbol (BBBY_old exists) is dropped
    assert n[day].tolist() == [1, 1, 0, 0]


def test_impossible_transaction_dates_are_dropped():
    from analyst.data import insiders
    s = pd.Series(["01-NOV-0013", "05-JAN-2024", "05-JAN-2024", "05-JAN-2020"])
    df = pd.DataFrame({"trans_date": insiders._date(s),
                       "filing_date": insiders._date(pd.Series(["03-NOV-2013", "07-JAN-2024", "02-JAN-2024", "07-JAN-2024"]))})
    assert insiders.bad_dates(df).tolist() == [True, False, True, True]


def test_dollars_days_since_and_officer_share():
    dates = pd.bdate_range("2020-01-01", periods=60)
    close = np.ones((60, 1))
    buys = pd.DataFrame({"owner": ["a", "b", "c"], "ticker": ["X"] * 3, "sec_ticker": ["X"] * 3,
                         "trans_date": dates[[4, 9, 30]], "filing_date": dates[[5, 10, 31]],
                         "value": [20_000.0, 30_000.0, 50_000.0], "officer": [True, False, False]})
    tick = pd.Index(["X"])
    dollars = insiders.buy_dollars(dates, tick, close, buys, window=10)[:, 0]
    assert dollars[5] == 0 and dollars[6] == 20_000 and dollars[11] == 50_000 and dollars[16] == 30_000 and dollars[25] == 0
    since = insiders.days_since_buy(dates, tick, close, buys, cap=15)[:, 0]
    assert np.isnan(since[5]) and since[6] == 0 and since[10] == 4 and since[11] == 0 and since[26] == 15 and np.isnan(since[27])
    share = insiders.officer_share(dates, tick, close, buys, window=20)[:, 0]
    assert np.isnan(share[5]) and share[6] == 1 and share[11] == 0.5 and share[32] == 0
    no_role = insiders.officer_share(dates, tick, close, buys.drop(columns="officer"), window=20)
    assert np.isnan(no_role).all()


def test_purchases_match_by_company_id_first():
    dates = pd.bdate_range("2013-05-01", "2013-07-30")
    tickers = pd.Index(["BBBY", "BBBY_old", "CLASSA", "CLASSB", "LATER"])
    close = np.ones((len(dates), 5))
    close[:, 4] = np.nan  # LATER has no price yet
    d = pd.Timestamp("2013-06-04")
    buys = pd.DataFrame({
        "owner": ["a", "b", "c", "d"], "cik": ["0004", "7", "9", "5"],
        "ticker": ["BBBY", "CLASSB", "LATER", "NOWHERE"], "sec_ticker": [""] * 4, "symbol_taken": [False] * 4,
        "trans_date": [d] * 4, "filing_date": [d] * 4})
    cik_cols = {"4": [1], "7": [2, 3], "9": [4]}  # the old company behind BBBY_old; one company with two classes
    ev = insiders.knowable_events(dates, tickers, close, buys, cik_cols)
    # a renamed listing gets its company's purchase; the filed share class wins; no price that day
    # and an unknown company with an unknown symbol are left out
    assert sorted(ev["tj"]) == [1, 3]
    n = insiders.knowable_buyers(dates, tickers, close, buys, window=5, cik_cols=cik_cols)
    assert n[dates.get_loc(pd.Timestamp("2013-06-05"))].tolist() == [0, 1, 0, 1, 0]
    assert sorted(insiders.knowable_events(dates, tickers, close, buys)["tj"]) == [3]  # symbols alone miss BBBY_old
