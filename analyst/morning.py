"""One command for the morning: the free diagnostics the testing lead has cleared, in order,
stopping at the first error, with one combined report to paste back.

    ./morning.sh                    # git pull, then this
    python -m analyst morning       # this alone

Steps (none spends a test: nothing is logged, no run, portfolio or holdout):
1. listing check: universe members on non-US exchanges or in non-USD currencies, 4 API calls, 2-5 min
   (the first run after a dollar-volume change rebuilds the price panel first),
   then the volume check: the level tests, the specially treated tickers, old against new by year
   and the timelines of the raw numbers, 2-5 min
2. insiders: re-read the downloaded SEC files once to store officer/director roles (5-15 min, no
   download), then the count of purchases dropped for impossible transaction dates
3. 8-Ks: fetched once more so delisted and renamed companies are covered too (matched through the
   symbols on insider filings; 15-30 min at 8 requests a second), then the acceptance hours in
   Eastern time
4. XBRL: re-read the downloaded SEC file once for the R9-1 fields (equity, net income, ROE,
   leverage, earnings surprise), 15-30 min, no download; then the coverage table
5. neutral insider_cluster:min_insiders=1 --matched --se-only: the R8-1b noise level, mean hidden,
   5-10 min. Purchases are matched by SEC company id, so delisted and renamed names are covered
6. wide --se-only: the R9-1 model's noise level, mean hidden. The first run computes about 38
   features (30-60 min); later runs read the cache
   Before it, a data-quality check: the style-neutral return gap between stocks matched to an SEC
   company and unmatched ones (not a model result). If that gap is outside +/-0.05% a period,
   the noise run takes unmatched stocks out of its rows by the plan's rule and says so
7. cache cleanup: deletes cache files not used in the last 5 days (old data versions)
"""
from __future__ import annotations

import contextlib
import io
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path


class _Tee(io.TextIOBase):
    def __init__(self, *streams):
        self.streams = streams

    def write(self, text):
        for s in self.streams:
            s.write(text)
        return len(text)

    def flush(self):
        for s in self.streams:
            s.flush()


def _steps(settings: dict) -> list[tuple[str, callable]]:
    from analyst import neutral, wide
    from analyst.data import filings, insiders, listingcheck, volumecheck, xbrl

    def need_filings():
        f = filings.load_8k(settings)
        current = set(xbrl.sec_current_map(settings)) if f is not None else set()
        covered = set(f.loc[f["form"] == "covered", "ticker"].astype(str)) if f is not None else set()
        if f is None or not (covered - current):  # only today's companies so far: add delisted ones
            print("Fetching 8-Ks for delisted and renamed companies too (matched through insider-filing symbols)...")
            f = filings.fetch(settings)
        else:
            filings._report(f, {}, None)
        return {"filings": len(f)}

    def insider_dates():
        raw = insiders.store.load(insiders._path(settings))
        if raw is None or "officer" not in raw:  # roles were added for R9-1: one re-read of the stored zips
            print("Re-reading the SEC insider files to store officer/director roles (no new download for "
                  "quarters already on disk)...")
            return {"purchases": len(insiders.fetch(settings))}
        bad = insiders.bad_dates(raw)
        kept = raw[~bad]
        print(f"Stored purchases: {len(raw):,}. Dropped at load for impossible transaction dates (after the "
              f"filing date, or more than 2 years before it): {int(bad.sum()):,} ({bad.mean():.2%}).")
        print(f"Transaction dates now run {kept['trans_date'].min():%Y-%m} to {kept['trans_date'].max():%Y-%m}; "
              f"filing dates {kept['filing_date'].min():%Y-%m} to {kept['filing_date'].max():%Y-%m}.")
        return {"dropped": int(bad.sum())}

    def cache_cleanup():
        from analyst import store

        n, freed = store.prune_unused(settings["cache_dir"], 5.0)
        print(f"Removed {n:,} cache files not used in the last 5 days, freed {freed / 1e9:.1f} GB. "
              "(Cache files belong to one data version; after the data changes the old ones are never read again.)")
        return {"removed": n}

    def need_xbrl():
        facts = xbrl.load(settings)
        if facts is not None and set(xbrl.FIELDS_V2) <= set(facts["field"].unique()):
            print("Already downloaded, with the R9-1 fields; skipped.")
            return {"skipped": True}
        del facts
        return xbrl.fetch(settings), xbrl.coverage(settings)

    return [("Listing check (non-US names in the universe)", lambda: listingcheck.run(settings)),
            ("Volume check (dollar volume: level tests, old against new, timelines)", lambda: volumecheck.run(settings)),
            ("Insider roles and transaction dates", insider_dates),
            ("8-K filings incl. delisted companies, Eastern time", need_filings),
            ("SEC XBRL financials (re-read once for the R9-1 fields)", need_xbrl),
            ("R8-1b noise level (SE only)",
             lambda: neutral.run(settings, "insider_cluster:min_insiders=1", horizon=21, se_only=True, matched=True)),
            ("Matched vs unmatched stocks (data-quality check)", lambda: wide.match_check(settings)),
            ("R9-1 wide model noise level (SE only)", lambda: wide.run(settings, se_only=True)),
            ("Cache cleanup", cache_cleanup)]


STEP_LIMIT = 400_000  # characters of one step's output kept in the report: far above any step today


def _whole(text: str, limit: int = STEP_LIMIT) -> str:
    """A step's output for the report. Every section is kept whole; only output beyond `limit` is
    cut, from the middle, and the report says so in capitals rather than dropping it silently."""
    if len(text) <= limit:
        return text
    half = limit // 2
    return (text[:half] + f"\n\n[... {len(text) - 2 * half:,} CHARACTERS CUT FROM THE MIDDLE OF THIS STEP: "
            "open the step's own report file, named at its end, for the rest ...]\n\n" + text[-half:])


def run(settings: dict) -> Path:
    folder = Path(settings["runs_dir"]) / "morning"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{datetime.now():%Y%m%d-%H%M}.md"
    import subprocess

    try:
        code = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=10,
                              cwd=settings.get("root")).stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        code = "unknown"
    lines = [f"# Morning run {datetime.now():%Y-%m-%d %H:%M}", "", f"Code version: {code}", ""]
    summary = []
    ok = True
    for name, step in _steps(settings):
        print(f"\n=== {name} ===", flush=True)
        buf = io.StringIO()
        t0 = time.time()
        try:
            with contextlib.redirect_stdout(_Tee(sys.stdout, buf)):
                step()
            mins = (time.time() - t0) / 60
            summary.append(f"- {name}: done in {mins:.0f} min")
        except (Exception, SystemExit) as e:  # stop at the first error, but keep what ran
            ok = False
            msg = str(e) if isinstance(e, SystemExit) else traceback.format_exc(limit=3)
            buf.write(f"\nERROR: {msg}\n")
            summary.append(f"- {name}: FAILED ({str(e)[:200]})")
        lines += [f"## {name}", "", "```", _whole(buf.getvalue().strip()), "```", ""]
        path.write_text("\n".join(lines))
        if not ok:
            break
    lines[4:4] = ["## Summary", "", *summary, "", "Stopped at the first error." if not ok else "All steps finished.", ""]
    path.write_text("\n".join(lines))
    print("\n" + "\n".join(summary))
    print(f"\nPaste this file back: {path}")
    return path
