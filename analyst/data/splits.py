"""Splits and dividends read from the vendor's two closes.

The vendor gives a raw close (the price as it traded) and a close adjusted for splits and dividends.
The ratio of the two steps on the day of a split (by the split ratio) and on the day of a dividend
(by a few percent), so both can be read from it without a separate table.

Two things are built on that:

- `dividend_drift`: how much later dividends have scaled a day's adjusted close down. Taking it
  out of adjusted close x volume gives dollar volume that later dividends don't move, with no split
  detection involved.
- `steps` / `later`: the split-like steps, used for the share count (analyst/data/xbrl.py) and
  printed by the volume check. Dollar volume does not depend on them.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SPLIT_MIN = 1.2       # a one-day step this big in adjusted/raw close is a split; smaller steps are dividends
ROUNDING = 5e-5       # the vendor keeps 4 decimals, so very small prices carry rounding noise
EVIDENCE_MIN = 1.9
WINDOW = 10           # trading days of volume compared before and after a split (printed, not used)


def _moves(close: np.ndarray, raw: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(the one-day change in log(adjusted/raw), the rounding noise it could carry, valid days)."""
    close, raw = np.asarray(close, dtype="float64"), np.asarray(raw, dtype="float64")
    with np.errstate(divide="ignore", invalid="ignore"):
        ok = np.isfinite(close) & np.isfinite(raw) & (close > 0) & (raw > 0)
        lf = pd.DataFrame(np.where(ok, np.log(close / raw), np.nan)).ffill().to_numpy()
        noise = pd.DataFrame(np.where(ok, ROUNDING / close + ROUNDING / raw, np.nan)).ffill().to_numpy()
    lf, noise = lf.reshape(close.shape), noise.reshape(close.shape)
    d = np.zeros_like(lf)
    d[1:] = lf[1:] - lf[:-1]
    bound = np.zeros_like(lf)
    bound[1:] = noise[1:] + noise[:-1]
    with np.errstate(invalid="ignore"):
        real = ok & np.isfinite(d) & (np.abs(d) > 4 * bound)
    return np.where(real, d, 0.0), bound, ok


def steps(close: np.ndarray, raw: np.ndarray) -> np.ndarray:
    """Per day (rows) and ticker (columns): the log of the split-like step in adjusted/raw close that
    day, 0 on other days. +log N for a forward split (N new shares per old), -log N for a reverse
    split. Dividends move the ratio by a few percent and are left out, as is anything no bigger than
    the rounding noise of very small prices."""
    d, _, _ = _moves(close, raw)
    return np.where(np.abs(d) > np.log(SPLIT_MIN), d, 0.0)


def later(step: np.ndarray) -> np.ndarray:
    """Per day and ticker: the sum of every later step (the log of today's shares per share then)."""
    return step[::-1].cumsum(axis=0)[::-1] - step  # a step on the day itself is already in that day's bar


def dividend_drift(close: np.ndarray, raw: np.ndarray) -> np.ndarray:
    """Per day and ticker: the log of how much later dividends have scaled that day's adjusted close
    down (0 or more). These are the small steps in adjusted/raw close, 20% or less in a day."""
    d, _, _ = _moves(close, raw)
    return later(np.where(np.abs(d) <= np.log(SPLIT_MIN), d, 0.0))


def evidence(step: np.ndarray, volume: np.ndarray, window: int = WINDOW, min_size: float = EVIDENCE_MIN) -> pd.DataFrame:
    """One line per split of `min_size` or larger: how the vendor's share volume moved across it.
    `jump` is log(median volume in the `window` days from the split / the `window` days before). As
    traded, that equals the split's own log ratio (score 1); split-adjusted, it's about zero (score
    0). Trading really does change several-fold around reverse splits, so this is printed for the
    overall picture and never decides a ticker."""
    step = step.reshape(len(step), -1)
    volume = np.asarray(volume, dtype="float64").reshape(len(step), -1)
    out = []
    for k, j in zip(*np.nonzero(np.abs(step) >= np.log(min_size))):
        before, after = volume[max(0, k - window):k, j], volume[k:k + window, j]
        before, after = before[np.isfinite(before) & (before > 0)], after[np.isfinite(after) & (after > 0)]
        if len(before) < window // 2 or len(after) < window // 2:
            continue
        jump = float(np.log(np.median(after) / np.median(before)))
        out.append({"day": int(k), "col": int(j), "step": float(step[k, j]), "jump": jump,
                    "score": jump / float(step[k, j])})
    return pd.DataFrame(out, columns=["day", "col", "step", "jump", "score"])
