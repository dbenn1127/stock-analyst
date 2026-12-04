"""Dollar volume: the money that changed hands in a ticker on a day.

It sets the universe's dollar-volume filter, the liquid half and the turnover feature, so it must
not use knowledge of what came later. Two readings of the vendor's data:

- Documented: adjusted close x the vendor's volume, with later dividends' drift taken out. The
  vendor documents its volume as split-adjusted, and across thousands of splits it is (the volume
  check shows the slope). Every ticker starts here. With no dividends it equals adjusted close x
  volume exactly; nothing in it depends on detecting splits.
- As traded: raw close x the vendor's volume. Right when the vendor's volume was never adjusted
  for what the adjusted close was adjusted for (restructurings, some extreme reverse splits).

The as-traded reading is used only when the documented number is impossible and the as-traded one
isn't. If both are impossible, dollar volume is left missing for the ticker and it's named. How
volume moved around each split is printed by the volume check but decides nothing: trading really
changes several-fold around reverse splits.

Days where the vendor's adjusted close is pinned at its cap (analyst/data/splits.py) have no dollar
volume on either reading: the adjusted price doesn't move there, so there's no usable return, and
the vendor's volume is often rounded down to a share or two. The panel removes those bars
(analyst/data/clean.py, rule 5), so a ticker is out of the universe on those days.

"Impossible" is a level test, on the other days:
T1. The ticker has MIN_DAYS or more days where the documented reading is EXPOSED (12x) or more above
    the as-traded one (net later reverse splits of 12x or more), and its median over those days is
    above T1_LIMIT.
    No real company with a 12-for-1 reverse split ahead of it traded $5B a day; AIG, the largest,
    was near $1B before its 1-for-20.
T2. Stocks only, the listing check's two catches computed the same way: a median above T2_MEDIAN a
    day over the days it would be in the universe, or a median above SPY's on the same days. So a
    stock that ends up with dollar volume can't be in either of those catches.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from analyst.data import splits

DOCUMENTED, AS_TRADED, MISSING = 0, 1, 2
NAMES = {DOCUMENTED: "documented", AS_TRADED: "as traded", MISSING: "missing"}
EXPOSED = 12.0     # documented / as-traded at or above this: a 12x+ later reverse split separates the readings
T1_LIMIT = 5e9     # median dollars a day over the exposed days
T2_MEDIAN = 15e9   # median dollars a day over universe days (the listing check's "beyond any US stock")
MIN_DAYS = 20      # T1 needs this many exposed days to speak
CHUNK = 400


def readings(close: np.ndarray, raw: np.ndarray, volume: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(documented, as traded) dollar volume per day and ticker; both missing on pinned days."""
    close, raw, volume = (np.asarray(x, dtype="float64") for x in (close, raw, volume))
    pin = splits.pinned(close, raw)
    with np.errstate(over="ignore", invalid="ignore"):
        doc, traded = close * volume * np.exp(splits.dividend_drift(close, raw)), raw * volume
    gone = pin | ~np.isfinite(close)  # no bar, no dollar volume (the panel removes pinned bars)
    return np.where(gone, np.nan, doc), np.where(gone, np.nan, traded)


def _rolling(x: np.ndarray, w: int) -> np.ndarray:
    return pd.DataFrame(x).rolling(w, min_periods=max(1, int(w * 0.75))).mean().to_numpy()


def _median(x: np.ndarray, where: np.ndarray, min_days: int = 1) -> np.ndarray:
    """Per column, the median of x over the rows where `where` holds; NaN with fewer than `min_days`."""
    y = np.where(where & np.isfinite(x), x, np.nan)
    n = np.isfinite(y).sum(axis=0)
    out = np.full(x.shape[1], np.nan)
    ok = n >= min_days
    if ok.any():
        out[ok] = np.nanmedian(y[:, ok], axis=0)
    return out


def level_tests(doc: np.ndarray, traded: np.ndarray, base: np.ndarray, spy: np.ndarray | None, is_stock: np.ndarray,
                universe: dict) -> pd.DataFrame:
    """Per ticker: the numbers each level test looks at, for both readings, and the outcome."""
    w, floor = universe["dollar_volume_window"], universe["min_dollar_volume"]
    with np.errstate(divide="ignore", invalid="ignore"):
        exposed = base & np.isfinite(doc) & np.isfinite(traded) & (traded > 0) & (doc / traded >= EXPOSED)
    out = {"exposed days": exposed.sum(axis=0)}
    fails = {}
    for name, x in (("documented", doc), ("as traded", traded)):
        with np.errstate(invalid="ignore"):
            member = base & (_rolling(x, w) > floor)  # the days it would be in the universe on this reading
        t1 = _median(x, exposed, MIN_DAYS)
        t2 = _median(x, member)
        vs_spy = _median(x / spy[:, None], member) if spy is not None else np.full(x.shape[1], np.nan)
        out[f"{name}: median on exposed days"] = t1
        out[f"{name}: median on universe days"] = t2
        out[f"{name}: median vs SPY"] = vs_spy
        with np.errstate(invalid="ignore"):
            fails[name] = (t1 > T1_LIMIT) | (is_stock & ((t2 > T2_MEDIAN) | (vs_spy > 1)))
    t = pd.DataFrame(out)
    code = np.full(doc.shape[1], DOCUMENTED, dtype=np.int8)
    code[fails["documented"] & ~fails["as traded"]] = AS_TRADED
    code[fails["documented"] & fails["as traded"]] = MISSING
    t["code"] = code
    t["dollar volume"] = [NAMES[c] for c in code]
    return t


def decide(close: np.ndarray, raw: np.ndarray, volume: np.ndarray, spy: np.ndarray | None, is_stock: np.ndarray,
           universe: dict) -> tuple[np.ndarray, pd.DataFrame]:
    """(dollar volume per day and ticker, the level-test table) for a block of tickers."""
    doc, traded = readings(close, raw, volume)
    has = np.isfinite(np.asarray(close, dtype="float64"))
    with np.errstate(invalid="ignore"):
        base = has & (np.asarray(raw, dtype="float64") > universe["min_price"]) \
            & (np.cumsum(has, axis=0) >= universe["min_history_days"])
    t = level_tests(doc, traded, base, spy, is_stock, universe)
    code = t["code"].to_numpy()
    dv = np.where(code[None, :] == AS_TRADED, traded, doc)
    dv = np.where(code[None, :] == MISSING, np.nan, dv)
    return dv, t


def build(fields: dict, assets: pd.DataFrame | None, universe: dict, chunk: int = CHUNK) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(the dollar-volume table, one line per ticker with its level tests) from a panel's price
    tables, a block of tickers at a time."""
    close, raw, volume = fields["close"], fields["close_raw"], fields["volume"]
    tickers = close.columns
    n = len(tickers)
    if assets is not None and len(assets):
        a = assets.set_index("ticker") if "ticker" in assets.columns else assets
        is_stock = (a["type"].reindex(tickers).astype(str) == "stock").to_numpy()
    else:
        is_stock = np.ones(n, dtype=bool)
    spy = None
    if "SPY" in tickers:
        j = tickers.get_loc("SPY")
        spy = readings(close.iloc[:, [j]].to_numpy(), raw.iloc[:, [j]].to_numpy(), volume.iloc[:, [j]].to_numpy())[0][:, 0]
        spy = np.where(spy > 0, spy, np.nan)
    out = np.empty(close.shape, dtype="float32")
    tables = []
    for a0 in range(0, n, chunk):
        cols = slice(a0, min(n, a0 + chunk))
        dv, t = decide(close.iloc[:, cols].to_numpy(), raw.iloc[:, cols].to_numpy(), volume.iloc[:, cols].to_numpy(),
                       spy, is_stock[cols], universe)
        with np.errstate(over="ignore"):
            out[:, cols] = dv.astype("float32")
        tables.append(t)
    table = pd.concat(tables, ignore_index=True)
    table.index = pd.Index(tickers, name="ticker")
    return pd.DataFrame(out, index=close.index, columns=tickers), table
