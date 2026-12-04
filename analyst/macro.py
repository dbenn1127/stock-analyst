"""The few macro facts the brief needs: whether the portfolio's stress brake is on and why,
the market's trend and breadth, and each stock's sensitivity to a macro series.

The full macro picture is left to your research pack; this module only covers what the
portfolio rules act on.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from analyst.indicators.library import _rolling_beta

MONTH = 21


def latest_beta(panel, series: str, d: int | None = None, window: int = 252) -> np.ndarray:
    """Each stock's sensitivity to daily changes in a macro series on day d, the same number
    as the macro_beta indicator's row for that day, from only the last `window` days."""
    d = len(panel.dates) - 1 if d is None else d
    lo = max(0, d - window)
    x = panel.macro[series].diff().iloc[lo:d + 1]
    return _rolling_beta(panel.ret.iloc[lo:d + 1], x, window).iloc[-1].to_numpy(dtype=float)


def _series(panel, sid: str) -> pd.Series:
    return panel.macro[sid].dropna() if sid in panel.macro.columns else pd.Series(dtype=float)


def market_check(panel, stress_today: bool, brake: dict) -> list[tuple[str, str]]:
    """A few plain sentences, each (tone, text) with tone good / warn / neutral."""
    out = []
    vix, vxv, hy = _series(panel, "VIXCLS"), _series(panel, "VXVCLS"), _series(panel, "BAMLH0A0HYM2")
    reasons, calm = [], []
    if len(vix) and len(vxv):
        v, v3 = float(vix.iloc[-1]), float(vxv.iloc[-1])
        (reasons if v - v3 > brake.get("vix_term_above", 0.0) else calm).append(
            f"VIX {v:.1f} vs 3-month VIX {v3:.1f}")
    if len(hy) > 20:
        chg = float(hy.iloc[-1] - hy.iloc[-21])
        (reasons if chg > brake.get("credit_change_20d_above", 0.5) else calm).append(
            f"credit spreads {chg:+.2f} pt in 20 days")
    if stress_today:
        out.append(("warn", f"Stress brake on: new positions open at {brake.get('size', 0.5):.0%} size "
                            f"({'; '.join(reasons) or 'stress signal'})."))
    elif calm:
        out.append(("good", f"Stress brake off ({'; '.join(calm)})."))
    if not brake.get("enabled", True):
        out.append(("neutral", "The stress brake is switched off in settings."))

    mi = panel.market_index
    if len(mi) >= 200:
        trend = float(mi.iloc[-1] / mi.iloc[-200:].mean() - 1)
        out.append(("good" if trend > 0 else "warn",
                    f"The market (equal-weight universe) is {abs(trend):.1%} "
                    f"{'above' if trend > 0 else 'below'} its 200-day average."))
    close = panel.close.iloc[-60:]
    above = (close.iloc[-1] > close.iloc[-50:].mean()).where(panel.universe.iloc[-1])
    if above.notna().any():
        b = float(above.mean())
        out.append(("good" if b > 0.6 else "warn" if b < 0.4 else "neutral",
                    f"{b:.0%} of the universe is above its 50-day average."))
    ten = _series(panel, "DGS10")
    if len(ten) > MONTH:
        chg = float(ten.iloc[-1] - ten.iloc[-1 - MONTH])
        out.append(("neutral", f"10-year Treasury yield {ten.iloc[-1]:.2f}%, {chg:+.2f} pt over the past month."))
    return out
