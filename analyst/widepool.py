"""R23-1: the R9-1 model among the 500 most-traded companies. The noise-only run.

Fixed in research/plans/r23-1-large-company-pool.md and ruled by the testing lead before any run:

- Model: test 41's yearly models and forecasts, unchanged. The run stops unless its forecasts
  reproduce test 41's saved spread period by period (the book's identity check).
- Pool: on each of test 41's period days, the 500 stocks with the highest 63-day median dollar
  volume (dollars as traded, through that day) among test 41's rows, stocks matched to an SEC
  company only, no funds.
- Measure: the 100 highest-forecast names in the pool, equal weight, less the equal-weight
  average of the whole pool, over the next 21 trading days, before costs.
- This command prints how noisy that measure is (periods, SD, SE) and counts. The average is
  never printed, saved or returned, and nothing is logged. A counted test is only run if
  0.20% divided by the SE is 2.5 or more; an SE above 0.25% drops the idea.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from analyst import wide, widebook

NAME = "r23_1_pool"
POOL = 500                # stocks in the pool each period day
TOP = 100                 # the highest-forecast names in it
WINDOW = 63               # trading days of dollar volume behind the pool's ranking, the day itself included
MIN_DAYS = 47             # a name needs this many traded days in the window (three quarters) to be ranked
EXPECTED = 0.0020         # research's written expectation per 21 days
TEST_AT = 2.5             # a counted test only if EXPECTED / SE is at least this
DROP_SE = 0.0025          # an SE above this drops the idea


def pool_of(dollar_volume: np.ndarray, di: int, names: np.ndarray, size: int | None = None) -> np.ndarray:
    """The `size` names (panel columns) among `names` with the highest median dollar volume over
    the WINDOW days ending on day `di`, highest first. Uses nothing after `di`."""
    size = POOL if size is None else size
    window = dollar_volume[max(0, di - WINDOW + 1):di + 1][:, names].astype(float)
    traded = np.isfinite(window) & (window > 0)
    with np.errstate(all="ignore"):
        typical = np.nanmedian(np.where(traded, window, np.nan), axis=0)
    typical[traded.sum(axis=0) < MIN_DAYS] = np.nan
    order = np.argsort(-np.nan_to_num(typical, nan=-1.0), kind="stable")
    order = order[np.isfinite(typical[order])]
    return names[order[:size]]


def measure(panel, labels, pred: pd.DataFrame, pool: int | None = None, top: int | None = None) -> pd.DataFrame:
    """One line per period day: the pool's size, the top group's size, how many of each have no
    21-day return, and the measure (top group's average return less the whole pool's). The pool
    and the top group are chosen with nothing from after the day."""
    pool, top = POOL if pool is None else pool, TOP if top is None else top
    ok = wide.sec_matched(panel) & wide.is_stock(panel)
    dv = panel.dollar_volume.to_numpy()
    X = labels.excess.to_numpy()
    out = []
    for di, g in pred.groupby("di", sort=True):
        di = int(di)
        g = g[np.isfinite(g["forecast"].to_numpy(dtype=float))]
        tj = g["tj"].to_numpy()
        f = g["forecast"].to_numpy(dtype=float)
        rows = ok[tj]
        members = pool_of(dv, di, tj[rows], pool)
        forecast = pd.Series(f, index=tj).reindex(members).to_numpy()
        best = members[np.argsort(-forecast, kind="stable")[:top]]
        r_pool, r_top = X[di, members].astype(float), X[di, best].astype(float)
        with np.errstate(all="ignore"):
            value = np.nanmean(r_top) - np.nanmean(r_pool) if len(members) >= pool and len(best) >= top else np.nan
        out.append({"date": panel.dates[di], "rows that day": int(len(tj)), "matched stocks among them": int(rows.sum()),
                    "pool": int(len(members)), "top": int(len(best)),
                    "pool without a return": int((~np.isfinite(r_pool)).sum()),
                    "top without a return": int((~np.isfinite(r_top)).sum()), "measure": float(value)})
    return pd.DataFrame(out)


def run(settings: dict, features=None, model: dict | None = None) -> dict:
    """`wide --pool-se`: noise and counts only. Nothing is logged; the average is not computed
    anywhere outside the noise figures."""
    from analyst.diagnostics import md_table, save_report
    from analyst.metrics import pct

    expect = wide.last_noise_setup(settings)
    if expect is None:
        raise SystemExit("The pool's noise run is not run: there's no `wide --se-only` setup to compare with, so it "
                         "can't be shown to match the counted run. Nothing was fitted and nothing was logged.")
    g1_row, g1_periods, g1_file = widebook.counted_g1(settings)
    g1_no = int(float(g1_row["test_no"]))
    b = wide.build(settings, features, model, require_all=True, expect=expect)
    same = widebook.same_forecasts(b["model_spread"], g1_periods)
    if not same["ok"]:
        raise SystemExit(
            f"The pool's noise run is not run: its forecasts are not test {g1_no}'s. Same dates: "
            f"{'yes' if same['same_dates'] else 'no'} ({same['periods_now']} periods now, {same['periods_then']} "
            f"then); correlation of the two series of periods {same['corr']:.4f}. Data version now "
            f"{b['panel'].version}, then {g1_row['data_version']}. Tell the testing lead. Nothing was logged.")
    panel, labels = b["panel"], b["labels"]
    table = measure(panel, labels, b["pred"])
    noise = wide._noise(table["measure"])
    counts = table.drop(columns="measure")                 # the per-period values are not saved or returned
    full = int((counts["pool"] >= POOL).sum())
    se = noise["se"]
    ratio = EXPECTED / se if se and np.isfinite(se) and se > 0 else np.nan
    if not np.isfinite(ratio):
        reading = "no noise figure could be measured"
    elif se > DROP_SE:
        reading = (f"the SE is above {DROP_SE:.2%}, so by the written rule the idea is dropped: too noisy to learn "
                   f"anything from, even on paper")
    elif ratio >= TEST_AT:
        reading = (f"{EXPECTED:.2%} divided by the SE is {ratio:.1f}, at least {TEST_AT}, so a counted test may be run "
                   f"(the testing lead decides)")
    else:
        reading = (f"{EXPECTED:.2%} divided by the SE is {ratio:.1f}, under {TEST_AT}, so no counted test: a paper "
                   f"record only")
    summary = counts.drop(columns="date").agg(["min", "median", "max"]).T.rename_axis("per period day")
    by_year = counts.assign(year=counts["date"].dt.year).groupby("year").agg(
        periods=("pool", "size"), pool=("pool", "median"), rows=("rows that day", "median"),
        matched=("matched stocks among them", "median")).rename(
        columns={"pool": "median pool", "rows": "median rows that day", "matched": "median matched stocks"})
    n0 = "{:,.0f}".format
    identity = (f"this run's G1 spread against test {g1_no}'s saved one: same dates "
                f"{'yes' if same['same_dates'] else 'no'}, correlation {same['corr']:.4f}, largest single-period gap "
                f"{pct(same['largest_gap'], 3)}. Data version now {panel.version}, then {g1_row['data_version']}.")
    text = "\n".join([
        "# R23-1: the model among the 500 most-traded companies. Noise only, no result", "",
        f"The measure: the {TOP} highest-forecast names among the {POOL} most-traded SEC-matched stocks in test "
        f"{g1_no}'s rows, equal weight, less the average of all {POOL}, over the next {wide.HORIZON} trading days, "
        f"before costs. The average is hidden: this only says how noisy the measure is. Nothing was logged and no "
        f"test was spent.", "",
        f"- Periods measured: {noise['periods']:,} of {len(table):,} period days ({full:,} had a full pool of {POOL}).",
        f"- Swing from period to period (SD): {noise['sd']:.2%}.",
        f"- Noise in the average over those periods (SE): {se:.3%}.",
        f"- Read by the written rule: {reading}.", "",
        "## Counts", "", md_table(summary, {c: n0 for c in summary.columns}), "",
        md_table(by_year, {c: n0 for c in by_year.columns}), "",
        f"The pool is ranked on the median of the last {WINDOW} trading days of dollar volume (dollars as traded), "
        f"through the decision day; a name needs {MIN_DAYS} traded days in that window. A period without a full "
        f"pool of {POOL} is not measured.", "",
        "## Same forecasts as the counted G1 run", "", f"Identity check only: {identity} Compared with "
        f"`{g1_file.parent.name}/periods.csv`.", ""])
    save_report(settings, "diagnostic", "r23_1_pool_noise", text, {"counts.csv": counts})
    return {"noise": noise, "ratio": ratio, "reading": reading, "counts": counts, "identity": same, "text": text}
