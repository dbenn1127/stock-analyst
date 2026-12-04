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
