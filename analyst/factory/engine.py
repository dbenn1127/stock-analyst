"""Deterministic backtest engine for the factory: returns, sweeps, plateau choice, walk-forward.

Return convention (the article's "position times next-bar log return", adapted to end-of-day
trading): the weight decided at day t's close is bought at day t+1's open and held to day t+2's
open, so day t earns  w[t] * log(open[t+2] / open[t+1]).  Changing a weight costs
`cost_bps` per unit traded (one side), charged on the same day. Cash earns nothing, which
slightly understates hold-or-cash strategies (T-bill interest is left out on purpose).

Strategies are judged on the annualised Sharpe ratio of these daily net log returns: average
daily return divided by its day-to-day wobble, times sqrt(252). Plain words: return per unit
of bumpiness.
"""
from __future__ import annotations

import itertools

import numpy as np
from scipy.ndimage import minimum_filter, uniform_filter

from analyst.factory.rules import RULES, Bars

DAYS_PER_YEAR = 252


# --- returns ------------------------------------------------------------------------------------
def next_open_returns(bars: Bars) -> np.ndarray:
    """log(open[t+2] / open[t+1]) per instrument; the last two days earn nothing."""
    lo = np.log(bars.o)
    r = np.zeros_like(lo)
    r[:-2] = lo[2:] - lo[1:-1]
    return np.nan_to_num(r)


def strategy_returns(weights: np.ndarray, fwd: np.ndarray, cost_bps: float) -> np.ndarray:
    w = np.nan_to_num(weights)
    turnover = np.abs(np.diff(w, axis=0, prepend=0.0)).sum(axis=1)
    return (w * fwd).sum(axis=1) - turnover * cost_bps / 1e4


# --- the parameter grid --------------------------------------------------------------------------
def expand_grid(grid: dict[str, list], fixed: dict | None = None) -> tuple[list[dict], tuple[int, ...], list[str]]:
    names = list(grid)
    combos = [dict(zip(names, vals), **(fixed or {})) for vals in itertools.product(*grid.values())]
    return combos, tuple(len(v) for v in grid.values()), names


def grid_weights(bars: Bars, rule: str, combos: list[dict]) -> np.ndarray:
    """Target weights for every setting: shape (settings, days, instruments)."""
    fn = RULES[rule]
    return np.stack([np.nan_to_num(fn(bars, **p)) for p in combos])


def grid_returns(bars: Bars, rule: str, combos: list[dict], cost_bps: float,
                 weights: np.ndarray | None = None) -> np.ndarray:
    """Daily net returns for every setting: shape (settings, days)."""
    W = grid_weights(bars, rule, combos) if weights is None else weights
    fwd = next_open_returns(bars)
    return np.vstack([strategy_returns(w, fwd, cost_bps) for w in W])


# --- statistics ----------------------------------------------------------------------------------
def sharpe(r: np.ndarray, axis: int = -1) -> np.ndarray:
    m = r.mean(axis=axis)
    s = r.std(axis=axis)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(s > 1e-12, m / s * np.sqrt(DAYS_PER_YEAR), 0.0)
    return out


def summary(r: np.ndarray) -> dict:
    eq = np.cumsum(r)
    dd = eq - np.maximum.accumulate(np.concatenate([[0.0], eq]))[1:]
    gains, losses = r[r > 0].sum(), -r[r < 0].sum()
    years = len(r) / DAYS_PER_YEAR
    return {"sharpe": float(sharpe(r)), "total_log": float(eq[-1]) if len(r) else 0.0,
            "cagr": float(np.expm1(eq[-1] / years)) if len(r) else 0.0,
            "max_drawdown": float(np.expm1(dd.min())) if len(r) else 0.0,
            "profit_factor": float(gains / losses) if losses > 0 else float("inf"),
            "time_in_market": None, "days": int(len(r)), "years": round(years, 2)}


def deflated_sharpe(R: np.ndarray, chosen: int) -> dict:
    """Deflated Sharpe ratio of one setting out of a sweep (Bailey and Lopez de Prado 2014).

    Plain words: the chance that the chosen setting's true Sharpe is above what the luckiest of
    this many settings would show with no edge at all, allowing for fat tails and lopsided
    returns. Near 1 is good; near 0.5 or below means the sweep alone could explain it. Shown for
    information only: the shuffle tests are the gate. Neighbouring settings are very alike, so
    counting each as a separate try makes this number stricter than it needs to be.
    R: daily returns of every setting over the window, shape (settings, days)."""
    from scipy.stats import kurtosis, norm, skew

    n, t = R.shape
    sd = R.std(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        sr = np.where(sd > 1e-12, R.mean(axis=1) / sd, 0.0)      # per day, not annualised
    x = R[chosen]
    if sd[chosen] <= 1e-12 or n < 2:
        return {"dsr": 0.0, "trials": int(n), "luck_sharpe": 0.0}
    gamma = 0.5772156649
    sr0 = sr.std(ddof=1) * ((1 - gamma) * norm.ppf(1 - 1 / n) + gamma * norm.ppf(1 - 1 / (n * np.e)))
    denom = np.sqrt(max(1 - skew(x) * sr[chosen] + (kurtosis(x, fisher=False) - 1) / 4 * sr[chosen] ** 2, 1e-12))
    dsr = norm.cdf((sr[chosen] - sr0) * np.sqrt(t - 1) / denom)
    return {"dsr": float(dsr), "trials": int(n), "luck_sharpe": float(sr0 * np.sqrt(DAYS_PER_YEAR))}


class WindowStats:
    """Sharpe of every setting over any window in O(settings), from running sums."""

    def __init__(self, R: np.ndarray):
        z = np.zeros((R.shape[0], 1))
        self.s1 = np.hstack([z, np.cumsum(R, axis=1)])
        self.s2 = np.hstack([z, np.cumsum(R * R, axis=1)])

    def sharpe(self, start: int, end: int) -> np.ndarray:
        n = end - start
        m = (self.s1[:, end] - self.s1[:, start]) / n
        var = np.maximum((self.s2[:, end] - self.s2[:, start]) / n - m * m, 0.0)
        sd = np.sqrt(var)
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(sd > 1e-12, m / sd * np.sqrt(DAYS_PER_YEAR), 0.0)


# --- plateau ---------------------------------------------------------------------------------------
def smooth(scores: np.ndarray, shape: tuple[int, ...]) -> np.ndarray:
    """Each setting's score averaged with its neighbours in the grid (edges repeat)."""
    return uniform_filter(scores.reshape(shape).astype(float), size=3, mode="nearest").ravel()


def choose(scores: np.ndarray, shape: tuple[int, ...]) -> tuple[int, float]:
    """The middle of the best plateau: the setting whose neighbourhood average is highest.
    Returns (setting index, that neighbourhood average). Used identically on real and shuffled
    data, so the permutation tests account for the search."""
    sm = smooth(scores, shape)
    i = int(np.argmax(sm))
    return i, float(sm[i])


def plateau_check(scores: np.ndarray, shape: tuple[int, ...], min_positive_share: float,
                  min_ratio: float) -> dict:
    """Is the good region a broad plateau or a single spike?

    * chosen: middle of the plateau (see `choose`)
    * neighbours_positive: every setting next to the chosen one has a positive score
    * positive_share: share of the whole grid with a positive score
    * ratio: the chosen neighbourhood's average / the single best cell. A lone spike has a
      high best cell surrounded by poor ones, so this ratio is low.
    """
    i, value = choose(scores, shape)
    nb_min = minimum_filter(scores.reshape(shape).astype(float), size=3, mode="nearest").ravel()[i]
    best = float(scores.max())
    ratio = value / best if best > 0 else 0.0
    share = float((scores > 0).mean())
    ok = bool(nb_min > 0 and share >= min_positive_share and ratio >= min_ratio)
    return {"chosen": i, "chosen_value": value, "best_cell": int(np.argmax(scores)), "best_value": best,
            "neighbours_min": float(nb_min), "positive_share": share, "ratio": float(ratio),
            "plateau": ok}


# --- walk-forward ------------------------------------------------------------------------------------
# day t's return uses the open of day t+2, so a choice made after day s-1's close may only use
# returns of days up to s-3
PURGE = 2


def walk_forward(R: np.ndarray, shape: tuple[int, ...], oos_start: int, oos_end: int,
                 train: int, step: int, W: np.ndarray | None = None, cost_bps: float = 0.0,
                 stats: WindowStats | None = None) -> tuple[np.ndarray, list[tuple]]:
    """Every `step` days from oos_start: pick the setting with `choose` on the previous `train`
    days only (ending PURGE days early, so nothing not yet known is used), then use it for the
    next `step` days. With W, a switch of setting is charged for the real trade (old setting's
    weights to the new one's). Returns the stitched out-of-sample daily returns and the
    (start day, setting index) of each step."""
    stats = stats or WindowStats(R)
    out = np.empty(oos_end - oos_start)
    picks = []
    prev = None
    for s in range(oos_start, oos_end, step):
        e = min(s + step, oos_end)
        i, _ = choose(stats.sharpe(s - PURGE - train, s - PURGE), shape)
        out[s - oos_start:e - oos_start] = R[i, s:e]
        if W is not None and prev is not None and prev != i:
            charged = np.abs(W[i, s] - W[i, s - 1]).sum()
            real = np.abs(W[i, s] - W[prev, s - 1]).sum()
            out[s - oos_start] += (charged - real) * cost_bps / 1e4
        picks.append((s, i))
        prev = i
    return out, picks
