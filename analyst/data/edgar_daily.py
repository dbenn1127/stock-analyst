"""Each night's Form 4s and 8-Ks straight from EDGAR, with their acceptance times (research R10-1).

The quarterly insider tables arrive months late, so a live trial can't use them. Each night this
reads EDGAR's daily form index, then each new filing's full text:

* Form 4: the acceptance time from the filing header and the ownership XML. Kept with the R8-1
  rules: transaction code P, acquired, by an officer or director, at least $10,000 per insider in
  the filing; amendments (4/A) left out.
* 8-K: acceptance time and items. For Item 2.02 (results of operations), the first Exhibit 99
  document (the earnings press release) is kept as text, to be scored by Claude like news (T2).

* Schedule 13D (an activist or other holder discloses a stake of 5% or more) and NT 10-K / NT 10-Q
  (the company says it can't file its annual or quarterly report on time): acceptance time and the
  company the filing is about. First filings only; amendments (/A) are left out. Logged for
  description in the event log, no trial (research round 18).

Stored append-only, one file per day: data/raw/reference/form4_live/, data/raw/reference/
filings_8k_live/, data/raw/reference/notices_live/ and data/news/press/. About 1,500-2,500 requests
a night at 8 a second.
"""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd
import requests

from analyst.data import http

INDEX_URL = "https://www.sec.gov/Archives/edgar/daily-index/{y}/QTR{q}/form.{d}.idx"
ARCHIVE = "https://www.sec.gov/Archives/"
MIN_VALUE = 10_000
EARNINGS_ITEM = "Results of Operations and Financial Condition"
PRESS_CHARS = 6000
STAKE_FORMS = ("SC 13D", "SCHEDULE 13D")  # EDGAR's old and new name for the same form
LATE_FORMS = ("NT 10-K", "NT 10-Q")
NOTICE_COLUMNS = ["accession", "accepted", "type", "kind", "cik", "by"]


def _root(settings: dict, name: str) -> Path:
    p = Path(settings["data_dir"]) / "raw" / "reference" / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def parse_index(text: str) -> pd.DataFrame:
    """form.YYYYMMDD.idx: fixed-width columns after a dashed line."""
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines) if l.startswith("----")), None)
    rows = []
    for line in lines[(start or 0) + 1:]:
        m = re.match(r"^(\S+(?: \S+)?)\s{2,}(.+?)\s{2,}(\d+)\s+(\d{8}|\d{4}-\d{2}-\d{2})\s+(edgar/\S+)\s*$", line)
        if m:
            rows.append({"form": m.group(1).strip(), "company": m.group(2).strip(), "cik": m.group(3),
                         "date": m.group(4), "filename": m.group(5)})
    return pd.DataFrame(rows, columns=["form", "company", "cik", "date", "filename"]).drop_duplicates("filename")


def header(text: str) -> dict:
    head = text.split("</SEC-HEADER>")[0]
    acc = re.search(r"<ACCEPTANCE-DATETIME>(\d{14})", head)
    num = re.search(r"ACCESSION NUMBER:\s*(\S+)", head)
    typ = re.search(r"CONFORMED SUBMISSION TYPE:\s*(\S+)", head)
    items = re.findall(r"ITEM INFORMATION:\s*(.+)", head)
    return {"accepted": pd.to_datetime(acc.group(1), format="%Y%m%d%H%M%S") if acc else pd.NaT,
            "accession": num.group(1) if num else "", "type": typ.group(1) if typ else "",
            "items": "; ".join(i.strip() for i in items)}


def _party(head: str, label: str) -> tuple[str, str]:
    """(SEC company id, name) of the first `label:` section of a filing header, or ("", "")."""
    m = re.search(rf"^{label}:\s*$(.*?)(?=^(?:SUBJECT COMPANY|FILED BY|FILER|ISSUER|REPORTING-OWNER):|\Z)", head,
                  re.DOTALL | re.MULTILINE)
    if not m:
        return "", ""
    cik = re.search(r"CENTRAL INDEX KEY:\s*(\d+)", m.group(1))
    name = re.search(r"COMPANY CONFORMED NAME:\s*(.+)", m.group(1))
    return (cik.group(1).lstrip("0") if cik else ""), (name.group(1).strip() if name else "")


def parse_notice(text: str) -> dict | None:
    """A first Schedule 13D or a late-filing notice: acceptance time and the company it's about.
    A 13D is filed by the holder about another company, so the company comes from the header's
    SUBJECT COMPANY section, and `by` names the holder."""
    h = header(text)
    head = text.split("</SEC-HEADER>")[0]
    form = re.search(r"CONFORMED SUBMISSION TYPE:\s*(.+)", head)
    form = form.group(1).strip() if form else ""
    if form in STAKE_FORMS:
        cik, _ = _party(head, "SUBJECT COMPANY")
        return {"accession": h["accession"], "accepted": h["accepted"], "type": form, "kind": "13D", "cik": cik,
                "by": _party(head, "FILED BY")[1]}
    if form in LATE_FORMS:
        return {"accession": h["accession"], "accepted": h["accepted"], "type": form, "kind": "NT",
                "cik": _party(head, "FILER")[0], "by": ""}
    return None


def _flag(el, path: str) -> bool:
    v = el.findtext(path)
    return str(v).strip().lower() in ("1", "true") if v is not None else False


def parse_form4(text: str) -> list[dict]:
    """Officer/director open-market purchases in one Form 4, with the filing's acceptance time."""
    h = header(text)
    m = re.search(r"<XML>\s*(.*?)\s*</XML>", text, re.DOTALL)
    if not m:
        return []
    try:
        doc = ET.fromstring(m.group(1).strip())
    except ET.ParseError:
        return []
    if (doc.findtext("documentType") or "").strip() != "4":
        return []
    owners = []
    for o in doc.findall("reportingOwner"):
        rel = o.find("reportingOwnerRelationship")
        if rel is not None and (_flag(rel, "isDirector") or _flag(rel, "isOfficer")):
            owners.append((o.findtext("reportingOwnerId/rptOwnerCik") or "").strip().lstrip("0"))
    if not owners:
        return []
    total, shares = 0.0, 0.0
    for t in doc.findall("nonDerivativeTable/nonDerivativeTransaction"):
        code = (t.findtext("transactionCoding/transactionCode") or "").strip().upper()
        ad = (t.findtext("transactionAmounts/transactionAcquiredDisposedCode/value") or "").strip().upper()
        try:
            sh = float(t.findtext("transactionAmounts/transactionShares/value") or "nan")
            px = float(t.findtext("transactionAmounts/transactionPricePerShare/value") or "nan")
        except ValueError:
            continue
        if code == "P" and ad == "A" and sh == sh and px == px:
            total += sh * px
            shares += sh
    if total < MIN_VALUE:
        return []
    return [{"accession": h["accession"], "accepted": h["accepted"], "owner": sorted(owners)[0],  # joint filing: once
             "cik": (doc.findtext("issuer/issuerCik") or "").strip().lstrip("0"),
             "ticker": (doc.findtext("issuer/issuerTradingSymbol") or "").strip().upper().replace(".", "-"),
             "shares": shares, "value": total}]


def _strip_html(s: str) -> str:
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def parse_8k(text: str) -> dict:
    """Acceptance time, items and (for Item 2.02) the press release text."""
    h = header(text)
    out = {**h, "earnings": EARNINGS_ITEM.lower() in h["items"].lower(), "press": ""}
    if out["earnings"]:
        for doc in re.findall(r"<DOCUMENT>(.*?)</DOCUMENT>", text, re.DOTALL):
            typ = re.search(r"<TYPE>\s*(\S+)", doc)
            if typ and typ.group(1).upper().startswith("EX-99"):
                body = re.search(r"<TEXT>(.*?)</TEXT>", doc, re.DOTALL)
                out["press"] = _strip_html(body.group(1) if body else doc)[:PRESS_CHARS]
                break
    return out


def fetch_day(settings: dict, day: str | None = None) -> dict:
    """Read one day's index (default: today in New York) and every new Form 4 and 8-K in it."""
    from analyst.data.xbrl import sec_current_map

    agent = (settings.get("sec") or {}).get("user_agent", "").strip()
    if not agent or "@" not in agent:
        raise SystemExit("Set sec.user_agent in config/settings.yaml to your name and email (the SEC requires it).")
    d = pd.Timestamp(day) if day else pd.Timestamp.now(tz="America/New_York").tz_localize(None).normalize()
    headers = {"User-Agent": agent, "Accept-Encoding": "gzip, deflate"}
    session, limiter = requests.Session(), http.RateLimiter(480)
    r = http.get(session, INDEX_URL.format(y=d.year, q=(d.month - 1) // 3 + 1, d=f"{d:%Y%m%d}"),
                 headers=headers, limiter=limiter, quiet=True)
    if r.status_code == 404:
        print(f"No EDGAR index for {d.date()} yet (it appears late in the evening; weekends and holidays have none).")
        return {}
    http.check(r)
    idx = parse_index(r.text)
    idx = idx[idx["form"].isin(["4", "8-K", *STAKE_FORMS, *LATE_FORMS])]
    print(f"EDGAR {d.date()}: {(idx['form'] == '4').sum():,} Form 4s, {(idx['form'] == '8-K').sum():,} 8-Ks, "
          f"{idx['form'].isin(STAKE_FORMS).sum():,} first 13Ds and {idx['form'].isin(LATE_FORMS).sum():,} late-filing "
          f"notices to read...")
    tick = sec_current_map(settings)
    by_cik = {}
    for t, c in tick.items():
        by_cik.setdefault(c, t)
    from analyst.data import insiders_live

    buys, eights, notices, tx, unread = [], [], [], [], 0
    for i, row in enumerate(idx.itertuples(), 1):
        resp = http.get(session, ARCHIVE + row.filename, headers=headers, limiter=limiter, quiet=True)
        if resp.status_code != 200:
            unread += row.form == "4"
            continue
        if row.form == "4":
            buys += parse_form4(resp.text)
            tx += insiders_live.parse(resp.text, insiders_live.listed_day(row.date, d))  # one row per transaction, for the model
        elif row.form != "8-K":
            n = parse_notice(resp.text)
            if n:
                notices.append(n)
        else:
            e = parse_8k(resp.text)
            e["cik"] = row.cik.lstrip("0")
            eights.append(e)
        if i % 500 == 0:
            print(f"  {i:,}/{len(idx):,}")
    b = pd.DataFrame(buys, columns=["accession", "accepted", "owner", "cik", "ticker", "shares", "value"])
    b["ticker"] = [by_cik.get(c, t) for c, t in zip(b["cik"], b["ticker"])]  # today's ticker for the company
    e = pd.DataFrame(eights, columns=["accession", "accepted", "type", "items", "earnings", "press", "cik"])
    e["ticker"] = e["cik"].map(by_cik).fillna("")
    n = pd.DataFrame(notices, columns=NOTICE_COLUMNS)
    n["ticker"] = n["cik"].map(by_cik).fillna("")
    stamp = f"{d:%Y-%m-%d}"
    if unread <= insiders_live.MAX_FAILED * max(1, int((idx["form"] == "4").sum())):  # only a completely read day
        insiders_live.save_day(settings, d, tx)
        insiders_live.merge(settings)
    n.to_parquet(_root(settings, "notices_live") / f"{stamp}.parquet", index=False)
    b.to_parquet(_root(settings, "form4_live") / f"{stamp}.parquet", index=False)
    e.drop(columns="press").to_parquet(_root(settings, "filings_8k_live") / f"{stamp}.parquet", index=False)
    press = e[e["earnings"] & (e["press"] != "") & (e["ticker"] != "")]
    pdir = Path(settings["data_dir"]) / "news" / "press"
    pdir.mkdir(parents=True, exist_ok=True)
    press[["accession", "accepted", "ticker", "cik", "press"]].to_parquet(pdir / f"{stamp}.parquet", index=False)
    print(f"Stored {len(b):,} insider purchases, {len(e):,} 8-Ks ({int(e['earnings'].sum()):,} earnings, "
          f"{len(press):,} press releases to score), {int((n['kind'] == '13D').sum()):,} first 13Ds and "
          f"{int((n['kind'] == 'NT').sum()):,} late-filing notices.")
    return {"form4": len(b), "8k": len(e), "press": len(press), "notices": len(n)}


def fetch_recent(settings: dict, days: int = 5) -> None:
    """Today plus any of the last `days` weekdays not stored yet (the index appears late in the
    evening, so a night that ran too early is picked up the next night)."""
    today = pd.Timestamp.now(tz="America/New_York").tz_localize(None).normalize()
    have = {f.stem for f in _root(settings, "filings_8k_live").glob("*.parquet")}
    for d in pd.bdate_range(end=today, periods=days):
        if f"{d:%Y-%m-%d}" not in have:
            fetch_day(settings, str(d.date()))


def _load(folder: Path) -> pd.DataFrame | None:
    files = sorted(folder.glob("*.parquet"))
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True) if files else None


def load_form4(settings: dict) -> pd.DataFrame | None:
    df = _load(_root(settings, "form4_live"))
    return None if df is None else df.drop_duplicates("accession")


def load_8k(settings: dict) -> pd.DataFrame | None:
    df = _load(_root(settings, "filings_8k_live"))
    return None if df is None else df.drop_duplicates("accession")


def load_notices(settings: dict) -> pd.DataFrame | None:
    df = _load(_root(settings, "notices_live"))
    return None if df is None else df.drop_duplicates("accession")


def load_press(settings: dict) -> pd.DataFrame | None:
    folder = Path(settings["data_dir"]) / "news" / "press"
    df = _load(folder) if folder.exists() else None
    return None if df is None else df.drop_duplicates("accession")
