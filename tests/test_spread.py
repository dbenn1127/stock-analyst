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
    if p_trade >= 1 and p_day >= 1:                         # every trade happens: no frozen bars
        return px[:, 0], px.max(axis=1), px.min(axis=1), px[:, -1], np.zeros(days, dtype=bool)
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


def windows(O, H, L, C, n: int | None = None) -> np.ndarray:
    n = spread.WINDOW if n is None else n
    return np.array([spread.estimate(O[i:i + n], H[i:i + n], L[i:i + n], C[i:i + n]) for i in range(0, len(O) - n + 1, n)])


def swing(C: np.ndarray) -> float:
    return float(spread.swing_on_day(C[:, None], len(C) - 1, np.array([0]))[0])


def test_a_planted_spread_is_recovered_from_daily_bars():
    assert (spread.WINDOW, spread.MIN_BARS, spread.ADD, spread.FLOOR, spread.BLANK) == (252, 126, 0.0010, 0.0025, 0.06)
    n = spread.WINDOW
    found = {}
    for gap in (0.005, 0.01, 0.03):
        O, H, L, C, _ = bars(60 * n, gap, seed=1)
        w = windows(O, H, L, C)
        found[gap] = np.median(w)
        assert len(w) == 60 and abs(np.median(w) - gap) < 0.08 * gap        # the typical one-year estimate: within 8%
        assert np.quantile(w, 0.1) > 0.75 * gap and np.quantile(w, 0.9) < 1.25 * gap
        assert abs(spread.estimate(O, H, L, C) - gap) < 0.05 * gap          # with many years of bars: within 5%
    # a small gap in a stock that swings 2% a day is near the edge of what a year can see, and the
    # absolute value leans upward, so costs are overstated, not understated
    small = windows(*bars(60 * n, 0.002, seed=1)[:4])
    assert 0.0012 < np.median(small) < 0.0030
    # the blank reading: no gap at all, measured here over a few hundred one-year windows
    blank = {}
    for vol in (0.01, 0.02, 0.04):
        O, H, L, C, _ = bars(300 * n, 0.0, seed=7, daily_vol=vol)
        ratio = windows(O, H, L, C) / np.array([swing(C[i:i + n]) for i in range(0, 300 * n, n)])
        blank[vol] = np.median(ratio)
        assert len(ratio) == 300 and 0.05 < np.median(ratio) < 0.07         # about 0.06 x the daily swing
    assert abs(np.mean(list(blank.values())) - spread.BLANK) < 0.01
    short = windows(*bars(300 * 63, 0.0, seed=7)[:4], n=126) / 0.02         # fewer days, a higher floor
    assert np.median(short) > np.mean(list(blank.values()))
    print(f"planted 0.5%, 1%, 3%: medians {found[0.005]:.3%}, {found[0.01]:.3%}, {found[0.03]:.3%}; planted 0.2%: median "
          f"{np.median(small):.3%}; no gap at all, estimate over daily swing at 1%, 2%, 4% a day: "
          + ", ".join(f"{v:.3f}" for v in blank.values()))


def test_removed_frozen_bars_change_the_estimate_little():
    """A thinly traded stock has days with no trade. The vendor repeats the last close on those
    days; our cleaning removes such bars. EDGE is close to the planted gap either way."""
    n = spread.WINDOW
    out = []
    for gap, p_day, p_trade in ((0.01, 0.7, 0.05), (0.03, 0.6, 0.02)):
        O, H, L, C, frozen = bars(40 * n, gap, seed=3, p_trade=p_trade, p_day=p_day)
        gone = [np.where(frozen, np.nan, x) for x in (O, H, L, C)]
        kept, removed = windows(O, H, L, C), windows(*gone)
        out.append((gap, 1 - frozen.mean(), np.nanmedian(kept), np.nanmedian(removed), np.isnan(removed).mean()))
        assert frozen.mean() > 0.25 and abs(np.nanmedian(kept) - gap) < 0.15 * gap
        assert abs(np.nanmedian(removed) - gap) < 0.15 * gap                # frozen bars removed: still within 15%
        assert abs(np.nanmedian(removed) - np.nanmedian(kept)) < 0.10 * gap
    print("; ".join(f"planted {g:.0%}, traded on {t:.0%} of days: frozen bars kept {k:.3%}, removed {r:.3%} "
                    f"(no estimate in {m:.0%} of windows)" for g, t, k, r, m in out))
    # too few days with a bar: no estimate, so not bought
    O, H, L, C, frozen = bars(n, 0.01, seed=4, p_day=0.3, p_trade=0.05)
    gone = [np.where(frozen, np.nan, x) for x in (O, H, L, C)]
    assert (~frozen).sum() < spread.MIN_BARS and np.isnan(spread.estimate(*gone))
    assert np.isfinite(spread.estimate(O, H, L, C))                          # the frozen bars had counted as days
    cost = spread.round_trip([np.nan, 0.0004, 0.0100])
    assert np.isnan(cost[0]) and np.isclose(cost[1], 0.0025) and np.isclose(cost[2], 0.0110)   # no estimate; the floor; gap + 0.10%
    assert list(spread.tenths(np.arange(20.0))) == [1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10]


def _made_up_names(specs, seed: int) -> pd.DataFrame:
    """One day's rows for made-up names: (how many, daily swing, planted gap, dollar volume) each."""
    rows = []
    for k, (count, vol, gap, volume) in enumerate(specs):
        for i in range(count):
            O, H, L, C, _ = bars(spread.WINDOW, gap, seed=seed + 1000 * k + i, daily_vol=vol)
            rows.append({"di": 0, "dollar volume": volume * (1 + 0.001 * i), "spread": spread.estimate(O, H, L, C),
                         "swing": swing(C)})
    return pd.DataFrame(rows)


def test_the_two_way_reading_tells_a_gap_from_volatility():
    assert list(spread.groups([3.0, np.nan, 1.0, 2.0], 3)) == [3, 0, 1, 2]
    c = 100 * np.cumprod(1 + np.where(np.arange(spread.WINDOW) % 2 == 0, 0.01, -0.01))
    assert np.isclose(swing(c), np.std(c[1:] / c[:-1] - 1, ddof=1))
    # at each level of swing, a gap of 0.5% in the most-traded names and 1.5% in the least-traded: it sees the gap
    gaps = _made_up_names([spec for vol in (0.012, 0.022, 0.040)
                           for spec in ((60, vol, 0.005, 9e8), (60, vol, 0.015, 9e6))], seed=10)
    seen = spread.two_way(gaps)
    assert seen["by_third"] == {1: True, 2: True, 3: True} and seen["beyond"] and seen["reading"] == spread.BEYOND
    assert (seen["table"].loc[1] > 2 * seen["table"].loc[5]).all()                    # about three times, in every third
    assert abs(seen["table"].loc[5].median() - 0.005) < 0.001 and abs(seen["table"].loc[1].median() - 0.015) < 0.002
    assert (seen["names"].loc[[1, 5]] >= 10).all().all() and list(seen["table"].index) == [5, 4, 3, 2, 1]
    # no gap anywhere; inside each third of swing the least-traded names are the calmer ones: all it reads is swing
    blank = _made_up_names([(60, 0.008, 0.0, 9e6), (60, 0.012, 0.0, 9e8), (60, 0.018, 0.0, 9e6), (60, 0.026, 0.0, 9e8),
                            (60, 0.036, 0.0, 9e6), (60, 0.050, 0.0, 9e8)], seed=20)
    none = spread.two_way(blank)
    print("no gap, the estimate over the daily swing, by cell:", (none["table"] / none["swing"]).round(3).to_dict("list"))
    assert not any(none["by_third"].values()) and not none["beyond"] and none["reading"] == spread.LIMIT
    assert 0.04 < (blank["spread"] / blank["swing"]).median() < 0.08                   # the blank reading again
    assert (none["swing"].loc[1] < none["swing"].loc[5]).all()                         # same third, different swings
    assert (none["names"].loc[[1, 5]] >= 10).all().all()
    # one third out of order is enough for the cautious reading
    flipped = gaps.copy()
    calm = flipped["swing"] < flipped["swing"].quantile(1 / 3)
    flipped.loc[calm, "dollar volume"] = 1e16 / flipped.loc[calm, "dollar volume"]      # calmest third: the gaps the other way round
    part = spread.two_way(flipped)
    assert part["by_third"] == {1: False, 2: True, 3: True} and part["reading"] == spread.LIMIT


def _rows(cells) -> pd.DataFrame:
    """Rows written by hand, with no simulation: (daily swing, dollar volume, estimate) for 30 names each."""
    return pd.DataFrame([{"di": 0, "dollar volume": volume * (1 + 0.001 * i), "swing": vol * (1 + 0.0001 * i),
                          "spread": estimate} for vol, volume, estimate in cells for i in range(30)])


def test_the_reading_allows_for_a_less_traded_fifth_that_swings_more():
    assert spread.ALLOW == 0.08 and spread.BLANK == 0.06            # the allowance is the blank reading plus a margin
    # inside each third the least-traded names swing twice as much as the most-traded ones
    pairs = ((0.006, 0.012), (0.018, 0.036), (0.045, 0.090))
    by_hand = lambda share: spread.two_way(_rows([c for calm, wild in pairs  # noqa: E731
                                                  for c in ((calm, 9e8, share * calm), (wild, 9e6, share * wild))]))
    under, over = by_hand(spread.ALLOW - 0.01), by_hand(spread.ALLOW + 0.01)
    for k, (calm, wild) in enumerate(pairs, start=1):
        assert np.isclose(under["allowance"][k], spread.ALLOW * (wild - calm), rtol=1e-2)
        assert under["above"][k] > 0                                 # the old reading (just "above") would have said yes
    # an estimate that is only a share of the swing: "no" while that share is under ALLOW, "yes" once it is over
    assert not any(under["by_third"].values()) and under["reading"] == spread.LIMIT
    assert all(over["by_third"].values()) and over["reading"] == spread.BEYOND
    # a less-traded fifth that swings less gets no allowance (never a negative one), and a missing cell is a no
    calmer = spread.two_way(_rows([c for calm, wild in pairs for c in ((wild, 9e8, 0.001), (calm, 9e6, 0.002))]))
    assert all(v == 0 for v in calmer["allowance"].values()) and calmer["beyond"]
    gone = spread.two_way(_rows([(0.006, 9e8, 0.001), (0.012, 9e8, 0.001), (0.018, 9e8, 0.001), (0.036, 9e6, 0.002),
                                 (0.045, 9e8, 0.001), (0.090, 9e6, 0.002)]))
    assert gone["by_third"][1] is False and gone["reading"] == spread.LIMIT


def test_no_gap_reads_as_no_even_when_the_less_traded_names_swing_more():
    # made-up trades with no gap at all, 1,000 names a cell; inside each third of swing the least-traded names are
    # the more volatile ones (by about half as much again), so they read higher for no reason but their swing
    pairs = ((0.008, 0.012), (0.018, 0.026), (0.036, 0.050))
    blank = _made_up_names([(1000, calm, 0.0, 9e8) for calm, _ in pairs] + [(1000, wild, 0.0, 9e6) for _, wild in pairs],
                           seed=30)
    # the three fifths in between are filled with rows written by hand, so the outer fifths hold all the made-up names
    middle = pd.DataFrame([{"di": 0, "dollar volume": 9e7 * (1 + 0.0001 * i), "swing": (calm + wild) / 2, "spread": 0.001}
                           for calm, wild in pairs for i in range(3000)])
    two = spread.two_way(pd.concat([blank, middle], ignore_index=True))
    share = {k: two["above"][k] / (two["swing"].loc[1, k] - two["swing"].loc[5, k]) for k in (1, 2, 3)}
    print("no gap, least-traded more volatile, 1,000 names a cell: how far above, as a share of the extra swing:",
          {k: round(float(v), 3) for k, v in share.items()}, "reading by third:", two["by_third"])
    assert (two["names"].loc[[1, 5]] == 1000).all().all()
    assert (two["table"].loc[1] > 1.2 * two["table"].loc[5]).all()   # read without the allowance, every third says yes
    assert all(spread.BLANK - 0.015 < v < spread.BLANK + 0.015 for v in share.values())   # above by about the blank reading
    assert two["by_third"] == {1: False, 2: False, 3: False} and two["reading"] == spread.LIMIT
    # cells of 200 drawn again and again from those names: a third says yes less than one time in twenty
    rng = np.random.default_rng(5)
    est, sw = blank["spread"].to_numpy().reshape(6, 1000), blank["swing"].to_numpy().reshape(6, 1000)
    yes = np.zeros(3)
    for _ in range(1000):
        for k in range(3):
            a, b = rng.integers(0, 1000, 200), rng.integers(0, 1000, 200)
            above = np.nanmedian(est[3 + k, b]) - np.nanmedian(est[k, a])
            yes[k] += above > spread.ALLOW * max(0.0, np.median(sw[3 + k, b]) - np.median(sw[k, a]))
    print("cells of 200, share of draws in which a third says yes:", (yes / 1000).round(3))
    assert (yes / 1000 < 0.05).all()


def test_the_check_prints_costs_only_and_logs_nothing(settings, panel, capsys):
    log = runlog.log_path(settings)
    before = log.read_text() if log.exists() else ""
    capsys.readouterr()
    out = spread.check(settings)
    text = capsys.readouterr().out
    assert (log.read_text() if log.exists() else "") == before               # nothing logged
    for part in ("Costs only", "Liquid half, median estimate", "Less-traded half", "rise as volume falls",
                 "By tenth of dollar volume", "By year", "no estimate", "median round-trip cost by the rule",
                 "median daily swing", "blank reading (0.06 x swing)", "For description only", "alarm",
                 "Dollar volume by daily swing", "calmest third", "most volatile third", "Names in each cell",
                 "Is it seeing gaps or just price swing?"):
        assert part in text
    two = out["two_way"]
    assert two["reading"] in (spread.BEYOND, spread.LIMIT) and f"**{two['reading']}**" in text
    assert two["table"].shape == (5, 3) and two["beyond"] == all(two["by_third"].values())
    bt = out["by_tenth"]
    assert np.allclose(bt["blank reading (0.06 x swing)"], 0.06 * bt["median daily swing"])
    one = out["rows"].iloc[7]
    c = panel.close.to_numpy()[int(one["di"]) - spread.WINDOW + 1:int(one["di"]) + 1, int(one["tj"])].astype(float)
    assert np.isclose(one["swing"], np.nanstd(c[1:] / c[:-1] - 1, ddof=1))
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
