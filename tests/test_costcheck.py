"""Spread estimators recover a known bid-ask spread from simulated daily high, low and close."""
from __future__ import annotations

import numpy as np
import pandas as pd

from analyst.diagnostics import spread_estimates


class _Fake:
    def __init__(self, high, low, close):
        self.high, self.low, self.close = high, low, close


def _simulate(spread: float, days: int = 600, trades: int = 80, vol: float = 0.015, seed: int = 0):
    """An efficient price walks; each trade prints at the bid or the ask around it."""
    rng = np.random.default_rng(seed)
    step = vol / np.sqrt(trades)
    logp = np.cumsum(rng.normal(0, step, days * trades)).reshape(days, trades) + np.log(50)
    side = rng.choice([-1, 1], size=(days, trades))
    px = np.exp(logp) * (1 + side * spread / 2)
    return px.max(1), px.min(1), px[:, -1]


def test_estimators_recover_a_known_spread():
    cols = {}
    days = 3000
    for s in (0.002, 0.01):
        h, l, c = _simulate(s, days=days, vol=0.008, seed=int(s * 1e4))
        cols[s] = (h, l, c)
    idx = pd.RangeIndex(days)
    H = pd.DataFrame({k: v[0] for k, v in cols.items()}, index=idx)
    L = pd.DataFrame({k: v[1] for k, v in cols.items()}, index=idx)
    C = pd.DataFrame({k: v[2] for k, v in cols.items()}, index=idx)
    di = np.repeat(np.arange(30, days), 2)
    tj = np.tile([0, 1], days - 30)
    est = spread_estimates(_Fake(H, L, C), di, tj, window=21)
    from analyst.diagnostics import pooled_ar
    est["tj"] = tj
    ar = est.groupby("tj")["abdi_ranaldo_sq"].apply(pooled_ar)
    cs = est.groupby("tj")["corwin_schultz"].mean()
    # pooled Abdi-Ranaldo is close to the truth; both estimators rank the wider spread higher
    assert abs(ar[0] - 0.002) < 0.0015
    assert abs(ar[1] - 0.01) < 0.002
    assert cs[1] > cs[0]
