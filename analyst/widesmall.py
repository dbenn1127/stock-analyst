"""R19-1: an R9-1-type model in the less-traded half of the universe. The noise-only run.

Frozen in research/plans/r19-1-less-traded-half.md by research and the testing lead before any
R19-1 figure existed:

- Pool: on each day, universe members below that day's median dollar volume (the members R9-1's
  liquid half leaves out), stocks matched to an SEC company only, with a spread estimate that day
  (analyst/spread.py: EDGE over 252 trading days, at least 126 bars). Funds, unmatched stocks and
  names with no estimate are out of the training rows, the buckets and the judged periods.
- Model: R9-1's inputs, settings, yearly walk-forward, purge and embargo, trained only on this
  pool's rows, inputs ranked within it. A new model: R9-1's own path is untouched (wide.py takes
  the pool as an argument; left out, it is the liquid half as before).
- Measure: G1's, inside this pool: the top fifth of each volatility-by-sector bucket less the
  bucket average, over the next 21 trading days, before costs. Beside it as description, the
  plain version (top fifth of the pool less the pool's average).
- This command prints how noisy those are (periods, SD, SE) and nothing about their average,
  which is never printed, saved or returned. Nothing is logged.
- Costs only, none of it the model's result: each period's cost drag for the top group re-formed
  at equal weight = the share of the group replaced x the average round-trip cost of the names
  sold and bought (estimate + 0.10%, at least 0.25%).
- The yardstick's level, also not the model: the pool's equal-weight return by year and over 2012
  to 2024, the liquid half's on the same filters, and SPY's, on the measure's periods.
- Gate (research's figures, written before the run): a counted test only if (0.55% less the
  average cost drag) divided by the SE is 2.5 or more, and 0.35% less the drag is above zero.

    python -m analyst wide-small --se-only
"""
from __future__ import annotations

import time

import numpy as np
import pandas as pd

from analyst import neutral, spread, wide

NAME = "r19_1_small"
EXPECTED = 0.0055          # research's expectation per 21 days, before costs
LOW_END = 0.0035           # the bottom of research's range: less the drag it must stay above zero
TEST_AT = 2.5              # a counted test only if (EXPECTED - drag) / SE is at least this
LEVEL_FROM, LEVEL_TO = 2012, 2024
PER_YEAR = 252 // wide.HORIZON   # periods in a year
EACH_ESTIMATE = 0.0003     # seconds one spread estimate takes, roughly (for the time shown before the run)


# --- the pool ---------------------------------------------------------------------------------------
def less_traded(adv_row: np.ndarray, uni_row: np.ndarray) -> np.ndarray:
    """The day's universe members below the median dollar volume: exactly the members
    `neutral.liquid_half` leaves out. Empty on a day with too few members for a liquid half."""
    liquid = neutral.liquid_half(adv_row, uni_row)
    if not liquid.any():
        return np.zeros_like(liquid)
    return uni_row & np.isfinite(adv_row) & ~liquid


def candidates(panel) -> np.ndarray:
    """Per ticker: a stock matched to an SEC company (no funds, no unmatched stocks)."""
    return wide.is_stock(panel) & wide.sec_matched(panel)


def estimates(panel, days: np.ndarray, both: np.ndarray, cand: np.ndarray, verbose: bool = True) -> pd.DataFrame:
    """The spread estimate (di, tj, spread; NaN = no estimate) for every candidate in the
    less-traded half on each of `days`, and in the liquid half too on the days in `both` (the
    period days, where the liquid half's level is shown beside the pool's). Each estimate uses the
    bars up to its own day only. Kept on disk, so a second run reads them."""
    from pathlib import Path

    from analyst import store

    spread._edge()
    uni, adv = panel.universe.to_numpy(), panel.avg_dollar_volume.to_numpy()
    key = store.stable_hash("r19-1-spreads-v1", panel.version, spread.WINDOW, spread.MIN_BARS,
                            [int(d) for d in days], [int(d) for d in both], cand.tobytes().hex())[:12]
    root = Path(panel.settings["cache_dir"]) / "spreads" / key
    saved = store.load(root / "estimates")
    if saved is not None:
        store.touch(root / "estimates")
        return saved
    O, H, L, C = (getattr(panel, f).to_numpy() for f in ("open", "high", "low", "close"))
    wide_days = set(int(d) for d in both)
    parts, t0 = [], time.time()
    for k, di in enumerate(days):
        di = int(di)
        here = less_traded(adv[di], uni[di])
        if di in wide_days:
            here = here | neutral.liquid_half(adv[di], uni[di])
        names = np.flatnonzero(here & cand)
        if len(names):
            parts.append(pd.DataFrame({"di": np.int32(di), "tj": names.astype(np.int32),
                                       "spread": spread.on_day(O, H, L, C, di, names).astype("float32")}))
        if verbose and (k + 1) % 100 == 0:
            print(f"  spread estimates: {k + 1:,} of {len(days):,} days ({time.time() - t0:.0f}s)", flush=True)
    out = (pd.concat(parts, ignore_index=True) if parts
           else pd.DataFrame({"di": pd.Series(dtype="int32"), "tj": pd.Series(dtype="int32"),
                              "spread": pd.Series(dtype="float32")}))
    store.save(out, root / "estimates")
    store.prune(root.parent, lambda name: True, keep=2)
    return out


class Pool:
    """Who is in the pool on a day, from that day's universe, dollar volume and spread estimates."""

    def __init__(self, panel, est: pd.DataFrame, cand: np.ndarray | None = None):
        self.uni, self.adv = panel.universe.to_numpy(), panel.avg_dollar_volume.to_numpy()
        self.cand = candidates(panel) if cand is None else cand
        self.m = len(panel.tickers)
        self.est = {int(di): (g["tj"].to_numpy(), g["spread"].to_numpy(dtype=float)) for di, g in est.groupby("di")}

    def spreads(self, di: int) -> np.ndarray:
        """Each ticker's estimate on the day (NaN where there is none or none was made)."""
        out = np.full(self.m, np.nan)
        if int(di) in self.est:
            tj, s = self.est[int(di)]
            out[tj] = s
        return out

    def half(self, di: int) -> np.ndarray:
        """Every member of the less-traded half that day, funds and unmatched stocks included."""
        return less_traded(self.adv[di], self.uni[di])

    def __call__(self, di: int) -> np.ndarray:
        """The pool: the half's matched stocks that have a spread estimate that day."""
        return self.half(di) & self.cand & np.isfinite(self.spreads(di))

    def liquid(self, di: int) -> np.ndarray:
        """The liquid half on the same filters, for the level shown beside the pool's."""
        return neutral.liquid_half(self.adv[di], self.uni[di]) & self.cand & np.isfinite(self.spreads(di))

    def counts(self, di: int) -> dict:
        half = self.half(di)
        stock = half & self.cand
        return {"half": int(half.sum()), "matched stocks": int(stock.sum()),
                "no spread estimate": int((stock & ~np.isfinite(self.spreads(di))).sum()), "pool": int(self(di).sum())}


# --- costs ------------------------------------------------------------------------------------------
def cost_drag(tops: dict[int, np.ndarray], cost_on) -> pd.DataFrame:
    """Per period day after the first: the share of the top group replaced, the average round-trip
    cost of the names sold and bought, and the drag (their product). `cost_on(di)` gives every
    ticker's round-trip cost by the rule on day di (NaN where it has no estimate that day); a name
    sold with no estimate on the day of the sale is costed at its estimate from the period before,
    when it was bought or held."""
    out, days = [], sorted(d for d in tops if len(tops[d]))
    for prev, cur in zip(days[:-1], days[1:]):
        before, now = np.asarray(tops[prev]), np.asarray(tops[cur])
        bought, sold = np.setdiff1d(now, before), np.setdiff1d(before, now)
        today, earlier = cost_on(cur), cost_on(prev)
        c_sold = np.where(np.isfinite(today[sold]), today[sold], earlier[sold])
        traded = np.concatenate([today[bought], c_sold])
        replaced = len(bought) / len(now)
        with np.errstate(all="ignore"):
            average = float(np.nanmean(traded)) if np.isfinite(traded).any() else np.nan
        out.append({"di": int(cur), "top": int(len(now)), "bought": int(len(bought)), "sold": int(len(sold)),
                    "share replaced": replaced, "round-trip cost of names traded": average,
                    "cost drag": replaced * average if len(bought) else 0.0,
                    "median round-trip cost, top group": float(np.nanmedian(today[now]))})
    return pd.DataFrame(out, columns=["di", "top", "bought", "sold", "share replaced", "round-trip cost of names traded",
                                      "cost drag", "median round-trip cost, top group"])


# --- the yardstick ----------------------------------------------------------------------------------
def held_return(panel, labels, di: int, names: np.ndarray) -> np.ndarray:
    """Each name's untrimmed return from the next open to the open 21 trading days after that, so
    the periods chain with nothing left out. A name with no open at the end (it stopped trading, or
    the data ends) gets the labels' forward return instead, which ends at its last price with the
    delisting rule. Windows the labels refuse (a data break, no trade on the day) stay empty."""
    fwd = labels.fwd.to_numpy()[di, names].astype(float)
    O = panel.open.to_numpy()
    end = di + 1 + wide.HORIZON
    if di + 1 >= len(O):
        return fwd
    start = O[di + 1, names].astype(float)
    stop = O[end, names].astype(float) if end < len(O) else np.full(len(names), np.nan)
    with np.errstate(all="ignore"):
        chained = stop / start - 1
    return np.where(np.isfinite(fwd) & np.isfinite(chained), chained, fwd)


def level(panel, labels, pool: Pool, days, fund: str | None) -> pd.DataFrame:
    """Per period day: the equal-weight return of the pool, of the liquid half on the same filters,
    and of `fund` (SPY), each from the next open to the open 21 trading days later."""
    col = panel.tickers.get_loc(fund) if fund is not None and fund in panel.tickers else None
    out = []
    for di in days:
        di = int(di)
        row = {"date": panel.dates[di]}
        for name, members in (("this pool", pool(di)), ("liquid half, same filters", pool.liquid(di))):
            r = held_return(panel, labels, di, np.flatnonzero(members))
            row[name] = float(np.nanmean(r)) if np.isfinite(r).any() else np.nan
            row[f"{name}: names"] = int(members.sum())
            row[f"{name}: no return"] = int((~np.isfinite(r)).sum())
        row[fund or "fund"] = float(held_return(panel, labels, di, np.array([col]))[0]) if col is not None else np.nan
        out.append(row)
    return pd.DataFrame(out)


def level_by_year(periods: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Each column's return compounded over the periods that start in each year, and a last line
    for LEVEL_FROM to LEVEL_TO as a yearly rate. A year with fewer periods than a full year says so
    in `periods`; a column with a missing period in a span is left empty for it."""
    p = periods.assign(year=periods["date"].dt.year)
    grow = lambda x: float(np.prod(1 + x.to_numpy()) - 1) if x.notna().all() and len(x) else np.nan  # noqa: E731
    out = p.groupby("year").agg(periods=("date", "size"), **{c: (c, grow) for c in columns})
    span = p[(p["year"] >= LEVEL_FROM) & (p["year"] <= LEVEL_TO)]
    if len(span):
        rate = lambda x: (float(np.prod(1 + x.to_numpy()) ** (PER_YEAR / len(x)) - 1)  # noqa: E731
                          if x.notna().all() else np.nan)
        out.loc[f"{LEVEL_FROM} to {LEVEL_TO}, a year"] = [len(span)] + [rate(span[c]) for c in columns]
    out["periods"] = out["periods"].astype(int)
    return out.rename_axis("year")


# --- the run ----------------------------------------------------------------------------------------
def _memory() -> tuple[float, float]:
    """(this process's peak so far, the machine's memory), in GB. Zero where it can't be read."""
    import os
    import resource

    try:
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6        # kB on Linux
        total = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1e9
    except (ValueError, OSError, AttributeError):
        return 0.0, 0.0
    return peak, total


def expected_load(panel, days: np.ndarray, periods: np.ndarray, cand: np.ndarray, n_features: int) -> dict:
    """Before anything slow: how many spread estimates and rows the run will make, and from those
    roughly how long the estimates take and how much memory the feature table needs."""
    uni, adv = panel.universe.to_numpy(), panel.avg_dollar_volume.to_numpy()
    wide_days = set(int(d) for d in periods)
    rows = n_est = 0
    for di in days:
        here = less_traded(adv[di], uni[di]) & cand
        rows += int(here.sum())
        n_est += int(here.sum())
        if int(di) in wide_days:
            n_est += int((neutral.liquid_half(adv[di], uni[di]) & cand).sum())
    table = rows * n_features * 4 / 1e9                                         # float32
    one_feature = panel.close.shape[0] * panel.close.shape[1] * 8 / 1e9         # a full-size feature while it is read
    peak, total = _memory()
    return {"estimates": n_est, "rows": rows, "estimate minutes": n_est * EACH_ESTIMATE / 60,
            "memory": peak + 2.5 * table + one_feature, "machine": total}


def gate(se: float, drag: float) -> dict:
    """Research's gate, written before the run: (EXPECTED - drag) / SE at least TEST_AT, and
    LOW_END - drag above zero."""
    ok = np.isfinite(se) and se > 0 and np.isfinite(drag)
    ratio = (EXPECTED - drag) / se if ok else np.nan
    low = LOW_END - drag if np.isfinite(drag) else np.nan
    if not ok:
        reading = "no noise figure or no cost drag could be measured"
    elif low <= 0:
        reading = (f"{LOW_END:.2%} (the bottom of research's range) less the drag is {low:+.2%}, not above zero, so "
                   f"by the written rule the idea is parked")
    elif ratio >= TEST_AT:
        reading = (f"({EXPECTED:.2%} less the drag) divided by the SE is {ratio:.1f}, at least {TEST_AT}, and "
                   f"{LOW_END:.2%} less the drag is {low:+.2%}, above zero: a counted test may be run (the testing "
                   f"lead decides)")
    else:
        reading = (f"({EXPECTED:.2%} less the drag) divided by the SE is {ratio:.1f}, under {TEST_AT}: no counted "
                   f"test, the idea is parked")
    return {"ratio": ratio, "low end": low, "reading": reading}


def run(settings: dict, features=None, model: dict | None = None) -> dict:
    """`wide-small --se-only`: noise, costs, counts and the yardstick's level. Nothing is logged and
    the measure's average is not computed anywhere outside the noise figures."""
    import copy

    from analyst import runlog
    from analyst.data.panel import data_stamp, load_panel
    from analyst.diagnostics import md_table, save_report
    from analyst.labels import compute_labels

    spread._edge()                                           # stop now, not ten minutes in, if the package is missing
    began = time.time()
    s = copy.deepcopy(settings)
    s["labels"]["horizon"] = wide.HORIZON
    panel = load_panel(s, verbose=False)
    hstart = runlog.holdout_start(s, panel.dates)
    labels = compute_labels(panel)
    cfg = wide.plan(settings)
    grid, periods = wide.row_days(panel, hstart, cfg["train_start"])
    days = np.union1d(grid, periods)
    cand = candidates(panel)
    specs = features or wide.FEATURES
    load = expected_load(panel, days, periods, cand, len(specs))
    print(f"R19-1 noise run. Expected: about {max(1, round(load['estimate minutes']))} minutes for "
          f"{load['estimates']:,} spread estimates (a second run reads them from disk), then the features and one "
          f"model per test year, about as long as `wide --se-only`. Peak memory about {load['memory']:.1f} GB"
          + (f" (this machine has {load['machine']:.0f} GB)" if load["machine"] else "")
          + f" for {load['rows']:,} rows at most.", flush=True)
    est = estimates(panel, days, periods, cand)
    pool = Pool(panel, est, cand)

    print(f"Rows: the pool on {len(grid):,} training days (every {wide.STEP}th) and {len(periods):,} test-period "
          f"days, {panel.dates[days[0]].date()} to {panel.dates[days[-1]].date()}.")
    rows = wide.build_rows(panel, labels, days, None, pool)
    print(f"{len(rows):,} rows. Features, one at a time (the first run computes them; later runs read the cache):")
    F = wide.add_features(panel, rows, features, True)
    surv, dropped = wide.survivorship_check(panel, rows, F, grid, features)   # read before anything is blanked
    masked, _ = wide.survivor_rule(surv)
    print("Survivor-coverage rule, feature families " + wide.describe_rule(masked, dropped) + ".")
    if dropped:
        raise SystemExit(f"The R19-1 noise run is not run: the survivor-coverage rule leaves out {', '.join(dropped)} "
                         f"in this pool, and the plan only allows the run with every family in. Tell research and "
                         f"the testing lead. Nothing was fitted and nothing was logged.")
    F = wide.mask_rows(panel, rows, F, masked, features)
    match = neutral.stats(wide.match_spreads(panel, labels, periods, wide.sec_matched(panel), pool=pool.half)["spread"])
    print("Walk-forward, one model per test year:")
    pred, folds = wide.walk_forward(panel, rows, F, grid, periods, model)

    tops: dict[int, np.ndarray] = {}
    measured = wide.spreads(panel, labels, pred, "forecast", None, pool, tops)
    noise, plain = wide._noise(measured["neutral"]), wide._noise(measured["raw"])
    period_days = panel.dates.get_indexer(measured["date"])
    counts = measured[["date", "names", "scored", "top"]].rename(
        columns={"names": "pool", "scored": "with a forecast", "top": "top group"})
    del measured                                             # the per-period values go no further than this

    drag = cost_drag(tops, lambda di: spread.round_trip(pool.spreads(di)))
    by_day = pd.DataFrame([{"date": panel.dates[int(di)], **pool.counts(int(di)),
                            "median daily dollar volume, pool": float(np.median(pool.adv[int(di)][pool(int(di))]))
                            if pool(int(di)).any() else np.nan,
                            "median round-trip cost, pool": float(np.nanmedian(spread.round_trip(
                                pool.spreads(int(di))[pool(int(di))]))) if pool(int(di)).any() else np.nan}
                           for di in period_days])
    counts = counts.merge(by_day.drop(columns="pool"), on="date", how="left").merge(
        drag.assign(date=panel.dates[drag["di"].to_numpy()]).drop(columns=["di", "top"]), on="date", how="left")
    avg_drag = float(drag["cost drag"].mean()) if len(drag) else np.nan
    g = gate(noise["se"], avg_drag)

    fund = s.get("portfolio", {}).get("second_benchmark", "SPY")
    fund = fund if fund in panel.tickers else None
    lv = level(panel, labels, pool, period_days, fund)
    cols = ["this pool", "liquid half, same filters"] + ([fund] if fund else [])
    yearly = level_by_year(lv, cols)
    all_days = pd.DataFrame([pool.counts(int(di)) for di in days])
    removed = int(all_days["no spread estimate"].sum())
    took, (peak, _) = (time.time() - began) / 60, _memory()

    pct, pct3, n0 = "{:.2%}".format, "{:.3%}".format, "{:,.0f}".format
    money = lambda v: f"${v / 1e6:,.1f}M"  # noqa: E731
    share = "{:.0%}".format
    line = lambda n: f"{n['periods']:,} periods, SD {n['sd']:.2%} a period, SE {n['se']:.3%}"  # noqa: E731
    med = counts.drop(columns="date").median()
    summary = counts.drop(columns="date").agg(["min", "median", "max"]).T.rename_axis("per period day")
    kind = lambda name: money if "dollar volume" in name else pct3 if "cost" in name else share if "share" in name else n0  # noqa: E731
    summary = pd.DataFrame({c: [kind(i)(v) if np.isfinite(v) else "" for i, v in summary[c].items()] for c in summary.columns},
                           index=summary.index)
    summary_text = md_table(summary)
    text = "\n".join([
        "# R19-1: the R9-1-type model in the less-traded half. Noise only, no result", "",
        f"Run time about {max(1, round(took))} minute{'' if round(took) <= 1 else 's'}, peak memory {peak:.1f} GB. Nothing was logged and no test was spent. The "
        f"average of the measure is hidden: this says how noisy it is, what trading it would cost, and how the pool "
        f"itself did.", "",
        f"The pool: universe members below the day's median dollar volume, stocks matched to an SEC company, with a "
        f"spread estimate that day. The measure: inside each volatility-by-sector bucket of the pool, the model's top "
        f"fifth less the bucket average, over the next {wide.HORIZON} trading days, before costs.", "",
        "## Noise", "",
        f"- The measure (bucket version): {line(noise)}.",
        f"- For description, the plain version (top fifth of the pool less the pool's average): {line(plain)}.", "",
        "## Costs (not the model's result)", "",
        f"- Average cost drag per period: {pct3(avg_drag)} (each period: the share of the top group replaced x the "
        f"average round-trip cost of the names sold and bought; a round trip is the spread estimate + "
        f"{spread.ADD:.2%}, at least {spread.FLOOR:.2%}).",
        f"- Share of the top group replaced each period: {share(drag['share replaced'].mean()) if len(drag) else 'n/a'} "
        f"on average.",
        f"- Median round-trip cost: top group {pct3(med.get('median round-trip cost, top group', np.nan))}, whole pool "
        f"{pct3(med.get('median round-trip cost, pool', np.nan))}.", "",
        "## The gate, by research's written rule", "",
        f"- Research expects {EXPECTED:.2%} per {wide.HORIZON} days before costs (range from {LOW_END:.2%}).",
        f"- Read: {g['reading']}.", "",
        "## Counts", "",
        f"Names with no spread estimate, taken out of everything: {removed:,} of {int(all_days['matched stocks'].sum()):,} "
        f"matched-stock rows in the half over all {len(days):,} row days "
        f"({removed / max(1, int(all_days['matched stocks'].sum())):.1%}). Median daily dollar volume of a pool "
        f"name: {money(med.get('median daily dollar volume, pool', np.nan))}.", "",
        summary_text, "",
        "## The pool's own level (the yardstick, not the model)", "",
        f"Equal-weight return from the next open to the open {wide.HORIZON} trading days later, untrimmed, with the "
        f"delisting rule, before costs, on the measure's periods. Each year compounds the periods that start in "
        f"it. The liquid half is taken on the same filters (matched stocks with a spread estimate).", "",
        md_table(yearly, {"periods": n0, **{c: pct for c in cols}}), "",
        "## Matched check (R9-1's, run inside this half)", "",
        f"Matched stocks less unmatched stocks, style-neutral, per {wide.HORIZON} days: "
        + (f"{match['mean']:+.2%} (SE {match['se']:.2%}, {match['periods']} periods)" if match["periods"] >= 10
           and np.isfinite(match["mean"]) else "too few periods to measure")
        + ". Unmatched stocks are out of this pool by design, whatever this reads.", "",
        "## Walk-forward folds", "", md_table(folds, {"train rows": n0, "test rows": n0}), "",
        "## Survivor check", "",
        f"Coverage of each input family among this pool's training rows, for names that survived to the end of the "
        f"data and names that later delisted, before anything is blanked. R9-1's rule applies as written. "
        f"**Families {wide.describe_rule(masked, dropped)}.**", "",
        md_table(surv, {c: (n0 if c.startswith("rows") else share) for c in surv.columns}) if len(surv) else "No rows.", "",
        "## What the training rows hold, by year (after any blanking)", "",
        md_table(wide.family_coverage(panel, rows, F, grid, features),
                 {"rows": n0, "at least one XBRL feature": share, "insider data": share,
                  "insider buy in the last 63 days": share}), "",
        f"Training rows start {cfg['train_start']}. " + data_stamp(panel), ""])
    save_report(settings, "diagnostic", "r19_1_small_noise", text,
                {"counts.csv": counts, "level_by_year.csv": yearly.reset_index()})
    return {"noise": noise, "plain": plain, "drag": avg_drag, "gate": g, "counts": counts, "level": yearly,
            "folds": folds, "survivorship": surv, "masked": masked, "match": match, "removed": removed, "text": text}
