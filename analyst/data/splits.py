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

One trap, found on real data 2026-12-04: the vendor caps its adjusted close at $1,000,000 (and the
cap shows lower once later factors are applied to it). For a ticker with huge later reverse splits
the adjusted close then sits still for years while the raw close moves, so adjusted/raw moves with
the price every day and says nothing about splits or dividends. `pinned` finds those days; their
steps are ignored here, and the days have no usable return or dollar volume.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SPLIT_MIN = 1.2       # a one-day step this big in adjusted/raw close is a split; smaller steps are dividends
ROUNDING = 5e-5       # the vendor keeps 4 decimals, so very small prices carry rounding noise
EVIDENCE_MIN = 1.9
WINDOW = 10           # trading days of volume compared before and after a split (printed, not used)
FLAT = 1e-6           # the adjusted close counts as unchanged when its log moves by less than this...
MOVED = 0.002         # ...on a day the raw close moved by more than this (plus rounding noise)
PIN_WINDOW = 21       # a day is pinned when PIN_MIN or more of the PIN_WINDOW days around it look like that
PIN_MIN = 8
PIN_TICKER = 20       # and the ticker has at least this many such days in all


def _logs(close: np.ndarray, raw: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(valid days, log adjusted close, log raw close, rounding noise of their ratio), the last three
    carried forward over days with no price."""
    close, raw = np.asarray(close, dtype="float64"), np.asarray(raw, dtype="float64")
    shape = close.shape
    with np.errstate(divide="ignore", invalid="ignore"):
        ok = np.isfinite(close) & np.isfinite(raw) & (close > 0) & (raw > 0)
        carried = lambda x: pd.DataFrame(np.where(ok, x, np.nan)).ffill().to_numpy().reshape(shape)  # noqa: E731
        return ok, carried(np.log(close)), carried(np.log(raw)), carried(ROUNDING / close + ROUNDING / raw)


def _change(x: np.ndarray) -> np.ndarray:
    d = np.zeros_like(x)
    d[1:] = x[1:] - x[:-1]
    return d


def _pinned(ok: np.ndarray, la: np.ndarray, lr: np.ndarray) -> np.ndarray:
    da, dr = _change(la), _change(lr)
    with np.errstate(invalid="ignore", over="ignore"):
        # the vendor keeps 4 decimals: a tiny adjusted close can sit still for that reason alone
        flat = ok & (np.abs(da) <= FLAT) & (np.abs(dr) > MOVED + 4 * ROUNDING / np.exp(la))
    flat[0] = False
    still = flat.copy()
    still[:-1] |= flat[1:]  # the day before such a day sat at the same value
    n, half = len(flat), PIN_WINDOW // 2
    k = np.arange(n)
    upper, lower = np.minimum(k + half + 1, n), np.maximum(k - half, 0)

    def running(x):
        total = np.cumsum(x, axis=0, dtype=np.int32)
        return np.concatenate([np.zeros((1,) + total.shape[1:], dtype=np.int32), total])

    f, st = running(flat), running(still)
    around = f[upper] - f[lower]
    # the day lies inside the stretch: a pinned-looking day at or before it and one at or after it,
    # so the days just after the adjusted close comes loose are kept
    inside = ((st[k + 1] - st[lower]) > 0) & ((st[upper] - st[k]) > 0)
    return (around >= PIN_MIN) & inside & (f[-1] >= PIN_TICKER)


def pinned(close: np.ndarray, raw: np.ndarray) -> np.ndarray:
    """Per day and ticker: True where the adjusted close is pinned at the vendor's cap. The adjusted
    close is unchanged while the raw close moved on PIN_MIN or more of the PIN_WINDOW days around
    the day (and the day lies between such days), for a ticker with PIN_TICKER or more such days.
    Returns computed from the adjusted close are zero there (then one cliff where it un-pins), and
    adjusted/raw says nothing."""
    return _pinned(*_logs(close, raw)[:3])


def _moves(close: np.ndarray, raw: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(the one-day change in log(adjusted/raw), pinned days). The change is 0 where it's no bigger
    than rounding noise and on pinned days."""
    ok, la, lr, noise = _logs(close, raw)
    d = _change(la - lr)
    bound = np.zeros_like(noise)
    bound[1:] = noise[1:] + noise[:-1]
    pin = _pinned(ok, la, lr)
    with np.errstate(invalid="ignore"):
        real = ok & np.isfinite(d) & (np.abs(d) > 4 * bound) & ~pin
    return np.where(real, d, 0.0), pin


def steps(close: np.ndarray, raw: np.ndarray) -> np.ndarray:
    """Per day (rows) and ticker (columns): the log of the split-like step in adjusted/raw close that
    day, 0 on other days. +log N for a forward split (N new shares per old), -log N for a reverse
    split. Dividends move the ratio by a few percent and are left out, as is anything no bigger than
    the rounding noise of very small prices, and anything on a pinned day."""
    d, _ = _moves(close, raw)
    return np.where(np.abs(d) > np.log(SPLIT_MIN), d, 0.0)


def later(step: np.ndarray) -> np.ndarray:
    """Per day and ticker: the sum of every later step (the log of today's shares per share then)."""
    return step[::-1].cumsum(axis=0)[::-1] - step  # a step on the day itself is already in that day's bar


def dividend_drift(close: np.ndarray, raw: np.ndarray) -> np.ndarray:
    """Per day and ticker: the log of how much later dividends have scaled that day's adjusted close
    down (0 or more). These are the small steps in adjusted/raw close, 20% or less in a day, on days
    the adjusted close isn't pinned."""
    d, _ = _moves(close, raw)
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
