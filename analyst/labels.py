"""What the system predicts: forward excess return over the holding period.

Entry is the next day's open (a signal on today's close can't trade at today's close).
Exit is the close `horizon` days later. If a stock delists inside the window, the exit
is its last traded price, cut by a penalty when it left in distress (see `delisting:` in
the settings), so collapses count as the losses shareholders actually took.

Windows that span a flagged data break (a 10x jump that didn't reverse) aren't used.
For testing, each day's returns are winsorized: the most extreme 0.5% at each end are
pulled in to the 0.5% and 99.5% marks, so one freak value can't swing an average.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from analyst import store


@dataclass
class Labels:
    fwd: pd.DataFrame        # forward return (windows across data breaks removed)
    bench: pd.Series         # benchmark forward return, same window (from winsorized returns)
    excess: pd.DataFrame     # winsorized forward return minus the benchmark
    cost: pd.DataFrame       # round-trip cost as a fraction (0.0025 = 25 bps)
    horizon: int


def _cost_frame(panel) -> pd.DataFrame:
    adv = panel.avg_dollar_volume
    cost = pd.DataFrame(np.float32(np.nan), index=adv.index, columns=adv.columns, dtype="float32")
    for threshold, bps in sorted(panel.settings["costs"]["buckets"], key=lambda b: -b[0]):
        cost = cost.where(cost.notna() | ~(adv >= threshold), bps / 1e4)
    return cost


def _drop_break_windows(fwd: pd.DataFrame, breaks: pd.DataFrame | None, h: int) -> pd.DataFrame:
    if breaks is None:
        return fwd
    b = breaks.reindex_like(fwd).fillna(False).to_numpy()
    cs = np.cumsum(b, axis=0, dtype=np.int32)
    n = len(cs)
    ahead = np.empty_like(cs)
    end = np.minimum(np.arange(n) + h, n - 1)
    ahead[:] = cs[end] - cs  # breaks on days t+1 .. t+h
    return fwd.where(ahead == 0)


def _winsorize(fwd: pd.DataFrame, members: pd.DataFrame, tail: float, chunk: int = 256) -> pd.DataFrame:
    vals = fwd.to_numpy(dtype="float32")
    inside = members.to_numpy()
    out = np.empty_like(vals)
    for r0 in range(0, len(vals), chunk):
        block = vals[r0:r0 + chunk]
        pick = np.where(inside[r0:r0 + chunk], block, np.nan)
        with np.errstate(all="ignore"), __import__("warnings").catch_warnings():
            __import__("warnings").simplefilter("ignore", RuntimeWarning)
            lo, hi = np.nanquantile(pick, [tail, 1 - tail], axis=1)
        out[r0:r0 + chunk] = np.clip(block, lo[:, None], hi[:, None])
    return pd.DataFrame(out, index=fwd.index, columns=fwd.columns)


def compute_labels(panel) -> Labels:
    s = panel.settings
    h = int(s["labels"]["horizon"])
    tail = float(s["labels"].get("winsorize", 0.005))
    bench_name = s["labels"]["benchmark"]
    key = store.stable_hash("labels-v5", panel.version, h, bench_name, s["universe"], tail)[:12]
    root = Path(s["cache_dir"]) / "labels" / key
    fwd, bench, excess = (store.load(root / n) for n in ("fwd", "bench", "excess"))
    if fwd is None or bench is None or excess is None:
        entry = panel.open.shift(-1)
        exit_ = panel.exit_prices().shift(-h)
        fwd = exit_ / entry - 1
        del entry, exit_
        fwd = fwd.where(panel.close.notna()).astype("float32")  # only label days the stock actually traded
        fwd = _drop_break_windows(fwd, panel.breaks, h).astype("float32")
        wins = _winsorize(fwd, panel.universe, tail) if tail > 0 else fwd
        if bench_name == "universe":
            bench = wins.where(panel.benchmark_members).mean(axis=1).astype("float64")
        else:
            if bench_name not in fwd.columns:
                raise SystemExit(f"Benchmark ticker {bench_name} is not in the data.")
            bench = fwd[bench_name].astype("float64")
        excess = wins.sub(bench.astype("float32"), axis=0).astype("float32")
        del wins
        for name, obj in (("fwd", fwd), ("bench", bench), ("excess", excess)):
            store.save(obj, root / name)
        store.prune(root.parent, lambda name: True, keep=2)
    for name in ("fwd", "bench", "excess"):
        store.touch(root / name)  # still in use
    for obj in (fwd, bench, excess):
        obj.index = pd.DatetimeIndex(obj.index)
    return Labels(fwd=fwd, bench=bench, excess=excess, cost=_cost_frame(panel), horizon=h)
