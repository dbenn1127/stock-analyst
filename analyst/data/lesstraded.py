"""R19-1: the data rules A to F, restated for the less-traded half of the universe.

Rules A to F were written for test 41, which worked in the liquid half. R19-1 works in the other
half (universe members below that day's median dollar volume), where the vendor's faults
concentrate. The testing lead restated the rules for it in testing/LEDGER.md ("R19-1: the data
rules restated for the less-traded half") before this was built:

- A. No size group's slope above +0.15, the groups formed from the splits of names that were in
  the less-traded half (on the dollar volume used now) within 21 trading days of the split.
- B. Unchanged, whole universe (the listing check's "over $15B a day" and "more than SPY" catches).
- C. Rows on specially treated tickers: the share of the half's rows on tickers read as traded,
  plus every universe row of the tickers left missing over the half's rows: at most 0.5% in every
  year from 2009 to 2024, names printed.
- D. Unchanged: no ticker read as traded or left missing while its documented number is possible.
- E. Does not carry over.
- F. Universe rows removed for a frozen (pinned) adjusted close: at most 0.5% of less-traded-half
  rows in every year from 2009 to 2024, tickers named.
  (C and F count every missing or pinned universe row, whichever half the old dollar volume put
  it in: that number was usually far too high and put the row in the liquid half, so counting
  only this half's old rows would be a rule that can't be missed. Ruled before the first run.)
- Description only, by year: the share of less-traded-half rows whose next 21 trading days
  contain a missing or blanked bar, and the share with no spread estimate.

No return is computed anywhere here and nothing is logged. If A, C, D or F is missed, nothing is
run on returns; the rule, the years and the tickers go to the testing lead.

`python -m analyst volume-check --less-traded` prints it.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from analyst.data import dollarvolume, volumecheck

LIMIT = 0.005             # rules C and F: at most this share of the half's rows, in every judged year
SLOPE_LIMIT = 0.15        # rule A
FIRST, LAST = 2009, 2024  # the years rules C and F are judged on
NEAR = 21                 # rule A: a split counts if its name was in the less-traded half within this many trading days of it
AHEAD = 21                # description: the trading days after a row that are looked at for a missing bar
SPREAD_STEP = 4           # description: spread estimates on every 4th sampled day (every 20th trading day)
SIZE_GROUPS = ("under 2x", "2x to 10x", "10x to 100x", "over 100x")
SHOWN = 40                # names printed per rule; all of them are in names.csv


def by_year(dates: pd.DatetimeIndex, old: tuple, new: tuple, code: np.ndarray, pinned: np.ndarray) -> pd.DataFrame:
    """Per year, for the less-traded half (universe members outside the liquid half): its rows on
    the new and the old dollar volume, and the shares rules C and F are read on.

    Rule C: the share of the half's new rows on as-traded tickers, plus every universe row of the
    missing tickers (which have no new rows) over the half's old rows. Rule F: every universe row
    on a pinned day over the half's old rows. The last two columns are description: the part of
    those missing and pinned rows that the old dollar volume itself put in this half (the old
    number was usually far too high, which put the rest in the liquid half)."""
    (u0, l0), (u1, l1) = old, new
    h0, h1 = u0 & ~l0, u1 & ~l1
    traded, missing = code == dollarvolume.AS_TRADED, code == dollarvolume.MISSING
    d = pd.DataFrame({"year": dates.year, "new": h1.sum(axis=1), "old": h0.sum(axis=1),
                      "traded": h1[:, traded].sum(axis=1), "missing": (h0 & ~pinned)[:, missing].sum(axis=1),
                      "pinned": (h0 & pinned).sum(axis=1), "missing_any": (u0 & ~pinned)[:, missing].sum(axis=1),
                      "pinned_any": (u0 & pinned).sum(axis=1)}).groupby("year").sum()
    rows_new, rows_old = d["new"].where(d["new"] > 0), d["old"].where(d["old"] > 0)
    out = pd.DataFrame({"less-traded-half rows, new": d["new"], "less-traded-half rows, old": d["old"],
                        "on as-traded tickers": d["traded"] / rows_new,
                        "every missing ticker's universe rows": d["missing_any"] / rows_old})
    out["rule C: specially treated, together"] = (out["on as-traded tickers"].fillna(0)
                                                  + out["every missing ticker's universe rows"].fillna(0))
    out["rule F: every pinned universe row"] = d["pinned_any"] / rows_old
    out["of the missing rows: put in this half by the old number"] = d["missing"] / rows_old
    out["of the pinned rows: put in this half by the old number"] = d["pinned"] / rows_old
    return out


def judged(years: pd.DataFrame) -> pd.DataFrame:
    """The years rules C and F are judged on: FIRST to LAST, where the half has any rows."""
    return years[(years.index >= FIRST) & (years.index <= LAST) & (years["less-traded-half rows, old"] > 0)]


HERE, THERE = "less-traded half", "liquid half"


def names_by_year(dates: pd.DatetimeIndex, tickers: pd.Index, old: tuple, new: tuple, code: np.ndarray,
                  pinned: np.ndarray) -> pd.DataFrame:
    """One line per rule, year, ticker and half for everything that counts against rule C or F: the
    rows, their share of the less-traded half's rows that year, and which half the dollar volume
    put them in (the new number for as-traded tickers; the old one for missing and pinned rows,
    which have no new number)."""
    (u0, l0), (u1, l1) = old, new
    h0, h1 = u0 & ~l0, u1 & ~l1
    traded, missing = code == dollarvolume.AS_TRADED, code == dollarvolume.MISSING
    year = np.asarray(dates.year)
    gone, pin = u0 & ~pinned & missing[None, :], u0 & pinned
    parts = (("C", "read as traded", h1 & traded[None, :], h1, HERE), ("C", "left missing", gone & ~l0, h0, HERE),
             ("C", "left missing", gone & l0, h0, THERE), ("F", "pinned days removed", pin & ~l0, h0, HERE),
             ("F", "pinned days removed", pin & l0, h0, THERE))
    cols = ["rule", "year", "ticker", "why", "half the dollar volume put it in", "rows", "share of the half's rows"]
    out = []
    for rule, what, rows, half, where in parts:
        for y in np.unique(year):
            here = year == y
            count, total = rows[here].sum(axis=0), int(half[here].sum())
            for j in np.flatnonzero(count):
                out.append({"rule": rule, "year": int(y), "ticker": tickers[j], "why": what,
                            "half the dollar volume put it in": where, "rows": int(count[j]),
                            "share of the half's rows": count[j] / total if total else np.nan})
    return pd.DataFrame(out, columns=cols)


def near_half(events: pd.DataFrame, half: np.ndarray, days: np.ndarray, near: int = NEAR) -> np.ndarray:
    """For each split: was its name in `half` on any sampled day within `near` trading days of it?
    (Either side: a reverse split often lifts a stock over the price floor, so it is only a
    member afterwards.)"""
    if not len(events):
        return np.zeros(0, dtype=bool)
    seen = np.vstack([np.zeros((1, half.shape[1]), dtype=np.int32), np.cumsum(half, axis=0, dtype=np.int32)])
    day, col = events["day"].to_numpy(), events["col"].to_numpy()
    lo, hi = np.searchsorted(days, day - near, side="left"), np.searchsorted(days, day + near, side="right")
    return seen[hi, col] - seen[lo, col] > 0


def missing_ahead(close: np.ndarray, days: np.ndarray, ahead: int = AHEAD) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """For each sampled day and name: does any of the next `ahead` trading days have no bar
    (missing or blanked), and is that because the name never trades again? Also, per sampled day,
    whether all `ahead` days exist in the data yet (rows near the end can't be read)."""
    n_days = close.shape[0]
    has = np.isfinite(close)
    count = np.int16 if n_days < 32_000 else np.int32                     # kept small: this is days x tickers
    gaps = np.vstack([np.zeros((1, close.shape[1]), dtype=count), np.cumsum(~has, axis=0, dtype=count)])
    known = days + ahead <= n_days - 1
    end = np.minimum(days + ahead, n_days - 1)
    gap = gaps[end + 1] - gaps[days + 1] > 0
    last = np.where(has.any(axis=0), n_days - 1 - np.argmax(has[::-1], axis=0), -1)
    gone = gap & (last[None, :] < end[:, None])
    return gap, gone, known


def ahead_by_year(dates: pd.DatetimeIndex, half: np.ndarray, liquid: np.ndarray, gap: np.ndarray, gone: np.ndarray,
                  known: np.ndarray) -> pd.DataFrame:
    """Per year: the share of less-traded-half rows with a missing or blanked bar in the days
    ahead, split into names that stop trading for good and the rest, and the liquid half's share."""
    k = known[:, None]
    d = pd.DataFrame({"year": dates.year, "rows": (half & k).sum(axis=1), "gap": (half & k & gap).sum(axis=1),
                      "gone": (half & k & gone).sum(axis=1), "liquid": (liquid & k).sum(axis=1),
                      "liquid gap": (liquid & k & gap).sum(axis=1)}).groupby("year").sum()
    rows, liq = d["rows"].where(d["rows"] > 0), d["liquid"].where(d["liquid"] > 0)
    return pd.DataFrame({"rows read": d["rows"], f"a bar missing in the next {AHEAD} days": d["gap"] / rows,
                         "of which: the name stops trading for good": d["gone"] / rows,
                         "of which: a hole, trading resumes": (d["gap"] - d["gone"]) / rows,
                         "liquid half, for comparison": d["liquid gap"] / liq})


def no_estimate(panel, half: np.ndarray, days: np.ndarray, step: int = SPREAD_STEP, verbose: bool = False) -> pd.DataFrame | None:
    """Per year: the share of less-traded-half rows with no spread estimate (the R19-1 estimator:
    too few bars in its window, or no answer). None when the `bidask` package isn't installed."""
    from importlib.util import find_spec

    from analyst import spread

    if find_spec("bidask") is None:
        return None
    O, H, L, C = (getattr(panel, f).to_numpy() for f in ("open", "high", "low", "close"))
    out = []
    picked = [i for i in range(0, len(days), step) if FIRST <= panel.dates[days[i]].year <= LAST]
    for k, i in enumerate(picked):
        names = np.flatnonzero(half[i])
        if not len(names):
            continue
        di = int(days[i])
        a = max(0, di - spread.WINDOW + 1)
        bars = np.isfinite(C[a:di + 1][:, names]).sum(axis=0)
        est = spread.on_day(O, H, L, C, di, names)
        out.append({"year": int(panel.dates[di].year), "rows": len(names), "none": int((~np.isfinite(est)).sum()),
                    "few": int((bars < spread.MIN_BARS).sum())})
        if verbose and (k + 1) % 20 == 0:
            print(f"  spread estimates: {k + 1} of {len(picked)} days done", flush=True)
    if not out:
        return pd.DataFrame(columns=["rows read", "no spread estimate", f"of which: fewer than {spread.MIN_BARS} bars"])
    d = pd.DataFrame(out).groupby("year").sum()
    return pd.DataFrame({"rows read": d["rows"], "no spread estimate": d["none"] / d["rows"],
                         f"of which: fewer than {spread.MIN_BARS} bars": d["few"] / d["rows"]})


def read_rules(years: pd.DataFrame, slope: pd.DataFrame, undocumented: int) -> dict:
    """The rules as written, from the tables. A, C and F hold or are missed; D is a count that must be 0."""
    j = judged(years)
    sizes = slope.reindex([g for g in SIZE_GROUPS if g in slope.index])
    a_max = float(sizes["slope"].max()) if len(sizes) else np.nan
    c, f = j["rule C: specially treated, together"], j["rule F: every pinned universe row"]
    worst = lambda s: (float(s.max()), int(s.idxmax())) if len(s) and s.notna().any() else (np.nan, None)  # noqa: E731
    (c_max, c_year), (f_max, f_year) = worst(c), worst(f)
    over = lambda s: [int(y) for y in s.index[s > LIMIT]]  # noqa: E731
    group = sizes["slope"].idxmax() if len(sizes) and np.isfinite(a_max) else None
    return {"A": {"largest": a_max, "group": group, "splits": int(sizes.loc[group, "splits"]) if group else 0,
                  "holds": bool(a_max <= SLOPE_LIMIT) if np.isfinite(a_max) else None},
            "C": {"largest": c_max, "year": c_year, "missed in": over(c), "holds": bool(c_max <= LIMIT) if np.isfinite(c_max) else None},
            "D": {"count": int(undocumented), "holds": undocumented == 0},
            "F": {"largest": f_max, "year": f_year, "missed in": over(f), "holds": bool(f_max <= LIMIT) if np.isfinite(f_max) else None},
            "years judged": len(j)}


def missed(rules: dict) -> list[str]:
    """The rules that are missed, each in a few words. Any one of them blocks every run on returns."""
    out = []
    if rules["A"]["holds"] is False:
        n = rules["A"]["splits"]
        out.append(f"A (splits {rules['A']['group']}: slope {rules['A']['largest']:+.2f} over {n:,} split{'' if n == 1 else 's'})")
    for rule, what in (("C", "specially treated tickers"), ("F", "pinned rows")):
        if rules[rule]["holds"] is False:
            out.append(f"{rule} ({what}: {rules[rule]['largest']:.2%} in {rules[rule]['year']}, over the limit in "
                       f"{len(rules[rule]['missed in'])} of {rules['years judged']} years)")
    if rules["D"]["holds"] is False:
        out.append(f"D ({_tickers(rules['D']['count'])} specially treated without tripping a level test)")
    return out


def _says(rule: dict) -> str:
    return "n/a (nothing to read)" if rule["holds"] is None else ("holds" if rule["holds"] else "MISSED")


def _tickers(n: int) -> str:
    return f"{n:,} ticker" + ("" if n == 1 else "s")


def run(settings: dict, panel=None, spread_step: int = SPREAD_STEP) -> dict:
    from analyst.data.panel import data_stamp, load_panel
    from analyst.diagnostics import md_table, save_report

    panel = panel if panel is not None else load_panel(settings, verbose=False)
    if panel.close_raw is None or panel.volume_basis is None:
        text = ("# Data rules for the less-traded half\n\nThis data has no unadjusted close (synthetic data doesn't), "
                "so there are no splits, special treatments or pinned prices to check. Nothing to report.\n")
        save_report(settings, "diagnostic", "data_rules_less_traded", text, None)
        return {"skipped": True}
    m = volumecheck.measure(panel)
    floor = panel.settings["universe"]["min_dollar_volume"]
    old = volumecheck.memberships(m["old"], m["base"], floor)
    new = volumecheck.memberships(m["new"], m["base_new"], floor)
    days, dates = m["days"], panel.dates[m["days"]]
    basis = panel.volume_basis.reindex(panel.tickers)
    code = basis["code"].to_numpy()
    half_new = new[0] & ~new[1]                                           # the half as R19-1 will see it

    years = by_year(dates, old, new, code, m["pinned"])
    names = names_by_year(dates, panel.tickers, old, new, code, m["pinned"])
    ev = m["events"]
    near = {"less-traded half": near_half(ev, half_new, days), "liquid half": near_half(ev, new[1], days)}
    slope = volumecheck.slopes(ev[near["less-traded half"]] if len(ev) else ev, m["delisted"])
    doc_t1 = basis["documented: median on exposed days"] > dollarvolume.T1_LIMIT
    doc_t2 = (basis["documented: median on universe days"] > dollarvolume.T2_MEDIAN) | (basis["documented: median vs SPY"] > 1)
    doc_t2 &= (panel.assets["type"].reindex(panel.tickers).astype(str) == "stock").to_numpy()
    undocumented = int(((code != dollarvolume.DOCUMENTED) & ~(doc_t1 | doc_t2).to_numpy()).sum())
    rules = read_rules(years, slope, undocumented)

    gap, gone, known = missing_ahead(panel.close.to_numpy(), days)
    ahead = ahead_by_year(dates, half_new, new[1], gap, gone, known)
    print("Less-traded half: counting spread estimates that can't be made (a minute or two).", flush=True)
    estimates = no_estimate(panel, half_new, days, spread_step, verbose=True)

    share, n0 = "{:.2%}".format, "{:,.0f}".format
    pct = lambda v: share(v) if v is not None and np.isfinite(v) else "n/a"  # noqa: E731
    j = judged(years)
    failed = missed(rules)
    blocked = bool(failed)
    in_judged = names[(names["year"] >= FIRST) & (names["year"] <= LAST)]
    where = "half the dollar volume put it in"

    def named(rule: str) -> pd.DataFrame:
        """The rule's tickers over the judged years: rows, which half the dollar volume put them in,
        the worst year and the share of the less-traded half's rows in it."""
        t = in_judged[in_judged["rule"] == rule]
        if not len(t):
            return pd.DataFrame(columns=["why", where, "rows, all years", "years", "worst year",
                                         "share of the half's rows then"])
        by_year = t.groupby(["ticker", "year"])["share of the half's rows"].sum()
        worst = by_year.groupby("ticker").idxmax().map(lambda k: k[1])
        g = t.groupby("ticker")
        both = lambda x: ", ".join(sorted(set(x)))  # noqa: E731
        out = pd.DataFrame({"why": g["why"].agg(both), where: g[where].agg(both), "rows, all years": g["rows"].sum(),
                            "years": g["year"].nunique(), "worst year": worst,
                            "share of the half's rows then": by_year.groupby("ticker").max()})
        if panel.assets is not None and "name" in panel.assets:
            out.insert(0, "name", panel.assets["name"].reindex(out.index).to_numpy())
        return out.sort_values("rows, all years", ascending=False)

    def missed_years(rule: str) -> list[str]:
        """For each year the rule is missed in: the tickers behind it, largest first, and the half
        the dollar volume put their rows in."""
        lines = []
        for y in rules[rule]["missed in"]:
            t = in_judged[(in_judged["rule"] == rule) & (in_judged["year"] == y)]
            t = t.groupby("ticker").agg(rows=("rows", "sum"), part=("share of the half's rows", "sum"),
                                        half=(where, lambda x: " and ".join(sorted(set(x))))).sort_values("rows", ascending=False)
            top = t.head(SHOWN)
            lines += [f"Rule {rule}, {y}: {_tickers(len(t))}. " + ", ".join(
                f"{tk} ({rows:,} rows, {part:.2%}, {half})" for tk, rows, part, half in
                zip(top.index, top["rows"], top["part"], top["half"])) + ".", ""]
        return lines

    fmt_names = {"rows, all years": n0, "years": n0, "worst year": "{:.0f}".format, "share of the half's rows then": share}
    c_names, f_names = named("C"), named("F")
    counts = (f"{len(ev):,} split-like steps in all; {int(near['less-traded half'].sum()):,} by names in the less-traded "
              f"half within {NEAR} trading days of the step, {int(near['liquid half'].sum()):,} by names in the liquid "
              f"half (a name can be in both over those days)")
    lines = [
        "# Data rules A to F for the less-traded half of the universe", "",
        "A data check with no returns in it; nothing is logged. The less-traded half is every universe member below "
        f"that day's median dollar volume, the half R19-1 works in. Rows are counted on every {volumecheck.STEP}th "
        f"trading day. \"New\" is the dollar volume used now; \"old\" is the number used before 2026-12-04, which is "
        f"the only one a missing or pinned row ever had. " + data_stamp(panel), "",
        "## The rules, as the testing lead restated them", "",
        f"- **A. No size group's slope above +{SLOPE_LIMIT:.2f}: {_says(rules['A'])}.** Largest: "
        + (f"{rules['A']['largest']:+.2f} ({rules['A']['group']})" if rules["A"]["group"] else "n/a")
        + f". From {counts}.",
        "- **B. Unchanged, whole universe.** Read from `python -m analyst listing-check` as before: no stock with an "
        "SEC company id in the \"over $15B a day\" or \"more than SPY\" catches. Not recomputed here.",
        f"- **C. Rows on specially treated tickers (this half's rows on as-traded tickers, plus every universe row "
        f"of the missing tickers) are at most {LIMIT:.1%} of less-traded-half rows in every year {FIRST} to {LAST}: "
        f"{_says(rules['C'])}.** Largest: {pct(rules['C']['largest'])}"
        + (f" in {rules['C']['year']}" if rules["C"]["year"] else "") + f", over {rules['years judged']} years. "
        f"{_tickers(len(c_names))} named below.",
        f"- **D. No ticker read as traded or left missing while its documented number is possible: {_says(rules['D'])}.** "
        f"Tickers specially treated without tripping a level test: {rules['D']['count']:,}.",
        "- **E. Does not carry over** (it was R9-1's noise figure).",
        f"- **F. Universe rows removed for a pinned adjusted close are at most {LIMIT:.1%} of less-traded-half rows "
        f"in every year {FIRST} to {LAST}: {_says(rules['F'])}.** Largest: {pct(rules['F']['largest'])}"
        + (f" in {rules['F']['year']}" if rules["F"]["year"] else "") + f". {_tickers(len(f_names))} named below. "
        f"Universe rows on a pinned day now: {m['pinned_in_universe']:,}.", ""]
    if blocked:
        lines += [f"**Missed: {'; '.join(failed)}. By the written rule nothing is run on returns for R19-1: A, C, D "
                  f"and F must all hold on one run. This goes to the testing lead, who rules first.**", ""]
        lines += missed_years("C") + missed_years("F")
    else:
        lines += ["**A, C, D and F hold on this run** (B is read from the listing check).", ""]
    lines += [
        "## Rules C and F, by year", "",
        "A missing ticker has no new dollar volume, and a pinned row's old one was usually far too high, so the old "
        "number put most of those rows in the liquid half. Nobody knows which half they belong in, so the rules "
        "count every one of them against this half: every universe row of a missing ticker, and every universe row "
        "on a pinned day, over this half's old rows. The last two columns are description: the part of those rows "
        "that the old number itself put in this half.", "",
        md_table(years, {"less-traded-half rows, new": n0, "less-traded-half rows, old": n0,
                         **{c: share for c in years.columns if "rows," not in c}}), "",
        f"### Rule C: the specially treated tickers ({min(len(c_names), SHOWN)} of {len(c_names):,} shown)", "",
        md_table(c_names.head(SHOWN), fmt_names) if len(c_names) else "None.", "",
        f"### Rule F: tickers with pinned universe rows ({min(len(f_names), SHOWN)} of {len(f_names):,} shown)", "",
        md_table(f_names.head(SHOWN), fmt_names) if len(f_names) else "None.", "",
        "## Rule A: how the vendor's volume moves across splits, names in this half", "",
        "Slope 0 means the volume is split-adjusted, slope 1 means it is as traded. The rule is read on the four "
        "size groups; the other lines are for the picture.", "",
        md_table(slope, {"splits": n0, "slope": "{:.2f}".format, "median score": "{:.2f}".format,
                         "spread": "{:.2f}".format, "score under 0.4": "{:.0%}".format, "score over 0.6": "{:.0%}".format})
        if len(slope) else "No splits to read.", "",
        "## Description only: bars missing in the days after a row", "",
        f"The share of this half's rows where at least one of the next {AHEAD} trading days has no bar (missing from "
        f"the vendor, or blanked by a cleaning rule). A {AHEAD}-day return from such a row would lean on a stale "
        f"price or not exist. Rows too close to the end of the data to have {AHEAD} days ahead are not read.", "",
        md_table(ahead, {"rows read": n0, **{c: share for c in ahead.columns if c != "rows read"}}), "",
        "## Description only: rows with no spread estimate", ""]
    if estimates is None:
        lines += ["Not counted: the `bidask` package isn't installed (`python -m pip install bidask`). The spread "
                  "check prints the same share by year.", ""]
    else:
        lines += [f"R19-1's spread estimate needs enough daily bars in its window; a row without one would not be "
                  f"bought and leaves the comparison pool. Counted on every {spread_step * volumecheck.STEP}th trading "
                  f"day, {FIRST} to {LAST}.", "",
                  md_table(estimates, {"rows read": n0, **{c: share for c in estimates.columns if c != "rows read"}}), ""]
    text = "\n".join(lines)
    extras = {"by_year.csv": years.reset_index(), "names.csv": names, "bars_ahead.csv": ahead.reset_index(),
              "slopes.csv": slope.reset_index()}
    if estimates is not None:
        extras["no_estimate.csv"] = estimates.reset_index()
    save_report(settings, "diagnostic", "data_rules_less_traded", text, extras)
    return {"rules": rules, "by_year": years, "names": names, "slopes": slope, "ahead": ahead, "no_estimate": estimates,
            "blocked": blocked, "near": {k: int(v.sum()) for k, v in near.items()}, "text": text}
