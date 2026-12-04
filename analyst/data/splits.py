"""Splits read from the two closes, and share volume as it traded.

The vendor gives a raw close (the price as it traded) and a close adjusted for splits and dividends.
The ratio of the two steps on the day of a split, so splits can be read from it without a separate
split table. The vendor says its volume is split-adjusted (in today's shares). Dollar volume as it
traded is then

    raw close x volume / (today's shares per share on that day)

and dividends don't enter at all. For some tickers the vendor's volume turns out not to be adjusted
(a company with a 1-for-millions reverse split showed trillions of dollars a day), so each ticker
with splits large enough to tell is read on its own evidence: across a split, share volume as traded
jumps by the split ratio, while split-adjusted volume runs straight through. Where a ticker's own
evidence is large but unclear, its volume before its last split is left missing rather than guessed.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SPLIT_MIN = 1.2       # a one-day step this big in adjusted/raw close is a split; smaller steps are dividends
ROUNDING = 5e-5       # the vendor keeps 4 decimals, so very small prices carry rounding noise
EVIDENCE_MIN = 1.9    # only splits of about 2-for-1 or larger say anything about the volume basis
WINDOW = 10           # trading days of volume compared before and after a split
NOISE = 0.5           # assumed day-to-day spread of log(volume after / before) around one split
MAX_SE = 0.2          # a ticker is read on its own evidence only if its score is known this tightly
ADJUSTED, AS_TRADED, UNCLEAR = 0, 1, 2
BASIS_NAMES = {ADJUSTED: "split-adjusted", AS_TRADED: "as traded", UNCLEAR: "unclear"}


def steps(close: np.ndarray, raw: np.ndarray) -> np.ndarray:
    """Per day (rows) and ticker (columns): the log of the split ratio that took effect that day,
    0 on other days. +log N for a forward split (N new shares per old), -log N for a reverse split.
    Read from the one-day change in adjusted/raw close. Dividends move it by a few percent and are
    left out, as is anything no bigger than the rounding noise of very small prices."""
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
        event = ok & np.isfinite(d) & (np.abs(d) > np.log(SPLIT_MIN)) & (np.abs(d) > 4 * bound)
    return np.where(event, d, 0.0)


def later(step: np.ndarray) -> np.ndarray:
    """Per day and ticker: the log of today's shares per share on that day (every later split)."""
    return step[::-1].cumsum(axis=0)[::-1] - step  # a split on the day itself is already in that day's bar


def evidence(step: np.ndarray, volume: np.ndarray, window: int = WINDOW, min_size: float = EVIDENCE_MIN) -> pd.DataFrame:
    """One line per split of `min_size` (about 2-for-1) or larger: how share volume moved across it. `jump` is
    log(median volume in the `window` days from the split / the `window` days before). As traded,
    that equals the split's own log ratio (score 1); split-adjusted, it's about zero (score 0)."""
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


def basis(events: pd.DataFrame, n: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per ticker: (the basis of its volume, its pooled score, how tightly that score is known).

    Every ticker starts on the vendor's documented basis, split-adjusted. A ticker is read on its own
    evidence only when its splits are big enough to tell the two apart (one split of about 12-for-1,
    or several adding up to more): then a pooled score above 0.6 means as traded, below 0.4 means
    split-adjusted, and in between it's unclear. Smaller splits can't tell one ticker's basis from
    noise, so those tickers stay on the documented basis; the volume check shows whether small
    splits, taken together, agree with it."""
    code = np.full(n, ADJUSTED, dtype=np.int8)
    score, se = np.full(n, np.nan), np.full(n, np.nan)
    if len(events):
        g = events.assign(signed=events["jump"] * np.sign(events["step"]), size=events["step"].abs()).groupby("col")
        tot, signed, count = g["size"].sum(), g["signed"].sum(), g["size"].size()
        cols = tot.index.to_numpy()
        score[cols] = (signed / tot).to_numpy()
        se[cols] = (NOISE * np.sqrt(count) / tot).to_numpy()
    own = np.isfinite(se) & (se <= MAX_SE)
    code[own & (score > 0.6)] = AS_TRADED
    code[own & (score >= 0.4) & (score <= 0.6)] = UNCLEAR
    return code, score, se


def traded_volume(volume: np.ndarray, step: np.ndarray, code: np.ndarray) -> np.ndarray:
    """Share volume as it traded on the day. Split-adjusted volume is divided by the later splits;
    as-traded volume is used as it is; an unclear ticker is missing before its last split."""
    volume = np.asarray(volume, dtype="float64")
    lat = later(step)
    out = np.where(code[None, :] == AS_TRADED, volume, volume * np.exp(-lat))
    unclear = (code[None, :] == UNCLEAR) & (lat != 0)
    return np.where(unclear, np.nan, out)


def traded(close: np.ndarray, raw: np.ndarray, volume: np.ndarray) -> tuple[np.ndarray, np.ndarray, pd.DataFrame]:
    """(share volume as traded, the basis code per ticker, the split evidence) for a block of
    tickers: rows are days, columns tickers."""
    step = steps(close, raw)
    ev = evidence(step, volume)
    code, _, _ = basis(ev, step.shape[1])
    return traded_volume(volume, step, code), code, ev
