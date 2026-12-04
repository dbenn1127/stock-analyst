"""Starter indicator pool. Every function may use only data up to and including each date.

The lookahead test in tests/test_no_lookahead.py checks every registered indicator
automatically, including any you add.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from analyst.indicators import indicator


# --- helpers -----------------------------------------------------------------------
def _sma(df, window):
    return df.rolling(window, min_periods=window).mean()


def _atr(p, window=14):
    prev = p.close.shift(1)
    tr = np.fmax(p.high - p.low, np.fmax((p.high - prev).abs(), (p.low - prev).abs()))
    return tr.ewm(alpha=1 / window, min_periods=window).mean()


def _rolling_beta(r, x, window, chunk=1500):
    """Rolling regression slope of each stock's returns on x, a block of tickers at a time
    so memory stays bounded however many stocks there are."""
    mp = window // 2
    xs = x.astype("float64")
    mean_x = xs.rolling(window, min_periods=mp).mean().to_numpy()
    var_x = xs.rolling(window, min_periods=mp).var(ddof=0).to_numpy()
    var_x = np.where(var_x == 0, np.nan, var_x)
    out = np.full(r.shape, np.nan, dtype="float32")
    for c0 in range(0, r.shape[1], chunk):
        block = r.iloc[:, c0:c0 + chunk].astype("float64")
        mean_xy = block.mul(xs, axis=0).rolling(window, min_periods=mp).mean().to_numpy()
        mean_r = block.rolling(window, min_periods=mp).mean().to_numpy()
        out[:, c0:c0 + chunk] = (mean_xy - mean_r * mean_x[:, None]) / var_x[:, None]
    return pd.DataFrame(out, index=r.index, columns=r.columns)


def _macro(p, series):
    if series not in p.macro.columns:
        raise KeyError(f"Macro series '{series}' not loaded. Have: {list(p.macro.columns)}")
    return p.macro[series]


# --- trend -----------------------------------------------------------------------
@indicator(family="trend")
def dist_ma(p, window=50):
    """Distance of the close from its moving average, in ATR units."""
    return (p.close - _sma(p.close, window)) / _atr(p)


@indicator(family="trend")
def ma_ratio(p, fast=50, slow=200):
    """Fast moving average over slow moving average, minus 1."""
    return _sma(p.close, fast) / _sma(p.close, slow) - 1


# --- momentum and mean reversion ----------------------------------------------------
@indicator(family="momentum")
def ret(p, window=5):
    """Return over the last `window` days."""
    return p.close / p.close.shift(window) - 1


@indicator(family="momentum")
def rel_strength(p, window=20):
    """Return over `window` days minus the median return of the stock's sector over the same
    days (the market's median when the sector is unknown). Medians ignore bad prints."""
    r = p.close / p.close.shift(window) - 1
    members = p.universe
    mkt = r.where(p.benchmark_members).median(axis=1)
    out = r.sub(mkt, axis=0)
    sectors = p.assets["sector"].reindex(p.tickers)
    for name in sectors.dropna().unique():
        cols = (sectors == name).to_numpy()
        peers = r.loc[:, cols].where(members.loc[:, cols]).median(axis=1)
        out.loc[:, cols] = r.loc[:, cols].sub(peers, axis=0).to_numpy()
    return out


@indicator(family="mean_reversion")
def rsi(p, window=14):
    """Wilder's RSI, 0 to 100."""
    delta = p.close.diff()
    up = delta.clip(lower=0).ewm(alpha=1 / window, min_periods=window).mean()
    down = (-delta.clip(upper=0)).ewm(alpha=1 / window, min_periods=window).mean()
    return 100 - 100 / (1 + up / down.replace(0, np.nan))


# --- volume and liquidity -------------------------------------------------------------
@indicator(family="volume")
def rel_volume(p, window=20):
    """Today's volume over the average of the previous `window` days."""
    return p.volume / p.volume.shift(1).rolling(window, min_periods=window).mean()


@indicator(family="volume")
def abnormal_volume(p, window=5, base=63):
    """Average volume over the last `window` days over the average of the `base` days before them."""
    recent = p.volume.rolling(window, min_periods=window).mean()
    normal = p.volume.shift(window).rolling(base, min_periods=base // 2).mean()
    return recent / normal.replace(0, np.nan)


@indicator(family="event")
def news_proxy(p, window=5, gap_atr=2.0, volume_x=3.0):
    """1 if the last `window` days had a probable news day: an overnight gap above `gap_atr` ATRs
    or volume above `volume_x` times its 63-day average. 0 otherwise. (Until real news dates exist.)"""
    atr = _atr(p).shift(1)
    gap = (p.open - p.close.shift(1)).abs() / atr
    vol = p.volume / p.volume.shift(1).rolling(63, min_periods=30).mean()
    news = ((gap > gap_atr) | (vol > volume_x)).astype("float32")
    seen = news.rolling(window, min_periods=1).max()
    return seen.where(atr.notna() & vol.notna().rolling(window, min_periods=1).max().astype(bool))


@indicator(family="event")
def filing_8k(p, window=5, before=1, earnings=0):
    """1 if an 8-K became knowable in the last `window` days or the `before` days ahead of them,
    else 0 (also 0 for stocks EDGAR has no company id for). earnings=1 counts only Item 2.02.
    Needs `python -m analyst fetch-filings` (synthetic data: all 0)."""
    from analyst.data.filings import knowable_table, load_8k

    found = load_8k(p.settings)
    if found is None and p.settings.get("source") != "synthetic":
        raise SystemExit("filing_8k needs 8-K data: run `python -m analyst fetch-filings` first.")
    events, _ = knowable_table(p.dates, p.tickers, found, "2.02" if earnings else None)
    seen = pd.DataFrame(events, index=p.dates, columns=p.tickers).rolling(window + before, min_periods=1).sum()
    return (seen > 0).astype("float32").where(p.close.notna())


@indicator(family="event")
def filing_coverage(p):
    """1 for stocks whose 8-K filings were looked up on EDGAR (listed today), 0 for the rest."""
    from analyst.data.filings import knowable_table, load_8k

    _, covered = knowable_table(p.dates[:1], p.tickers, load_8k(p.settings))
    out = pd.DataFrame(np.broadcast_to(covered.astype("float32"), p.close.shape), index=p.dates, columns=p.tickers)
    return out.where(p.close.notna())


@indicator(family="liquidity")
def amihud(p, window=20):
    """Average absolute return per million dollars traded (higher = less liquid)."""
    return (p.ret.abs() / (p.dollar_volume / 1e6)).rolling(window, min_periods=window).mean()


@indicator(family="liquidity")
def dollar_volume(p, window=20):
    """Average daily dollar volume (log10)."""
    return np.log10(p.dollar_volume.rolling(window, min_periods=window).mean())


# --- volatility -------------------------------------------------------------------
@indicator(family="volatility")
def atr_pct(p, window=14):
    """Average true range as a share of price."""
    return _atr(p, window) / p.close


@indicator(family="volatility")
def bb_width(p, window=20):
    """Bollinger band width: 4 standard deviations over the moving average."""
    return 4 * p.close.rolling(window, min_periods=window).std() / _sma(p.close, window)


# --- market-wide context --------------------------------------------------------------
@indicator(family="market")
def market_trend(p, window=200):
    """Equal-weight market index over its moving average, minus 1."""
    return p.market_index / p.market_index.rolling(window, min_periods=window).mean() - 1


@indicator(family="market")
def breadth(p, window=50):
    """Share of universe stocks above their moving average."""
    above = (p.close > _sma(p.close, window)).where(p.universe)
    return above.mean(axis=1)


# --- macro ------------------------------------------------------------------------
@indicator(family="macro")
def macro_level(p, series="VIXCLS"):
    """Latest known value of a macro series."""
    return _macro(p, series)


@indicator(family="macro")
def macro_change(p, series="VIXCLS", days=20):
    """Change in a macro series over `days` trading days."""
    s = _macro(p, series)
    return s - s.shift(days)


@indicator(family="macro")
def vix_term(p):
    """VIX minus 3-month VIX. Above zero means short-term stress."""
    return _macro(p, "VIXCLS") - _macro(p, "VXVCLS")


@indicator(family="macro")
def net_liquidity(p):
    """Fed balance sheet minus reverse repo and Treasury cash, in $ trillions (20-day change)."""
    # WALCL and WTREGEN are in $ millions; RRPONTSYD is in $ billions (check units on FRED)
    level = (_macro(p, "WALCL") - _macro(p, "WTREGEN") - _macro(p, "RRPONTSYD") * 1000) / 1e6
    return level - level.shift(20)


@indicator(family="macro")
def macro_beta(p, series="DGS10", window=252):
    """Each stock's rolling sensitivity of daily returns to daily changes in a macro series."""
    return _rolling_beta(p.ret, _macro(p, series).diff(), window)


@indicator(family="market")
def beta(p, window=252):
    """Each stock's rolling beta to the equal-weight market."""
    return _rolling_beta(p.ret, p.market_ret, window)


@indicator(family="macro")
def macro_exposure(p, series="DGS10", window=252, days=20):
    """Sensitivity to a macro series times its recent change: who the latest move helps or hurts."""
    s = _macro(p, series)
    return macro_beta(p, series, window).mul(s - s.shift(days), axis=0)
