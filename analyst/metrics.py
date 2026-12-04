"""Statistics that respect how stock data actually behaves.

* Returns are averaged per day first, then across days, so one selloff that fires
  400 signals counts once, not 400 times.
* Confidence intervals come from a block bootstrap over days (blocks as long as the
  holding period), because overlapping windows make neighbouring days correlated.
* p-values come from a t-statistic with Newey-West standard errors, which also allow for
  overlapping windows, so they can go as low as the evidence supports (a bootstrap alone
  can't report anything below 1 in the number of resamples).
* The significance bar tightens with every test you have run (Sidak correction).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def newey_west_p(x: np.ndarray, lags: int, two_sided: bool = False) -> float:
    from scipy.stats import norm

    x = np.asarray(x, dtype=float)
    T = len(x)
    if T < 3:
        return np.nan
    d = x - x.mean()
    var = d @ d / T
    for lag in range(1, min(lags, T - 1) + 1):
        var += 2 * (1 - lag / (lags + 1)) * (d[lag:] @ d[:-lag]) / T
    se = np.sqrt(max(var, 1e-30) / T)
    t = x.mean() / se
    return float(2 * norm.sf(abs(t)) if two_sided else norm.sf(t))


def block_bootstrap(daily: pd.Series, block: int, n: int = 1000, seed: int = 0, two_sided: bool = False) -> dict:
    """Mean of a daily series, a 90% block-bootstrap interval, and a Newey-West p-value."""
    x = pd.Series(daily).dropna().to_numpy(dtype=float)
    T = len(x)
    if T < max(10, 2 * block):
        return {"mean": float(np.mean(x)) if T else np.nan, "lo": np.nan, "hi": np.nan, "p": np.nan, "days": T}
    rng = np.random.default_rng(seed)
    nblocks = int(np.ceil(T / block))
    starts = rng.integers(0, T - block + 1, (n, nblocks))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(n, -1)[:, :T]
    means = x[idx].mean(axis=1)
    return {"mean": float(x.mean()), "lo": float(np.quantile(means, 0.05)), "hi": float(np.quantile(means, 0.95)),
            "p": newey_west_p(x, lags=block, two_sided=two_sided), "days": T}


def sidak_alpha(alpha: float, n_tests: int) -> float:
    return 1 - (1 - alpha) ** (1 / max(1, n_tests))


def calibration_table(prob: np.ndarray, win: np.ndarray, bins: int = 10) -> tuple[pd.DataFrame, float]:
    df = pd.DataFrame({"prob": prob, "win": win.astype(float)})
    df["bin"] = pd.qcut(df["prob"].rank(method="first"), bins, labels=False)
    table = df.groupby("bin").agg(predicted=("prob", "mean"), actual=("win", "mean"), n=("win", "size"))
    ece = float((table["n"] / table["n"].sum() * (table["predicted"] - table["actual"]).abs()).sum())
    return table.reset_index(drop=True), ece


def daily_mean(values: pd.Series, dates: pd.Series) -> pd.Series:
    return pd.Series(np.asarray(values, dtype=float)).groupby(np.asarray(dates)).mean()


def pick_mask(scores: np.ndarray, dates: np.ndarray, q: float) -> np.ndarray:
    """True for the top `q` share of rows by score on each date (at least one per date)."""
    df = pd.DataFrame({"s": scores, "d": dates})
    rank = df.groupby("d")["s"].rank(ascending=False, method="first")
    count = df.groupby("d")["s"].transform("size")
    return (rank <= np.maximum(1, np.ceil(q * count))).to_numpy()


def by_group(daily: pd.Series, groups: pd.Series) -> pd.DataFrame:
    df = pd.DataFrame({"v": daily, "g": groups.reindex(daily.index)}).dropna()
    return df.groupby("g")["v"].agg(mean="mean", days="size")


def pct(x: float, digits: int = 2) -> str:
    return "n/a" if x is None or not np.isfinite(x) else f"{x * 100:+.{digits}f}%"


def fmt_p(p: float) -> str:
    if p is None or not np.isfinite(p):
        return "n/a"
    return f"{p:.1e}" if p < 1e-4 else f"{p:.4f}"
