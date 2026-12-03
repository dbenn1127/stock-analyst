"""What the system predicts: forward excess return over the holding period.

Entry is the next day's open (a signal on today's close can't trade at today's close).
Exit is the close `horizon` days later. If a stock delists inside the window, the exit
is its last traded price, cut by a penalty when it left in distress (see `delisting:` in
the settings), so collapses count as the losses shareholders actually took.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from analyst import store


@dataclass
class Labels:
    fwd: pd.DataFrame        # raw forward return
    bench: pd.Series         # benchmark forward return, same window
    excess: pd.DataFrame     # fwd - bench
    cost: pd.DataFrame       # round-trip cost as a fraction (0.0025 = 25 bps)
    horizon: int


def _cost_frame(panel) -> pd.DataFrame:
    adv = panel.avg_dollar_volume
    cost = pd.DataFrame(np.float32(np.nan), index=adv.index, columns=adv.columns, dtype="float32")
    for threshold, bps in sorted(panel.settings["costs"]["buckets"], key=lambda b: -b[0]):
        cost = cost.where(cost.notna() | ~(adv >= threshold), bps / 1e4)
    return cost


def compute_labels(panel) -> Labels:
    s = panel.settings
    h = int(s["labels"]["horizon"])
    bench_name = s["labels"]["benchmark"]
    key = store.stable_hash("labels-v4", panel.version, h, bench_name, s["universe"])[:12]
    root = Path(s["cache_dir"]) / "labels" / key
    fwd = store.load(root / "fwd")
    bench = store.load(root / "bench")
    if fwd is None or bench is None:
        entry = panel.open.shift(-1)
        exit_ = panel.exit_prices().shift(-h)
        fwd = exit_ / entry - 1
        fwd = fwd.where(panel.close.notna()).astype("float32")  # only label days the stock actually traded
        if bench_name == "universe":
            bench = fwd.where(panel.benchmark_members).mean(axis=1)
        else:
            if bench_name not in fwd.columns:
                raise SystemExit(f"Benchmark ticker {bench_name} is not in the data.")
            bench = fwd[bench_name]
        store.save(fwd, root / "fwd")
        store.save(bench, root / "bench")
    fwd.index = pd.DatetimeIndex(fwd.index)
    bench.index = pd.DatetimeIndex(bench.index)
    excess = fwd.sub(bench, axis=0)
    return Labels(fwd=fwd, bench=bench, excess=excess, cost=_cost_frame(panel), horizon=h)
