"""Synthetic market for testing the pipeline offline.

The data is fake, but built with the problems real data has: IPOs, bankruptcies,
buyouts, penny stocks, volatility regimes, sector ETFs, leveraged and inverse ETFs,
and stocks that react to interest rates and oil. Two small effects are planted so a
working pipeline has something to find:

* short-term reversal: stocks hit by a stock-specific drop over 5 days drift back
  (stronger when the VIX is above 25)
* medium-term momentum: stocks with good stock-specific news over 120 days keep drifting up

Nothing here says anything about real markets.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from analyst import store

SECTORS = ["Technology", "Financials", "Health Care", "Industrials", "Consumer Discretionary",
           "Consumer Staples", "Energy", "Utilities", "Materials", "Communication Services"]
SECTOR_CODES = ["TEC", "FIN", "HLC", "IND", "DIS", "STA", "ENE", "UTL", "MAT", "COM"]
# daily return per 1.00-point move in the 10-year yield, and per $1 move in oil
RATE_SENS = np.array([-0.03, 0.03, -0.01, 0.0, -0.02, -0.01, 0.01, -0.04, 0.0, -0.02])
OIL_SENS = np.array([0.0, 0.0, 0.0, -0.0005, -0.001, 0.0, 0.004, 0.0, 0.001, 0.0])


def _refuse_if_real_data(settings: dict) -> None:
    """Never overwrite real downloads with fake data."""
    raw = Path(settings["data_dir"]) / "raw"
    prices = store.data_files(raw / "prices")
    real_prices = [p for p in prices if not p.stem.startswith("synthetic-")]
    fake_prices = [p for p in prices if p.stem.startswith("synthetic-")]
    real_other = not fake_prices and (store.data_files(raw / "macro") or store.data_files(raw / "reference"))
    eodhd = store.data_files(raw / "eodhd" / "history") or store.data_files(raw / "eodhd" / "daily")
    if real_prices or real_other or eodhd:
        raise SystemExit(
            f"{raw} holds real downloads, and synthetic data would overwrite them. "
            "Set `source: massive` in config/settings.yaml (or pass --source massive), "
            "or delete the data folder first if you really want fake data.")


def generate(
    settings: dict,
    n_tickers: int = 400,
    start: str = "2014-01-02",
    end: str = "2026-11-30",
    seed: int = 7,
) -> None:
    _refuse_if_real_data(settings)
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start, end)
    T, N = len(dates), n_tickers
    tickers = [f"SYN{i:04d}" for i in range(N)]

    # --- listing and delisting -------------------------------------------------
    listed_from = np.zeros(N, dtype=int)
    ipo = rng.random(N) < 0.3
    listed_from[ipo] = rng.integers(0, int(T * 0.75), ipo.sum())
    listed_to = np.full(N, T)  # exclusive
    delist = rng.random(N) < 0.12
    kind = np.where(rng.random(N) < 0.5, "bankrupt", "acquired")
    for i in np.where(delist)[0]:
        lo = listed_from[i] + 300
        if lo < T - 20:
            listed_to[i] = rng.integers(lo, T - 10)
        else:
            delist[i] = False

    # --- macro drivers -----------------------------------------------------------
    log_vix = np.empty(T)
    log_vix[0] = np.log(16)
    for t in range(1, T):
        shock = rng.normal(0, 0.06) + (0.25 if rng.random() < 0.004 else 0.0)
        log_vix[t] = log_vix[t - 1] + 0.03 * (np.log(17) - log_vix[t - 1]) + shock
    vix = np.exp(log_vix)
    mkt = rng.normal(0.0003, 1.0, T) * vix / 100 / np.sqrt(252)
    d10 = rng.normal(0, 0.04, T)
    dgs10 = np.clip(2.5 + np.cumsum(d10), 0.5, 6.0)
    d_oil = rng.normal(0, 0.9, T)
    oil = np.clip(70 + np.cumsum(d_oil), 15, 140)

    # --- stock parameters ------------------------------------------------------
    beta = rng.uniform(0.6, 1.5, N)
    idio_vol = rng.uniform(0.012, 0.035, N)
    sector = rng.integers(0, 10, N)
    sector_ret = rng.normal(0, 0.006, (T, 10))
    base_volume = np.exp(rng.normal(np.log(1.5e6), 1.1, N))
    price0 = np.exp(rng.normal(np.log(30), 0.8, N))
    penny = rng.random(N) < 0.1
    price0[penny] = rng.uniform(2, 6, penny.sum())

    close = np.full((T, N), np.nan)
    opn = np.full((T, N), np.nan)
    shocks = np.zeros((T, N))  # stock-specific surprises; the planted effects key off these
    etf_ret = np.zeros((T, 11))  # 10 sector funds + the whole market
    prev = price0.copy()

    for t in range(T):
        alive = (t >= listed_from) & (t < listed_to)
        s5 = shocks[max(0, t - 5):t].sum(0)
        s120 = shocks[max(0, t - 120):t].sum(0)
        rev_k = 0.02 if vix[t - 1 if t else 0] > 25 else 0.01
        alpha = -rev_k * s5 + 0.0004 * s120
        noise = rng.standard_t(4, N) / np.sqrt(2) * idio_vol
        macro = RATE_SENS[sector] * d10[t] + OIL_SENS[sector] * d_oil[t]
        r = beta * mkt[t] + sector_ret[t, sector] + macro + alpha + noise
        # bankrupt names bleed out over their last 120 days; buyouts jump on the last day
        dying = delist & (kind == "bankrupt") & (t >= listed_to - 120) & alive
        r[dying] -= 0.012
        bought = delist & (kind == "acquired") & (t == listed_to - 1)
        r[bought] += 0.25
        r = np.clip(r, -0.6, 1.0)
        for k in range(10):
            members = alive & (sector == k)
            etf_ret[t, k] = r[members].mean() if members.any() else 0.0
        etf_ret[t, 10] = r[alive].mean()
        new_close = prev * (1 + r)
        overnight = 0.35 * r + rng.normal(0, 0.002, N)
        close[t, alive] = new_close[alive]
        opn[t, alive] = (prev * (1 + overnight))[alive]
        shocks[t] = np.where(alive, noise, 0.0)
        prev = np.where(alive, new_close, prev)  # unlisted names wait at their IPO price

    body = rng.normal(0, 1, (T, N))
    hi = np.fmax(opn, close) * (1 + np.abs(body) * idio_vol * 0.4)
    lo = np.fmin(opn, close) * (1 - np.abs(rng.normal(0, 1, (T, N))) * idio_vol * 0.4)
    daily_ret = np.vstack([np.zeros(N), close[1:] / close[:-1] - 1])
    volume = base_volume * np.exp(rng.normal(0, 0.3, (T, N)) + 8 * np.nan_to_num(np.abs(daily_ret)))
    volume = np.where(np.isnan(close), np.nan, np.round(volume))

    # --- ETFs: sector funds, a market fund, and leveraged / inverse versions --------------
    etfs = [(f"XS{c}", etf_ret[:, k], 1, SECTORS[k]) for k, c in enumerate(SECTOR_CODES)]
    etfs += [("XSMKT", etf_ret[:, 10], 1, None), ("XSMKT3X", etf_ret[:, 10], 3, None),
             ("XSTEC3X", etf_ret[:, 0], 3, "Technology"), ("XSMKTINV", etf_ret[:, 10], -1, None),
             ("XSMKT3INV", etf_ret[:, 10], -3, None)]
    e_close, e_open, e_hi, e_lo, e_vol = [], [], [], [], []
    for _, base_r, lev, _ in etfs:
        r = np.clip(lev * base_r, -0.9, 3.0)
        c = 50 * np.cumprod(1 + r)
        p = np.r_[50, c[:-1]]
        o = p * (1 + 0.35 * r)
        e_close.append(c)
        e_open.append(o)
        e_hi.append(np.fmax(o, c) * (1 + np.abs(rng.normal(0, 0.003, T)) * abs(lev)))
        e_lo.append(np.fmin(o, c) * (1 - np.abs(rng.normal(0, 0.003, T)) * abs(lev)))
        e_vol.append(np.round(np.exp(rng.normal(np.log(4e6), 0.3, T))))
    tickers += [e[0] for e in etfs]
    close = np.hstack([close, np.array(e_close).T])
    opn = np.hstack([opn, np.array(e_open).T])
    hi = np.hstack([hi, np.array(e_hi).T])
    lo = np.hstack([lo, np.array(e_lo).T])
    volume = np.hstack([volume, np.array(e_vol).T])

    # --- write prices, one file per year ----------------------------------------
    raw = Path(settings["data_dir"]) / "raw" / "prices"
    raw.mkdir(parents=True, exist_ok=True)
    for old in store.data_files(raw):
        old.unlink()
    frames = {"open": opn, "high": hi, "low": lo, "close": close, "volume": volume}
    long = None
    for field, arr in frames.items():
        s = pd.DataFrame(arr, index=dates, columns=tickers).stack(future_stack=True).rename(field)
        long = s.to_frame() if long is None else long.join(s)
    long = long.dropna(subset=["close"]).reset_index()
    long.columns = ["date", "ticker", "open", "high", "low", "close", "volume"]
    for year, chunk in long.groupby(long["date"].dt.year):
        store.save(chunk.reset_index(drop=True), raw / f"synthetic-{year}")

    # --- write asset labels --------------------------------------------------------
    assets = pd.DataFrame({
        "ticker": tickers,
        "name": [f"Synthetic stock {i}" for i in range(N)] + [f"Synthetic fund {e[0]}" for e in etfs],
        "type": ["stock"] * N + ["etf"] * len(etfs),
        "sector": [SECTORS[k] for k in sector] + [e[3] for e in etfs],
        "leveraged": [False] * N + [abs(e[2]) > 1 for e in etfs],
        "inverse": [False] * N + [e[2] < 0 for e in etfs],
    })
    ref = Path(settings["data_dir"]) / "raw" / "reference"
    ref.mkdir(parents=True, exist_ok=True)
    store.save(assets, ref / "assets")

    # --- write macro series -----------------------------------------------------
    macro_dir = Path(settings["data_dir"]) / "raw" / "macro"
    macro_dir.mkdir(parents=True, exist_ok=True)
    for old in store.data_files(macro_dir):
        old.unlink()
    rw = lambda start, sd: start + np.cumsum(rng.normal(0, sd, T))  # noqa: E731
    curve = np.clip(rw(0.8, 0.02), -1.2, 2.5)
    dgs2 = np.clip(dgs10 - curve, 0.1, 6.0)
    series = {
        "VIXCLS": vix,
        "VXVCLS": pd.Series(vix).ewm(span=40).mean().to_numpy() + 1.5,
        "DGS10": dgs10,
        "DGS2": dgs2,
        "T10Y2Y": dgs10 - dgs2,
        "DFF": np.round(np.clip(dgs2 - 0.2, 0.05, 6.0) * 4) / 4,
        "DTWEXBGS": rw(110, 0.25),
        "BAMLH0A0HYM2": np.clip(3 + 0.12 * (vix - 18) + rng.normal(0, 0.05, T), 2, 12),
        "T10YIE": np.clip(rw(2.2, 0.01), 0.5, 3.5),
        "DCOILWTICO": oil,
        "RRPONTSYD": np.clip(rw(500, 15), 0, 2500),
    }
    weekly = {"WALCL": rw(7e6, 8e3), "WTREGEN": np.clip(rw(7e5, 2e4), 5e4, 1.5e6),
              "NFCI": -0.4 + 0.03 * (vix - 18) + rng.normal(0, 0.02, T)}
    for sid, values in series.items():
        store.save(pd.DataFrame({"date": dates, "value": values}), macro_dir / sid)
    wed = dates.day_of_week == 2
    fri = dates.day_of_week == 4
    for sid, values in weekly.items():
        mask = fri if sid == "NFCI" else wed
        store.save(pd.DataFrame({"date": dates[mask], "value": values[mask]}), macro_dir / sid)

    n_del = int(delist.sum())
    print(f"Synthetic data: {N} stocks and {len(etfs)} ETFs, {T} days ({dates[0].date()} to "
          f"{dates[-1].date()}), {int(ipo.sum())} IPOs, {n_del} delistings.")
