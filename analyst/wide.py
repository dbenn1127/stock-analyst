"""R9-1: one model on many kinds of information (research/plans/r9-1-wide-model.md).

A gradient-boosted tree model reads insider buying, 8-K filings, company financials and price
context together, so it can learn combinations ("insiders are buying AND the stock fell on no
news AND the company is profitable"). Everything here is frozen by the plan: the feature list,
the model settings and the walk-forward. Nothing is searched or tuned.

* Rows: the liquid half of the universe (20-day dollar volume at or above the day's median) on
  every 5th trading day, from 2009 (when the insider features start). Missing values stay
  missing: the trees handle them, and "no data" is information.
* Target: the stock's 21-day return from the next open minus the average of its volatility x
  sector bucket (the R6-0 standard), as a rank within the day (0 to 1).
* Features: continuous ones (financials, price context) as ranks within the day's liquid half;
  flags, counts and day counts as they are; market-wide and sector-wide values as they are.
* Model: sklearn's histogram gradient boosting, depth 4, learning rate 0.05, 300 trees, at least
  2,000 rows per leaf, L2 0.1.
* Walk-forward: retrained each January on everything before it, leaving out rows whose 21-day
  label would reach into the test year (the purge) plus 5 more days (the embargo). The first test
  year is the first with 3 years of rows behind it.
* G1: the out-of-sample forecast's style-neutral top-quintile spread on non-overlapping 21-day
  periods, measured exactly like `neutral`.

Beside it, as a description and not a trial (R13-6): the plain average of the financial and
momentum ranks, with each one pointed in its published direction, on the same periods.

    python -m analyst wide --se-only     # the noise level only: mean, t and p hidden, nothing logged
    python -m analyst wide --log         # the one test (kind "neutral"), only when testing clears it
"""
from __future__ import annotations

import copy
import time

import numpy as np
import pandas as pd

from analyst import neutral

HORIZON = 21
STEP = 5            # one row per stock every 5th trading day
EMBARGO = 5
START = "2009-01-01"
MIN_TRAIN_YEARS = 3
MODEL = dict(max_depth=4, learning_rate=0.05, max_iter=300, min_samples_leaf=2000, l2_regularization=0.1,
             early_stopping=False, random_state=0)

# (feature spec, family, how): "rank" = percentile within the day's liquid half, "raw" = as is
FEATURES = [
    ("insider_cluster", "insider", "raw"),
    ("insider_buyers:window=21", "insider", "raw"),
    ("insider_buyers:window=63", "insider", "raw"),
    ("insider_buy_size:window=21", "insider", "raw"),
    ("insider_days_since", "insider", "raw"),
    ("insider_officer_share", "insider", "raw"),
    ("filing_8k:window=5,before=0", "filings", "raw"),
    ("filing_8k:window=21,before=0", "filings", "raw"),
    ("filing_8k:window=5,before=0,earnings=1", "filings", "raw"),
    ("filing_8k:window=21,before=0,earnings=1", "filings", "raw"),
    ("days_to_earnings", "filings", "raw"),
    ("gross_profitability", "fundamental", "rank"),
    ("accruals", "fundamental", "rank"),
    ("asset_growth", "fundamental", "rank"),
    ("share_issuance", "fundamental", "rank"),
    ("market_cap", "fundamental", "rank"),
    ("turnover", "fundamental", "rank"),
    ("book_to_market", "fundamental", "rank"),
    ("earnings_yield", "fundamental", "rank"),
    ("roe", "fundamental", "rank"),
    ("leverage", "fundamental", "rank"),
    ("sue", "fundamental", "rank"),
    ("rel_strength:window=5", "price", "rank"),
    ("rel_strength:window=21", "price", "rank"),
    ("momentum_12_1", "price", "rank"),
    ("realized_vol:window=63", "price", "rank"),
    ("max_ret:window=21", "price", "rank"),
    ("near_high", "price", "rank"),
    ("rel_volume", "price", "rank"),
    ("market_return:window=21", "market", "raw"),
    ("market_return:window=63", "market", "raw"),
    ("market_return:window=252", "market", "raw"),
    ("market_vol:window=21", "market", "raw"),
    ("sector_runup", "sector", "raw"),
    ("sector_acceleration", "sector", "raw"),
    ("sector_vol_change", "sector", "raw"),
    ("sector_issuance", "sector", "raw"),
    ("paid_dividend", "dividend", "raw"),
]

# R13-6: the plain composite. Each rank pointed in its published direction, equal weights.
COMPOSITE = {"gross_profitability": 1, "accruals": -1, "asset_growth": -1, "share_issuance": -1,
             "book_to_market": 1, "earnings_yield": 1, "roe": 1, "leverage": -1, "sue": 1, "momentum_12_1": 1}
COMPOSITE_MIN = 4   # a name needs at least this many of the ten


# --- the rows -------------------------------------------------------------------------------------
def row_days(panel, hstart, start: str | None = None, horizon: int = HORIZON, step: int = STEP) -> tuple[np.ndarray, np.ndarray]:
    """(training-grid days, G1 period days) as positions in panel.dates, all before the holdout."""
    dates = panel.dates
    first = int(dates.searchsorted(pd.Timestamp(start or START)))
    last = int(dates.searchsorted(hstart)) - horizon - 2  # each label window ends before the holdout
    grid = np.arange(first, max(first, last), step)
    periods = np.arange(first, max(first, last), horizon)
    return grid, periods


def build_rows(panel, labels, days: np.ndarray) -> pd.DataFrame:
    """One row per liquid-half name per day: di, tj, bucket, the label (bucket-neutral return) and
    its rank within the day. Names without a bucket or a label keep NaN (predicted, not trained on)."""
    uni = panel.universe.to_numpy()
    adv = panel.avg_dollar_volume.to_numpy()
    R = panel.ret.to_numpy()
    X = labels.excess.to_numpy()
    sectors = neutral.sector_codes(panel)
    parts = []
    for di in days:
        liquid = neutral.liquid_half(adv[di], uni[di])
        tj = np.flatnonzero(liquid)
        if len(tj) < 5 * neutral.MIN_BUCKET:
            continue
        bucket = neutral.buckets_row(liquid, neutral.realized_vol(R, di), sectors)[tj]
        x = X[di, tj].astype("float64")
        ok = (bucket >= 0) & np.isfinite(x)
        y = np.full(len(tj), np.nan)
        if ok.any():
            means = pd.Series(x[ok]).groupby(bucket[ok]).transform("mean").to_numpy()
            y[ok] = x[ok] - means
        rank = pd.Series(y).rank(pct=True).to_numpy()
        parts.append(pd.DataFrame({"di": np.int32(di), "tj": tj.astype(np.int32), "bucket": bucket.astype(np.int32),
                                   "excess": x.astype("float32"), "y": y.astype("float32"),
                                   "y_rank": rank.astype("float32")}))
    if not parts:
        raise SystemExit("No day has enough liquid names for the style buckets; nothing to build.")
    return pd.concat(parts, ignore_index=True)


def add_features(panel, rows: pd.DataFrame, features=None, verbose: bool = True) -> pd.DataFrame:
    """Each feature's values on the rows, float32, one feature at a time (a full-size feature is
    hundreds of MB, so it's read, sampled and dropped before the next)."""
    from analyst.features import clear_memo, feature

    di, tj = rows["di"].to_numpy(), rows["tj"].to_numpy()
    out = {}
    for spec, family, how in (features or FEATURES):
        t0 = time.time()
        f = feature(panel, spec)
        if isinstance(f, pd.Series):  # market-wide: one value per date
            v = f.to_numpy(dtype="float32")[di]
        else:
            v = f.to_numpy()[di, tj].astype("float32")
        del f
        clear_memo()
        if how == "rank":
            v = pd.Series(v).groupby(di).rank(pct=True).to_numpy(dtype="float32")
        out[spec] = v
        if verbose:
            print(f"  {family:<11} {spec:<42} {np.isfinite(v).mean():>5.0%} of rows have a value "
                  f"({time.time() - t0:.0f}s)", flush=True)
    return pd.DataFrame(out, index=rows.index)


def composite(F: pd.DataFrame) -> np.ndarray:
    """R13-6: the average of the ten signed ranks; NaN with fewer than COMPOSITE_MIN of them."""
    parts = [F[c].to_numpy() if s > 0 else 1 - F[c].to_numpy() for c, s in COMPOSITE.items() if c in F]
    if not parts:
        return np.full(len(F), np.nan, dtype="float32")
    block = np.vstack(parts)
    n = np.isfinite(block).sum(axis=0)
    with np.errstate(all="ignore"):
        avg = np.nansum(block, axis=0) / np.maximum(n, 1)
    return np.where(n >= min(COMPOSITE_MIN, len(parts)), avg, np.nan).astype("float32")


# --- walk-forward ---------------------------------------------------------------------------------
def years_to_test(panel, grid: np.ndarray, periods: np.ndarray, min_years: int | None = None) -> list[int]:
    if not len(grid) or not len(periods):
        return []
    min_years = MIN_TRAIN_YEARS if min_years is None else min_years
    first = panel.dates[grid[0]]
    first_year = first.year + min_years + (0 if (first.month, first.day) <= (1, 10) else 1)
    last_year = panel.dates[periods[-1]].year
    return list(range(first_year, last_year + 1))


def walk_forward(panel, rows: pd.DataFrame, F: pd.DataFrame, grid: np.ndarray, periods: np.ndarray,
                 model: dict | None = None, horizon: int = HORIZON, embargo: int = EMBARGO,
                 min_years: int | None = None, verbose: bool = True) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(out-of-sample forecasts on the G1 period days, one line per test year about its fit)."""
    from sklearn.ensemble import HistGradientBoostingRegressor

    params = {**MODEL, **(model or {})}
    dates = panel.dates
    di = rows["di"].to_numpy()
    on_grid = np.isin(di, grid) & np.isfinite(rows["y_rank"].to_numpy())
    on_period = np.isin(di, periods)
    year_of = dates.year.to_numpy()[di]
    Xall = F.to_numpy(dtype="float32")
    y = rows["y_rank"].to_numpy()
    preds, info = [], []
    for year in years_to_test(panel, grid, periods, min_years):
        start_pos = int(dates.searchsorted(pd.Timestamp(year=year, month=1, day=1)))
        train = on_grid & (di <= start_pos - horizon - 1 - embargo)
        test = on_period & (year_of == year)
        if not test.any() or train.sum() < 4 * params["min_samples_leaf"]:
            continue
        t0 = time.time()
        Xtr = Xall[train]
        used = np.isfinite(Xtr).any(axis=0)  # a feature with no value yet in the training years is left out
        m = HistGradientBoostingRegressor(**params).fit(Xtr[:, used], y[train])
        del Xtr
        f = m.predict(Xall[test][:, used]).astype("float32")
        preds.append(pd.DataFrame({"di": di[test], "tj": rows["tj"].to_numpy()[test], "forecast": f}))
        info.append({"test year": year, "train rows": int(train.sum()),
                     "train from": str(dates[di[train].min()].date()), "train to": str(dates[di[train].max()].date()),
                     "test periods": int(len(np.unique(di[test]))), "test rows": int(test.sum()),
                     "features used": int(used.sum())})
        if verbose:
            print(f"  {year}: trained on {int(train.sum()):,} rows to {dates[di[train].max()].date()}, "
                  f"{int(len(np.unique(di[test])))} test periods ({time.time() - t0:.0f}s)", flush=True)
        del m
    if not preds:
        raise SystemExit("Not enough history for one test year (3 years of rows are needed before the first).")
    return pd.concat(preds, ignore_index=True), pd.DataFrame(info).set_index("test year")


def spreads(panel, labels, signal: pd.DataFrame, value: str) -> pd.DataFrame:
    """The style-neutral top-quintile spread per period for a sparse signal (columns di, tj, value),
    measured as `neutral.measure` does."""
    uni = panel.universe.to_numpy()
    adv = panel.avg_dollar_volume.to_numpy()
    R = panel.ret.to_numpy()
    X = labels.excess.to_numpy()
    sectors = neutral.sector_codes(panel)
    m = len(panel.tickers)
    out = []
    for di, g in signal.groupby("di", sort=True):
        liquid = neutral.liquid_half(adv[di], uni[di])
        if liquid.sum() < 5 * neutral.MIN_BUCKET:
            continue
        vals = np.full(m, np.nan)
        vals[g["tj"].to_numpy()] = g[value].to_numpy(dtype=float)
        bucket = neutral.buckets_row(liquid, neutral.realized_vol(R, di), sectors)
        neut, top = neutral.neutral_row(vals, X[di], bucket)
        out.append({"date": panel.dates[di], "neutral": neut, "raw": neutral.raw_row(vals, X[di], liquid),
                    "scored": int(np.isfinite(vals[liquid]).sum()), "names": int(liquid.sum()), "top": int(top.sum())})
    return pd.DataFrame(out, columns=["date", "neutral", "raw", "scored", "names", "top"])


# --- the run ---------------------------------------------------------------------------------------
def build(settings: dict, features=None, model: dict | None = None, verbose: bool = True) -> dict:
    """Everything up to the per-period spreads; nothing is printed about the mean."""
    from analyst import runlog
    from analyst.data.panel import load_panel
    from analyst.labels import compute_labels

    s = copy.deepcopy(settings)
    s["labels"]["horizon"] = HORIZON
    panel = load_panel(s, verbose=False)
    hstart = runlog.holdout_start(s, panel.dates)
    if verbose:
        print(f"Labels for {HORIZON}-day holds (the first run builds and caches them)...")
    labels = compute_labels(panel)
    grid, periods = row_days(panel, hstart)
    days = np.union1d(grid, periods)
    if verbose:
        print(f"Rows: the liquid half on {len(grid):,} training days (every {STEP}th) and {len(periods):,} "
              f"test-period days, {panel.dates[days[0]].date()} to {panel.dates[days[-1]].date()}.")
    rows = build_rows(panel, labels, days)
    if verbose:
        print(f"{len(rows):,} rows. Features, one at a time (the first run computes them; later runs read the cache):")
    F = add_features(panel, rows, features, verbose)
    if verbose:
        print("Walk-forward, one model per test year:")
    pred, folds = walk_forward(panel, rows, F, grid, periods, model, verbose=verbose)
    comp = rows[["di", "tj"]].assign(score=composite(F.rename(columns=lambda c: c.split(":")[0])))
    test_days = np.unique(pred["di"].to_numpy())
    comp = comp[np.isin(comp["di"].to_numpy(), test_days) & comp["score"].notna()]
    coverage = F[np.isin(rows["di"].to_numpy(), grid)].notna().mean().rename("share of training rows with a value")
    fam = {spec: family for spec, family, _ in (features or FEATURES)}
    coverage = coverage.to_frame().assign(family=[fam[c] for c in coverage.index]).rename_axis("feature")
    return {"panel": panel, "labels": labels, "pred": pred, "folds": folds, "coverage": coverage,
            "model_spread": spreads(panel, labels, pred, "forecast"),
            "composite_spread": spreads(panel, labels, comp, "score"), "settings": s}


def _noise(x: pd.Series) -> dict:
    x = x.dropna()
    sd = float(x.std(ddof=1)) if len(x) > 1 else np.nan
    return {"periods": int(len(x)), "sd": sd, "se": sd / np.sqrt(len(x)) if len(x) > 1 else np.nan}


def run(settings: dict, se_only: bool = True, log: bool = False, note: str = "", features=None,
        model: dict | None = None) -> dict:
    from analyst import runlog
    from analyst.diagnostics import md_table, save_report
    from analyst.metrics import pct, sidak_alpha

    if se_only == log:
        raise SystemExit("Use --se-only (the noise level, mean hidden) or --log (the one test, counted in the "
                         "run log). There's no unlogged look at the result.")
    b = build(settings, features, model)
    ms, cs = b["model_spread"], b["composite_spread"]
    first, last = ms["date"].min().date(), ms["date"].max().date()
    cov = md_table(b["coverage"][["family", "share of training rows with a value"]],
                   {"share of training rows with a value": "{:.0%}".format})
    folds = md_table(b["folds"], {"train rows": "{:,.0f}".format, "test rows": "{:,.0f}".format})
    setup = (f"Out-of-sample forecasts from {first} to {last}: one model per test year, trained on everything "
             f"before it less a {HORIZON}-day purge and a {EMBARGO}-day embargo. Liquid half, non-overlapping "
             f"{HORIZON}-day periods, before costs. Median names scored per period: {ms['scored'].median():.0f}.")
    if se_only:
        n1, n2 = _noise(ms["neutral"]), _noise(cs["neutral"])
        line = lambda n: (f"- periods: {n['periods']}\n- SD per period: {pct(n['sd'])}\n"  # noqa: E731
                          f"- SE of the average: {pct(n['se'])}\n"
                          f"- an edge of {pct(2.5 * n['se'])} would show at t = 2.5, {pct(3.0 * n['se'])} at t = 3.0\n")
        text = (f"# Noise level only: R9-1 wide model\n\nStyle-neutral top-quintile spread per {HORIZON}-day period. "
                f"Mean, t and p are hidden on purpose; nothing is logged.\n\n{setup}\n\n"
                f"## R9-1 (the tree model)\n\n{line(n1)}\n"
                f"## R13-6 (plain average of the financial and momentum ranks; a description, not a trial)\n\n{line(n2)}\n"
                f"## Walk-forward folds\n\n{folds}\n\n## Feature coverage\n\n{cov}\n")
        print(text)
        save_report(settings, "diagnostic", "r9_1_noise", text, None)
        return {"model": n1, "composite": n2, "folds": b["folds"], "coverage": b["coverage"]}

    stats_m, stats_c = neutral.stats(ms["neutral"]), neutral.stats(cs["neutral"])
    raw_m = neutral.stats(ms["raw"])
    headline = (f"R9-1 wide model: style-neutral top quintile {pct(stats_m['mean'])} per {HORIZON} days before costs, "
                f"SE {pct(stats_m['se'])}, t = {stats_m['t']:.2f} over {stats_m['periods']} periods; the plain composite "
                f"(R13-6, description) {pct(stats_c['mean'])}, t = {stats_c['t']:.2f}")
    table = pd.DataFrame({"R9-1 neutral": stats_m, "R9-1 raw (vs liquid half)": raw_m,
                          "R13-6 composite neutral (description)": stats_c}).T.rename_axis("spread")
    years = ms.assign(year=pd.DatetimeIndex(ms["date"]).year).groupby("year")["neutral"].mean().to_frame("R9-1")
    years["R13-6 composite"] = cs.assign(year=pd.DatetimeIndex(cs["date"]).year).groupby("year")["neutral"].mean()
    after = ms[ms["date"] >= "2016-01-01"]["neutral"].mean()
    fmt = {"periods": "{:.0f}".format, "mean": pct, "se": pct, "t": "{:.2f}".format, "p": "{:.4f}".format}
    text = "\n".join([
        "# R9-1 wide model: style-neutral spread", "", headline, "", setup
, "", md_table(table, fmt), "",
        f"After 2015 (the plan's kill check): {pct(after)} per period.", "",
        "## By year (average spread per period)", "", md_table(years, {"R9-1": pct, "R13-6 composite": pct}), "",
        "## Walk-forward folds", "", folds, "", "## Feature coverage", "", cov, ""])
    out = {"headline": headline, "model": stats_m, "composite": stats_c, "raw": raw_m, "after_2015": float(after)}
    from analyst.experiments import Result, finish

    test_no = runlog.tests_so_far(settings) + 1
    bar = sidak_alpha(settings["gates"]["alpha"], test_no)
    p = stats_m["p"]
    gates = [(f"Significant after {test_no} tests (p < {bar:.4f})", bool(np.isfinite(p) and p < bar),
              f"t = {stats_m['t']:.2f}, p = {p:.4f}"),
             ("Positive after 2015", bool(after > 0), pct(after))]
    metrics = {f"neutral_{k}": v for k, v in stats_m.items()} | {f"composite_{k}": v for k, v in stats_c.items()}
    metrics["after_2015"] = float(after)
    res = Result("neutral", "r9_1_wide", headline, p, bar, test_no, gates, metrics,
                 {"Spreads": table, "By year": years, "Folds": b["folds"], "Feature coverage": b["coverage"]},
                 [f for f, _, _ in (features or FEATURES)],
                 {"type": "neutral", "feature": "r9_1_wide", "horizon": HORIZON, "model": {**MODEL, **(model or {})},
                  "idea_id": "R9-1", "hypothesis": "Combinations of insider, filing, financial and price information "
                  "predict 21-day bucket-neutral returns: +0.30% per period expected (plan r9-1-wide-model.md)."})
    finish(settings, res, b["panel"].version, note)
    save_report(settings, "neutral", "r9_1_wide", text, {"periods.csv": ms, "composite_periods.csv": cs})
    return out
