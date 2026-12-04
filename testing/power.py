"""How big must an edge be before a test can see it? Standard errors from real data.

    python testing/power.py                          # 21-day holds, default signals
    python testing/power.py --horizon 10
    python testing/power.py --signals atr_pct "ret:window=20" ma_ratio

Costs no test: it writes nothing to the run log and never reads the holdout.

On non-overlapping rebalance dates (every `horizon` trading days, 2008 to the holdout),
inside the liquid half of the universe (20-day dollar volume at or above the day's median),
it measures the return of three portfolios minus the liquid-half average, before costs:

  quintile   top 20% of names by the signal
  decile     top 10%
  top 20     the 20 highest names (a book like the portfolio)

  neutral    (with --neutral) the round-6 style-neutral spread: inside buckets of 5
             63-day-volatility groups x sector (at least 20 names; small sectors merged
             into "other" within their volatility group), top quintile minus the bucket
             average, buckets weighted by their number of names

and reports the standard deviation per period and the standard error of the average.
"edge for t=2.5" is the smallest true average edge per period that a test would expect to
show at t = 2.5 (the research rule for spending a test); "t=3.0" is about our current
Sidak bar. "random" ranks names by chance (several draws averaged): the noise floor any
signal faces. Real signals have somewhat larger errors because they lean on a style.

The standard error assumes periods are independent; trends across periods make it larger.
"""
from __future__ import annotations

import argparse
import copy
import sys
from pathlib import Path

import numpy as np
import pandas as pd

DEFAULT_SIGNALS = ["ret:window=20", "atr_pct", "ma_ratio", "rel_volume"]
RANDOM_DRAWS = 5


def spreads(values: np.ndarray, excess: np.ndarray, top_n: int = 20) -> tuple[float, float, float]:
    """Top quintile, top decile and top-N average minus the group average, for one date."""
    ok = np.isfinite(values) & np.isfinite(excess)
    v, x = values[ok], excess[ok]
    if len(v) < 5 * top_n:
        return np.nan, np.nan, np.nan
    order = np.argsort(-v, kind="stable")
    base = x.mean()
    q = x[order[: len(v) // 5]].mean() - base
    d = x[order[: len(v) // 10]].mean() - base
    t = x[order[:top_n]].mean() - base
    return q, d, t


def neutral_spread(values: np.ndarray, excess: np.ndarray, vol: np.ndarray, sector: np.ndarray,
                   min_names: int = 20) -> float:
    """Round-6 style-neutral top-quintile spread for one date (see the module notes)."""
    ok = np.isfinite(values) & np.isfinite(excess) & np.isfinite(vol)
    v, x, s = values[ok], excess[ok], sector[ok]
    if len(v) < 5 * min_names:
        return np.nan
    volq = np.minimum((pd.Series(vol[ok]).rank(method="first").to_numpy() - 1) * 5 // len(v), 4).astype(int)
    total, weight = 0.0, 0
    for q in range(5):
        inq = volq == q
        secs = pd.Series(s[inq])
        counts = secs.value_counts()
        label = secs.where(secs.map(counts).to_numpy() >= min_names, "other").to_numpy()
        for g in np.unique(label):
            members = np.flatnonzero(inq)[label == g]
            if len(members) < min_names:
                continue
            gv, gx = v[members], x[members]
            top = np.argsort(-gv, kind="stable")[: len(members) // 5]
            total += len(members) * (gx[top].mean() - gx.mean())
            weight += len(members)
    return total / weight if weight else np.nan


def summarize(rows: pd.DataFrame) -> pd.DataFrame:
    out = []
    for (sig, kind), g in rows.groupby(["signal", "portfolio"], sort=False):
        s = g["spread"].dropna()
        sd = float(s.std(ddof=1))
        se = sd / np.sqrt(len(s))
        out.append({"signal": sig, "portfolio": kind, "periods": len(s), "average": s.mean(),
                    "sd per period": sd, "standard error": se, "edge for t=2.5": 2.5 * se,
                    "edge for t=3.0": 3.0 * se})
    df = pd.DataFrame(out)
    if df["signal"].str.startswith("random").any():  # average the random draws into one row per portfolio
        rnd = df[df["signal"].str.startswith("random")]
        df = df[~df["signal"].str.startswith("random")]
        avg = rnd.groupby("portfolio", sort=False).mean(numeric_only=True).reset_index().assign(signal="random")
        df = pd.concat([avg[df.columns], df], ignore_index=True)
    return df


def collect(panel, excess: pd.DataFrame, dates_idx: np.ndarray, signals: list[str], seed: int = 0,
            neutral: bool = False) -> pd.DataFrame:
    from analyst.features import feature

    uni = panel.universe.to_numpy()
    adv = panel.avg_dollar_volume.to_numpy()
    X = excess.to_numpy()
    liquid = {}
    for di in dates_idx:
        members = uni[di] & np.isfinite(adv[di])
        if members.sum() < 100:
            continue
        cut = np.nanmedian(adv[di][members])
        liquid[di] = members & (adv[di] >= cut)
    rows = []
    vol, sector = {}, None
    if neutral:
        R = panel.ret.to_numpy()
        sector = panel.assets["sector"].fillna("Unknown").astype(str).to_numpy()
        for di in liquid:
            with np.errstate(all="ignore"), __import__("warnings").catch_warnings():
                __import__("warnings").simplefilter("ignore", RuntimeWarning)
                win = R[max(0, di - 62):di + 1]
                vol[di] = np.where(np.isfinite(win).sum(axis=0) >= 42, np.nanstd(win, axis=0), np.nan)
        del R

    def add(name, value_rows):
        for di, vals in value_rows:
            m = liquid[di]
            q, d, t = spreads(vals[m], X[di][m])
            rows.extend([(name, "quintile", di, q), (name, "decile", di, d), (name, "top 20", di, t)])
            if neutral:
                rows.append((name, "neutral", di, neutral_spread(vals[m], X[di][m], vol[di][m], sector[m])))

    rng = np.random.default_rng(seed)
    for k in range(RANDOM_DRAWS):
        add(f"random{k}", [(di, rng.random(X.shape[1])) for di in liquid])
    for spec in signals:
        f = feature(panel, spec)
        F = f.to_numpy() if isinstance(f, pd.DataFrame) else None
        if F is None:
            print(f"  skipped {spec}: not a per-stock indicator")
            continue
        add(spec, [(di, F[di].astype(float)) for di in liquid])
        del f, F
    return pd.DataFrame(rows, columns=["signal", "portfolio", "di", "spread"])


def main(argv: list[str]) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run from anywhere
    from analyst import runlog
    from analyst.config import load_settings
    from analyst.data.panel import load_panel
    from analyst.labels import compute_labels

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--horizon", type=int, default=21)
    ap.add_argument("--signals", nargs="*", default=DEFAULT_SIGNALS)
    ap.add_argument("--start", default="2008-01-01")
    ap.add_argument("--neutral", action="store_true", help="add the round-6 style-neutral spread")
    a = ap.parse_args(argv)

    settings = copy.deepcopy(load_settings())
    settings["labels"]["horizon"] = a.horizon
    panel = load_panel(settings, verbose=False)
    hstart = runlog.holdout_start(settings, panel.dates)
    print(f"Labels for {a.horizon}-day holds (first run builds and caches them)...")
    labels = compute_labels(panel)
    dates = panel.dates
    first = int(dates.searchsorted(pd.Timestamp(a.start)))
    last = int(dates.searchsorted(hstart)) - a.horizon - 2  # the whole window ends before the holdout
    idx = np.arange(first, max(first, last), a.horizon)
    print(f"{len(idx)} non-overlapping {a.horizon}-day periods, {dates[idx[0]].date()} to {dates[idx[-1]].date()}, "
          f"liquid half of the universe")
    rows = collect(panel, labels.excess, idx, a.signals, neutral=a.neutral)
    table = summarize(rows)
    table["periods"] = table["periods"].astype(int)
    for c in ["average", "sd per period", "standard error", "edge for t=2.5", "edge for t=3.0"]:
        table[c] = (table[c] * 100).map("{:+.2f}%".format if c == "average" else "{:.2f}%".format)
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        print(f"\nPer {a.horizon}-day period, before costs:\n")
        print(table.to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1:])
