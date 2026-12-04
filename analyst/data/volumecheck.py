"""Volume check: is dollar volume the money that really changed hands? A free diagnostic, no returns.

The universe's $5M filter, the "liquid half" and the turnover feature rest on 20-day dollar volume.
Until 2026-12-04 that was adjusted close x the vendor's volume ("old"), which uses hindsight twice:

- Dividends. The adjusted close is scaled down in the past for every later dividend; volume isn't.
  A stock that went on to pay a lot of dividends looked less liquid in the past than it was.
- For a few tickers the adjusted close carries factors the vendor's volume was never adjusted for
  (restructurings, some extreme reverse splits), and past dollar volume came out in the billions or
  trillions a day.

Dollar volume now (analyst/data/dollarvolume.py): every ticker is on the documented reading, the
old number with the dividend drift taken out. Only where that number is impossible by a level test
is raw close x volume used instead, and where both are impossible it's left missing.

Bars where the vendor's adjusted close is pinned at its cap are removed when the panel is built
(analyst/data/clean.py, rule 5). "Old" here still counts them, as every earlier run did.

This check prints what the next rule would need: how the vendor's volume moves across splits (for
the overall picture; it decides nothing), the level tests and every specially treated ticker with
both readings, the giants the tests must not trip, old against new by year, and a year-by-year
timeline of the raw numbers for a few named tickers.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from analyst.data import dollarvolume, splits

STEP = 5      # rows are compared on every 5th trading day
CHUNK = 400   # tickers handled at a time, to keep memory flat
GIANTS = ["AIG", "C", "AAPL", "TSLA", "NVDA", "SPY"]
PINNED_SHOWN = 150
TIMELINES = ["ACOR", "DRYS", "WFT", "KEG", "IGOI", "PACD", "DCIX", "RGSE", "UVXY", "CHFS", "AAPL"]


def _rolling(x: np.ndarray, w: int, min_periods: int) -> np.ndarray:
    return pd.DataFrame(x).rolling(w, min_periods=min_periods).mean().to_numpy(dtype="float32")


def removed_bars(panel) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(day, column, close, volume) of every bar removed for a pinned adjusted close."""
    gone = panel.pinned
    if gone is None or not len(gone):
        return np.zeros(0, dtype=int), np.zeros(0, dtype=int), np.zeros(0), np.zeros(0)
    di, ci = panel.dates.get_indexer(pd.DatetimeIndex(gone["date"])), panel.tickers.get_indexer(gone["ticker"].astype(str))
    keep = (di >= 0) & (ci >= 0)
    return di[keep], ci[keep], gone["close"].to_numpy(dtype="float64")[keep], gone["volume"].to_numpy(dtype="float64")[keep]


def as_delivered(panel, cols: slice, removed: tuple) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(adjusted close, raw close, volume) for a block of tickers with the removed bars put back:
    the vendor's numbers as every earlier run saw them."""
    close = panel.close.iloc[:, cols].to_numpy(dtype="float64", copy=True)
    raw = panel.close_raw.iloc[:, cols].to_numpy(dtype="float64")
    vol = panel.volume.iloc[:, cols].to_numpy(dtype="float64", copy=True)
    di, ci, c, v = removed
    start = cols.start or 0
    here = (ci >= start) & (ci < start + close.shape[1])
    close[di[here], ci[here] - start] = c[here]
    vol[di[here], ci[here] - start] = v[here]
    return close, raw, vol


def measure(panel, days: np.ndarray | None = None, chunk: int = CHUNK) -> dict:
    """Everything the tables need, a block of tickers at a time, kept only on the sampled days."""
    u = panel.settings["universe"]
    w = u["dollar_volume_window"]
    n_days, n = panel.close.shape
    days = np.arange(0, n_days, STEP) if days is None else days
    eligible = panel.eligible.reindex(panel.close.columns).to_numpy(dtype=bool)
    shape = (len(days), n)
    old, new = np.full(shape, np.nan, dtype="float32"), np.full(shape, np.nan, dtype="float32")
    turn = np.full(shape, np.nan, dtype="float32")   # log of old turnover / new turnover
    base = np.zeros(shape, dtype=bool)               # passes every universe rule except dollar volume, as delivered
    base_new = np.zeros(shape, dtype=bool)           # the same with the pinned bars removed
    split_total = np.zeros(n)
    events, moves = [], []
    mp = max(1, int(w * 0.75))
    removed = removed_bars(panel)
    pin = np.zeros((n_days, n), dtype=bool)
    pin[removed[0], removed[1]] = True
    for a in range(0, n, chunk):
        cols = slice(a, min(n, a + chunk))
        close, raw, vol = as_delivered(panel, cols, removed)
        dv = panel.dollar_volume.iloc[:, cols].to_numpy(dtype="float64")
        step = splits.steps(close, raw)
        lat = splits.later(step)
        ev = splits.evidence(step, vol, min_size=splits.SPLIT_MIN)
        ev["col"] += a
        events.append(ev)
        mv = step_rows(close, raw, vol, step)
        mv["col"] += a
        moves.append(mv)
        split_total[cols] = np.abs(step).sum(axis=0)
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
            old[:, cols] = _rolling(close * vol, w, mp)[days]
            new[:, cols] = _rolling(dv, w, mp)[days]
            # turnover was volume / shares (both in today's shares); it is dollar volume / market value now.
            # With the same share count the ratio of the two is volume x raw close / (dollar volume x later splits).
            t_old, t_new = _rolling(vol, 21, 13)[days], _rolling(dv, 21, 13)[days] * np.exp(lat[days]) / raw[days]
            turn[:, cols] = np.log(t_old / t_new)
        for target, has in ((base, np.isfinite(close)), (base_new, np.isfinite(close) & ~pin[:, cols])):
            with np.errstate(invalid="ignore"):
                target[:, cols] = (has & (raw > u["min_price"]) & (np.cumsum(has, axis=0) >= u["min_history_days"]))[days]
            target[:, cols] &= eligible[cols]
    has = np.isfinite(panel.close.to_numpy()) | pin
    last = n_days - 1 - np.argmax(has[::-1], axis=0)
    in_universe = int(panel.universe.to_numpy()[removed[0], removed[1]].sum()) if len(removed[0]) else 0
    return {"days": days, "old": old, "new": new, "turnover": turn, "base": base, "base_new": base_new,
            "split_total": split_total, "pinned": pin[days], "pinned_days": pin.sum(axis=0),
            "pinned_first": np.argmax(pin, axis=0), "pinned_last": n_days - 1 - np.argmax(pin[::-1], axis=0),
            "pinned_in_universe": in_universe, "removed": removed,
            "events": pd.concat(events, ignore_index=True), "moves": pd.concat(moves, ignore_index=True),
            "delisted": (last < n_days - 6) | ~has.any(axis=0)}


def memberships(adv: np.ndarray, base: np.ndarray, floor: float) -> tuple[np.ndarray, np.ndarray]:
    """(universe, liquid half) on each sampled day for one version of dollar volume."""
    from analyst import neutral

    with np.errstate(invalid="ignore"):
        uni = base & (adv > floor)
    return uni, np.stack([neutral.liquid_half(adv[i], uni[i]) for i in range(len(adv))])


def by_year(dates: pd.DatetimeIndex, old: tuple, new: tuple, code: np.ndarray, pinned: np.ndarray | None = None) -> pd.DataFrame:
    """Per year: old universe and liquid-half rows, the shares leaving and joining, the share of
    liquid-half rows on specially treated tickers (as traded: of the new rows; missing: of the old
    rows, since they have no new ones), and the share of old liquid-half rows on pinned days."""
    (u0, l0), (u1, l1) = old, new
    traded, missing = code == dollarvolume.AS_TRADED, code == dollarvolume.MISSING
    pinned = np.zeros(l0.shape, dtype=bool) if pinned is None else pinned
    d = pd.DataFrame({"year": dates.year, "u": u0.sum(axis=1), "u_out": (u0 & ~u1).sum(axis=1),
                      "u_in": (u1 & ~u0).sum(axis=1), "l": l0.sum(axis=1), "l_out": (l0 & ~l1).sum(axis=1),
                      "l_in": (l1 & ~l0).sum(axis=1), "l_new": l1.sum(axis=1), "l_traded": l1[:, traded].sum(axis=1),
                      "l_missing": (l0 & ~pinned)[:, missing].sum(axis=1),
                      "l_pinned": (l0 & pinned).sum(axis=1)}).groupby("year").sum()
    u, half, half_new = d["u"].where(d["u"] > 0), d["l"].where(d["l"] > 0), d["l_new"].where(d["l_new"] > 0)
    return pd.DataFrame({"universe rows, old": d["u"], "leave": d["u_out"] / u, "join": d["u_in"] / u,
                         "liquid-half rows, old": d["l"], "leave ": d["l_out"] / half, "join ": d["l_in"] / half,
                         "liquid half on as-traded tickers": d["l_traded"] / half_new,
                         "old liquid half on tickers now missing": d["l_missing"] / half,
                         "old liquid half on pinned days": d["l_pinned"] / half})


def slopes(events: pd.DataFrame, delisted: np.ndarray) -> pd.DataFrame:
    """How the vendor's share volume moved across splits, by group. Slope 0: split-adjusted. Slope 1:
    as traded. (Least squares through zero of the volume jump on the split's log ratio; `spread` is
    the typical size of a jump not explained by it.)"""
    cols = ["splits", "slope", "median score", "spread", "score under 0.4", "score over 0.6"]
    if not len(events):
        return pd.DataFrame(columns=cols).rename_axis("splits of")
    size = np.exp(events["step"].abs())
    gone = delisted[events["col"].to_numpy()]
    groups = {"all": np.ones(len(events), dtype=bool), "forward": (events["step"] > 0).to_numpy(),
              "reverse": (events["step"] < 0).to_numpy(), "later-delisted tickers": gone,
              "under 2x": (size < 1.9).to_numpy(), "2x to 10x": ((size >= 1.9) & (size < 10)).to_numpy(),
              "10x to 100x": ((size >= 10) & (size < 100)).to_numpy(), "over 100x": (size >= 100).to_numpy()}
    out = {}
    for name, m in groups.items():
        e = events[m]
        if not len(e):
            continue
        slope = float((e["jump"] * e["step"]).sum() / (e["step"] ** 2).sum())
        out[name] = {"splits": len(e), "slope": slope, "median score": float(e["score"].median()),
                     "spread": float((e["jump"] - slope * e["step"]).std(ddof=0)),
                     "score under 0.4": float((e["score"] < 0.4).mean()), "score over 0.6": float((e["score"] > 0.6).mean())}
    return pd.DataFrame(out).T[cols].rename_axis("splits of")


def step_rows(close: np.ndarray, raw: np.ndarray, volume: np.ndarray, step: np.ndarray | None = None) -> pd.DataFrame:
    """One line per split-like step in adjusted/raw close: the step, how the adjusted and the raw
    close each moved that day, and the vendor's volume in the 10 days before and after.

    A real split moves the raw close by the split ratio and leaves the adjusted close where it was.
    If the adjusted close itself jumps on the day, the step is a break in the adjusted series (a
    restructuring, a spliced ticker, a bad factor), not a change in what one share is."""
    step = splits.steps(close, raw) if step is None else step
    a_prev = pd.DataFrame(np.where(np.isfinite(close) & (close > 0), close, np.nan)).ffill().to_numpy()
    r_prev = pd.DataFrame(np.where(np.isfinite(raw) & (raw > 0), raw, np.nan)).ffill().to_numpy()
    out = []
    for k, j in zip(*np.nonzero(step)):
        if k == 0:
            continue
        before, after = volume[max(0, k - 10):k, j], volume[k:k + 10, j]
        before, after = before[np.isfinite(before) & (before > 0)], after[np.isfinite(after) & (after > 0)]
        out.append({"day": int(k), "col": int(j), "ratio": float(np.exp(step[k, j])),
                    "adj before": float(a_prev[k - 1, j]), "adj after": float(close[k, j]),
                    "raw before": float(r_prev[k - 1, j]), "raw after": float(raw[k, j]),
                    "volume before": float(np.median(before)) if len(before) else np.nan,
                    "volume after": float(np.median(after)) if len(after) else np.nan})
    d = pd.DataFrame(out, columns=["day", "col", "ratio", "adj before", "adj after", "raw before", "raw after",
                                   "volume before", "volume after"])
    with np.errstate(divide="ignore", invalid="ignore"):
        d["adjusted close steady"] = np.abs(np.log(d["adj after"] / d["adj before"])) <= 0.5 * np.abs(np.log(d["ratio"]))
    return d


def steady_summary(moves: pd.DataFrame) -> pd.DataFrame:
    """Split-like steps by direction and size: how many left the adjusted close steady (a real split)
    and how many came with a jump in the adjusted close itself (a break in the series)."""
    if not len(moves):
        return pd.DataFrame(columns=["steps", "adjusted close steady", "adjusted close jumps"]).rename_axis("steps of")
    size = np.where(moves["ratio"] >= 1, moves["ratio"], 1 / moves["ratio"])
    band = pd.cut(size, [0, 1.9, 10, 100, np.inf], labels=["under 2x", "2x to 10x", "10x to 100x", "over 100x"])
    kind = np.where(moves["ratio"] >= 1, "forward", "reverse")
    g = moves.assign(group=pd.Series(kind, index=moves.index) + ", " + band.astype(str)).groupby("group", sort=False)
    out = pd.DataFrame({"steps": g.size(), "adjusted close steady": g["adjusted close steady"].sum(),
                        "adjusted close jumps": g.apply(lambda d: int((~d["adjusted close steady"]).sum()))})
    order = [f"{k}, {b}" for k in ("forward", "reverse") for b in ("under 2x", "2x to 10x", "10x to 100x", "over 100x")]
    return out.reindex([o for o in order if o in out.index]).rename_axis("steps of")


def ticker_table(panel, m: dict, old: tuple, new: tuple) -> pd.DataFrame:
    """Per ticker that ever passes the other universe rules: how far the old dollar volume was from
    the new one at its worst, and the days its membership differs."""
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.log(m["old"].astype("float64") / m["new"])
    ratio = np.where(m["base"] & np.isfinite(ratio), ratio, np.nan)
    seen = m["base"].any(axis=0)
    measured = np.isfinite(ratio).any(axis=0)
    worst_i = np.where(measured, np.argmax(np.where(np.isfinite(ratio), np.abs(ratio), -1.0), axis=0), 0)
    cols = np.arange(ratio.shape[1])
    dates = panel.dates[m["days"]]
    basis = panel.volume_basis["dollar volume"].reindex(panel.tickers).to_numpy()
    t = pd.DataFrame({"old / new, at worst": np.where(measured, np.exp(ratio[worst_i, cols]), np.nan),
                      "on": dates[worst_i].date, "all split steps together": np.exp(m["split_total"]),
                      "dollar volume": basis,
                      "days in universe, old": old[0].sum(axis=0) * STEP, "days in universe, new": new[0].sum(axis=0) * STEP,
                      "days in liquid half, old": old[1].sum(axis=0) * STEP,
                      "days in liquid half, new": new[1].sum(axis=0) * STEP},
                     index=pd.Index(panel.tickers, name="ticker"))
    if panel.assets is not None:
        for i, c in enumerate(("name", "type")):
            if c in panel.assets:
                t.insert(i, c, panel.assets[c].reindex(t.index).to_numpy())
    t = t[seen]
    order = t["old / new, at worst"].map(lambda r: abs(np.log(r)) if np.isfinite(r) and r > 0 else -1.0)
    return t.reindex(order.sort_values(ascending=False).index)


def pinned_table(panel, m: dict, half_old: np.ndarray) -> pd.DataFrame:
    """Every ticker with pinned days: how many, the first and the last, the value the adjusted close
    sat at, and how many of those days it was in the old liquid half."""
    cols = np.flatnonzero(m["pinned_days"] > 0)
    di, ci, c, _ = m["removed"]
    level = pd.Series(c).groupby(ci).median().reindex(cols).to_numpy() if len(cols) else np.zeros(0)
    t = pd.DataFrame({"pinned days": m["pinned_days"][cols], "first": panel.dates[m["pinned_first"][cols]].date,
                      "last": panel.dates[m["pinned_last"][cols]].date, "adjusted close sat at": level,
                      "of them in the old liquid half": (half_old & m["pinned"])[:, cols].sum(axis=0) * STEP,
                      "dollar volume after": panel.volume_basis["dollar volume"].reindex(panel.tickers[cols]).to_numpy()},
                     index=pd.Index(panel.tickers[cols], name="ticker"))
    if panel.assets is not None and "name" in panel.assets:
        t.insert(0, "name", panel.assets["name"].reindex(t.index).to_numpy())
    return t.sort_values("pinned days", ascending=False)


def timeline(panel, ticker: str, removed: tuple | None = None) -> pd.DataFrame:
    """Year by year for one ticker, medians of the vendor's numbers as delivered: raw close,
    adjusted/raw, the vendor's volume, both dollar-volume readings and the one used, the later
    split-like steps we detect, the dividend drift taken out, and the days the adjusted close is
    pinned (those bars are removed from the panel, so the readings and the used number are blank
    there)."""
    j = panel.tickers.get_loc(ticker)
    close, raw, vol = as_delivered(panel, slice(j, j + 1), removed_bars(panel) if removed is None else removed)
    doc, traded = dollarvolume.readings(close, raw, vol)
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        d = pd.DataFrame({"raw close": raw[:, 0], "adjusted / raw": close[:, 0] / raw[:, 0],
                          "vendor volume (M shares)": vol[:, 0] / 1e6,
                          "documented $M": doc[:, 0] / 1e6, "as traded $M": traded[:, 0] / 1e6,
                          "used $M": panel.dollar_volume.iloc[:, j].to_numpy(dtype="float64") / 1e6,
                          "later split steps (x)": np.exp(splits.later(splits.steps(close, raw))[:, 0]),
                          "dividend drift (x)": np.exp(splits.dividend_drift(close, raw)[:, 0])})
    seen = np.isfinite(raw[:, 0])
    year = panel.dates.year[seen]
    out = d[seen].groupby(year).median().rename_axis("year")
    out["pinned days"] = pd.Series(splits.pinned(close, raw)[seen, 0]).groupby(year).sum().reindex(out.index).to_numpy()
    return out


def run(settings: dict, panel=None, tickers: list[str] | None = None) -> dict:
    from analyst.data.panel import data_stamp, load_panel
    from analyst.diagnostics import md_table, save_report

    panel = panel if panel is not None else load_panel(settings, verbose=False)
    if panel.close_raw is None or panel.volume_basis is None:
        text = ("# Volume check\n\nThis data has no unadjusted close (synthetic data doesn't), so there are no "
                "splits or dividends to check. Nothing to report.\n")
        save_report(settings, "diagnostic", "volume_check", text, None)
        return {"skipped": True}
    m = measure(panel)
    floor = panel.settings["universe"]["min_dollar_volume"]
    old, new = memberships(m["old"], m["base"], floor), memberships(m["new"], m["base_new"], floor)
    dates = panel.dates[m["days"]]
    basis = panel.volume_basis.reindex(panel.tickers)
    code = basis["code"].to_numpy()
    years = by_year(dates, old, new, code, m["pinned"])
    pins = pinned_table(panel, m, old[1])
    judged = (years.index >= 2009) & (years.index <= 2024) & (years["liquid-half rows, old"] > 0)
    pinned_max = float(years.loc[judged, "old liquid half on pinned days"].max()) if judged.any() else np.nan
    both = (years["liquid half on as-traded tickers"].fillna(0) + years["old liquid half on tickers now missing"].fillna(0))
    both = both[(both.index >= 2009) & (both.index <= 2024) & (years["liquid-half rows, old"] > 0)]
    special_max = float(both.max()) if len(both) else np.nan
    table = ticker_table(panel, m, old, new)
    r = table["old / new, at worst"]
    over, under = int((r > 2).sum()), int((r < 0.5).sum())
    slope = slopes(m["events"], m["delisted"])
    seen = m["base"].any(axis=0)
    doc_t1 = basis["documented: median on exposed days"] > dollarvolume.T1_LIMIT
    doc_t2 = (basis["documented: median on universe days"] > dollarvolume.T2_MEDIAN) | (basis["documented: median vs SPY"] > 1)
    is_stock = (panel.assets["type"].reindex(panel.tickers).astype(str) == "stock").to_numpy()
    doc_t2 &= is_stock
    n_traded, n_missing = int((code == dollarvolume.AS_TRADED).sum()), int((code == dollarvolume.MISSING).sum())
    in_half = new[1] | old[1]
    t = m["turnover"][in_half]
    off = float((np.abs(t[np.isfinite(t)]) > np.log(2)).mean()) if np.isfinite(t).any() else np.nan
    share, share1 = "{:.2%}".format, "{:.0%}".format
    times = lambda v: f"{v:,.2f}x" if 0.01 <= v < 1000 else f"{v:,.3g}x"  # noqa: E731
    money = lambda v: f"{v / 1e6:,.1f}"  # noqa: E731
    num = lambda v: f"{v:,.4g}"  # noqa: E731
    tfmt = {"old / new, at worst": times, "all split steps together": times,
            **{c: "{:,.0f}".format for c in table.columns if c.startswith("days in")}}
    bfmt = {c: money for c in basis.columns if "median on" in c} | {c: "{:.2f}".format for c in basis.columns if "vs SPY" in c} \
        | {"exposed days": "{:,.0f}".format}
    bcols = [c for c in basis.columns if c != "code"]
    named = lambda rows: (rows.assign(name=panel.assets["name"].reindex(rows.index).to_numpy())  # noqa: E731
                          [["name"] + bcols] if panel.assets is not None else rows[bcols])
    special = basis[code != dollarvolume.DOCUMENTED].sort_values("documented: median on universe days", ascending=False)
    giants = basis.reindex([g for g in GIANTS if g in basis.index])
    lines = ["# Volume check: is dollar volume the money that really changed hands?", "",
             "A data check with no returns in it; nothing is logged. \"Old\" is adjusted close x the vendor's "
             "volume, which every run before 2026-12-04 used (tests 39 and 40 included). \"New\" is what the universe "
             "filter, the liquid half and the turnover feature use now: the documented reading (old with later "
             "dividends' drift taken out) for every ticker, except where that number is impossible. "
             + data_stamp(panel), "",
             "## 1. How the vendor's volume moves across splits (for the picture; it decides nothing)", "",
             f"Read from {len(m['events']):,} split-like steps. Across a split, share volume as traded jumps by the "
             f"split ratio (slope 1, score 1); split-adjusted volume runs straight through (slope 0, score 0). Volume "
             f"is compared over the {splits.WINDOW} trading days before and after. Trading really changes several-fold "
             f"around reverse splits, so no ticker is decided by this.", "",
             md_table(slope, {"splits": "{:,.0f}".format, "slope": "{:.2f}".format, "median score": "{:.2f}".format,
                              "spread": "{:.2f}".format, "score under 0.4": share1, "score over 0.6": share1}), "",
             "A real split moves the raw close by the ratio and leaves the adjusted close steady. Where the adjusted "
             "close itself jumps by more than half the step that day, the step is a break in the adjusted series "
             "(a restructuring, a spliced ticker, a bad factor), not a change in what one share is:", "",
             md_table(steady_summary(m["moves"]), {c: "{:,.0f}".format for c in ("steps", "adjusted close steady",
                                                                                 "adjusted close jumps")}), "",
             "## 2. The level tests and the specially treated tickers", "",
             f"Documented reading = adjusted close x vendor volume with the dividend drift taken out. As-traded reading "
             f"= raw close x vendor volume. A reading is impossible if: (T1) the ticker has at least "
             f"{dollarvolume.MIN_DAYS} days where the documented reading is {dollarvolume.EXPOSED:.0f}x or more above "
             f"the as-traded one, and its median over those days is above ${dollarvolume.T1_LIMIT / 1e9:.0f}B a day; or "
             f"(T2, stocks only) its median over the days it would be in the universe is above "
             f"${dollarvolume.T2_MEDIAN / 1e9:.0f}B a day, or above SPY's on the same days. Documented impossible and "
             f"as traded not: as traded. Both impossible: missing.", "",
             f"Of {len(basis):,} tickers ({int(seen.sum()):,} ever pass the other universe rules): "
             f"**{int(doc_t1.sum()):,} trip T1 and {int(doc_t2.sum()):,} trip T2 on the documented reading "
             f"({int((doc_t1 | doc_t2).sum()):,} either). {n_traded:,} are read as traded and {n_missing:,} are left "
             f"missing.** Dollar figures below are $M a day.", ""]
    if len(special):
        lines += ["Every specially treated ticker, both readings:", "", md_table(named(special), bfmt), ""]
    if len(giants):
        lines += ["Real giants the tests must not trip (all should say documented):", "", md_table(named(giants), bfmt), ""]
    lines += ["### Pinned adjusted closes", "",
              f"The vendor caps its adjusted close at $1,000,000 (lower once later factors apply), so for a ticker "
              f"with huge later reverse splits it sits still while the raw close moves: every return is zero, then "
              f"one cliff where it un-pins, and adjusted/raw says nothing about splits or dividends. A day is pinned "
              f"when the adjusted close is unchanged while the raw close moved on {splits.PIN_MIN} or more of the "
              f"{splits.PIN_WINDOW} days around it, for a ticker with {splits.PIN_TICKER} or more such days. Those "
              f"bars are removed from the panel: no return, no dollar volume, not in the universe.", "",
              f"**{len(pins):,} tickers have pinned days, {int(m['pinned_days'].sum()):,} bars in all. Universe rows "
              f"on a pinned day now: {m['pinned_in_universe']:,}.**"
              + (f" The {min(len(pins), PINNED_SHOWN)} with the most (all are in pinned.csv):" if len(pins) else ""), ""]
    if len(pins):
        lines += [md_table(pins.head(PINNED_SHOWN), {"pinned days": "{:,.0f}".format, "adjusted close sat at": num,
                                                     "of them in the old liquid half": "{:,.0f}".format}), ""]
    lines += ["## 3. Old against new: rows that change, by year", "",
              f"Every {STEP}th trading day. \"Leave\" are rows in the old universe (or liquid half) that aren't in "
              f"the new one; \"join\" are the other way round; both as a share of the old rows. Tests 39 and 40 "
              f"ran on the old columns. The last three columns are the specially treated tickers' share of the "
              f"liquid half and the share of old liquid-half rows that sat on a pinned day (removed now).", "",
              f"**Specially treated tickers hold at most {share(special_max) if np.isfinite(special_max) else 'n/a'} of "
              f"liquid-half rows in any year from 2009 to 2024** (as traded and missing together). **Pinned days hold "
              f"at most {share(pinned_max) if np.isfinite(pinned_max) else 'n/a'} of the old liquid half in any of "
              f"those years.**", "",
              md_table(years, {"universe rows, old": "{:,.0f}".format, "liquid-half rows, old": "{:,.0f}".format,
                               "leave": share, "join": share, "leave ": share, "join ": share,
                               "liquid half on as-traded tickers": share,
                               "old liquid half on tickers now missing": share,
                               "old liquid half on pinned days": share}), "",
              "## 4. Tickers whose old dollar volume was off by more than 2x", "",
              f"**{over:,} were overstated by more than 2x** on some day and **{under:,} were understated by more "
              f"than 2x** (later dividends scale the adjusted close down). Pinned days aren't compared: they have "
              f"no new number. The 20 most overstated:", "",
              md_table(table[r > 2].head(20), tfmt), "", "The 20 most understated:", "",
              md_table(table[r < 0.5].head(20), tfmt), "",
              "## 5. The turnover feature", "",
              "Turnover was share volume over shares outstanding; it is dollar volume over market value now, the "
              "same number on the same basis as the liquid half. Among liquid-half rows, "
              f"**{'n/a' if not np.isfinite(off) else share(off)} of turnover values differ by more than 2x** between "
              f"the two (compared through the split steps we detect, so the tickers in section 6 whose steps don't "
              f"add up to their adjusted/raw ratio show here too).", "",
              "## 6. Timelines: yearly medians of the raw numbers", ""]
    for tk in [x for x in dict.fromkeys(TIMELINES + (tickers or [])) if x in panel.tickers]:
        j = panel.tickers.get_loc(tk)
        tl = timeline(panel, tk, m["removed"])
        mine = m["moves"][m["moves"]["col"] == j]
        top = mine.reindex(np.abs(np.log(mine["ratio"])).sort_values(ascending=False).index).head(6).sort_values("day")
        lines += [f"### {tk}" + (f" ({panel.assets.loc[tk, 'name']})" if panel.assets is not None else "")
                  + f": dollar volume {basis.loc[tk, 'dollar volume']}", "",
                  md_table(tl, {c: num for c in tl.columns}), ""]
        if len(top):
            show = top.assign(date=panel.dates[top["day"].to_numpy()].date).set_index("date").drop(columns=["day", "col"])
            lines += [f"{len(mine)} split-like steps; the {len(top)} largest (the day before and the day of the step; "
                      f"volume is the 10-day median each side):", "",
                      md_table(show, {c: num for c in show.columns if c != "adjusted close steady"}), ""]
    text = "\n".join(lines)
    ev = m["events"]
    ev_out = ev.assign(ticker=panel.tickers[ev["col"].to_numpy()], date=panel.dates[ev["day"].to_numpy()].date,
                       ratio=np.exp(ev["step"])).drop(columns=["day", "col"]) if len(ev) else ev
    save_report(settings, "diagnostic", "volume_check", text,
                {"tickers.csv": table.reset_index(), "splits.csv": ev_out, "by_year.csv": years.reset_index(),
                 "level_tests.csv": basis.reset_index(), "pinned.csv": pins.reset_index()})
    return {"by_year": years, "tickers": table, "slopes": slope, "basis": basis, "as_traded": n_traded,
            "missing": n_missing, "special_max": special_max, "pinned": pins, "pinned_max": pinned_max,
            "pinned_in_universe": m["pinned_in_universe"], "overstated": over, "understated": under, "turnover_off": off,
            "trip_t1": int(doc_t1.sum()), "trip_t2": int(doc_t2.sum())}
