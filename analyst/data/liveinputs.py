"""Keeping the live model's inputs as fresh as the tested ones (R9-1 forward paper record).

In the test the model knew every insider filing, 8-K and financial statement filed up to the day
before. As the code stood, a live run would have read insider purchases months late (quarterly
tables only), and 8-Ks and financial statements only as of the last manual fetch. This module
refreshes the three before a forecast and says how fresh each input family is:

  SEC company list       the ticker -> company id list, fetched again (new listings get an id)
  insider filings        every weekday's Form 4s since the last quarterly table (insiders_live.py)
  8-K filings            each company's recent filings (filings.py)
  financial statements   the SEC's XBRL bulk file, downloaded again and re-read (xbrl.py)

Each step either finishes or counts as failed: an error, or more than 1 in 100 of its requests
unread. Stored files are replaced only when the new one is complete (`store.save`). The outcome of
the last run of each step is kept in data/raw/sec/refresh_status.json.

The latest date of each source, after the refresh:

  prices                 the last price day
  insider filings        the last filing day with unbroken coverage (tables, then nightly files)
  8-K filings            the day of the last complete refresh, or the newest stored filing if earlier
  financial statements   the same

A family is as fresh as the oldest of its sources. More than 5 trading days behind the decision
day, or a step that failed that night, makes the night "inputs stale": no forecast is made from it.

No key is needed for any of this. The SEC asks only for a name and email in the request header,
read from sec.user_agent in the local config/settings.yaml. Prices use the key in ~/.bashrc as always.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pandas as pd

from analyst import store
from analyst.data import insiders, insiders_live

STALE_AFTER = 5  # trading days behind the decision day
COMPANIES, INSIDER, EIGHT_K, FINANCIALS, PRICES = ("SEC company list", "insider filings", "8-K filings",
                                                   "financial statements", "prices")
STEPS = (COMPANIES, INSIDER, EIGHT_K, FINANCIALS)
SOURCES = {"insider": (INSIDER,), "filings": (EIGHT_K,), "fundamental": (FINANCIALS, PRICES), "price": (PRICES,),
           "market": (PRICES,), "sector": (PRICES, FINANCIALS), "dividend": (PRICES,)}


class RefreshFailed(RuntimeError):
    pass


def _status_path(settings: dict) -> Path:
    return Path(settings["data_dir"]) / "raw" / "sec" / "refresh_status.json"


def status(settings: dict) -> dict:
    p = _status_path(settings)
    try:
        return json.loads(p.read_text()) if p.exists() else {}
    except ValueError:
        return {}


def _record(settings: dict, step: str, entry: dict) -> None:
    p = _status_path(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    all_ = {**status(settings), step: entry}
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(all_, indent=1))
    os.replace(tmp, p)


def _companies(settings: dict) -> str:
    from analyst.data import xbrl

    return f"{len(xbrl.sec_current_map(settings, refresh=True)):,} tickers"


def _insiders(settings: dict) -> str:
    got = insiders_live.fill(settings)
    return f"complete through {got['latest'].date()}"


def _eight_k(settings: dict) -> str:
    from analyst.data import filings

    out = filings.fetch(settings)
    n, failed = int(out.attrs.get("companies", 0)), int(out.attrs.get("failed", 0))
    if failed > insiders_live.MAX_FAILED * max(1, n):
        raise RefreshFailed(f"{failed:,} of {n:,} companies could not be read")
    return f"{n:,} companies" + (f", {failed:,} unread" if failed else "")


def _financials(settings: dict) -> str:
    from analyst.data import xbrl

    return f"{len(xbrl.fetch(settings, refresh=True)):,} rows"


RUN = {COMPANIES: _companies, INSIDER: _insiders, EIGHT_K: _eight_k, FINANCIALS: _financials}


def refresh(settings: dict, steps=STEPS) -> dict:
    """Run each step, keep going when one fails, and return (and store) each one's outcome:
    ok, error, minutes and when it finished (New York time)."""
    out = {}
    for step in steps:
        t0 = time.time()
        print(f"\n--- {step} ---", flush=True)
        try:
            note, error = RUN[step](settings), ""
        except KeyboardInterrupt:
            raise
        except (Exception, SystemExit) as e:  # a failed step marks the night stale; the others still run
            note, error = "", f"{type(e).__name__}: {e}"[:300]
        entry = {"ok": not error, "error": error, "note": note, "minutes": round((time.time() - t0) / 60, 1),
                 "finished": f"{pd.Timestamp.now(tz='America/New_York').tz_localize(None):%Y-%m-%d %H:%M}"}
        _record(settings, step, entry)
        out[step] = entry
        print(f"{step}: " + (f"done, {note}" if not error else f"FAILED ({error})") + f" ({entry['minutes']:.0f} min)",
              flush=True)
    return out


def _completed(settings: dict, step: str) -> pd.Timestamp | None:
    entry = status(settings).get(step) or {}
    return pd.Timestamp(entry["finished"]).normalize() if entry.get("ok") and entry.get("finished") else None


def _newest(df: pd.DataFrame | None, col: str) -> pd.Timestamp | None:
    if df is None or not len(df) or col not in df:
        return None
    d = pd.to_datetime(df[col], errors="coerce").max()
    return None if pd.isna(d) else pd.Timestamp(d).normalize()


def _older(a, b):
    return None if a is None or b is None else min(a, b)


def latest_dates(settings: dict, last_price_day) -> dict:
    """Each source's latest date (None when it has never been refreshed completely)."""
    from analyst.data import filings, xbrl

    tables = store.load(insiders._path(settings))
    return {PRICES: pd.Timestamp(last_price_day).normalize(),
            INSIDER: insiders_live.latest(settings, tables),
            EIGHT_K: _older(_completed(settings, EIGHT_K), _newest(filings.load_8k(settings), "filing_date")),
            FINANCIALS: _older(_completed(settings, FINANCIALS), _newest(xbrl.load(settings), "filed"))}


def tables_end(settings: dict) -> pd.Timestamp | None:
    """The last day the quarterly insider tables cover; nightly rows feed the days after it."""
    tables = store.load(insiders._path(settings))
    return None if tables is None or not len(tables) else insiders_live.cut(tables)


def freshness(latest: dict, dates: pd.DatetimeIndex, day, outcome: dict | None = None) -> dict:
    """Per input family on decision day `day`: its latest date, how many trading days behind that is,
    and whether it is stale (more than STALE_AFTER behind, never refreshed, or a source's refresh
    failed tonight per `outcome`, the result of `refresh`). Also the overall reading and reasons."""
    day = pd.Timestamp(day).normalize()
    failed = {s for s, e in (outcome or {}).items() if not e.get("ok")}
    fams, reasons = {}, []
    for fam, sources in SOURCES.items():
        ds = [latest.get(s) for s in sources]
        at = None if any(d is None for d in ds) else min(ds)
        behind = None if at is None else max(0, int(dates.searchsorted(day, side="right") - dates.searchsorted(at, side="right")))
        broke = sorted(failed & set(sources)) + ([COMPANIES] if COMPANIES in failed and fam in ("insider", "filings",
                                                                                               "fundamental", "sector") else [])
        stale = at is None or behind > STALE_AFTER or bool(broke)
        fams[fam] = {"latest": None if at is None else f"{at:%Y-%m-%d}", "behind": behind, "stale": stale}
        if stale:
            reasons.append(f"{fam}: " + ("its refresh failed tonight (" + ", ".join(broke) + ")" if broke else
                                         "never refreshed completely" if at is None else
                                         f"{behind} trading days behind (latest {at:%Y-%m-%d})"))
    return {"stale": bool(reasons), "reasons": reasons, "families": fams}


def describe(fresh: dict) -> str:
    lines = ["| input family | latest date | trading days behind | |", "| --- | --- | --- | --- |"]
    for fam, f in fresh["families"].items():
        lines.append(f"| {fam} | {f['latest'] or 'none'} | {'' if f['behind'] is None else f['behind']} | "
                     f"{'STALE' if f['stale'] else 'fresh'} |")
    lines.append("")
    lines.append("**Inputs stale: no forecast would be made tonight.** " + "; ".join(fresh["reasons"]) if fresh["stale"]
                 else f"All input families are within {STALE_AFTER} trading days of the last price day.")
    return "\n".join(lines)


def run(settings: dict, fill: bool = False, insiders_only: bool = False) -> dict:
    """`python -m analyst refresh-inputs`: the one-time insider fill (`fill`), the nightly Form 4
    top-up (`insiders_only`), or the full refresh a decision night needs, then each family's date."""
    if settings.get("source") == "synthetic":
        print("Made-up data has no SEC inputs to refresh. On real data this fetches insider filings, 8-Ks and "
              "financial statements from the SEC (no key needed).")
        return {"skipped": True}
    if fill:
        from analyst.data import http

        t0 = time.time()
        try:
            got = insiders_live.fill(settings, overlap=True)
        except (insiders_live.Incomplete, http.RequestFailed) as e:
            raise SystemExit(f"The fill stopped: {e}. The days read so far are kept; run the same command again "
                             "to carry on from here.") from None
        print(f"Fill done in {(time.time() - t0) / 60:.0f} min. Next: python -m analyst insider-check")
        return {"fill": got}
    outcome = refresh(settings, (INSIDER,) if insiders_only else STEPS)
    from analyst.data.panel import load_panel

    panel = load_panel(settings, verbose=False)
    fresh = freshness(latest_dates(settings, panel.dates[-1]), panel.dates, panel.dates[-1], outcome)
    end = tables_end(settings)
    print(f"\nInputs as of the last price day, {panel.dates[-1].date()} (quarterly insider tables end "
          f"{'never fetched' if end is None else end.date()}; nightly filings feed the days after):\n")
    print(describe(fresh))
    print("\nMinutes: " + ", ".join(f"{s} {e['minutes']:.0f}" for s, e in outcome.items()))
    return {"outcome": outcome, "freshness": fresh}
