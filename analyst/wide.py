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

Beside it (R13-6, counted as a second test because its result is seen): the plain average of the financial and
momentum ranks, with each one pointed in its published direction, on the same periods. A name
with fewer than 4 of the ten gets the neutral rank and stays in the cross-section.

    python -m analyst wide --se-only     # the noise level only: mean, t and p hidden, nothing logged
    python -m analyst wide --log         # the test, only when testing clears it. It counts as two
                                         # (R9-1 and the R13-6 composite), because both results are seen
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
SURVIVOR_RATIO = 0.8      # a family is left out if later-delisted names have under 80% of the survivors' coverage
MIN_DELISTED_ROWS = 100   # ...in any training year with at least this many later-delisted rows
FAMILY_OF = {"XBRL": "fundamental", "8-K": "filings", "insider": "insider"}  # survivor-table column -> family
MUST_MATCH = ("matched_only", "fund_rule", "exclusions", "blanked", "left_out")  # `wide --log` vs the last noise run
FUND_LIMIT = 25           # more fund-labelled tickers with no ISIN than this: all of them leave the rows
MATCH_GAP = 0.0005        # matched-vs-unmatched spread beyond this per period: unmatched stocks leave the rows
COMPOSITE_MIN = 4   # with fewer of the ten, a name gets the neutral rank 0.5 and stays in the cross-section


def plan(settings: dict) -> dict:
    """The plan settings research may set before a run (config/r9_1_wide.yaml): today only
    `train_start`. Without the file, the defaults in this module."""
    from pathlib import Path

    import yaml

    path = Path(settings.get("root", ".")) / "config" / "r9_1_wide.yaml"
    found = (yaml.safe_load(path.read_text()) or {}) if path.exists() else {}
    unknown = set(found) - {"train_start"}
    if unknown:
        raise SystemExit(f"{path}: unknown setting(s) {sorted(unknown)}; only train_start can be set.")
    return {"train_start": str(found.get("train_start") or START)}


# --- the rows -------------------------------------------------------------------------------------
def row_days(panel, hstart, start: str | None = None, horizon: int = HORIZON, step: int = STEP) -> tuple[np.ndarray, np.ndarray]:
    """(training-grid days, G1 period days) as positions in panel.dates, all before the holdout."""
    dates = panel.dates
    first = int(dates.searchsorted(pd.Timestamp(start or START)))
    last = int(dates.searchsorted(hstart)) - horizon - 2  # each label window ends before the holdout
    grid = np.arange(first, max(first, last), step)
    periods = np.arange(first, max(first, last), horizon)
    return grid, periods


def book_days(panel, grid: np.ndarray, periods: np.ndarray, every: int = HORIZON, n: int = 4) -> np.ndarray:
    """The days the G4 book decides on: each G1 period day of the test years, and the days 5, 10 and
    16 trading days after it (the four staggered start days of the ledger's book rule). The last one
    is still before the holdout, because the last period day leaves a full label window before it."""
    from analyst.portfolio import offsets_for

    years = years_to_test(panel, grid, periods)
    if not years:
        return np.array([], dtype=int)
    test = periods[panel.dates.year.to_numpy()[periods] >= years[0]]
    return np.unique(np.concatenate([test + o for o in offsets_for(every, n)]))


def members(adv: np.ndarray, uni: np.ndarray, di: int, pool=None) -> np.ndarray:
    """The day's members. R9-1's are the liquid half; with `pool` (a function from a day to that
    day's member mask, used by other models built on this code: R19-1) they are whatever it says."""
    return neutral.liquid_half(adv[di], uni[di]) if pool is None else np.asarray(pool(int(di)), dtype=bool)


def build_rows(panel, labels, days: np.ndarray, keep: np.ndarray | None = None, pool=None) -> pd.DataFrame:
    """One row per liquid-half name per day: di, tj, bucket, the label (bucket-neutral return) and
    its rank within the day. Names without a bucket or a label keep NaN (predicted, not trained on).
    `keep` (per ticker) takes names out of the rows and out of the buckets their returns are measured
    against; `attrs["rows_before"]` is the count with nobody taken out. `pool`: see `members`."""
    uni = panel.universe.to_numpy()
    adv = panel.avg_dollar_volume.to_numpy()
    R = panel.ret.to_numpy()
    X = labels.excess.to_numpy()
    sectors = neutral.sector_codes(panel)
    parts, before = [], 0
    for di in days:
        liquid = members(adv, uni, di, pool)
        before += int(liquid.sum())
        if keep is not None:
            liquid = liquid & keep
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
    out = pd.concat(parts, ignore_index=True)
    out.attrs["rows_before"] = before
    return out


def add_features(panel, rows: pd.DataFrame, features=None, verbose: bool = True, delay: int = 0) -> pd.DataFrame:
    """Each feature's values on the rows, float32, one feature at a time (a full-size feature is
    hundreds of MB, so it's read, sampled and dropped before the next). `delay` (the delay check
    only) reads every feature that many trading days late: the row for day t gets what was known
    on day t - delay. Ranks are still taken within the row's own day."""
    from analyst.features import clear_memo, feature

    di, tj = rows["di"].to_numpy(), rows["tj"].to_numpy()
    seen = di - int(delay)
    if (seen < 0).any():
        raise SystemExit("The delay reaches back before the first day of data.")
    out = {}
    for spec, family, how in (features or FEATURES):
        t0 = time.time()
        f = feature(panel, spec)
        if isinstance(f, pd.Series):  # market-wide: one value per date
            v = f.to_numpy(dtype="float32")[seen]
        else:
            v = f.to_numpy()[seen, tj].astype("float32")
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
    """R13-6: the average of the ten signed ranks. A name with fewer than COMPOSITE_MIN of them gets
    the neutral rank 0.5 and stays in, so thin XBRL coverage can't turn the measure into "companies
    with good XBRL" (the testing lead's condition for anything built on XBRL)."""
    parts = [F[c].to_numpy() if s > 0 else 1 - F[c].to_numpy() for c, s in COMPOSITE.items() if c in F]
    if not parts:
        return np.full(len(F), 0.5, dtype="float32")
    block = np.vstack(parts)
    n = np.isfinite(block).sum(axis=0)
    with np.errstate(all="ignore"):
        avg = np.nansum(block, axis=0) / np.maximum(n, 1)
    return np.where(n >= min(COMPOSITE_MIN, len(parts)), avg, 0.5).astype("float32")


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
                 min_years: int | None = None, verbose: bool = True,
                 bars: tuple | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(out-of-sample forecasts on the G1 period days, one line per test year about its fit).
    `bars` (the G4 book) adds, for each percentile asked for, that year's model's forecast at that
    percentile of its own training rows: a buy bar known before the test year starts."""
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
        if bars:
            fitted = m.predict(Xall[train][:, used])
            info[-1].update({f"bar {q:g}": float(np.percentile(fitted, q)) for q in bars})
            del fitted
        if verbose:
            print(f"  {year}: trained on {int(train.sum()):,} rows to {dates[di[train].max()].date()}, "
                  f"{int(len(np.unique(di[test])))} test periods ({time.time() - t0:.0f}s)", flush=True)
        del m
    if not preds:
        raise SystemExit("Not enough history for one test year (3 years of rows are needed before the first).")
    return pd.concat(preds, ignore_index=True), pd.DataFrame(info).set_index("test year")


def spreads(panel, labels, signal: pd.DataFrame, value: str, keep: np.ndarray | None = None, pool=None,
            tops: dict | None = None) -> pd.DataFrame:
    """The style-neutral top-quintile spread per period for a sparse signal (columns di, tj, value),
    measured as `neutral.measure` does. With `keep`, the buckets and the comparison hold only those names.
    `pool`: see `members`. `tops`, when given, receives each period day's top group (panel columns)."""
    uni = panel.universe.to_numpy()
    adv = panel.avg_dollar_volume.to_numpy()
    R = panel.ret.to_numpy()
    X = labels.excess.to_numpy()
    sectors = neutral.sector_codes(panel)
    m = len(panel.tickers)
    out = []
    for di, g in signal.groupby("di", sort=True):
        liquid = members(adv, uni, di, pool)
        if keep is not None:
            liquid = liquid & keep
        if liquid.sum() < 5 * neutral.MIN_BUCKET:
            continue
        vals = np.full(m, np.nan)
        vals[g["tj"].to_numpy()] = g[value].to_numpy(dtype=float)
        bucket = neutral.buckets_row(liquid, neutral.realized_vol(R, di), sectors)
        neut, top = neutral.neutral_row(vals, X[di], bucket)
        if tops is not None:
            tops[int(di)] = np.flatnonzero(top)
        out.append({"date": panel.dates[di], "neutral": neut, "raw": neutral.raw_row(vals, X[di], liquid),
                    "scored": int(np.isfinite(vals[liquid]).sum()), "names": int(liquid.sum()), "top": int(top.sum())})
    return pd.DataFrame(out, columns=["date", "neutral", "raw", "scored", "names", "top"])


# --- the run ---------------------------------------------------------------------------------------
def build(settings: dict, features=None, model: dict | None = None, verbose: bool = True,
          require_all: bool = False, expect: dict | None = None, delay: int = 0, book: bool = False,
          bars: tuple | None = None) -> dict:
    """Everything up to the per-period spreads; nothing is printed about the mean. `require_all`
    stops before any model is fitted if the survivor rule leaves a family out (the counted test).
    `expect` is the last noise run's setup: any difference stops the run before fitting. `delay`
    is for the delay check only: every feature is read that many trading days late; rows, labels,
    buckets and rules are the same. `book` (the G4 book) also forecasts the book's decision days with
    the same yearly models: the training rows, and so the models and the period-day forecasts, are
    unchanged; the extra forecasts come back as `book_pred`, and `bars` asks for each year's buy bars."""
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
    cfg = plan(settings)
    grid, periods = row_days(panel, hstart, cfg["train_start"])
    days = np.union1d(grid, periods)
    extra = book_days(panel, grid, periods) if book else np.array([], dtype=int)
    if book:
        days = np.union1d(days, extra)
    if verbose:
        print(f"Training rows start {cfg['train_start']} (plan setting train_start).")
        print(f"Rows: the liquid half on {len(grid):,} training days (every {STEP}th) and {len(periods):,} "
              f"test-period days, {panel.dates[days[0]].date()} to {panel.dates[days[-1]].date()}.")
    match = match_decision(panel, labels, periods)
    keep = allowed(panel, match["restricted"])
    funds = fund_decision(panel)
    if funds["rule"] == "removed":
        keep = ~funds["tickers"] if keep is None else keep & ~funds["tickers"]
    rows = build_rows(panel, labels, days, keep)
    match |= {"rows_before": int(rows.attrs["rows_before"]), "rows_after": int(len(rows)),
              "stocks_removed": int(match["restricted"] and (~allowed(panel, True)).sum())}
    if verbose:
        print(describe_match(match))
        print(describe_funds(funds))
        print(f"{len(rows):,} rows. Features, one at a time (the first run computes them; later runs read the cache):")
    F = add_features(panel, rows, features, verbose, **({"delay": delay} if delay else {}))
    surv, dropped = survivorship_check(panel, rows, F, grid, features)  # read before anything is blanked
    masked, _ = survivor_rule(surv)
    surv_stocks, _ = survivorship_check(panel, rows, F, grid, features, stocks_only=True)
    masked_stocks, dropped_stocks = survivor_rule(surv_stocks)
    F = mask_rows(panel, rows, F, masked, features)
    fam = {spec: family for spec, family, _ in (features or FEATURES)}
    used = [c for c in F.columns if fam[c] not in dropped]
    if verbose:
        print("Survivor-coverage rule, feature families " + describe_rule(masked, dropped) + ".")
    if require_all and dropped:
        raise SystemExit(f"The test is not run: the survivor-coverage rule leaves out {', '.join(dropped)} "
                         f"(see the survivor table in `wide --se-only`). The plan only allows the test with "
                         f"every family in. Nothing was fitted and nothing was logged.")
    setup = {"matched_only": bool(match["restricted"]), "match_check": _round(match["mean"]),
             "fund_rule": funds["rule"], "funds_without_isin": funds["count"],
             "exclusions": exclusions_id(settings), "blanked": {f: int(y) for f, y in masked.items()},
             "left_out": list(dropped)}
    if expect is not None:
        diff = [k for k in MUST_MATCH if setup[k] != expect.get(k)]
        if diff:
            was = "; ".join(f"{k}: noise run {expect.get(k)!r}, now {setup[k]!r}" for k in diff)
            if delay:
                raise SystemExit(f"The delay check is not run: the setup differs from the counted run's ({was}), so "
                                 f"it wouldn't be the same test read a day late. Tell the testing lead. Nothing was "
                                 f"fitted and nothing was logged.")
            raise SystemExit(f"The test is not run: the setup differs from the last `wide --se-only` ({was}). "
                             f"Run `wide --se-only` again and have the testing lead read it first. "
                             f"Nothing was fitted and nothing was logged.")
    if verbose:
        print("Walk-forward, one model per test year:")
    book_pred = None
    if book:
        pred, folds = walk_forward(panel, rows, F[used], grid, np.union1d(periods, extra), model, verbose=verbose,
                                   bars=bars)
        book_pred = pred[np.isin(pred["di"].to_numpy(), extra)].merge(
            rows[["di", "tj", "bucket"]], on=["di", "tj"], how="left").reset_index(drop=True)  # each name's style bucket
        pred = pred[np.isin(pred["di"].to_numpy(), periods)].reset_index(drop=True)
    else:
        pred, folds = walk_forward(panel, rows, F[used], grid, periods, model, verbose=verbose)
    comp = rows[["di", "tj"]].assign(score=composite(F.rename(columns=lambda c: c.split(":")[0])))
    test_days = np.unique(pred["di"].to_numpy())
    comp = comp[np.isin(comp["di"].to_numpy(), test_days)]
    coverage = F[np.isin(rows["di"].to_numpy(), grid)].notna().mean().rename("share of training rows with a value")
    coverage = coverage.to_frame().assign(family=[fam[c] for c in coverage.index]).rename_axis("feature")
    return {"panel": panel, "labels": labels, "pred": pred, "folds": folds, "coverage": coverage,
            "by_year": family_coverage(panel, rows, F, grid, features), "survivorship": surv, "dropped": dropped,
            "survivorship_stocks": surv_stocks, "dropped_stocks": dropped_stocks, "plan": cfg,
            "masked": masked, "masked_stocks": masked_stocks, "match": match, "setup": setup, "funds": funds,
            "book_pred": book_pred, "keep": keep,
            "model_spread": spreads(panel, labels, pred, "forecast", keep),
            "composite_spread": spreads(panel, labels, comp, "score", keep), "settings": s}


def family_coverage(panel, rows: pd.DataFrame, F: pd.DataFrame, grid: np.ndarray, features=None) -> pd.DataFrame:
    """Per year, the share of liquid-half training rows with at least one XBRL value, with insider
    data at all, and with a non-routine insider purchase in the last 63 days."""
    fam = {spec: family for spec, family, _ in (features or FEATURES)}
    on = np.isin(rows["di"].to_numpy(), grid)
    year = panel.dates.year.to_numpy()[rows["di"].to_numpy()[on]]
    cols = lambda name: [c for c in F.columns if fam.get(c) == name]  # noqa: E731
    any_value = lambda cs: (F.loc[on, cs].notna().any(axis=1).to_numpy() if cs  # noqa: E731
                            else np.zeros(int(on.sum()), dtype=bool))
    recent = "insider_buyers:window=63"
    out = pd.DataFrame({"year": year, "rows": 1, "at least one XBRL feature": any_value(cols("fundamental")),
                        "insider data": any_value(cols("insider")),
                        "insider buy in the last 63 days": (F.loc[on, recent].to_numpy() > 0) if recent in F
                        else np.zeros(int(on.sum()), dtype=bool)})
    return out.groupby("year").agg({"rows": "sum", "at least one XBRL feature": "mean", "insider data": "mean",
                                    "insider buy in the last 63 days": "mean"})


def is_stock(panel) -> np.ndarray:
    """Per ticker: True for a company's stock, False for a fund (ETF)."""
    if panel.assets is None or "type" not in panel.assets:
        return np.ones(len(panel.tickers), dtype=bool)
    return (panel.assets["type"].reindex(panel.tickers).astype(str) == "stock").to_numpy()


def later_delisted(panel, slack: int = 5) -> np.ndarray:
    """Per ticker: True if its last price is before the end of the data (it stopped trading later).
    This looks into the future on purpose; it's used only to check coverage, never as a feature."""
    has = np.isfinite(panel.close.to_numpy())
    n = len(has)
    last = n - 1 - np.argmax(has[::-1], axis=0)
    return (last < n - 1 - slack) | ~has.any(axis=0)


def insider_matchable(panel) -> np.ndarray:
    """Per ticker: True if an insider filing could be matched to it: the ticker has an SEC company
    id (today's list, or the insider-filing symbol links for delisted and renamed listings), or
    some filing used its symbol and the symbol isn't a renamed "X_old" listing or reused."""
    from analyst.data import insiders

    out = np.zeros(len(panel.tickers), dtype=bool)
    buys = insiders.load(panel.settings)
    if buys is None or not len(buys):
        return out
    for cols in insiders.company_columns(panel).values():
        out[cols] = True
    known = set(buys["ticker"].astype(str)) | set(buys.get("sec_ticker", pd.Series(dtype=str)).astype(str))
    reused = {str(t).split("_")[0] for t in panel.tickers if "_" in str(t)}
    for j, t in enumerate(panel.tickers):
        t = str(t)
        out[j] |= "_" not in t and t in known and t not in reused
    return out


def survivorship_check(panel, rows: pd.DataFrame, F: pd.DataFrame, grid: np.ndarray, features=None,
                       stocks_only: bool = False) -> tuple[pd.DataFrame, list[str]]:
    """Coverage of each non-price family per training year, for names that survived and names that
    later delisted, and the families the pre-registered rule leaves out (research plan 6d21229):
    later-delisted coverage under 80% of the survivors' in any training year. Trees read "missing"
    as information, so uneven coverage would let the model learn who disappears later.

    `stocks_only` leaves funds out. ETFs have no filings or financials by nature and mostly survive,
    so with them in, the survivors' coverage looks lower than it is and the true gap is hidden."""
    from analyst.features import clear_memo, feature

    fam = {spec: family for spec, family, _ in (features or FEATURES)}
    on = np.isin(rows["di"].to_numpy(), grid)
    di, tj = rows["di"].to_numpy()[on], rows["tj"].to_numpy()[on]
    fund = [c for c in F.columns if fam.get(c) == "fundamental"]
    cover = {"XBRL": F.loc[on, fund].notna().any(axis=1).to_numpy() if fund else np.zeros(len(di), dtype=bool)}
    looked_up = feature(panel, "filing_coverage").to_numpy()[di, tj]
    clear_memo()
    cover["8-K"] = np.nan_to_num(looked_up) > 0.5
    cover["insider"] = insider_matchable(panel)[tj]
    gone = later_delisted(panel)[tj]
    year = panel.dates.year.to_numpy()[di]
    d = pd.DataFrame({"year": year, "gone": gone, **cover})
    if stocks_only:
        d = d[is_stock(panel)[tj]]
    if d.empty:
        return pd.DataFrame(), []
    t = d.groupby(["year", "gone"]).agg(rows=("gone", "size"), **{k: (k, "mean") for k in cover}).unstack("gone")
    out = pd.DataFrame(index=t.index)
    for label, g in (("survivors", False), ("later delisted", True)):
        out[f"rows, {label}"] = t["rows"][g] if g in t["rows"] else 0
    for k in cover:
        sv = t[k][False] if False in t[k] else pd.Series(np.nan, index=t.index)
        dl = t[k][True] if True in t[k] else pd.Series(np.nan, index=t.index)
        out[f"{k}, survivors"], out[f"{k}, later delisted"] = sv, dl
    out = out.fillna({c: 0 for c in out.columns if c.startswith("rows")})
    return out, survivor_rule(out)[1]


def survivor_rule(table: pd.DataFrame) -> tuple[dict[str, int], list[str]]:
    """Read the survivor table by rule: (families to blank in their phase-in years, as family -> the
    last blanked year; families left out entirely).

    A year trips for a family when it holds at least MIN_DELISTED_ROWS later-delisted rows and their
    coverage is under SURVIVOR_RATIO of the survivors'. Years where the family is blank for everyone
    can't trip (there's nothing to compare). Plan amendment 2026-12-04 (phase-in masking): if the
    tripped years are all in one unbroken run at the start of the training data, the family's features
    are set to missing for every row up to the end of the last tripped year and the family stays in
    from then on. A trip in any later year, or in every year, still leaves the family out."""
    masked, dropped = {}, []
    if table is None or table.empty:
        return masked, dropped
    years = list(table.index)
    enough = (table["rows, later delisted"].fillna(0) >= MIN_DELISTED_ROWS).to_numpy()
    for k, family in FAMILY_OF.items():
        if f"{k}, survivors" not in table:
            continue
        sv = table[f"{k}, survivors"].fillna(0).to_numpy(dtype=float)
        dl = table[f"{k}, later delisted"].to_numpy(dtype=float)
        tripped = enough & (sv > 0) & (dl < SURVIVOR_RATIO * sv)  # no later-delisted rows (NaN) can't trip
        if not tripped.any():
            continue
        blank = (sv <= 0) & ~(np.nan_to_num(dl) > 0)
        run = 0  # the unbroken run of tripped (or all-blank) years at the start
        while run < len(years) and (tripped[run] or blank[run]):
            run += 1
        if tripped[run:].any() or run == len(years):
            dropped.append(family)
        else:
            masked[family] = int(max(y for y, hit in zip(years[:run], tripped[:run]) if hit))
    return masked, dropped


def mask_rows(panel, rows: pd.DataFrame, F: pd.DataFrame, masked: dict[str, int], features=None) -> pd.DataFrame:
    """Phase-in masking: every feature of a masked family is set to missing on every row dated up to
    the end of the family's last tripped year, whether or not the name has data. A feature that's
    blank for everyone on a day can't tell the trees who has data, so it can't teach "has data =
    survived"."""
    fam = {spec: family for spec, family, _ in (features or FEATURES)}
    year = panel.dates.year.to_numpy()[rows["di"].to_numpy()]
    for family, last in masked.items():
        early = year <= last
        for c in F.columns:
            if fam.get(c) == family:
                F[c] = np.where(early, np.nan, F[c].to_numpy()).astype(F[c].dtype)
    return F


def describe_rule(masked: dict[str, int], dropped: list[str]) -> str:
    blanked = ", ".join(f"{f} through {y}-12-31" for f, y in masked.items()) or "none"
    return f"blanked in the phase-in years: {blanked}; left out: {', '.join(dropped) or 'none'}"


def sec_matched(panel) -> np.ndarray:
    """Per ticker: True if it's matched to an SEC company (it has a CIK, from today's SEC list or
    the insider-filing symbol links). Unmatched stocks have no 8-K, insider or XBRL data."""
    from analyst.data import insiders

    out = np.zeros(len(panel.tickers), dtype=bool)
    for cols in insiders.company_columns(panel).values():
        out[cols] = True
    return out


def match_spreads(panel, labels, periods: np.ndarray, matched: np.ndarray, min_names: int | None = None,
                  pool=None) -> pd.DataFrame:
    """Per period: the average style-neutral return of matched stocks minus unmatched stocks.
    Liquid-half stocks only (funds left out); each return is taken against the average of the
    stocks in its volatility x sector bucket. A period needs `min_names` on each side.
    `pool`: see `members`."""
    uni = panel.universe.to_numpy()
    adv = panel.avg_dollar_volume.to_numpy()
    R = panel.ret.to_numpy()
    X = labels.excess.to_numpy()
    sectors = neutral.sector_codes(panel)
    stock = is_stock(panel)
    gone = later_delisted(panel)
    min_names = neutral.MIN_MATCHED if min_names is None else min_names
    out = []
    for di in periods:
        liquid = members(adv, uni, di, pool)
        bucket = neutral.buckets_row(liquid, neutral.realized_vol(R, di), sectors)
        ok = stock & (bucket >= 0) & np.isfinite(X[di])
        if ok.sum() < 2 * min_names:
            continue
        x = X[di, ok].astype(float)
        x = x - pd.Series(x).groupby(bucket[ok]).transform("mean").to_numpy()
        m = matched[ok]
        row = {"date": panel.dates[di], "matched": int(m.sum()), "unmatched": int((~m).sum()),
               "unmatched that later delisted": float(gone[ok][~m].mean()) if (~m).any() else np.nan,
               "matched that later delisted": float(gone[ok][m].mean()) if m.any() else np.nan}
        row["spread"] = float(x[m].mean() - x[~m].mean()) if min(m.sum(), (~m).sum()) >= min_names else np.nan
        out.append(row)
    return pd.DataFrame(out, columns=["date", "matched", "unmatched", "unmatched that later delisted",
                                      "matched that later delisted", "spread"])


def match_decision(panel, labels, periods: np.ndarray) -> dict:
    """The matched-vs-unmatched spread and what the pre-committed rule does with it (plan, settled
    2026-12-04 before the check ran on real data): outside +/-MATCH_GAP a period, unmatched stocks
    leave the model's rows. Too few periods to measure counts as no restriction."""
    st = neutral.stats(match_spreads(panel, labels, periods, sec_matched(panel))["spread"])
    mean = float(st["mean"]) if st["periods"] and np.isfinite(st["mean"]) else np.nan
    return {"mean": mean, "se": float(st["se"]), "periods": int(st["periods"]),
            "restricted": bool(np.isfinite(mean) and abs(mean) > MATCH_GAP)}


def allowed(panel, restricted: bool) -> np.ndarray | None:
    """Per ticker, who may be in the rows. Restricted: stocks not matched to an SEC company leave
    (failing to match is tied to delisting later, which is hindsight). Funds stay: being a fund is
    known on the day. Unrestricted: None, everyone."""
    return ~(is_stock(panel) & ~sec_matched(panel)) if restricted else None


def describe_match(match: dict) -> str:
    from analyst.metrics import pct

    if not np.isfinite(match["mean"]):
        return ("Rows: every liquid-half name. The matched-vs-unmatched check had too few periods to measure, "
                "so nothing is restricted.")
    gap = f"{pct(match['mean'])} per period over {match['periods']} periods"
    if not match["restricted"]:
        return (f"Rows: every liquid-half name ({match['rows_after']:,} rows). The matched-vs-unmatched check "
                f"gave {gap}, inside +/-{pct(MATCH_GAP)}, so nothing is restricted.")
    return (f"Rows: RESTRICTED. The matched-vs-unmatched check gave {gap}, outside +/-{pct(MATCH_GAP)}, so by the "
            f"plan's rule the {match['stocks_removed']:,} stocks not matched to an SEC company are taken out of "
            f"the training rows, the test rows and the buckets returns are compared within (funds stay). "
            f"Rows before: {match['rows_before']:,}; after: {match['rows_after']:,}.")


def fund_decision(panel) -> dict:
    """Fund-labelled tickers with no ISIN (most likely foreign lines under a US label) and what the
    rule does with them. Set by the testing lead on 2026-12-04 before the count was seen: more than
    FUND_LIMIT ever in the universe and they all leave the rows; at FUND_LIMIT or fewer they stay
    and the testing lead reviews the names. The ISINs come from the last listing check's symbol list."""
    from analyst.data import listingcheck

    flagged = listingcheck.funds_without_isin(panel, listingcheck.stored_meta(panel.settings))
    if flagged is None:
        return {"rule": "not checked", "count": None, "tickers": None}
    count = int(flagged.sum())
    return {"rule": "removed" if count > FUND_LIMIT else "kept", "count": count, "tickers": flagged}


def describe_funds(funds: dict) -> str:
    if funds["rule"] == "not checked":
        return ("Fund-labelled tickers with no ISIN: not checked (no stored symbol list; `python -m analyst "
                "listing-check` saves one). None were removed.")
    head = f"Fund-labelled tickers with no ISIN ever in the universe: {funds['count']:,}. "
    if funds["rule"] == "removed":
        return head + (f"That is more than {FUND_LIMIT}, so by the rule set before the count was seen all of "
                       f"them are taken out of the rows (they are most likely foreign lines under a US label).")
    return head + (f"That is {FUND_LIMIT} or fewer, so by the rule set before the count was seen they stay in "
                   f"the rows and the testing lead reviews the names.")


def _round(x: float) -> float | None:
    return round(float(x), 6) if np.isfinite(x) else None


def exclusions_id(settings: dict) -> str:
    """A fingerprint of the exclusions file's content (not its timestamp)."""
    import hashlib

    from analyst.data.panel import universe_exclusions

    return hashlib.sha1(repr(sorted(universe_exclusions(settings).items())).encode()).hexdigest()[:12]


def _state_path(settings: dict):
    from pathlib import Path

    return Path(settings["runs_dir"]) / "r9_1_noise_setup.json"


def last_noise_setup(settings: dict) -> dict | None:
    import json

    path = _state_path(settings)
    return json.loads(path.read_text()) if path.exists() else None


def match_check(settings: dict) -> dict:
    """A data-quality check, not a model result (the testing lead's ask): do stocks matched to an
    SEC company return differently from unmatched ones, style-neutral, over 21 days? The trees can
    see who is unmatched (their filing features are blank), so a real gap would be learnable for
    the wrong reason. Within about +/-0.05% a period the gap is harmless. Nothing is logged."""
    from analyst import runlog
    from analyst.data.panel import data_stamp, load_panel
    from analyst.diagnostics import md_table, save_report
    from analyst.labels import compute_labels
    from analyst.metrics import pct

    s = copy.deepcopy(settings)
    s["labels"]["horizon"] = HORIZON
    panel = load_panel(s, verbose=False)
    hstart = runlog.holdout_start(s, panel.dates)
    labels = compute_labels(panel)
    cfg = plan(settings)
    _, periods = row_days(panel, hstart, cfg["train_start"])
    rows = match_spreads(panel, labels, periods, sec_matched(panel))
    st = neutral.stats(rows["spread"])
    share = "{:.0%}".format
    years = rows.assign(year=pd.DatetimeIndex(rows["date"]).year).groupby("year").agg(
        periods=("spread", "count"), spread=("spread", "mean"), matched=("matched", "mean"),
        unmatched=("unmatched", "mean"), gone_u=("unmatched that later delisted", "mean"),
        gone_m=("matched that later delisted", "mean")).rename(columns={
            "matched": "matched stocks", "unmatched": "unmatched stocks",
            "gone_u": "unmatched that later delisted", "gone_m": "matched that later delisted"})
    verdict = ("not enough periods to say" if not np.isfinite(st["mean"]) else
               "inside +/-0.05%: the gap is harmless, the model's rows are not restricted"
               if abs(st["mean"]) <= MATCH_GAP else
               "outside +/-0.05%: by the plan's rule `wide --se-only` and `wide --log` take unmatched stocks out "
               "of the model's rows (funds stay)")
    text = "\n".join([
        "# Matched vs unmatched stocks (data-quality check)", "",
        f"Style-neutral {HORIZON}-day return of liquid-half stocks matched to an SEC company minus unmatched "
        f"stocks: {pct(st['mean'])} per period, SE {pct(st['se'])}, t = {st['t']:.2f} over {st['periods']} periods. "
        f"Verdict: {verdict}.", "",
        "Funds are left out. Each return is measured against the average of the stocks in its volatility x "
        f"sector bucket, before costs, on non-overlapping periods from {cfg['train_start']} to the holdout. A "
        f"period needs {neutral.MIN_MATCHED} stocks on each side. This is not a model result and nothing is logged. "
        + data_stamp(panel), "",
        "## By year", "",
        md_table(years, {"periods": "{:.0f}".format, "spread": pct, "matched stocks": "{:,.0f}".format,
                         "unmatched stocks": "{:,.0f}".format, "unmatched that later delisted": share,
                         "matched that later delisted": share}), ""])
    save_report(settings, "diagnostic", "match_check", text, {"periods.csv": rows})
    return {"stats": st, "years": years, "rows": rows}


def _noise(x: pd.Series) -> dict:
    x = x.dropna()
    sd = float(x.std(ddof=1)) if len(x) > 1 else np.nan
    return {"periods": int(len(x)), "sd": sd, "se": sd / np.sqrt(len(x)) if len(x) > 1 else np.nan}


def run(settings: dict, se_only: bool = True, log: bool = False, note: str = "", features=None,
        model: dict | None = None, delay: int = 0) -> dict:
    """`delay` (1 or more) is the delay check the testing lead asked for after the counted test: the
    same run with every feature read that many trading days late. A result that depends on seeing a
    day ahead falls apart; a real one barely moves. It is not a test: it can't be logged, it writes
    nothing to the run log, and it stops if the setup differs from the counted run's."""
    from analyst import runlog
    from analyst.data.panel import data_stamp
    from analyst.diagnostics import md_table, save_report
    from analyst.metrics import pct, sidak_alpha

    delay = int(delay or 0)
    if delay < 0:
        raise SystemExit("--delay must be 1 or more trading days.")
    if delay and (log or se_only):
        raise SystemExit("--delay is a check on the counted test, not a test: run it on its own, without --log or "
                         "--se-only. Nothing was fitted and nothing was logged.")
    if not delay and se_only == log:
        raise SystemExit("Use --se-only (the noise level, mean hidden) or --log (the test, counted in the run log "
                         "as two: R9-1 and the R13-6 composite). There's no unlogged look at the result.")
    expect = None
    if log or delay:
        expect = last_noise_setup(settings)
        if expect is None:
            raise SystemExit("The test is not run: there's no `wide --se-only` run to compare the setup with. "
                             "Run it first and have the testing lead read it. Nothing was logged."
                             if log else
                             "The delay check is not run: there's no `wide --se-only` setup to compare with, so it "
                             "can't be shown to match the counted run. Nothing was fitted.")
    b = build(settings, features, model, require_all=bool(log or delay), expect=expect, delay=delay)
    ms, cs = b["model_spread"], b["composite_spread"]
    first, last = ms["date"].min().date(), ms["date"].max().date()
    cov = md_table(b["coverage"][["family", "share of training rows with a value"]],
                   {"share of training rows with a value": "{:.0%}".format})
    folds = md_table(b["folds"], {"train rows": "{:,.0f}".format, "test rows": "{:,.0f}".format})
    share = "{:.0%}".format
    sv = b["survivorship"]
    surv = md_table(sv, {c: ("{:,.0f}".format if c.startswith("rows") else share) for c in sv.columns})
    rule = (f"Coverage of each family among liquid-half training rows, for names that survived to the end of the "
            f"data and names that later delisted, before anything is blanked. Pre-registered rule: a year trips for "
            f"a family if the later-delisted coverage is under {SURVIVOR_RATIO:.0%} of the survivors' and the year "
            f"has at least {MIN_DELISTED_ROWS} later-delisted rows. If the tripped years are one unbroken run at the "
            f"start of training (the years the data was being phased in), the family's features are set to missing "
            f"for every row through the end of the last tripped year and the family stays in after that. A trip in "
            f"any later year leaves the family out, and the counted test is then not run. XBRL = at least one "
            f"financial value; 8-K = the company's filings were looked up; insider = an insider filing could be "
            f"matched to the ticker.\n\n"
            f"**Families {describe_rule(b['masked'], b['dropped'])}.**")
    ss = b["survivorship_stocks"]
    surv += ("\n\n### Stocks only (funds left out)\n\nETFs have no filings or financials by nature and mostly "
             "survive, so the table above understates the survivors' coverage. The rule is applied to the table "
             f"above, as pre-registered; on stocks only it would give: families "
             f"**{describe_rule(b['masked_stocks'], b['dropped_stocks'])}**.\n\n"
             + md_table(ss, {c: ("{:,.0f}".format if c.startswith("rows") else share) for c in ss.columns}))
    by_year = md_table(b["by_year"], {"rows": "{:,.0f}".format, "at least one XBRL feature": share,
                                      "insider data": share, "insider buy in the last 63 days": share})
    setup = (f"Out-of-sample forecasts from {first} to {last}: one model per test year, trained on everything "
             f"before it less a {HORIZON}-day purge and a {EMBARGO}-day embargo. Liquid half, non-overlapping "
             f"{HORIZON}-day periods, before costs. Median names scored per period: {ms['scored'].median():.0f}."
             + f" Training rows start {b['plan']['train_start']} (plan setting train_start in config/r9_1_wide.yaml)."
             + f" Feature families {describe_rule(b['masked'], b['dropped'])} (survivor check below)."
             + "\n\n" + describe_match(b["match"]) + "\n\n" + describe_funds(b["funds"]) + "\n\n"
             + data_stamp(b["panel"]))
    if se_only:
        n1, n2 = _noise(ms["neutral"]), _noise(cs["neutral"])
        line = lambda n: (f"- periods: {n['periods']}\n- SD per period: {pct(n['sd'])}\n"  # noqa: E731
                          f"- SE of the average: {pct(n['se'])}\n"
                          f"- an edge of {pct(2.5 * n['se'])} would show at t = 2.5, {pct(3.0 * n['se'])} at t = 3.0\n")
        text = (f"# Noise level only: R9-1 wide model\n\nStyle-neutral top-quintile spread per {HORIZON}-day period. "
                f"Mean, t and p are hidden on purpose; nothing is logged.\n\n{setup}\n\n"
                f"## R9-1 (the tree model)\n\n{line(n1)}\n"
                f"## R13-6 (plain average of the financial and momentum ranks; counted as a second test when the "
                f"test is run, because its result is seen)\n\n{line(n2)}\n"
                f"## Walk-forward folds\n\n{folds}\n\n"
                f"## Survivor check\n\n{rule}\n\n{surv}\n\n"
                f"## What the training rows hold, by year (share of liquid-half rows, after any blanking)\n\n{by_year}\n\n"
                f"## Feature coverage\n\n{cov}\n")
        save_report(settings, "diagnostic", "r9_1_noise", text, None)  # prints it too
        import json

        _state_path(settings).write_text(json.dumps(b["setup"], indent=1))  # what `wide --log` must match
        return {"model": n1, "composite": n2, "folds": b["folds"], "coverage": b["coverage"], "by_year": b["by_year"],
                "survivorship": sv, "dropped": b["dropped"], "survivorship_stocks": ss,
                "dropped_stocks": b["dropped_stocks"], "plan": b["plan"], "masked": b["masked"],
                "masked_stocks": b["masked_stocks"], "match": b["match"], "setup": b["setup"],
                "funds": {k: v for k, v in b["funds"].items() if k != "tickers"}}

    from analyst.experiments import Result, finish

    stats_m, stats_c = neutral.stats(ms["neutral"]), neutral.stats(cs["neutral"])
    raw_m = neutral.stats(ms["raw"])
    if not delay:
        first_no = runlog.tests_so_far(settings) + 1
        bar = sidak_alpha(settings["gates"]["alpha"], first_no + 1)  # two results are seen, so both face the later bar
    headline = (f"R9-1 wide model: style-neutral top quintile {pct(stats_m['mean'])} per {HORIZON} days before costs, "
                f"SE {pct(stats_m['se'])}, t = {stats_m['t']:.2f} over {stats_m['periods']} periods")
    headline_c = (f"R13-6 plain rank composite: style-neutral top quintile {pct(stats_c['mean'])} per {HORIZON} days "
                  f"before costs, SE {pct(stats_c['se'])}, t = {stats_c['t']:.2f} over {stats_c['periods']} periods")
    table = pd.DataFrame({"R9-1 neutral": stats_m, "R9-1 raw (vs liquid half)": raw_m,
                          "R13-6 composite neutral": stats_c}).T.rename_axis("spread")
    years = ms.assign(year=pd.DatetimeIndex(ms["date"]).year).groupby("year")["neutral"].mean().to_frame("R9-1")
    years["R13-6 composite"] = cs.assign(year=pd.DatetimeIndex(cs["date"]).year).groupby("year")["neutral"].mean()
    after = float(ms[ms["date"] >= "2016-01-01"]["neutral"].mean())
    after_c = float(cs[cs["date"] >= "2016-01-01"]["neutral"].mean())
    fmt = {"periods": "{:.0f}".format, "mean": pct, "se": pct, "t": "{:.2f}".format, "p": "{:.4f}".format}
    days = f"{delay} trading day" + ("s" if delay != 1 else "")
    top = (["# R9-1 wide model: style-neutral spread", "", headline, "", headline_c, "",
            f"Counted as tests #{first_no} (R9-1) and #{first_no + 1} (R13-6): both results are seen, so both count."]
           if not delay else
           [f"# DELAY CHECK, not a test: R9-1 wide model with every feature read {days} late", "",
            f"**DELAY CHECK, not a test.** Every feature is read {days} late: the row for day t gets what was known "
            f"on day t - {delay}, in training and test rows alike. Labels, universe, liquid half, buckets, the "
            f"matched and fund rules and the model settings are those of the counted run, and the setup was checked "
            f"against it before anything was fitted. Nothing is logged and no test is counted. The testing lead "
            f"reads the R9-1 average below against the rule already written in testing/LEDGER.md.", "",
            headline, "", headline_c])
    text = "\n".join([
        *top, "",
        setup, "", md_table(table, fmt), "",
        f"After 2015 (the plan's kill check): R9-1 {pct(after)} per period, R13-6 {pct(after_c)}.", "",
        "## By year (average spread per period)", "", md_table(years, {"R9-1": pct, "R13-6 composite": pct}), "",
        "## Walk-forward folds", "", folds, "", "## Survivor check", "", rule, "", surv, "",
        "## What the training rows hold, by year (share of liquid-half rows, after any blanking)",
        "", by_year, "", "## Feature coverage", "", cov, ""])
    if delay:
        save_report(settings, "diagnostic", f"r9_1_delay_check_{delay}", text,
                    {"periods.csv": ms, "composite_periods.csv": cs})  # prints it too; never touches the run log
        return {"headline": headline, "model": stats_m, "composite": stats_c, "raw": raw_m, "after_2015": after,
                "delay": delay, "tests": []}
    used = [f for f, fam, _ in (features or FEATURES) if fam not in b["dropped"]]
    common = {"Spreads": table, "By year": years, "Folds": b["folds"], "Survivor check": sv}
    for k, (name, idea, st, aft, head, feats) in enumerate([
            ("r9_1_wide", "R9-1", stats_m, after, headline, used),
            ("r13_6_composite", "R13-6", stats_c, after_c, headline_c, list(COMPOSITE))]):
        p = st["p"]
        gates = [(f"Significant after {first_no + 1} tests (p < {bar:.4f})", bool(np.isfinite(p) and p < bar),
                  f"t = {st['t']:.2f}, p = {p:.4f}"),
                 ("Positive after 2015", bool(aft > 0), pct(aft))]
        metrics = {f"neutral_{m}": v for m, v in st.items()} | {"after_2015": aft}
        record = {"type": "neutral", "feature": name, "horizon": HORIZON, "idea_id": idea,
                  "families_left_out": b["dropped"], "plan": b["plan"],
                  "families_blanked_through": {f: f"{y}-12-31" for f, y in b["masked"].items()},
                  "matched_only": b["match"]["restricted"],
                  "match_check": {k: (_round(v) if isinstance(v, float) else v) for k, v in b["match"].items()},
                  "exclusions": b["setup"]["exclusions"], "fund_rule": b["funds"]["rule"],
                  "funds_without_isin": b["funds"]["count"]}
        if k == 0:
            record |= {"model": {**MODEL, **(model or {})},
                       "hypothesis": "Combinations of insider, filing, financial and price information predict 21-day "
                                     "bucket-neutral returns: +0.30% per period expected (plan r9-1-wide-model.md)."}
        else:
            record |= {"hypothesis": "The plain average of value, quality, earnings-surprise and momentum ranks earns "
                                     "about +0.15% per period (round 13); the benchmark the trees must beat."}
        res = Result("neutral", name, head, p, bar, first_no + k, gates, metrics,
                     common | ({"Feature coverage": b["coverage"]} if k == 0 else {}), feats, record)
        finish(settings, res, b["panel"].version, note)
    save_report(settings, "neutral", "r9_1_wide", text, {"periods.csv": ms, "composite_periods.csv": cs})
    return {"headline": headline, "model": stats_m, "composite": stats_c, "raw": raw_m, "after_2015": after,
            "tests": [first_no, first_no + 1]}
