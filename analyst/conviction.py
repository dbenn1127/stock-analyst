"""Conviction: a 0-100 score per stock per day, built from four questions.

* Expected value: how big is the predicted move after costs?
* Edge: is the chance of beating the market above the base rate? (a filter, not a weight)
* Agreement: do the indicators point the same way, or does one carry the call?
* Certainty: does the prediction hold up when the model is refit on resampled history?

Expected value and certainty are scored against the stocks with a positive expected value
in the calibration window (the late part of each training period), so a score of 80
means the same thing on a quiet day as on a busy one. Agreement is rescaled so an even
split between indicators counts as zero.
Every backtest reports realized returns by tier, and a gate checks that High beats Medium.
"""
from __future__ import annotations

import numpy as np
from sklearn.linear_model import Ridge


def side_model(fit, targets: list, n_bags: int = 8, max_rows: int = 100_000, block: int = 20, seed: int = 0):
    """Bagged ridge regressions on resampled blocks of dates. For each dataset in `targets`
    returns (agreement, relative uncertainty) per row."""
    X = fit.X.to_numpy(dtype=float)
    mu = np.nanmean(X, axis=0)
    sd = np.nanstd(X, axis=0)
    sd[~np.isfinite(sd) | (sd == 0)] = 1.0
    mu[~np.isfinite(mu)] = 0.0
    z = lambda A: np.nan_to_num((A - mu) / sd)  # noqa: E731
    Z = z(X)
    lo, hi = np.quantile(fit.excess, [0.01, 0.99])
    y = np.clip(fit.excess, lo, hi)
    dates = fit.unique_di()
    rng = np.random.default_rng(seed)
    coefs, intercepts = [], []
    for _ in range(n_bags):
        n_blocks = max(1, len(dates) // block)
        starts = rng.integers(0, max(1, len(dates) - block), n_blocks)
        chosen = dates[np.clip(starts[:, None] + np.arange(block), 0, len(dates) - 1).ravel()]
        weight = np.bincount(chosen, minlength=int(fit.di.max()) + 1)[fit.di].astype(float)
        rows = np.flatnonzero(weight > 0)
        if len(rows) > max_rows:
            rows = rng.choice(rows, max_rows, replace=False)
        m = Ridge(alpha=10.0).fit(Z[rows], y[rows], sample_weight=weight[rows])
        coefs.append(m.coef_)
        intercepts.append(m.intercept_)
    B, c0 = np.array(coefs), np.array(intercepts)
    out = []
    for ds in targets:
        Zt = z(ds.X.to_numpy(dtype=float))
        preds = Zt @ B.T + c0
        rel_unc = preds.std(axis=1) / (np.abs(preds.mean(axis=1)) + 1e-4)
        contrib = Zt * B.mean(axis=0)
        agreement = np.clip(contrib, 0, None).sum(axis=1) / (np.abs(contrib).sum(axis=1) + 1e-12)
        out.append((agreement, rel_unc))
    return out


def _percentile(sorted_anchor: np.ndarray, values: np.ndarray) -> np.ndarray:
    if len(sorted_anchor) == 0:
        return np.full(len(values), 0.5)
    return np.searchsorted(sorted_anchor, values, side="right") / len(sorted_anchor)


def score(ev, prob, base_rate, agreement, rel_unc, anchor_ev, anchor_unc, settings: dict) -> np.ndarray:
    w = settings["conviction"]["weights"]
    total = w["expected_value"] + w["agreement"] + w["certainty"]
    ev_pct = _percentile(anchor_ev, ev)
    certainty = 1 - _percentile(anchor_unc, rel_unc)
    agree = np.clip(2 * agreement - 1, 0, 1)
    raw = (w["expected_value"] * ev_pct + w["agreement"] * agree + w["certainty"] * certainty) / total
    eligible = (ev > 0) & (prob > base_rate)
    return np.where(eligible, np.round(100 * raw, 1), 0.0)


def tiers(conviction: np.ndarray, settings: dict) -> np.ndarray:
    c = settings["conviction"]
    return np.where(conviction >= c["high"], "High", np.where(conviction >= c["medium"], "Medium", "None"))
