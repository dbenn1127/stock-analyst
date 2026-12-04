"""Asset registry: which instruments the factory may test, checked against the data every night.

A spec may only name tickers whose registry row says ok. The checks, in plain words:
* the ticker is in the price data, and is a stock or an ETF;
* it is not a leveraged or inverse fund (they decay over time and would distort a test);
* it still trades (last price within 5 trading days of the newest date);
* it trades enough: median dollar volume over the last year above `min_dollar_volume`;
* few missing days: under 1% of its trading life.
History length is checked per spec (`check_spec`), since it depends on the spec's lookbacks.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from analyst.factory.rules import Bars


def folder(settings: dict) -> Path:
    p = Path(settings["runs_dir"]) / "factory"
    p.mkdir(parents=True, exist_ok=True)
    return p


def is_synthetic(panel) -> bool:
    return "XSMKT" in panel.tickers and "SPY" not in panel.tickers


def resolve(settings: dict, panel, ticker: str) -> str:
    if is_synthetic(panel):
        return settings["factory"]["synthetic_aliases"].get(ticker, ticker)
    return ticker


def refresh(settings: dict, panel, extra: list[str] | None = None) -> pd.DataFrame:
    cfg = settings["factory"]
    names = list(dict.fromkeys(list(cfg["registry_tickers"]) + list(extra or [])))
    close = panel.close
    last_date = close.index[-1]
    rows = []
    for t in names:
        src = resolve(settings, panel, t)
        row = {"ticker": t, "data_ticker": src, "ok": False, "problem": ""}
        if src not in close.columns:
            row["problem"] = "not in the price data"
            rows.append(row)
            continue
        a = panel.assets.loc[src]
        c = close[src]
        valid = c.notna()
        first, last = c.index[valid.argmax()], c.index[len(c) - 1 - valid[::-1].argmax()]
        life = valid.loc[first:last]
        dv = panel.dollar_volume_of(src).loc[last - pd.DateOffset(years=1):].median()
        row.update({"type": a["type"], "leveraged": bool(a["leveraged"]), "inverse": bool(a["inverse"]),
                    "first": str(first.date()), "last": str(last.date()),
                    "missing_share": round(float(1 - life.mean()), 4),
                    "median_dollar_volume": float(dv) if np.isfinite(dv) else 0.0})
        problems = []
        if a["type"] not in ("stock", "etf"):
            problems.append(f"type is {a['type']}")
        if a["leveraged"] or a["inverse"]:
            problems.append("leveraged or inverse fund")
        if close.index.get_loc(last) < len(close.index) - 6:
            problems.append(f"stopped trading on {last.date()}")
        if row["median_dollar_volume"] < cfg["min_dollar_volume"]:
            problems.append(f"thin: median ${row['median_dollar_volume'] / 1e6:.1f}M a day")
        if row["missing_share"] > 0.01:
            problems.append(f"{row['missing_share']:.1%} of days missing")
        row["ok"] = not problems
        row["problem"] = "; ".join(problems)
        rows.append(row)
    reg = pd.DataFrame(rows)
    reg.insert(0, "checked", str(last_date.date()))
    reg.to_csv(folder(settings) / "registry.csv", index=False)
    return reg


def load(settings: dict) -> pd.DataFrame | None:
    p = folder(settings) / "registry.csv"
    return pd.read_csv(p) if p.exists() else None


def check_tickers(reg: pd.DataFrame, tickers: list[str]) -> list[str]:
    out = []
    for t in tickers:
        row = reg[reg["ticker"] == t]
        if row.empty:
            out.append(f"{t}: not in the registry")
        elif not bool(row["ok"].iloc[0]):
            out.append(f"{t}: {row['problem'].iloc[0]}")
    return out


def load_bars(settings: dict, panel, tickers: list[str], end: pd.Timestamp | None = None) -> Bars:
    """OHLC for the tickers from the first day all of them trade, up to (not including) `end`.
    A missing day inside that range is filled flat at the previous close (and counted)."""
    src = [resolve(settings, panel, t) for t in tickers]
    tables = {}
    for f in ("open", "high", "low", "close"):
        df = getattr(panel, f)[src].astype("float64")
        if end is not None:
            df = df.loc[:end - pd.Timedelta(days=1)]
        tables[f] = df
    c = tables["close"]
    start = c.apply(lambda s: s.first_valid_index()).max()
    for f in tables:
        tables[f] = tables[f].loc[start:]
    c = tables["close"].ffill()
    filled = tables["open"].isna()
    o = tables["open"].fillna(c)
    h = tables["high"].fillna(c)
    l = tables["low"].fillna(c)  # noqa: E741
    # repair impossible bars (high below open/close, low above them) so logs stay valid
    h = np.maximum.reduce([h.to_numpy(), o.to_numpy(), c.to_numpy()])
    l = np.minimum.reduce([l.to_numpy(), o.to_numpy(), c.to_numpy()])  # noqa: E741
    macro = panel.macro.reindex(c.index) if panel.macro is not None else pd.DataFrame(index=c.index)
    bars = Bars(c.index, list(tickers), o.to_numpy(), h, l, c.to_numpy(), macro)
    bars.filled_days = int(filled.to_numpy().sum())
    return bars
