"""Style-neutral spread (research R6-0): one measurement standard for signal tests.

On non-overlapping rebalance dates (every `horizon` trading days, from 2008 to the holdout):

* the liquid half of the universe: 20-day dollar volume at or above the day's median
* style buckets: 5 volatility buckets (63-day realized volatility, quintiles within the liquid
  half) crossed with sector. A sector cell with fewer than 20 names joins an "other" cell in
  its volatility bucket; an "other" still under 20 joins the largest cell of that bucket.
* inside each bucket, the signal's top quintile minus the bucket average, over the next
  `horizon` days (entry at the next open, the labels' excess return)
* buckets averaged, each weighted by its number of names

Also reported: the raw spread (top quintile of the whole liquid half minus its average) and
the momentum exposure of the neutral top quintile (its average 12-1 month return rank within
the liquid half; 0.5 = none), so a signal that is secretly momentum shows up.

`--select` measures a group instead of a quintile: names whose signal is above 0.5 (a 0/1
flag such as avoid_list) minus the liquid-half average, raw. Signals that are a style, like
the avoid list, are measured raw on purpose: neutralizing volatility would remove the thing
being tested.

`--matched` (research R8-1) measures a 0/1 flag against look-alikes: each flagged name's
return minus the average of its volatility x sector bucket, averaged over the flagged names.
A period with fewer than 15 flagged names counts as zero exposure (spread 0), and the share
of such periods is reported.

Not logged unless --log is given; then it counts as a test (kind "neutral").
"""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd

MIN_BUCKET = 20
MIN_MATCHED = 15  # --matched: fewer flagged names than this in a period counts as zero exposure
VOL_BUCKETS = 5


# --- buckets -------------------------------------------------------------------------------------
def sector_codes(panel) -> np.ndarray:
    s = panel.assets["sector"].reindex(panel.tickers) if panel.assets is not None else pd.Series(index=panel.tickers)
    return pd.Categorical(s.fillna("Unknown").astype(str)).codes.astype(np.int32)


def liquid_half(adv_row: np.ndarray, uni_row: np.ndarray) -> np.ndarray:
    members = uni_row & np.isfinite(adv_row)
    if members.sum() < 2 * MIN_BUCKET:
        return np.zeros_like(members)
    return members & (adv_row >= np.nanmedian(adv_row[members]))


def buckets_row(liquid: np.ndarray, vol: np.ndarray, sectors: np.ndarray, min_size: int | None = None) -> np.ndarray:
    """Bucket id per name (-1 outside the liquid half or without a volatility)."""
    min_size = MIN_BUCKET if min_size is None else min_size
    out = np.full(len(liquid), -1, dtype=np.int64)
    ok = liquid & np.isfinite(vol)
    if ok.sum() < VOL_BUCKETS * min_size:
        return out
    idx = np.flatnonzero(ok)
    vq = np.minimum((pd.Series(vol[idx]).rank(pct=True, method="first").to_numpy() * VOL_BUCKETS).astype(int),
                    VOL_BUCKETS - 1)
    sec = sectors[idx].astype(np.int64)
    other = int(sectors.max()) + 1
    for q in range(VOL_BUCKETS):
        in_q = vq == q
        counts = pd.Series(sec[in_q]).value_counts()
        small = counts.index[counts < min_size]
        s = sec.copy()
        s[in_q & np.isin(sec, small)] = other
        if in_q.any():
            n_other = int((s[in_q] == other).sum())
            if 0 < n_other < min_size:
                big = pd.Series(s[in_q & (s != other)]).value_counts()
                if len(big):
                    s[in_q & (s == other)] = int(big.index[0])
        sec = np.where(in_q, s, sec)
    out[idx] = vq * (other + 1) + sec
    return out


def bucket_rank(values: np.ndarray, bucket: np.ndarray) -> np.ndarray:
    """Percentile rank of each name's value within its bucket (NaN outside buckets)."""
    out = np.full(len(values), np.nan)
    ok = (bucket >= 0) & np.isfinite(values)
    if ok.any():
        out[ok] = pd.Series(values[ok]).groupby(bucket[ok]).rank(pct=True).to_numpy()
    return out


def realized_vol(R: np.ndarray, di: int, window: int = 63) -> np.ndarray:
    block = R[max(0, di - window + 1):di + 1]
    with np.errstate(all="ignore"), __import__("warnings").catch_warnings():
        __import__("warnings").simplefilter("ignore", RuntimeWarning)
        sd = np.nanstd(block, axis=0, ddof=1)
        n = np.isfinite(block).sum(axis=0)
    return np.where(n >= int(window * 0.66), sd, np.nan)


# --- spreads for one date ------------------------------------------------------------------------------
def neutral_row(values: np.ndarray, x: np.ndarray, bucket: np.ndarray) -> tuple[float, np.ndarray]:
    """(weighted top-quintile-minus-bucket spread, mask of the names in the top quintiles)."""
    ok = (bucket >= 0) & np.isfinite(values) & np.isfinite(x)
    top = np.zeros(len(values), dtype=bool)
    if not ok.any():
        return np.nan, top
    df = pd.DataFrame({"b": bucket[ok], "v": values[ok], "x": x[ok], "i": np.flatnonzero(ok)})
    total, weight = 0.0, 0
    for _, g in df.groupby("b"):
        n = len(g)
        k = n // 5
        if n < MIN_BUCKET // 2 or k < 1:
            continue
        best = g.nlargest(k, "v")
        total += n * (best["x"].mean() - g["x"].mean())
        weight += n
        top[best["i"].to_numpy()] = True
    return (total / weight if weight else np.nan), top


def matched_row(flag: np.ndarray, x: np.ndarray, bucket: np.ndarray) -> tuple[float, int]:
    """(average of flagged names' return minus their bucket average, number of flagged names)."""
    ok = (bucket >= 0) & np.isfinite(x)
    if not ok.any() or not np.isfinite(flag[ok]).any():  # no data for the flag yet: not a zero period
        return np.nan, 0
    means = pd.Series(x[ok]).groupby(bucket[ok]).mean()
    chosen = ok & (np.nan_to_num(flag) > 0.5)
    n = int(chosen.sum())
    if n < MIN_MATCHED:
        return 0.0, n
    return float((x[chosen] - means.reindex(bucket[chosen]).to_numpy()).mean()), n


def raw_row(values: np.ndarray, x: np.ndarray, liquid: np.ndarray, select: bool = False) -> float:
    ok = liquid & np.isfinite(values) & np.isfinite(x)
    if ok.sum() < 5 * MIN_BUCKET:
        return np.nan
    v, xx = values[ok], x[ok]
    if select:
        chosen = v > 0.5
        return float(xx[chosen].mean() - xx.mean()) if chosen.any() else np.nan
    k = len(v) // 5
    return float(xx[np.argsort(-v, kind="stable")[:k]].mean() - xx.mean())


# --- the run ---------------------------------------------------------------------------------------
def period_dates(panel, hstart, horizon: int, start: str = "2008-01-01") -> np.ndarray:
    dates = panel.dates
    first = int(dates.searchsorted(pd.Timestamp(start)))
    last = int(dates.searchsorted(hstart)) - horizon - 2  # each window ends before the holdout
    return np.arange(first, max(first, last), horizon)


def measure(panel, labels, signal: pd.DataFrame, idx: np.ndarray, sign: float = 1.0,
            select: bool = False, matched: bool = False) -> pd.DataFrame:
    uni = panel.universe.to_numpy()
    adv = panel.avg_dollar_volume.to_numpy()
    R = panel.ret.to_numpy()
    C = panel.close.to_numpy()
    X = labels.excess.to_numpy()
    S = signal.reindex(index=panel.dates, columns=panel.tickers).to_numpy()
    sectors = sector_codes(panel)
    rows = []
    for di in idx:
        liquid = liquid_half(adv[di], uni[di])
        if liquid.sum() < 5 * MIN_BUCKET:
            continue
        vals = S[di].astype(float) * (1 if select or matched else sign)
        raw = raw_row(vals, X[di], liquid, select or matched)
        if matched:
            bucket = buckets_row(liquid, realized_vol(R, di), sectors)
            spread, n = matched_row(S[di].astype(float), X[di], bucket)
            rows.append({"date": panel.dates[di], "raw": raw, "neutral": spread, "momentum_rank": np.nan,
                         "names": int(liquid.sum()), "flagged": n, "exposed": n >= MIN_MATCHED})
            continue
        if select:
            rows.append({"date": panel.dates[di], "raw": raw, "neutral": np.nan, "momentum_rank": np.nan,
                         "names": int(liquid.sum())})
            continue
        bucket = buckets_row(liquid, realized_vol(R, di), sectors)
        neut, top = neutral_row(vals, X[di], bucket)
        mom = C[di - 21] / C[di - 252] - 1 if di >= 252 else np.full(C.shape[1], np.nan)
        mrank = pd.Series(np.where(liquid, mom, np.nan)).rank(pct=True).to_numpy()
        rows.append({"date": panel.dates[di], "raw": raw, "neutral": neut,
                     "momentum_rank": float(np.nanmean(mrank[top])) if top.any() else np.nan,
                     "names": int(liquid.sum()), "buckets": int(len(np.unique(bucket[bucket >= 0])))})
    return pd.DataFrame(rows)


def stats(s: pd.Series) -> dict:
    from analyst.metrics import newey_west_p

    s = s.dropna()
    n = len(s)
    if n < 10:
        return {"periods": n, "mean": np.nan, "se": np.nan, "t": np.nan, "p": np.nan}
    se = float(s.std(ddof=1) / np.sqrt(n))
    return {"periods": n, "mean": float(s.mean()), "se": se, "t": float(s.mean() / se) if se > 0 else np.nan,
            "p": newey_west_p(s.to_numpy(), lags=2, two_sided=True)}


def run(settings: dict, spec: str, sign: float = 1.0, horizon: int = 21, start: str = "2008-01-01",
        select: bool = False, log: bool = False, note: str = "", se_only: bool = False,
        matched: bool = False) -> dict:
    from analyst import runlog
    from analyst.data.panel import data_stamp, load_panel
    from analyst.diagnostics import md_table, save_report
    from analyst.features import feature
    from analyst.labels import compute_labels
    from analyst.metrics import pct, sidak_alpha

    s = copy.deepcopy(settings)
    s["labels"]["horizon"] = horizon
    panel = load_panel(s, verbose=False)
    hstart = runlog.holdout_start(s, panel.dates)
    print(f"Labels for {horizon}-day holds (the first run builds and caches them)...")
    labels = compute_labels(panel)
    sig = feature(panel, spec)
    if isinstance(sig, pd.Series):
        raise SystemExit(f"{spec} is market-wide (same for every stock), so it can't rank stocks.")
    idx = period_dates(panel, hstart, horizon, start)
    if matched and select:
        raise SystemExit("Use --matched or --select, not both.")
    rows = measure(panel, labels, sig, idx, sign, select, matched)
    exposure = ""
    if matched and len(rows):
        rows = rows[rows["neutral"].notna()]  # periods before the flag's data starts are left out
        f = rows["flagged"]
        exposure = (f"- flagged names per period: median {f.median():.0f}, fewest {f.min()}, most {f.max()}\n"
                    f"- periods with {MIN_MATCHED} or more flagged names (active): {rows['exposed'].mean():.0%} "
                    f"({int(rows['exposed'].sum())} of {len(rows)}); the rest count as zero\n")
    if se_only:  # the noise level only, so a test can be sized without seeing its result
        if log:
            raise SystemExit("--se-only can't be logged as a test.")
        col = "raw" if select else "neutral"
        x = rows[col].dropna()
        zero_filled = ""
        if matched and len(rows):  # headline: active periods only, as the expected edge assumes
            zx = x
            x = rows.loc[rows["exposed"], col].dropna()
            zsd = float(zx.std(ddof=1))
            zero_filled = (f"- zero-filled, all {len(zx)} periods (for reference): SD {pct(zsd)}, "
                           f"SE {pct(zsd / np.sqrt(len(zx)))}\n")
        sd = float(x.std(ddof=1)) if len(x) > 1 else np.nan
        se = sd / np.sqrt(len(x)) if len(x) > 1 else np.nan
        kind = "Bucket-matched flagged-group" if matched else "Raw flagged-group" if select else "Style-neutral"
        text = (f"# Noise level only: {spec}\n\n{kind} spread per "
                f"{horizon}-day period, before costs. Mean, t and p are hidden on purpose.\n\n" + exposure +
                f"- periods{' (active only)' if matched else ''}: {len(x)}\n- SD per period: {pct(sd)}\n"
                f"- SE of the average: {pct(se)}\n"
                f"- an edge of {pct(2.5 * se)} would show at t = 2.5, {pct(3.0 * se)} at t = 3.0\n" + zero_filled
                + f"\n{data_stamp(panel)}\n")
        print(text)
        out = {"periods": len(x), "sd": sd, "se": se}
        if matched and len(rows):
            out |= {"flagged_median": float(rows["flagged"].median()), "zero_share": float((~rows["exposed"]).mean())}
        return out
    neutral, raw = stats(rows["neutral"]), stats(rows["raw"])
    head = raw if select else neutral
    what = ("flagged names minus their volatility x sector look-alikes" if matched else
            "flagged names minus the liquid-half average (raw)" if select else "style-neutral top quintile")
    headline = (f"{spec}{' (sign -1)' if sign < 0 and not select else ''}: {what} {pct(head['mean'])} per "
                f"{horizon} days before costs, SE {pct(head['se'])}, t = {head['t']:.2f} over {head['periods']} periods")
    table = pd.DataFrame({"neutral (style-matched)": neutral, "raw (vs liquid half)": raw}).T.rename_axis("spread")
    years = rows.assign(year=pd.DatetimeIndex(rows["date"]).year).groupby("year")[["neutral", "raw"]].mean()
    mom = float(rows["momentum_rank"].mean()) if "momentum_rank" in rows else np.nan
    lines = [f"# Style-neutral spread: {spec}", "", headline, "",
             f"Liquid half of the universe, non-overlapping {horizon}-day periods from "
             f"{rows['date'].min().date()} to {rows['date'].max().date()}; before costs."
             + ("" if log else " Not counted as a test in the run log."), "",
             md_table(table, {"periods": "{:.0f}".format, "mean": pct, "se": pct, "t": "{:.2f}".format, "p": "{:.4f}".format}), ""]
    if matched:
        lines += [exposure]
    if not select and not matched:
        lines += [f"Momentum exposure of the neutral top quintile: average 12-1 month return rank "
                  f"{mom:.2f} (0.50 = none).", ""]
    lines += ["## By year (average spread per period)", "", md_table(years, {"neutral": pct, "raw": pct}), ""]
    text = "\n".join(lines)
    out = {"headline": headline, "neutral": neutral, "raw": raw, "momentum_rank": mom}
    if log:
        from analyst.experiments import Result, finish

        test_no = runlog.tests_so_far(settings) + 1
        bar = sidak_alpha(settings["gates"]["alpha"], test_no)
        p = head["p"]
        gates = [(f"Significant after {test_no} tests (p < {bar:.4f})", bool(np.isfinite(p) and p < bar),
                  f"t = {head['t']:.2f}, p = {p:.4f}")]
        metrics = {f"neutral_{k}": v for k, v in neutral.items()} | {f"raw_{k}": v for k, v in raw.items()}
        metrics["momentum_rank"] = mom
        res = Result("neutral", spec, headline, p, bar, test_no, gates, metrics,
                     {"Spreads": table, "By year": years}, [spec],
                     {"type": "neutral", "feature": spec, "sign": sign, "horizon": horizon, "select": select, "matched": matched})
        finish(settings, res, panel.version, note)
    else:
        save_report(settings, "neutral", spec.replace(":", "_").replace("=", "-").replace("@", "_"), text,
                    {"periods.csv": rows})
    return out
