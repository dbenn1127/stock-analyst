"""Shuffled price histories: same moves, order scrambled, for the permutation tests.

Each day is split into its overnight gap (open vs the previous close) and its day shape (high,
low and close relative to the open). The days inside a region are re-ordered and the prices
rebuilt from the day before the region. Every instrument gets the same re-ordering, so the
instruments still move together the way they really did on each day. The total move over the
region is unchanged (the same returns, added in another order), so a strategy that merely holds
through a rising market scores the same on real and shuffled data. Only timing skill survives.

Three modes:
* "vol" (default): single days are shuffled, gaps and day shapes separately as in the article,
  but each day is rescaled to the typical size of moves at the place it lands. Calm and stormy
  spells therefore stay where they really were (volatility clustering is real but is not an
  edge, the testing lead's point), while the ORDER of ups and downs is destroyed at every
  horizon, including one day.
* "block": runs of consecutive days (random lengths averaging `block`) are moved whole. Also
  keeps volatility clustering, but it keeps every pattern shorter than a run too, so it cannot
  detect a short-term edge (tests/test_factory.py shows planted 1-day momentum is invisible to
  it). Use only for strategies that hold for months.
* "plain": the article's method as written, no rescaling.
"""
from __future__ import annotations

import numpy as np

from analyst.factory.rules import Bars


def _block_order(n: int, block: float, rng: np.random.Generator) -> np.ndarray:
    starts = [0]
    while True:
        nxt = starts[-1] + int(rng.geometric(1.0 / block))
        if nxt >= n:
            break
        starts.append(nxt)
    bounds = list(zip(starts, starts[1:] + [n]))
    order = rng.permutation(len(bounds))
    return np.concatenate([np.arange(*bounds[k]) for k in order])


def _local_vol(move: np.ndarray, window: int) -> np.ndarray:
    """How big moves typically were around each day: centred average of |move|, per instrument."""
    import pandas as pd

    a = pd.DataFrame(np.abs(move))
    roll = a.rolling(window, center=True, min_periods=max(3, window // 4))
    # leave the day itself out, or a big day would shrink itself when it is moved
    v = ((roll.sum() - a) / (roll.count() - 1)).to_numpy()
    return np.maximum(v, np.nanmedian(v, axis=0) * 0.05 + 1e-8)


def permute(bars: Bars, start: int, end: int, rng: np.random.Generator, mode: str = "vol",
            block: float = 20, vol_window: int = 21) -> Bars:
    """A copy of `bars` with days [start, end) shuffled. Days before `start` are untouched;
    days from `end` on keep their own moves, re-anchored to the shuffled path."""
    start = max(start, 1)
    lo, lh, ll, lc = (np.log(a) for a in (bars.o, bars.h, bars.l, bars.c))
    gap = lo[1:] - lc[:-1]                 # gap[t-1] belongs to day t
    shape = np.stack([lh - lo, ll - lo, lc - lo])[:, 1:]
    n = end - start
    idx = np.arange(start - 1, end - 1)    # positions of days start..end-1 in gap/shape
    if mode == "block":
        order = gap_order = _block_order(n, block, rng)
    else:
        order, gap_order = rng.permutation(n), rng.permutation(n)
    real_total = (gap[idx] + shape[2][idx]).sum(axis=0)
    new_gap, new_shape = gap[idx[gap_order]], shape[:, idx[order]]
    if mode == "vol":
        vol = _local_vol(gap + shape[2], vol_window)[idx]
        new_gap = new_gap * (vol / vol[gap_order])
        new_shape = new_shape * (vol / vol[order])[None]
        # same overall bumpiness as the real history (rescaling by a noisy estimate shifts it a little)
        real_move = gap[idx] + shape[2][idx]
        k = real_move.std(axis=0) / np.maximum((new_gap + new_shape[2]).std(axis=0), 1e-12)
        new_gap, new_shape = new_gap * k, new_shape * k[None]
        # same total move over the region as the real history, so drift is not a source of "skill"
        new_gap = new_gap + (real_total - (new_gap + new_shape[2]).sum(axis=0)) / n
    gap = gap.copy()
    shape = shape.copy()
    gap[idx] = new_gap
    shape[:, idx] = new_shape
    # rebuild from the first day's close
    step = gap + shape[2]                  # close-to-close log move of each day
    new_c = np.vstack([lc[:1], lc[:1] + np.cumsum(step, axis=0)])
    new_o = np.vstack([lo[:1], new_c[:-1] + gap])
    new_h = np.vstack([lh[:1], new_o[1:] + shape[0]])
    new_l = np.vstack([ll[:1], new_o[1:] + shape[1]])
    return bars.replace_prices(*(np.exp(a) for a in (new_o, new_h, new_l, new_c)))
