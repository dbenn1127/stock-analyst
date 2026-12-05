"""R19-1's first pre-condition: the gap between buying and selling prices, estimated from daily bars.

Fixed in research/rounds/round-21.md before any R19-1 run, with the testing lead's additions:

- Estimator: EDGE (Ardia, Guidotti and Kroencke, Journal of Financial Economics 2024), from each
  day's open, high, low and close, as implemented in the authors' own package `bidask`
  (`pip install bidask`, no API key). Nothing is re-derived here.
- For a stock on a decision day: EDGE over the 252 trading days ending that day, on split-adjusted
  prices, with at least 126 days that have a bar. (Research changed the window from 63 days before
  any real run: four times the days cuts the estimator's noise floor by about a quarter, from
  about 0.08 to 0.06 x the daily swing.) The package's default (absolute value) is used, which
  leans towards overstating the cost.
- A round trip costs the estimated spread plus 0.10%, and never less than the standard 0.25%.
- A stock with no estimate is not bought, and leaves the comparison pool too.
- Check before use: on the liquid half the median estimate should be roughly 0.05% to 0.20%; above
  0.5% the estimator is misbehaving on our data and research is told before anything else runs.
  By tenth of dollar volume the median must rise as volume falls.
- Added by the testing lead after development's made-up-data finding (with no gap at all the
  estimate still reads about 0.06 x the stock's daily swing over 252 days): each tenth also shows its median
  daily swing and that blank reading; a two-way table of dollar-volume fifths by daily-swing
  thirds says whether the estimate sees gaps beyond volatility. If, within every third, the
  least-traded fifth reads above the most-traded fifth by more than the allowance for its extra
  swing (0.08 x how much more its typical name swings a day than the most-traded fifth's; nothing
  if it swings less; 0.08 and not the blank reading's 0.06, which would sit on the line and say
  yes by chance), it is used as written; otherwise it is an upper limit set mostly by
  volatility: usable as a cost because it overstates, not used to rank or choose stocks by cost.
  The 0.05% to 0.20% band is description only; the 0.5% alarm stays.

`python -m analyst spread-check` prints that check: costs only, no returns, nothing logged.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

WINDOW = 252              # trading days behind each estimate, the decision day included
MIN_BARS = 126            # days with a bar needed in the window
ADD = 0.0010              # added to the estimated spread for a round trip
FLOOR = 0.0025            # a round trip never costs less than the project's standard
EXPECT_LOW, EXPECT_HIGH = 0.0005, 0.0020   # where the liquid half's median should be
ALARM = 0.0050            # above this on the liquid half the estimator is misbehaving
START = "2009-01-01"
EVERY = 21                # the check looks at every 21st trading day
BLANK = 0.06              # with no gap at all the estimate reads about this share of the daily swing (tests/test_spread.py measures it)
ALLOW = 0.08              # the two-way reading's allowance, per unit of extra daily swing: the blank reading plus a margin, so
                          # that with no gap at all a third doesn't say yes by chance (the testing lead's ruling)
BEYOND = "seeing gaps beyond volatility, used as written"
LIMIT = ("an upper limit set mostly by volatility: usable as a cost because it overstates; not used to rank or "
         "choose stocks by cost")


def _edge():
    try:
        from bidask import edge
    except ImportError:
        raise SystemExit("The spread estimate needs the `bidask` package (the EDGE authors' own code). Install it "
                         "with `pip install bidask`; it needs no API key.") from None
    return edge


def estimate(open_, high, low, close) -> float:
    """EDGE on one stock's window of daily bars (oldest first; a day without a bar is NaN and
    stays in its place). NaN when fewer than MIN_BARS days have a bar or EDGE has no answer."""
    o, h, l, c = (np.asarray(x, dtype=float) for x in (open_, high, low, close))
    bars = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & (l > 0)
    if bars.sum() < MIN_BARS:
        return np.nan
    blank = lambda x: np.where(bars, x, np.nan)  # noqa: E731
    with np.errstate(all="ignore"):
        s = _edge()(blank(o), blank(h), blank(l), blank(c))
    return float(s) if s is not None and np.isfinite(s) else np.nan


def on_day(O: np.ndarray, H: np.ndarray, L: np.ndarray, C: np.ndarray, di: int, names: np.ndarray) -> np.ndarray:
    """The estimate for each of `names` (panel columns) from the WINDOW days ending on day `di`."""
    a = max(0, di - WINDOW + 1)
    return np.array([estimate(O[a:di + 1, j], H[a:di + 1, j], L[a:di + 1, j], C[a:di + 1, j]) for j in names])


def swing_on_day(C: np.ndarray, di: int, names: np.ndarray) -> np.ndarray:
    """Each name's daily swing: the standard deviation of its close-to-close returns over the same
    WINDOW days, between days that both have a bar."""
    a = max(0, di - WINDOW + 1)
    c = C[a:di + 1][:, names].astype(float)
    with np.errstate(all="ignore"):
        r = c[1:] / c[:-1] - 1
        sd = np.nanstd(r, axis=0, ddof=1)
    sd[np.isfinite(r).sum(axis=0) < MIN_BARS - 1] = np.nan
    return sd


def groups(values: np.ndarray, n: int) -> np.ndarray:
    """1 (lowest) to n (highest) by rank among the values given; 0 where there is no value."""
    v = pd.Series(np.asarray(values, dtype=float))
    rank = v.rank(method="first")
    return np.ceil(rank / v.notna().sum() * n).fillna(0).astype(int).to_numpy()


def two_way(rows: pd.DataFrame) -> dict:
    """Fifths of dollar volume by thirds of daily swing, both formed each day among that day's
    names: the median estimate in each cell (each day's median, then across days), the names in
    it, and the reading. `rows` has di, dollar volume, swing and spread.

    The reading, third by third: the least-traded fifth's median must be above the most-traded
    fifth's by more than the allowance, ALLOW x how much more the least-traded cell's median name
    swings a day (inside a third the two cells need not swing alike, and the top third has no
    upper end). All three thirds must say yes."""
    r = rows[["di", "dollar volume", "swing", "spread"]].copy()
    r["fifth"] = r.groupby("di")["dollar volume"].transform(lambda x: groups(x.to_numpy(), 5))
    r["third"] = r.groupby("di")["swing"].transform(lambda x: groups(x.to_numpy(), 3))
    r = r[(r["fifth"] > 0) & (r["third"] > 0)]
    cell = r.groupby(["di", "fifth", "third"])["spread"]
    table = cell.median().groupby(["fifth", "third"]).median().unstack("third").sort_index(ascending=False)
    names = cell.size().groupby(["fifth", "third"]).median().unstack("third").sort_index(ascending=False)
    swing = (r.groupby(["di", "fifth", "third"])["swing"].median().groupby(["fifth", "third"]).median()
             .unstack("third").sort_index(ascending=False))
    by_third, allowance, above = {}, {}, {}
    for third in (1, 2, 3):
        low, high = _cell(table, 1, third), _cell(table, 5, third)
        extra = _cell(swing, 1, third) - _cell(swing, 5, third)        # the least-traded fifth's swing above the most-traded's
        allowance[third] = ALLOW * max(0.0, extra) if np.isfinite(extra) else np.nan
        above[third] = low - high
        by_third[third] = bool(np.isfinite(above[third]) and np.isfinite(allowance[third])
                               and above[third] > allowance[third])
    beyond = all(by_third.values())
    return {"table": table, "names": names, "swing": swing, "by_third": by_third, "above": above,
            "allowance": allowance, "beyond": beyond, "reading": BEYOND if beyond else LIMIT}


def _cell(table: pd.DataFrame, fifth: int, third: int) -> float:
    return float(table.loc[fifth, third]) if fifth in table.index and third in table.columns else np.nan


def round_trip(spread):
    """What a round trip costs under the rule: the estimated spread plus ADD, at least FLOOR.
    No estimate, no cost: the stock isn't bought."""
    s = np.asarray(spread, dtype=float)
    return np.where(np.isfinite(s), np.maximum(s + ADD, FLOOR), np.nan)


def tenths(volume: np.ndarray) -> np.ndarray:
    """1 (least traded) to 10 (most traded) by rank among the names given."""
    rank = pd.Series(volume).rank(method="first").to_numpy()
    return np.ceil(rank / len(volume) * 10).astype(int)


def measure(panel, days: np.ndarray, verbose: bool = False) -> pd.DataFrame:
    """One row per universe member on each of `days`: its dollar-volume tenth that day, whether it
    is in the liquid half, and its spread estimate."""
    from analyst import neutral

    uni = panel.universe.to_numpy()
    adv = panel.avg_dollar_volume.to_numpy()
    O, H, L, C = (getattr(panel, f).to_numpy() for f in ("open", "high", "low", "close"))
    out = []
    for k, di in enumerate(days):
        names = np.flatnonzero(uni[di] & np.isfinite(adv[di]))
        if len(names) < 20:
            continue
        liquid = neutral.liquid_half(adv[di], uni[di])[names]
        out.append(pd.DataFrame({"di": int(di), "tj": names, "tenth": tenths(adv[di, names]), "liquid": liquid,
                                 "dollar volume": adv[di, names].astype(float),
                                 "swing": swing_on_day(C, int(di), names),
                                 "spread": on_day(O, H, L, C, int(di), names)}))
        if verbose and (k + 1) % 20 == 0:
            print(f"  {k + 1} of {len(days)} days ({panel.dates[di].date()})")
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(
        columns=["di", "tj", "tenth", "liquid", "dollar volume", "swing", "spread"])


def check_days(panel, hstart) -> np.ndarray:
    first = int(np.searchsorted(panel.dates, pd.Timestamp(START)))
    first = max(first, WINDOW)
    last = int(np.searchsorted(panel.dates, hstart))       # never a day in the holdout
    return np.arange(first, last, EVERY)


def check(settings: dict) -> dict:
    """`spread-check`: the estimator on our data, by tenth of dollar volume. Costs only."""
    from analyst import runlog
    from analyst.data.panel import data_stamp, load_panel
    from analyst.diagnostics import md_table, save_report

    _edge()
    panel = load_panel(settings, verbose=False)
    days = check_days(panel, runlog.holdout_start(settings, panel.dates))
    print(f"Estimating spreads for every universe member on {len(days)} days ({panel.dates[days[0]].date()} to "
          f"{panel.dates[days[-1]].date()}), {WINDOW} trading days of bars each. This takes a few minutes.")
    t = measure(panel, days, verbose=True)
    t["cost"] = round_trip(t["spread"])
    t["year"] = panel.dates[t["di"].to_numpy()].year
    per_day = t.groupby(["di", "tenth"])["spread"].median().unstack()          # each day's median, then across days
    swing = t.groupby(["di", "tenth"])["swing"].median().unstack().median()
    by_tenth = pd.DataFrame({
        "median dollar volume a day": t.groupby("tenth")["dollar volume"].median(),
        "median spread estimate": per_day.median(),
        "median daily swing": swing,
        f"blank reading ({BLANK:g} x swing)": BLANK * swing,
        "a quarter of names below": t.groupby("tenth")["spread"].quantile(0.25),
        "a quarter of names above": t.groupby("tenth")["spread"].quantile(0.75),
        "no estimate": t.groupby("tenth")["spread"].apply(lambda x: x.isna().mean()),
        "median round-trip cost by the rule": t.groupby("tenth")["cost"].median(),
    }).sort_index(ascending=False).rename_axis("tenth by dollar volume (10 = most traded)")
    med = by_tenth["median spread estimate"].to_numpy()                        # from most traded to least
    rises = bool(np.all(np.diff(med) >= 0))
    out_of_order = [int(by_tenth.index[i + 1]) for i in np.flatnonzero(np.diff(med) < 0)]
    halves = t.groupby(["di", "liquid"])["spread"].median().unstack().median()
    liquid, other = float(halves.get(True, np.nan)), float(halves.get(False, np.nan))
    if not np.isfinite(liquid):
        reading = "no estimate on the liquid half"
    elif liquid > ALARM:
        reading = (f"ABOVE the {ALARM:.2%} alarm: the estimator is misbehaving on our data. Tell research before "
                   f"anything else is run")
    else:
        reading = f"under the {ALARM:.2%} alarm"
    band = (f"For description only: research expected {EXPECT_LOW:.2%} to {EXPECT_HIGH:.2%} here, and this is "
            f"{'inside' if EXPECT_LOW <= liquid <= EXPECT_HIGH else 'outside'} it. The blank reading (what the "
            f"estimate shows for a stock with no gap at all, about {BLANK:g} x its daily swing) sits in that band "
            f"too, so this line can't confirm small gaps.")
    two = two_way(t)
    thirds = {1: "calmest third", 2: "middle third", 3: "most volatile third"}
    cells = two["table"].rename(columns=thirds).rename_axis("fifth by dollar volume (5 = most traded)")
    cell_names = two["names"].rename(columns=thirds).rename_axis("fifth by dollar volume (5 = most traded)")
    cell_swing = two["swing"].rename(columns=thirds).rename_axis("fifth by dollar volume (5 = most traded)")
    by_year = (t.groupby(["year", "di", "liquid"])["spread"].median().unstack().groupby("year").median()
               .rename(columns={True: "liquid half", False: "less-traded half"}).reindex(
                   columns=["liquid half", "less-traded half"]))
    by_year["no estimate, less-traded half"] = t[~t["liquid"].astype(bool)].groupby("year")["spread"].apply(
        lambda x: x.isna().mean())
    p3, money = "{:.3%}".format, lambda v: f"${v / 1e6:,.1f}M"  # noqa: E731
    text = "\n".join([
        "# Spread check: the estimated gap between buying and selling prices, by how much a stock trades", "",
        f"Costs only: no return is computed here and nothing is logged. The estimate is EDGE (the `bidask` package) "
        f"over the {WINDOW} trading days ending on each of {len(days)} days ({panel.dates[days[0]].date()} to "
        f"{panel.dates[days[-1]].date()}, one day in every {EVERY} trading days), for every universe member; a name needs "
        f"{MIN_BARS} days with a bar. A spread of 0.10% means buying costs about 0.05% more than the middle price "
        f"and selling about 0.05% less.", "",
        f"- Liquid half, median estimate: {liquid:.3%}: {reading}. {band}",
        f"- Less-traded half, median estimate: {other:.3%}.",
        f"- Does the median rise as volume falls, tenth by tenth: {'yes' if rises else 'NO'}"
        + (f" (out of order at tenth {', '.join(map(str, out_of_order))})" if out_of_order else "") + ".",
        f"- Is it seeing gaps or just price swing? Within stocks of similar daily swing, does the least-traded "
        f"fifth read above the most-traded fifth by more than its extra swing explains (the allowance, {ALLOW:g} x "
        f"how much more its typical name swings a day): "
        + "; ".join(f"{thirds[k]} {'yes' if v else 'NO'} (above by {two['above'][k]:.3%}, allowance "
                    f"{two['allowance'][k]:.3%})" for k, v in two["by_third"].items())
        + f". Reading: **{two['reading']}**.",
        f"- Names with no estimate: {t['spread'].isna().mean():.1%} of {len(t):,} rows; they would not be bought and "
        f"leave the comparison pool.", "",
        "## By tenth of dollar volume", "",
        md_table(by_tenth, {"median dollar volume a day": money, "median spread estimate": p3,
                            "median daily swing": "{:.2%}".format, f"blank reading ({BLANK:g} x swing)": p3,
                            "a quarter of names below": p3, "a quarter of names above": p3,
                            "no estimate": "{:.1%}".format, "median round-trip cost by the rule": p3}), "",
        f"The round-trip cost by the rule is the estimate plus {ADD:.2%}, never less than {FLOOR:.2%}. The daily "
        f"swing is the standard deviation of daily returns over the same {WINDOW} days; the blank reading is what "
        f"the estimate would show for that swing with no gap at all.", "",
        "## Dollar volume by daily swing: the median estimate", "",
        "Both groupings are formed each day among that day's universe members. Reading down a column compares "
        "stocks with similar swing, so a rise towards the less-traded fifths is the gap itself, not volatility.", "",
        md_table(cells, {c: p3 for c in cells.columns}), "",
        "Names in each cell on a typical day:", "", md_table(cell_names, {c: "{:,.0f}".format for c in cell_names.columns}), "",
        "Median daily swing in each cell:", "", md_table(cell_swing, {c: "{:.2%}".format for c in cell_swing.columns}), "",
        "## By year (median of each day's median)", "",
        md_table(by_year, {"liquid half": p3, "less-traded half": p3, "no estimate, less-traded half": "{:.1%}".format}),
        "", data_stamp(panel), ""])
    save_report(settings, "diagnostic", "spread_check", text,
                {"by_tenth.csv": by_tenth.reset_index(), "by_year.csv": by_year.reset_index(),
                 "volume_by_swing.csv": cells.reset_index()})
    return {"by_tenth": by_tenth, "by_year": by_year, "liquid": liquid, "other": other, "rises": rises,
            "reading": reading, "two_way": two, "rows": t, "text": text}
