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
            "ISSUERTRADINGSYMBOL": "abc.b"} for a, d in [("1", "4"), ("2", "4"), ("3", "4/A"), ("4", "4"), ("5", "4")]]
    own = [{"ACCESSION_NUMBER": "1", "RPTOWNERCIK": "0009", "RPTOWNER_RELATIONSHIP": "Director"},
           {"ACCESSION_NUMBER": "2", "RPTOWNERCIK": "0008", "RPTOWNER_RELATIONSHIP": "TenPercentOwner"},
           {"ACCESSION_NUMBER": "3", "RPTOWNERCIK": "0007", "RPTOWNER_RELATIONSHIP": "Officer"},
           {"ACCESSION_NUMBER": "4", "RPTOWNERCIK": "0006", "RPTOWNER_RELATIONSHIP": "Officer"},
           {"ACCESSION_NUMBER": "5", "RPTOWNERCIK": "0005", "RPTOWNER_RELATIONSHIP": "Officer"},
           {"ACCESSION_NUMBER": "5", "RPTOWNERCIK": "0004", "RPTOWNER_RELATIONSHIP": "Director"}]
    tr = [{"ACCESSION_NUMBER": a, "TRANS_DATE": "03-MAR-2015", "TRANS_CODE": c, "TRANS_SHARES": sh,
           "TRANS_PRICEPERSHARE": "10", "TRANS_ACQUIRED_DISP_CD": "A"}
          for a, c, sh in [("1", "P", "2000"), ("2", "P", "2000"), ("3", "P", "2000"), ("4", "P", "500"),
                           ("5", "P", "5000"), ("1", "S", "2000")]]
    out = insiders.parse_zip(_zip(sub, own, tr))
    # 1: director buy kept; 2: 10% owner dropped; 3: amendment dropped; 4: under $10k; 5: joint filing once
    assert sorted(out["accession"]) == ["1", "5"]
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
