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
def insider_cluster(p, window=21, min_insiders=2):
    """1 if at least `min_insiders` distinct officers or directors made non-routine open-market
    purchases ($10k+) that became knowable in the last `window` trading days (research R8-1).
    Purchases are matched to tickers by the issuer's SEC company id, so delisted and renamed
    listings are covered.
    Blank before 2009: the routine test needs 3 years of history and the SEC data starts in 2006.
    Needs `python -m analyst fetch-insiders` (synthetic data: all 0)."""
    from analyst.data import insiders

    buys = insiders.load(p.settings)
    if buys is None and p.settings.get("source") != "synthetic":
        raise SystemExit("insider_cluster needs the SEC insider data: run `python -m analyst fetch-insiders` first.")
    count = insiders.knowable_buyers(p.dates, p.tickers, p.close.to_numpy(), buys, window,
                                     insiders.company_columns(p))
    out = pd.DataFrame((count >= min_insiders).astype("float32"), index=p.dates, columns=p.tickers)
    out = out.where(p.close.notna())
    out.loc[out.index < pd.Timestamp("2009-01-01")] = np.nan
    return out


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


@indicator(family="volatility")
def realized_vol(p, window=21):
    """Standard deviation of daily returns over `window` days."""
    return p.ret.rolling(window, min_periods=int(window * 0.66)).std()


@indicator(family="volatility")
def max_ret(p, window=21):
    """Largest daily return over `window` days (the 'MAX' or lottery measure)."""
    return p.ret.rolling(window, min_periods=int(window * 0.66)).max()


def _liquid_half(p) -> pd.DataFrame:
    """Universe names with 20-day dollar volume at or above that day's universe median."""
    adv = p.avg_dollar_volume.where(p.universe)
    return p.universe & adv.ge(adv.median(axis=1), axis=0)


def _top_of_liquid(values: pd.DataFrame, liquid: pd.DataFrame, top: float, chunk: int = 512) -> pd.DataFrame:
    """True where a value is at or above the liquid half's (1 - top) quantile that day."""
    v = values.to_numpy(dtype="float32")
    m = liquid.to_numpy()
    out = np.zeros(v.shape, dtype=bool)
    for r0 in range(0, len(v), chunk):
        block = np.where(m[r0:r0 + chunk], v[r0:r0 + chunk], np.nan)
        with np.errstate(all="ignore"), __import__("warnings").catch_warnings():
            __import__("warnings").simplefilter("ignore", RuntimeWarning)
            cut = np.nanquantile(block, 1 - top, axis=1)
        out[r0:r0 + chunk] = v[r0:r0 + chunk] >= cut[:, None]
    return pd.DataFrame(out, index=values.index, columns=values.columns)


@indicator(family="veto")
def avoid_list(p, window=21, top=0.1):
    """1 if the stock is in the liquid half's top `top` on any of: realized volatility, largest daily
    return (MAX), or return over `window` days. Research R6-1: names to refuse to buy."""
    liquid = _liquid_half(p)
    vol = p.ret.rolling(window, min_periods=int(window * 0.66)).std()
    mx = p.ret.rolling(window, min_periods=int(window * 0.66)).max()
    r = p.close / p.close.shift(window) - 1
    flag = _top_of_liquid(vol, liquid, top) | _top_of_liquid(mx, liquid, top) | _top_of_liquid(r, liquid, top)
    known = vol.notna() & mx.notna() & r.notna()
    return flag.astype("float32").where(known)


@indicator(family="composite")
def composite_r6_2(p, min_bucket=0):
    """Research R6-2, frozen: equal-weight average of six signals' ranks inside style buckets
    (liquid half, 63-day volatility quintile x sector). Higher = buy. See composite_parts."""
    from analyst import neutral

    parts = composite_parts(p)
    liquid = _liquid_half(p).to_numpy()
    vol = p.ret.rolling(63, min_periods=int(63 * 0.66)).std().to_numpy()
    sectors = neutral.sector_codes(p)
    size = min_bucket or neutral.MIN_BUCKET
    total = np.zeros(liquid.shape, dtype="float64")
    count = np.zeros(liquid.shape, dtype="int8")
    for di in range(len(p.dates)):
        if liquid[di].sum() < neutral.VOL_BUCKETS * size:
            continue
        bucket = neutral.buckets_row(liquid[di], vol[di], sectors, min_size=size)
        if not (bucket >= 0).any():
            continue
        for name, values, keep in parts:
            v = values[di].astype("float64")
            if keep is None:
                r = neutral.bucket_rank(v, bucket)
            else:  # a conditional signal: ranked among the names meeting it; the rest get the middle
                r = neutral.bucket_rank(np.where(keep[di], v, np.nan), bucket)
                r = np.where(np.isfinite(r), r, np.where((bucket >= 0) & np.isfinite(v), 0.5, np.nan))
            ok = np.isfinite(r)
            total[di, ok] += r[ok]
            count[di] += ok
    out = np.where(count >= 4, total / np.maximum(count, 1), np.nan).astype("float32")
    return pd.DataFrame(out, index=p.dates, columns=p.tickers)


def composite_parts(p) -> list[tuple[str, np.ndarray, np.ndarray | None]]:
    """The six frozen R6-2 components as (name, values with higher = better, condition or None).

    1. sector-relative return over days t-24..t-3, only for high-turnover names (top 30% of the
       liquid half by turnover; turnover proxy = 21-day over 252-day average volume, because the
       data has no shares outstanding). Other names score the middle of their bucket.
    2. smooth path: minus information discreteness over the same days, where
       ID = sign(the stock's own return) x (share of down days - share of up days)
    3. price over the 52-week high (highest daily close over 252 days)
    4. minus the sector-relative 5-day return (short-term reversal)
    5. minus MAX, the largest daily return in 21 days
    6. calm volume shock: in the last 5 days, a day whose dollar volume was in the top 10% of its
       50-day window while the price moved less than 1 ATR (1 if so, else 0)
    """
    f32 = lambda df: df.to_numpy(dtype="float32")  # noqa: E731
    r = p.ret
    out = []
    mom = rel_strength(p, window=21).shift(3)
    turnover = p.volume.rolling(21, min_periods=15).mean() / p.volume.rolling(252, min_periods=126).mean()
    high_turnover = _top_of_liquid(turnover, _liquid_half(p), 0.3).to_numpy() & turnover.notna().to_numpy()
    out.append(("momentum_x_turnover", f32(mom), high_turnover))
    del turnover
    past = r.shift(3)
    up = (past > 0).astype("float32").where(past.notna()).rolling(21, min_periods=15).mean()
    down = (past < 0).astype("float32").where(past.notna()).rolling(21, min_periods=15).mean()
    raw = p.close.shift(3) / p.close.shift(24) - 1  # the stock's own return over the same days
    out.append(("smoothness", f32(-(np.sign(raw) * (down - up))), None))
    del past, up, down, mom, raw
    high = p.close.rolling(252, min_periods=200).max()
    out.append(("near_52w_high", f32(p.close / high), None))
    del high
    out.append(("reversal_5d", f32(-rel_strength(p, window=5)), None))
    out.append(("minus_max", f32(-max_ret(p, window=21)), None))
    dv = p.dollar_volume
    shock = dv >= dv.rolling(50, min_periods=40).quantile(0.9)
    calm = (p.close - p.close.shift(1)).abs() < _atr(p).shift(1)
    known = dv.notna() & r.notna()
    event = (shock & calm & known).astype("float32").rolling(5, min_periods=5).max()
    out.append(("calm_volume_shock", f32(event.where(known)), None))
    return out


# --- company financials (SEC XBRL, research R8-2) ------------------------------------------------
def _xbrl(p, field, carry=True):
    from analyst.data import xbrl

    facts, ciks = xbrl.load_for_panel(p)
    if facts is None:
        if p.settings.get("source") != "synthetic":
            raise SystemExit("This indicator needs SEC XBRL data: run `python -m analyst fetch-xbrl` first.")
        return pd.DataFrame(np.nan, index=p.dates, columns=p.tickers, dtype="float32")
    if field in xbrl.FIELDS_V2 and not (facts["field"] == field).any():
        raise SystemExit(f"The stored XBRL data predates `{field}`: run `python -m analyst fetch-xbrl` again "
                         "(it re-reads the downloaded file, no new download).")
    return xbrl.field_frame(p, facts, field, ciks, carry).where(p.close.notna())


def _shares_today_basis(p):
    from analyst.data import xbrl

    known = _xbrl(p, "shares", carry=False)
    adj = known * xbrl.split_factor(p)  # on the day each count became known
    return adj.ffill(limit=xbrl.STALE_DAYS).where(p.close.notna())


@indicator(family="fundamental")
def gross_profitability(p):
    """(Revenue - cost of revenue) over assets, trailing 4 quarters, as first filed (Novy-Marx 2013)."""
    return _xbrl(p, "gross_profit_ratio")


@indicator(family="fundamental")
def accruals(p):
    """(Net income - operating cash flow) over average assets, trailing 4 quarters (Sloan 1996)."""
    return _xbrl(p, "accruals")


@indicator(family="fundamental")
def asset_growth(p):
    """Assets over assets a year earlier, minus 1, as first filed (Cooper, Gulen & Schill 2008)."""
    return _xbrl(p, "asset_growth")


@indicator(family="fundamental")
def share_issuance(p, days=252):
    """log of split-adjusted shares outstanding now over `days` trading days earlier (Pontiff & Woodgate 2008)."""
    sh = _shares_today_basis(p)
    return np.log(sh / sh.shift(days))


@indicator(family="fundamental")
def market_cap(p):
    """Shares outstanding (latest filing, adjusted for later splits) x the price as it traded."""
    from analyst.data import xbrl

    sh = _shares_today_basis(p)
    raw = p.close_raw if p.close_raw is not None else p.close
    return sh / xbrl.split_factor(p) * raw


@indicator(family="fundamental")
def turnover(p, window=21):
    """Average daily share volume over `window` days / shares outstanding, both in today's shares.
    The volume is the shares as they traded put on today's basis with the same split reading as the
    share count, so a ticker whose vendor volume isn't really split-adjusted is still on one basis."""
    from analyst.data import xbrl

    sh = _shares_today_basis(p)
    volume = p.volume_traded * xbrl.split_factor(p) if p.volume_traded is not None else p.volume
    return volume.rolling(window, min_periods=int(window * 0.66)).mean() / sh


@indicator(family="fundamental")
def book_to_market(p):
    """Stockholders' equity (latest filing) over market cap. Negative equity stays negative (R13-1)."""
    return _xbrl(p, "equity") / market_cap(p)


@indicator(family="fundamental")
def earnings_yield(p):
    """Net income over the trailing 4 quarters, over market cap: the inverse of P/E, so losses rank low (R13-1)."""
    return _xbrl(p, "net_income_ttm") / market_cap(p)


@indicator(family="fundamental")
def roe(p):
    """Trailing-4-quarter net income over stockholders' equity, positive equity only (R13-2)."""
    return _xbrl(p, "roe")


@indicator(family="fundamental")
def leverage(p):
    """Total liabilities over total assets, as first filed (R13-2)."""
    return _xbrl(p, "leverage")


@indicator(family="fundamental")
def sue(p):
    """Seasonal earnings surprise: quarterly EPS minus the same quarter a year before, over the
    standard deviation of that change in the 8 quarters before; knowable at the filing (R13-3)."""
    return _xbrl(p, "sue")


# --- insider purchases beyond the cluster flag (R9-1 inputs) -------------------------------------
def _insider_buys(p):
    from analyst.data import insiders

    buys = insiders.load(p.settings)
    if buys is None and p.settings.get("source") != "synthetic":
        raise SystemExit("This indicator needs the SEC insider data: run `python -m analyst fetch-insiders` first.")
    return buys


def _insider_frame(p, values: np.ndarray) -> pd.DataFrame:
    out = pd.DataFrame(values, index=p.dates, columns=p.tickers).where(p.close.notna())
    out.loc[out.index < pd.Timestamp("2009-01-01")] = np.nan  # the routine rule needs 3 years of history
    return out


@indicator(family="event")
def insider_buyers(p, window=21):
    """Number of distinct officers or directors with a non-routine open-market purchase that became
    knowable in the last `window` trading days (0 when none). Blank before 2009."""
    from analyst.data import insiders

    return _insider_frame(p, insiders.knowable_buyers(p.dates, p.tickers, p.close.to_numpy(), _insider_buys(p), window,
                                                         insiders.company_columns(p)))


@indicator(family="event")
def insider_buy_size(p, window=21):
    """Dollars of non-routine insider purchases knowable in the last `window` days, over the stock's
    average daily dollar volume (0 when none). Blank before 2009."""
    from analyst.data import insiders

    dollars = insiders.buy_dollars(p.dates, p.tickers, p.close.to_numpy(), _insider_buys(p), window,
                                   insiders.company_columns(p))
    adv = p.avg_dollar_volume.to_numpy()
    with np.errstate(all="ignore"):
        return _insider_frame(p, np.where(adv > 0, dollars / adv, np.nan).astype("float32"))


@indicator(family="event")
def insider_days_since(p, cap=252):
    """Trading days since the latest non-routine insider purchase became knowable; blank when there
    was none in the last `cap` days (the trees read blank as "no recent buying")."""
    from analyst.data import insiders

    return _insider_frame(p, insiders.days_since_buy(p.dates, p.tickers, p.close.to_numpy(), _insider_buys(p), cap,
                                                        insiders.company_columns(p)))


@indicator(family="event")
def insider_officer_share(p, window=63):
    """Share of the non-routine purchases knowable in the last `window` days that were made by
    officers (the rest by directors). Blank with no purchases, or before `fetch-insiders` is rerun
    to store roles."""
    from analyst.data import insiders

    return _insider_frame(p, insiders.officer_share(p.dates, p.tickers, p.close.to_numpy(), _insider_buys(p), window,
                                                       insiders.company_columns(p)))


@indicator(family="event")
def days_to_earnings(p, cap=126):
    """Trading days until the expected next earnings report: the same report a year ago (an 8-K with
    Item 2.02) plus 252 trading days. 0 on the expected day; blank when none is expected within
    `cap` days or the company's 8-Ks weren't looked up. Uses only filings already knowable."""
    from analyst.data.filings import knowable_table, load_8k

    found = load_8k(p.settings)
    if found is None and p.settings.get("source") != "synthetic":
        raise SystemExit("days_to_earnings needs 8-K data: run `python -m analyst fetch-filings` first.")
    events, covered = knowable_table(p.dates, p.tickers, found, "2.02")
    n, m = events.shape
    nxt = np.full((n, m), 10 ** 9, dtype=np.int32)
    if n > 252:
        hit = events[:n - 252] > 0  # an earnings day d expects the next at d + 252
        rows = np.arange(252, n, dtype=np.int32)[:, None]
        nxt[252:] = np.where(hit, rows, np.int32(10 ** 9))
    nxt = np.minimum.accumulate(nxt[::-1], axis=0)[::-1]  # the next expected day at or after each day
    gap = (nxt - np.arange(n, dtype=np.int32)[:, None]).astype("float32")
    gap[(gap > cap) | ~covered[None, :]] = np.nan
    return pd.DataFrame(gap, index=p.dates, columns=p.tickers).where(p.close.notna())


# --- price context for R9-1 ---------------------------------------------------------------------
@indicator(family="momentum")
def momentum_12_1(p):
    """Return from 252 to 21 trading days ago (12 months, skipping the latest month)."""
    return p.close.shift(21) / p.close.shift(252) - 1


@indicator(family="trend")
def near_high(p, window=252):
    """Close over the highest close of the last `window` days (1 = at the 52-week high)."""
    return p.close / p.close.rolling(window, min_periods=int(window * 0.8)).max()


# --- live news read by Claude (research R7-4, shadow only) --------------------------------------
def _news(p, value):
    from analyst import news

    t = news.daily_table(p, value)
    return pd.DataFrame(np.nan, index=p.dates, columns=p.tickers, dtype="float32") if t is None else t


@indicator(family="news")
def news_tone(p, window=21):
    """Average of direction x surprise over articles in the last `window` days (blank with no news).
    Live only: scores exist from the first night of `news score`."""
    n = _news(p, "count").rolling(window, min_periods=1).sum()
    return (_news(p, "tone").rolling(window, min_periods=1).sum() / n.where(n > 0)).where(p.close.notna())


@indicator(family="news")
def news_material(p, window=21, base=63):
    """Articles with new information in the last `window` days over the stock's own `base`-day pace."""
    m = _news(p, "material")
    recent = m.rolling(window, min_periods=1).sum()
    normal = m.rolling(base, min_periods=window).sum() * window / base
    return (recent / normal.where(normal > 0)).where(p.close.notna())


@indicator(family="news")
def news_long_horizon(p, window=21):
    """Share of the last `window` days' articles whose effect plays out over months."""
    n = _news(p, "count").rolling(window, min_periods=1).sum()
    return (_news(p, "months").rolling(window, min_periods=1).sum() / n.where(n > 0)).where(p.close.notna())


# --- dividends (research R12-4, context for R9-1) -------------------------------------------------
def dividend_days(close_raw: pd.DataFrame, close: pd.DataFrame, lo=2e-4, hi=0.2) -> pd.DataFrame:
    """True on ex-dividend days, read from the adjustment factor (raw close / adjusted close): on an
    ex-date it drops by about dividend / price. Drops under `lo` are rounding; over `hi` are splits."""
    q = (close_raw / close).ffill()
    step = q / q.shift(1)
    return (step < 1 - lo) & (step > 1 - hi)


@indicator(family="fundamental")
def paid_dividend(p, window=252):
    """1 if the stock went ex-dividend in the last `window` trading days, else 0 (point-in-time by
    ex-date; needs raw closes, so blank on data without them). Use raw as context."""
    if p.close_raw is None:
        return pd.DataFrame(np.nan, index=p.dates, columns=p.tickers)
    ex = dividend_days(p.close_raw, p.close).astype("float32")
    seen = p.close.notna().astype("float32").rolling(window, min_periods=1).sum()
    out = (ex.rolling(window, min_periods=1).max() > 0).astype("float32")
    return out.where(p.close.notna() & (seen >= min(window, 63)))


# --- sector bubble signs (research R11-7, Greenwood, Shleifer & You 2019; for R9-1, used raw) -----
def _sector_weights(p):
    """Previous day's market cap (XBRL) as weights; 252-day average dollar volume where there's no
    XBRL data yet (`fetch-xbrl` not run, or synthetic data)."""
    try:
        w = market_cap(p)
    except SystemExit:
        w = None
    if w is None or not w.notna().to_numpy().any():
        w = p.dollar_volume.rolling(252, min_periods=126).mean()
    return w.where(p.universe).shift(1)


def _sector_series(p, values=None):
    """Per sector: (weighted daily return series, or the sector median of `values`), broadcast to members."""
    sectors = p.assets["sector"].reindex(p.tickers) if p.assets is not None else pd.Series(index=p.tickers)
    out = pd.DataFrame(np.nan, index=p.dates, columns=p.tickers, dtype="float64")
    w = _sector_weights(p) if values is None else None
    r = p.ret.where(p.universe)
    for name in sectors.dropna().unique():
        cols = (sectors == name).to_numpy()
        if values is None:
            ww = w.loc[:, cols].where(r.loc[:, cols].notna())
            series = (r.loc[:, cols] * ww).sum(axis=1, min_count=1) / ww.sum(axis=1, min_count=1)
        else:
            series = values.loc[:, cols].where(p.universe.loc[:, cols]).median(axis=1)
        out.loc[:, cols] = np.repeat(series.to_numpy()[:, None], cols.sum(), axis=1)
    return out


def _weighted_universe_ret(p):
    w = _sector_weights(p)
    r = p.ret.where(p.universe)
    w = w.where(r.notna())
    return (r * w).sum(axis=1, min_count=1) / w.sum(axis=1, min_count=1)


@indicator(family="sector")
def sector_runup(p, window=504):
    """The stock's sector's value-weighted return over `window` days minus the universe's (two years:
    the bubble screen of Greenwood, Shleifer & You). Same for every stock in a sector: use raw."""
    sec = (1 + _sector_series(p).fillna(0)).cumprod()
    mkt = (1 + _weighted_universe_ret(p).fillna(0)).cumprod()
    rel = sec / sec.shift(window) - 1
    return rel.sub(mkt / mkt.shift(window) - 1, axis=0).where(p.close.notna())


@indicator(family="sector")
def sector_acceleration(p, window=126):
    """The sector's last `window`-day value-weighted return minus the `window` days before that."""
    sec = (1 + _sector_series(p).fillna(0)).cumprod()
    last = sec / sec.shift(window) - 1
    return (last - last.shift(window)).where(p.close.notna())


@indicator(family="sector")
def sector_vol_change(p, window=63, lag=252):
    """The sector's `window`-day volatility (value-weighted daily returns) minus its level `lag` days earlier."""
    vol = _sector_series(p).rolling(window, min_periods=int(window * 0.66)).std()
    return (vol - vol.shift(lag)).where(p.close.notna())


@indicator(family="sector")
def sector_issuance(p):
    """Sector median of net share issuance (XBRL, last 12 months): a bubble sign when firms rush to sell stock."""
    return _sector_series(p, share_issuance(p)).where(p.close.notna())


# --- market-wide context --------------------------------------------------------------
@indicator(family="market")
def market_trend(p, window=200):
    """Equal-weight market index over its moving average, minus 1."""
    return p.market_index / p.market_index.rolling(window, min_periods=window).mean() - 1


@indicator(family="market")
def market_return(p, window=21):
    """Equal-weight universe return over `window` days (21, 63, 252 = 1, 3, 12 months). Same for
    every stock on a date: use raw, not ranked (research R11-2, for R9-1)."""
    return p.market_index / p.market_index.shift(window) - 1


@indicator(family="market")
def market_vol(p, window=21):
    """Standard deviation of the equal-weight universe's daily return over `window` days (raw, R11-2)."""
    return p.market_ret.rolling(window, min_periods=int(window * 0.66)).std()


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
