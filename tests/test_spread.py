"""The end-of-day spread estimate (EDGE, through the authors' `bidask` package): a known spread is
planted in made-up trades and recovered from the daily bars alone."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("bidask")

from analyst import runlog, spread  # noqa: E402


def bars(days: int, gap: float, seed: int, daily_vol: float = 0.02, steps: int = 390, p_trade: float = 1.0,
         p_day: float = 1.0):
    """Daily bars from made-up trades: a middle price that wanders, and every trade lands half the
    gap above or below it. On a day with no trade the bar repeats the last close (a frozen bar)."""
    rng = np.random.default_rng(seed)
    mid = np.exp(np.cumsum(rng.normal(0, daily_vol / np.sqrt(steps), days * steps))).reshape(days, steps)
    px = mid * (1 + rng.choice([-1.0, 1.0], (days, steps)) * gap / 2)
    traded = (rng.random((days, steps)) < p_trade) & (rng.random(days) < p_day)[:, None]
    O, H, L, C = (np.empty(days) for _ in range(4))
    frozen = np.zeros(days, dtype=bool)
    last = px[0, 0]
    for d in range(days):
        p = px[d, traded[d]]
        if len(p) == 0:
            O[d] = H[d] = L[d] = C[d] = last
            frozen[d] = True
        else:
            O[d], H[d], L[d], C[d] = p[0], p.max(), p.min(), p[-1]
            last = p[-1]
    return O, H, L, C, frozen


def windows(O, H, L, C, n: int = spread.WINDOW) -> np.ndarray:
    return np.array([spread.estimate(O[i:i + n], H[i:i + n], L[i:i + n], C[i:i + n]) for i in range(0, len(O) - n, n)])


def test_a_planted_spread_is_recovered_from_daily_bars():
    assert (spread.WINDOW, spread.MIN_BARS, spread.ADD, spread.FLOOR) == (63, 21, 0.0010, 0.0025)
    found = {}
    for gap in (0.01, 0.03):
        O, H, L, C, _ = bars(4000, gap, seed=1)
        w = windows(O, H, L, C)
        found[gap] = np.median(w)
        assert abs(np.median(w) - gap) < 0.08 * gap                        # the typical 63-day estimate: within 8%
        assert np.quantile(w, 0.1) > 0.7 * gap and np.quantile(w, 0.9) < 1.3 * gap
        assert abs(spread.estimate(O, H, L, C) - gap) < 0.05 * gap          # with years of bars: within 5%
    # a small gap in a stock that swings 2% a day is at the edge of what 63 days can see: noisy, and
    # the absolute value leans upward, so costs are overstated, not understated
    O, H, L, C, _ = bars(4000, 0.002, seed=1)
    small = windows(O, H, L, C)
    none = windows(*bars(4000, 0.0, seed=1)[:4])
    print(f"planted 1% and 3%: medians {found[0.01]:.3%}, {found[0.03]:.3%}; planted 0.2%: median {np.median(small):.3%} "
          f"(middle half {np.quantile(small, 0.25):.3%} to {np.quantile(small, 0.75):.3%}); no gap at all: median "
          f"{np.median(none):.3%}; a calm stock (1% a day), no gap: "
          f"{np.median(windows(*bars(4000, 0.0, seed=2, daily_vol=0.01)[:4])):.3%}")
    assert 0.0010 < np.median(small) < 0.0035 and np.median(small) > np.median(none)
    assert np.median(none) < 0.0025                                          # the floor it reads when there is no gap


def test_removed_frozen_bars_change_the_estimate_little():
    """A thinly traded stock has days with no trade. The vendor repeats the last close on those
    days; our cleaning removes such bars. EDGE is close to the planted gap either way."""
    out = []
    for gap, p_day, p_trade in ((0.01, 0.7, 0.05), (0.03, 0.5, 0.02)):
        O, H, L, C, frozen = bars(4000, gap, seed=3, p_trade=p_trade, p_day=p_day)
        gone = [np.where(frozen, np.nan, x) for x in (O, H, L, C)]
        kept, removed = windows(O, H, L, C), windows(*gone)
        out.append((gap, 1 - frozen.mean(), np.nanmedian(kept), np.nanmedian(removed), np.isnan(removed).mean()))
        assert 0.3 < frozen.mean() + 0.01 and abs(np.nanmedian(kept) - gap) < 0.15 * gap
        assert abs(np.nanmedian(removed) - gap) < 0.15 * gap                # frozen bars removed: still within 15%
        assert abs(np.nanmedian(removed) - np.nanmedian(kept)) < 0.10 * gap
    print("; ".join(f"planted {g:.0%}, traded on {t:.0%} of days: frozen bars kept {k:.3%}, removed {r:.3%} "
                    f"(no estimate in {n:.0%} of windows)" for g, t, k, r, n in out))
    # too few days with a bar: no estimate, so not bought
    O, H, L, C, frozen = bars(63, 0.01, seed=4, p_day=0.25, p_trade=0.05)
    gone = [np.where(frozen, np.nan, x) for x in (O, H, L, C)]
    assert (~frozen).sum() < spread.MIN_BARS and np.isnan(spread.estimate(*gone))
    assert np.isfinite(spread.estimate(O, H, L, C))                          # the frozen bars had counted as days
    cost = spread.round_trip([np.nan, 0.0004, 0.0100])
    assert np.isnan(cost[0]) and np.isclose(cost[1], 0.0025) and np.isclose(cost[2], 0.0110)   # no estimate; the floor; gap + 0.10%
    assert list(spread.tenths(np.arange(20.0))) == [1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10]


def test_the_check_prints_costs_only_and_logs_nothing(settings, panel, capsys):
    log = runlog.log_path(settings)
    before = log.read_text() if log.exists() else ""
    capsys.readouterr()
    out = spread.check(settings)
    text = capsys.readouterr().out
    assert (log.read_text() if log.exists() else "") == before               # nothing logged
    for part in ("Costs only", "Liquid half, median estimate", "Less-traded half", "rise as volume falls",
                 "By tenth of dollar volume", "By year", "no estimate", "median round-trip cost by the rule"):
        assert part in text
    for word in ("Sharpe", "per yr", "a year", "drawdown", "excess", "forecast"):
        assert word not in text
    t = out["rows"]
    assert list(out["by_tenth"].index) == list(range(10, 0, -1)) and t["tenth"].between(1, 10).all()
    days = np.unique(t["di"])
    assert (np.diff(days) == spread.EVERY).all() and panel.dates[days[-1]] < runlog.holdout_start(settings, panel.dates)
    assert panel.universe.to_numpy()[t["di"], t["tj"]].all()                 # universe members only
    # an estimate uses the 63 days ending on its day and nothing later
    O, H, L, C = (getattr(panel, f).to_numpy().copy() for f in ("open", "high", "low", "close"))
    di = int(days[5])
    names = t.loc[t["di"] == di, "tj"].to_numpy()
    first = spread.on_day(O, H, L, C, di, names)
    assert np.allclose(first, t.loc[t["di"] == di, "spread"], equal_nan=True)
    for x in (O, H, L, C):
        x[di + 1:] *= 1.5
        x[:di - spread.WINDOW + 1] *= 0.5
    assert np.allclose(spread.on_day(O, H, L, C, di, names), first, equal_nan=True)
    C[di - 5:di + 1] *= 1.01
    assert not np.allclose(spread.on_day(O, H, L, C, di, names), first, equal_nan=True)
