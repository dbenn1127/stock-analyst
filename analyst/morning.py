"""One command for the morning: the free diagnostics the testing lead has cleared, in order,
stopping at the first error, with one combined report to paste back.

    ./morning.sh                    # git pull, then this
    python -m analyst morning       # this alone

Steps (none spends a test: nothing is logged, no run, portfolio or holdout):
1. listing check: universe members on non-US exchanges or in non-USD currencies, 4 API calls, 2-5 min
2. 8-K timing: acceptance hours in Eastern time (EDGAR stamps are UTC), from the stored data, 1 min
3. insider dates: purchases dropped for impossible transaction dates, from the stored data, 1 min
4. neutral insider_cluster:min_insiders=1 --matched --se-only: the R8-1b noise level, mean hidden, 5-10 min
5. fetch-xbrl and fetch-filings run only if their data is missing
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
    from analyst import neutral
    from analyst.data import filings, insiders, listingcheck, xbrl

    def need_filings():
        f = filings.load_8k(settings)
        if f is None:
            f = filings.fetch(settings)
        else:
            filings._report(f, {}, None)
        return {"filings": len(f)}

    def insider_dates():
        raw = insiders.store.load(insiders._path(settings))
        if raw is None:
            return {"purchases": len(insiders.fetch(settings))}
        bad = insiders.bad_dates(raw)
        kept = raw[~bad]
        print(f"Stored purchases: {len(raw):,}. Dropped at load for impossible transaction dates (after the "
              f"filing date, or more than 2 years before it): {int(bad.sum()):,} ({bad.mean():.2%}).")
        print(f"Transaction dates now run {kept['trans_date'].min():%Y-%m} to {kept['trans_date'].max():%Y-%m}; "
              f"filing dates {kept['filing_date'].min():%Y-%m} to {kept['filing_date'].max():%Y-%m}.")
        return {"dropped": int(bad.sum())}

    def need_xbrl():
        if xbrl.load(settings) is not None:
            print("Already downloaded; skipped.")
            return {"skipped": True}
        return xbrl.fetch(settings), xbrl.coverage(settings)

    return [("Listing check (non-US names in the universe)", lambda: listingcheck.run(settings)),
            ("8-K timing in Eastern time", need_filings),
            ("Insider transaction dates", insider_dates),
            ("R8-1b noise level (SE only)",
             lambda: neutral.run(settings, "insider_cluster:min_insiders=1", horizon=21, se_only=True, matched=True)),
            ("SEC XBRL financials (only if missing)", need_xbrl)]


def run(settings: dict) -> Path:
    folder = Path(settings["runs_dir"]) / "morning"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{datetime.now():%Y%m%d-%H%M}.md"
    lines = [f"# Morning run {datetime.now():%Y-%m-%d %H:%M}", ""]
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
        lines += [f"## {name}", "", "```", buf.getvalue().strip()[-20000:], "```", ""]
        path.write_text("\n".join(lines))
        if not ok:
            break
    lines[2:2] = ["## Summary", "", *summary, "", "Stopped at the first error." if not ok else "All steps finished.", ""]
    path.write_text("\n".join(lines))
    print("\n" + "\n".join(summary))
    print(f"\nPaste this file back: {path}")
    return path
