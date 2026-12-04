"""One command for the morning: the free diagnostics the testing lead has cleared, in order,
stopping at the first error, with one combined report to paste back.

    ./morning.sh                    # git pull, then this
    python -m analyst morning       # this alone

Steps (none spends a test: nothing is logged, no run, portfolio or holdout):
1. news-probe: how far back EODHD news goes (R7-1), about 1,800 API calls, 5-10 min
2. fetch-filings: 8-K dates, only if not downloaded yet, 10-20 min
3. fetch-insiders: SEC Form 4 purchases (R8-1), about 80 quarterly zips (1-2 GB), 20-40 min
   the first time, a minute after that
4. neutral insider_cluster --matched --se-only: the R8-1 noise level, mean hidden, 5-10 min
5. fetch-xbrl: company financials as first filed (R8-2 data, no test), 1-1.5 GB, 30-60 min
   the first time, then a coverage table by year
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
    from analyst.data import filings, insiders, newsprobe, xbrl

    def need_filings():
        if filings.load_8k(settings) is not None:
            print("Already downloaded; skipped.")
            return {"skipped": True}
        return {"filings": len(filings.fetch(settings))}

    def insider_se():
        out = neutral.run(settings, "insider_cluster", horizon=21, se_only=True, matched=True)
        return out

    return [("R7-1 news depth probe", lambda: newsprobe.run(settings)["summary"]),
            ("8-K filings", need_filings),
            ("SEC insider purchases", lambda: {"purchases": len(insiders.fetch(settings))}),
            ("R8-1 noise level (SE only)", insider_se),
            ("SEC XBRL financials (data only)", lambda: (xbrl.fetch(settings), xbrl.coverage(settings)))]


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
