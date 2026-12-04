"""Price cleaning, applied once when the panel is built.

Vendor data has bad prints. A single wrong opening price can turn into a fake gain of
millions of percent, because every backtest buys at the next open. The rules here are
deliberately conservative: they only touch prices that can't be real.

1. Spikes: a close that jumps 3x or more and comes straight back the next day (or the
   reverse) is a bad print. The whole bar is removed.
2. Opens: an open below half or above double both the previous close and the same day's
   close is removed. Without an entry price, that day can't be traded.
3. Highs and lows: pulled back to a plausible range around the open and close, so ATR
   and other range measures aren't distorted.
4. Breaks: a one-day move beyond 10x either way that doesn't reverse is usually a missed
   split or a unit change. It's flagged: returns that span it aren't used for testing,
   and the portfolio exits at the last good price.
5. Pinned adjusted closes: the vendor caps its adjusted close (at $1,000,000, lower once later
   factors apply), so for a ticker with huge later reverse splits it sits still for years while
   the raw close moves. Every return is zero there, then one cliff where it un-pins. Those bars
   are removed (open, high, low, close, volume): no return, no dollar volume, not in the
   universe, and windows that reach back into them come out short instead of flat. The rule and
   its thresholds are in analyst/data/splits.py (`pinned`).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SPIKE = 3.0
OPEN_BAND = 2.0
BREAK = 10.0


def _prev_valid(a: np.ndarray) -> np.ndarray:
    """For each cell, the most recent earlier non-NaN value in its column."""
    filled = pd.DataFrame(a).ffill().to_numpy()
    out = np.full_like(a, np.nan)
    out[1:] = filled[:-1]
    return out


def _next_valid(a: np.ndarray) -> np.ndarray:
    filled = pd.DataFrame(a).bfill().to_numpy()
    out = np.full_like(a, np.nan)
    out[:-1] = filled[1:]
    return out


def clean_block(o, h, lo, c, v, raw=None) -> tuple[dict, dict]:
    """Clean one block of tickers (numpy float32 arrays, dates x tickers), in place."""
    stats = {}
    with np.errstate(invalid="ignore", divide="ignore"):
        prev, nxt = _prev_valid(c), _next_valid(c)
        r_in, r_out = c / prev, nxt / c
        spike = ((r_in > SPIKE) & (r_out < 1 / SPIKE)) | ((r_in < 1 / SPIKE) & (r_out > SPIKE))
        stats["spikes"] = int(spike.sum())
        for arr in (o, h, lo, c, v) + ((raw,) if raw is not None else ()):
            arr[spike] = np.nan

        prev = _prev_valid(c)
        ref_lo = np.fmin(prev, c)
        ref_hi = np.fmax(prev, c)
        bad_open = np.isfinite(o) & ((o <= 0) | (o < ref_lo / OPEN_BAND) | (o > ref_hi * OPEN_BAND))
        stats["bad_opens"] = int(bad_open.sum())
        o[bad_open] = np.nan

        top = np.fmax(o, c)
        bottom = np.fmin(o, c)
        bad_high = np.isfinite(c) & ~((h >= top) & (h <= top * OPEN_BAND))
        bad_low = np.isfinite(c) & ~((lo <= bottom) & (lo >= bottom / OPEN_BAND) & (lo > 0))
        stats["fixed_ranges"] = int((bad_high | bad_low).sum())
        h[bad_high] = top[bad_high]
        lo[bad_low] = bottom[bad_low]

        bad_vol = np.isfinite(v) & (v < 0)
        v[bad_vol] = np.nan

        r = c / _prev_valid(c)
        breaks = np.isfinite(r) & ((r > BREAK) | (r < 1 / BREAK))
        stats["breaks"] = int(breaks.sum())
    return {"breaks": breaks}, stats


def blank_pinned(fields: dict, chunk: int = 400, verbose: bool = True) -> pd.DataFrame:
    """Remove the bars on days the adjusted close is pinned at the vendor's cap (rule 5), in place.
    Returns what was removed, one line per day and ticker: date, ticker, close, volume."""
    from analyst.data import splits

    idx, cols = fields["close"].index, fields["close"].columns
    pin = np.zeros(fields["close"].shape, dtype=bool)
    for c0 in range(0, len(cols), chunk):
        sl = slice(c0, c0 + chunk)
        pin[:, sl] = splits.pinned(fields["close"].iloc[:, sl].to_numpy(), fields["close_raw"].iloc[:, sl].to_numpy())
    di, ci = np.nonzero(pin)
    gone = pd.DataFrame({"date": idx[di], "ticker": cols[ci].astype(str),
                         "close": fields["close"].to_numpy()[di, ci].astype("float64"),
                         "volume": fields["volume"].to_numpy()[di, ci].astype("float64")})
    if len(gone):
        for f in ("open", "high", "low", "close", "volume"):
            a = fields[f].to_numpy(dtype="float32", copy=True)
            a[pin] = np.nan
            fields[f] = pd.DataFrame(a, index=idx, columns=cols)
    if verbose:
        print(f"Pinned adjusted closes: {len(gone):,} bars removed on {gone['ticker'].nunique():,} tickers "
              f"(the vendor caps the adjusted close; it sits still while the raw close moves).")
    return gone


def clean_fields(fields: dict, chunk: int = 2000, verbose: bool = True) -> dict:
    """Clean the wide tables a block of tickers at a time; adds a `breaks` table."""
    names = list(fields)
    shape = fields["close"].shape
    idx, cols = fields["close"].index, fields["close"].columns
    arrays = {}
    for f in names:  # convert one table at a time and let the original go, to keep the peak low
        arrays[f] = fields.pop(f).to_numpy(dtype="float32", copy=True)
    breaks = np.zeros(shape, dtype=bool)
    totals: dict = {}
    for c0 in range(0, shape[1], chunk):
        sl = slice(c0, c0 + chunk)
        out, stats = clean_block(arrays["open"][:, sl], arrays["high"][:, sl], arrays["low"][:, sl],
                                 arrays["close"][:, sl], arrays["volume"][:, sl],
                                 arrays["close_raw"][:, sl] if "close_raw" in arrays else None)
        breaks[:, sl] = out["breaks"]
        for k, n in stats.items():
            totals[k] = totals.get(k, 0) + n
    cleaned = {f: pd.DataFrame(arrays.pop(f), index=idx, columns=cols) for f in names}
    cleaned["breaks"] = pd.DataFrame(breaks, index=idx, columns=cols)
    if verbose:
        print(f"Cleaned prices: {totals.get('spikes', 0):,} one-day spikes removed, "
              f"{totals.get('bad_opens', 0):,} impossible opens removed, "
              f"{totals.get('fixed_ranges', 0):,} highs/lows repaired, "
              f"{totals.get('breaks', 0):,} 10x jumps flagged.")
    return cleaned


def winsorized_row_mean(values: pd.DataFrame, members: pd.DataFrame, tail: float = 0.005,
                        chunk: int = 256) -> pd.Series:
    """Each day's average across `members`, after pulling the most extreme `tail` share at
    each end in to the cutoffs. One bad print among thousands of stocks can't move it."""
    import warnings

    vals = values.to_numpy(dtype="float32")
    inside = members.reindex_like(values).fillna(False).to_numpy()
    out = np.full(len(vals), np.nan)
    for r0 in range(0, len(vals), chunk):
        block = np.where(inside[r0:r0 + chunk], vals[r0:r0 + chunk], np.nan)
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            lo, hi = np.nanquantile(block, [tail, 1 - tail], axis=1)
            out[r0:r0 + chunk] = np.nanmean(np.clip(block, lo[:, None], hi[:, None]), axis=1)
    return pd.Series(out, index=values.index)
