"""The rule library: each rule turns prices into target weights, using only data up to each close.

A rule is `fn(bars, **params) -> weights`, an array of shape (days, assets) with values from 0
(cash) to 1, summing to at most 1 across assets on each day. The weight decided at day t's close
is traded at the next open (see engine.bar_returns). Long-only, no leverage: Derek's book.

To add a rule: write the function here, add it to RULES, and give it a docstring a non-quant can
read. Every rule must be causal; tests/test_factory.py checks that changing the future does not
change today's weight.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass
class Bars:
    """Daily open/high/low/close for a few instruments, plus macro series on the same dates."""
    dates: pd.DatetimeIndex
    tickers: list[str]
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray  # noqa: E741
    c: np.ndarray
    macro: pd.DataFrame = field(default_factory=pd.DataFrame)

    def __len__(self) -> int:
        return len(self.dates)

    def replace_prices(self, o, h, l, c) -> "Bars":  # noqa: E741
        return Bars(self.dates, self.tickers, o, h, l, c, self.macro)

    def head(self, n: int) -> "Bars":
        return Bars(self.dates[:n], self.tickers, self.o[:n], self.h[:n], self.l[:n], self.c[:n],
                    self.macro.iloc[:n] if len(self.macro) else self.macro)


# --- helpers ---------------------------------------------------------------------------------
def _df(a: np.ndarray) -> pd.DataFrame:
    return pd.DataFrame(a)


def sma(a: np.ndarray, n: int) -> np.ndarray:
    return _df(a).rolling(int(n), min_periods=int(n)).mean().to_numpy()


def rsi(c: np.ndarray, n: int) -> np.ndarray:
    d = np.diff(c, axis=0, prepend=np.nan)
    up = _df(np.clip(d, 0, None)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean().to_numpy()
    dn = _df(np.clip(-d, 0, None)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        return 100 - 100 / (1 + up / dn)


def hold_between(entry: np.ndarray, exit_: np.ndarray) -> np.ndarray:
    """In the position from an entry day until the next exit day (exit wins a tie)."""
    state = np.where(exit_, 0.0, np.where(entry, 1.0, np.nan))
    return _df(state).ffill().fillna(0.0).to_numpy()


def equal_split(on: np.ndarray) -> np.ndarray:
    """Each instrument that is 'on' gets 1/(number of instruments) of the account."""
    return on.astype(float) / on.shape[1]


# --- rules -------------------------------------------------------------------------------------
def trend_ma(bars: Bars, lookback: int, band: float = 0.0) -> np.ndarray:
    """Hold while the close is above its `lookback`-day average by more than `band` (e.g. 0.01 = 1%)."""
    return equal_split(np.nan_to_num(bars.c > sma(bars.c, lookback) * (1 + band)) > 0)


def tsmom(bars: Bars, lookback: int, threshold: float = 0.0) -> np.ndarray:
    """Hold while the return over the last `lookback` days is above `threshold`."""
    past = np.roll(bars.c, lookback, axis=0)
    past[:lookback] = np.nan
    with np.errstate(invalid="ignore"):
        return equal_split(np.nan_to_num(bars.c / past - 1 > threshold) > 0)


def rsi_pullback(bars: Bars, rsi_window: int, entry: float, trend: int = 200, exit_ma: int = 5) -> np.ndarray:
    """Buy a short, sharp dip inside an uptrend: enter when RSI(`rsi_window`) falls below `entry`
    while the close is above its `trend`-day average; sell when the close gets back above its
    `exit_ma`-day average."""
    r = rsi(bars.c, int(rsi_window))
    with np.errstate(invalid="ignore"):
        ent = (r < entry) & (bars.c > sma(bars.c, trend))
        ext = bars.c > sma(bars.c, exit_ma)
    return equal_split(hold_between(ent, ext) > 0)


def breakout(bars: Bars, lookback: int, exit_frac: float = 0.5) -> np.ndarray:
    """Buy when the close reaches the highest high of the previous `lookback` days; sell when it
    falls to the lowest low of the previous `lookback * exit_frac` days."""
    n_exit = max(2, int(round(lookback * exit_frac)))
    hi = _df(bars.h).rolling(int(lookback)).max().shift(1).to_numpy()
    lo = _df(bars.l).rolling(n_exit).min().shift(1).to_numpy()
    with np.errstate(invalid="ignore"):
        return equal_split(hold_between(bars.c >= hi, bars.c <= lo) > 0)


def vix_curve(bars: Bars, lookback: int, threshold: float) -> np.ndarray:
    """Hold while the VIX curve is calm: the `lookback`-day average of VIX / 3-month VIX is below
    `threshold` (below 1 means normal 'contango'; above 1 means traders pay up for near-term
    protection). Uses FRED VIXCLS and VXVCLS, already lagged by their release delay."""
    if not {"VIXCLS", "VXVCLS"} <= set(bars.macro.columns):
        raise ValueError("vix_curve needs macro series VIXCLS and VXVCLS (python -m analyst fetch-macro)")
    ratio = (bars.macro["VIXCLS"] / bars.macro["VXVCLS"]).ffill().to_numpy()
    calm = pd.Series(ratio).rolling(int(lookback), min_periods=int(lookback)).mean().to_numpy() < threshold
    return equal_split(np.repeat(calm[:, None], len(bars.tickers), axis=1))


def rotation(bars: Bars, lookback: int, top: int = 1) -> np.ndarray:
    """Every day, hold the `top` instruments with the best `lookback`-day return, each 1/`top` of
    the account, but only those whose return is positive (otherwise that slice sits in cash)."""
    past = np.roll(bars.c, lookback, axis=0)
    past[:lookback] = np.nan
    with np.errstate(invalid="ignore"):
        mom = bars.c / past - 1
    m = np.where(np.isfinite(mom), mom, -np.inf)
    order = np.argsort(-m, axis=1)
    w = np.zeros_like(bars.c)
    rows = np.arange(len(w))
    for k in range(min(int(top), w.shape[1])):
        pick = order[:, k]
        good = m[rows, pick] > 0
        w[rows[good], pick[good]] += 1.0 / int(top)
    return w


def _ewma_vol(c: np.ndarray, span: int) -> np.ndarray:
    """Recent volatility per year: recent days count more, with a 'half-life' set by `span`."""
    r = np.diff(np.log(c), axis=0, prepend=np.nan)
    return np.sqrt(_df(r * r).ewm(span=int(span), min_periods=int(span)).mean().to_numpy() * 252)


def vol_target(bars: Bars, lookback: int, target: float) -> np.ndarray:
    """Hold more when the market is calm and less when it is stormy: the weight is `target`
    (a yearly volatility, e.g. 0.12 = 12%) divided by recent volatility over about `lookback`
    days, never above 1 (no borrowing). The rest sits in cash. With several instruments each
    gets an equal slice sized this way."""
    with np.errstate(divide="ignore", invalid="ignore"):
        w = np.minimum(1.0, target / _ewma_vol(bars.c, lookback))
    return np.nan_to_num(w) / bars.c.shape[1]


def tsmom_volscaled(bars: Bars, lookback: int, vol_window: int = 60) -> np.ndarray:
    """Hold each instrument whose return over the last `lookback` days is positive, sized so
    that calmer instruments get more money and each carries about the same risk: an
    instrument's slice is (1 / its volatility) divided by the sum of 1 / volatility over ALL the
    instruments. Slices of instruments that are 'off' stay in cash, so the total never exceeds 1."""
    past = np.roll(bars.c, lookback, axis=0)
    past[:lookback] = np.nan
    with np.errstate(divide="ignore", invalid="ignore"):
        on = np.nan_to_num(bars.c / past - 1 > 0) > 0
        inv = 1.0 / _ewma_vol(bars.c, vol_window)
    inv = np.where(np.isfinite(inv), inv, 0.0)
    total = inv.sum(axis=1, keepdims=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.nan_to_num(np.where(total > 0, on * inv / total, 0.0))


def _nyse_holidays(start, end) -> pd.DatetimeIndex:
    """Regular NYSE holidays from the calendar rules (one-off closures such as storms are not
    included; a day off by one there moves an entry by a day, nothing more)."""
    from pandas.tseries import holiday as h

    class NYSE(h.AbstractHolidayCalendar):
        rules = [h.Holiday("New Year", month=1, day=1, observance=h.sunday_to_monday),
                 h.USMartinLutherKingJr, h.USPresidentsDay, h.GoodFriday, h.USMemorialDay,
                 h.Holiday("Juneteenth", month=6, day=19, start_date="2022-01-01", observance=h.nearest_workday),
                 h.Holiday("Independence Day", month=7, day=4, observance=h.nearest_workday),
                 h.USLaborDay, h.USThanksgivingDay,
                 h.Holiday("Christmas", month=12, day=25, observance=h.nearest_workday)]

    return NYSE().holidays(start, end)


_MONTH_CACHE: dict = {}


def month_position(dates: pd.DatetimeIndex) -> tuple[np.ndarray, np.ndarray]:
    """For each date: (trading days left in its month after it, its trading-day number in the
    month), counted from the calendar (weekdays minus regular NYSE holidays). Nothing here
    looks at later rows of the price data, so it is known on the day itself."""
    key = (dates[0], dates[-1], len(dates))
    if key in _MONTH_CACHE:      # the calendar is rebuilt thousands of times in a shuffle test otherwise
        return _MONTH_CACHE[key]
    first = dates.min().to_period("M").start_time
    last = dates.max().to_period("M").end_time.normalize()
    sessions = pd.bdate_range(first, last).difference(_nyse_holidays(first, last))
    month = sessions.to_period("M")
    number = pd.Series(1, index=sessions).groupby(month).cumsum()
    total = pd.Series(1, index=sessions).groupby(month).transform("sum")
    pos = np.clip(sessions.searchsorted(dates, side="right") - 1, 0, None)   # last session on or before the date
    if len(_MONTH_CACHE) > 16:
        _MONTH_CACHE.clear()
    _MONTH_CACHE[key] = (total.to_numpy() - number.to_numpy())[pos], number.to_numpy()[pos]
    return _MONTH_CACHE[key]


def month_end(bars: Bars, last_days: int, first_days: int = 0) -> np.ndarray:
    """Hold only around the turn of the month: buy at the open after the close that has
    `last_days` trading days of the month left, and stay in through the first `first_days`
    trading days of the new month (0 = sell at the first open of the new month). Cash otherwise.
    The days left in the month come from the calendar, never from later prices."""
    left, number = month_position(bars.dates)
    on = ((left >= 1) & (left <= last_days)) | ((left == 0) & (first_days >= 1)) | (number <= first_days - 1)
    return equal_split(np.repeat(on[:, None], len(bars.tickers), axis=1))


def random_entry(bars: Bars, hold: int, variant: int = 0, seed: int = 0) -> np.ndarray:
    """No edge by construction (for the size check only): enters on random days, about half the
    time in the market, and holds `hold` days. It never looks at prices."""
    rng = np.random.default_rng([int(seed), int(hold), int(variant)])
    n = len(bars)
    entry = rng.random(n) < 1.0 / (2 * hold)
    on = pd.Series(entry.astype(float)).rolling(int(hold), min_periods=1).max().to_numpy() > 0
    return equal_split(np.repeat(on[:, None], len(bars.tickers), axis=1))


RULES = {f.__name__: f for f in (trend_ma, tsmom, rsi_pullback, breakout, vix_curve, rotation, vol_target,
                                    tsmom_volscaled, month_end, random_entry)}

# the largest lookback-like parameter, so the warm-up period can be checked
LOOKBACK_PARAMS = ("lookback", "trend", "rsi_window", "exit_ma", "vol_window")
