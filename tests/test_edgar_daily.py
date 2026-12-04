"""R10-1 nightly EDGAR: index parsing, Form 4 purchases with acceptance times, 8-K press releases."""
from __future__ import annotations

import pandas as pd

from analyst.data import edgar_daily as ed

INDEX = """Description:           Daily Index of EDGAR Dissemination Feed by Form Type
Form Type   Company Name                                                  CIK         Date Filed  File Name
---------------------------------------------------------------------------------------------------------------------------------------------
4           ACME CORP                                                     1234567     20261203    edgar/data/1234567/0001234567-26-000010.txt
4           SMITH JOHN                                                    7654321     20261203    edgar/data/1234567/0001234567-26-000010.txt
8-K         ACME CORP                                                     1234567     20261203    edgar/data/1234567/0001234567-26-000011.txt
SC 13G      OTHER INC                                                     1111111     20261203    edgar/data/1111111/0001111111-26-000001.txt
"""

FORM4 = """<SEC-DOCUMENT>
<SEC-HEADER>
<ACCEPTANCE-DATETIME>20261203163012
ACCESSION NUMBER:		0001234567-26-000010
CONFORMED SUBMISSION TYPE:	4
</SEC-HEADER>
<DOCUMENT><TYPE>4<TEXT><XML>
<ownershipDocument>
<documentType>4</documentType>
<issuer><issuerCik>0001234567</issuerCik><issuerTradingSymbol>acme</issuerTradingSymbol></issuer>
<reportingOwner><reportingOwnerId><rptOwnerCik>0007654321</rptOwnerCik></reportingOwnerId>
<reportingOwnerRelationship><isDirector>1</isDirector><isTenPercentOwner>1</isTenPercentOwner></reportingOwnerRelationship></reportingOwner>
<nonDerivativeTable>
<nonDerivativeTransaction><transactionCoding><transactionCode>P</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>600</value></transactionShares><transactionPricePerShare><value>10</value></transactionPricePerShare>
<transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode></transactionAmounts></nonDerivativeTransaction>
<nonDerivativeTransaction><transactionCoding><transactionCode>P</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>600</value></transactionShares><transactionPricePerShare><value>10</value></transactionPricePerShare>
<transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode></transactionAmounts></nonDerivativeTransaction>
<nonDerivativeTransaction><transactionCoding><transactionCode>S</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>9000</value></transactionShares><transactionPricePerShare><value>10</value></transactionPricePerShare>
<transactionAcquiredDisposedCode><value>D</value></transactionAcquiredDisposedCode></transactionAmounts></nonDerivativeTransaction>
</nonDerivativeTable>
</ownershipDocument>
</XML></TEXT></DOCUMENT></SEC-DOCUMENT>"""

EIGHTK = """<SEC-DOCUMENT>
<SEC-HEADER>
<ACCEPTANCE-DATETIME>20261203071501
ACCESSION NUMBER:		0001234567-26-000011
CONFORMED SUBMISSION TYPE:	8-K
ITEM INFORMATION:		Results of Operations and Financial Condition
ITEM INFORMATION:		Financial Statements and Exhibits
</SEC-HEADER>
<DOCUMENT>
<TYPE>8-K
<TEXT>cover</TEXT>
</DOCUMENT>
<DOCUMENT>
<TYPE>EX-99.1
<TEXT><html><body><p>ACME Corp reports record revenue &amp; raises guidance.</p><script>x()</script></body></html></TEXT>
</DOCUMENT>
</SEC-DOCUMENT>"""


def test_index_keeps_one_row_per_filing():
    idx = ed.parse_index(INDEX)
    assert len(idx) == 3 and set(idx["form"]) == {"4", "8-K", "SC 13G"}


def test_form4_purchase_with_acceptance_time():
    rows = ed.parse_form4(FORM4)
    assert len(rows) == 1
    r = rows[0]
    # two $6,000 buys make $12,000 in the filing; a director who is also a 10% owner is kept
    assert r["value"] == 12_000 and r["ticker"] == "ACME" and r["owner"] == "7654321"
    assert r["accepted"] == pd.Timestamp("2026-12-03 16:30:12")
    small = FORM4.replace("<value>600</value>", "<value>400</value>")
    assert ed.parse_form4(small) == []  # $8,000 in all: under the minimum
    assert ed.parse_form4(FORM4.replace("<isDirector>1</isDirector>", "")) == []  # pure 10% owner


def test_8k_earnings_press_release():
    e = ed.parse_8k(EIGHTK)
    assert e["earnings"] and e["accepted"] == pd.Timestamp("2026-12-03 07:15:01")
    assert e["press"] == "ACME Corp reports record revenue & raises guidance."


STAKE = """<SEC-DOCUMENT>
<SEC-HEADER>
<ACCEPTANCE-DATETIME>20261203170233
ACCESSION NUMBER:		0000902664-26-004321
CONFORMED SUBMISSION TYPE:	SCHEDULE 13D
PUBLIC DOCUMENT COUNT:		2

SUBJECT COMPANY:	

	COMPANY DATA:	
		COMPANY CONFORMED NAME:			ACME CORP
		CENTRAL INDEX KEY:			0001234567

FILED BY:		

	COMPANY DATA:	
		COMPANY CONFORMED NAME:			Sharp Elbows Capital LP
		CENTRAL INDEX KEY:			0007777777
</SEC-HEADER>
<DOCUMENT><TYPE>SCHEDULE 13D<TEXT>...</TEXT></DOCUMENT></SEC-DOCUMENT>"""

LATE = """<SEC-DOCUMENT>
<SEC-HEADER>
<ACCEPTANCE-DATETIME>20261203161500
ACCESSION NUMBER:		0001111111-26-000009
CONFORMED SUBMISSION TYPE:	NT 10-Q

FILER:

	COMPANY DATA:	
		COMPANY CONFORMED NAME:			OTHER INC
		CENTRAL INDEX KEY:			0001111111
</SEC-HEADER>
<DOCUMENT><TYPE>NT 10-Q<TEXT>...</TEXT></DOCUMENT></SEC-DOCUMENT>"""


def test_first_13d_is_about_the_subject_company_and_late_notices_about_the_filer():
    s = ed.parse_notice(STAKE)
    assert (s["kind"], s["cik"], s["by"], s["type"]) == ("13D", "1234567", "Sharp Elbows Capital LP", "SCHEDULE 13D")
    assert s["accepted"] == pd.Timestamp("2026-12-03 17:02:33") and s["accession"] == "0000902664-26-004321"
    assert ed.parse_notice(STAKE.replace("SCHEDULE 13D", "SC 13D"))["kind"] == "13D"   # the form's name before 2025
    late = ed.parse_notice(LATE)
    assert (late["kind"], late["cik"], late["by"], late["type"]) == ("NT", "1111111", "", "NT 10-Q")
    assert ed.parse_notice(STAKE.replace("SCHEDULE 13D", "SCHEDULE 13D/A")) is None    # amendments are left out
    assert ed.parse_notice(EIGHTK) is None
    idx = ed.parse_index(INDEX + "SCHEDULE 13D  SHARP ELBOWS CAPITAL LP   7777777     20261203    edgar/data/1234567/0000902664-26-004321.txt\n"
                         "NT 10-K     OTHER INC      1111111     20261203    edgar/data/1111111/0001111111-26-000009.txt\n"
                         "SCHEDULE 13D/A  SOMEONE LP   8888888     20261203    edgar/data/1234567/0000902664-26-004400.txt\n")
    assert idx["form"].isin([*ed.STAKE_FORMS, *ed.LATE_FORMS]).sum() == 2


def test_notices_become_events(tmp_path, monkeypatch):
    from analyst import events

    rows = pd.DataFrame([{**ed.parse_notice(STAKE), "ticker": "ACME"}, {**ed.parse_notice(LATE), "ticker": "OTHR"},
                         {**ed.parse_notice(LATE), "accession": "x", "ticker": ""}])   # no ticker: not logged
    monkeypatch.setattr(ed, "load_notices", lambda s: rows)
    ev = events.notice_events({}).set_index("ticker")
    assert list(ev.columns) == [c for c in events.COLUMNS[:-1] if c != "ticker"] and len(ev) == 2
    assert (ev.loc["ACME", "kind"], ev.loc["ACME", "type"], ev.loc["ACME", "direction"]) == ("13D", "13D:first", 1.0)
    assert ev.loc["ACME", "detail"] == "Sharp Elbows Capital LP"
    assert (ev.loc["OTHR", "kind"], ev.loc["OTHR", "type"], ev.loc["OTHR", "direction"]) == ("NT", "NT:10-Q", -1.0)
    assert str(ev.loc["ACME", "time"]) == "2026-12-03 17:02:33-05:00"   # after the close: known at the next day's close
    monkeypatch.setattr(ed, "load_notices", lambda s: None)
    assert events.notice_events({}).empty


def test_cboe_history_file_is_told_from_an_error_page():
    from analyst.data import cboe

    df = cboe.read_history("DATE,PUT\n06/30/1986,100.00\n07/01/1986,100.12\n07/02/1986,100.31\n")
    assert list(df.columns) == ["date", "PUT"] and str(df["date"].iloc[0].date()) == "1986-06-30" and len(df) == 3
    assert cboe.read_history("<html><body>Access denied</body></html>") is None
    assert cboe.read_history("") is None
