"""Volume check: is dollar volume measured as it traded? A free diagnostic, no returns.

The universe's $5M filter and the "liquid half" rest on 20-day dollar volume. Until 2026-12-04 that
was adjusted close x the vendor's volume, which is only the money that changed hands if the two are
on the same share basis, and it isn't for two reasons:

- Dividends. The adjusted close is scaled down in the past for every later dividend; volume isn't.
  A stock that went on to pay a lot of dividends looked less liquid in the past than it was.
- Splits. The vendor documents its volume as split-adjusted. For some tickers it isn't, and then a
  later reverse split (1 new share for N old) multiplies past dollar volume by N: a small shipping
  company showed $3 trillion a day. Either way the old number used knowledge of later splits and
  dividends, which is hindsight.

Dollar volume is now raw close x shares as traded (analyst/data/splits.py). This check shows:

1. What basis the vendor's volume is on, read from the data at every split.
2. Old against new: universe rows and liquid-half rows that change, by year.
3. Tickers whose old number was off by more than 2x, worst first, and tickers left missing.
4. The same for the `turnover` feature.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from analyst.data import splits

STEP = 5      # rows are compared on every 5th trading day
CHUNK = 400   # tickers handled at a time, to keep memory flat


def _rolling(x: np.ndarray, w: int, min_periods: int) -> np.ndarray:
    return pd.DataFrame(x).rolling(w, min_periods=min_periods).mean().to_numpy(dtype="float32")


def basis_used(volume: np.ndarray, traded: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """Per ticker, the basis the stored as-traded volume was built on, read back from it: on days
    with a later split, as-traded volume equal to the vendor's means the vendor's was taken as
    traded; missing means unclear; otherwise the later splits were undone (split-adjusted)."""
    before = (lat != 0) & np.isfinite(volume) & (volume > 0)
    code = np.full(volume.shape[1], splits.ADJUSTED, dtype=np.int8)
    with np.errstate(invalid="ignore", divide="ignore"):
        same = before & np.isfinite(traded) & (np.abs(np.log(traded / volume)) < 1e-3)
    n = before.sum(axis=0)
    code[(n > 0) & (same.sum(axis=0) > 0.5 * n)] = splits.AS_TRADED
    code[(n > 0) & ((before & ~np.isfinite(traded)).sum(axis=0) > 0.5 * n)] = splits.UNCLEAR
    return code


def measure(panel, days: np.ndarray | None = None, chunk: int = CHUNK) -> dict:
    """Everything the report needs, a block of tickers at a time, kept only on the sampled days."""
    u = panel.settings["universe"]
    w = u["dollar_volume_window"]
    n_days, n = panel.close.shape
    days = np.arange(0, n_days, STEP) if days is None else days
    eligible = panel.eligible.reindex(panel.close.columns).to_numpy(dtype=bool)
    shape = (len(days), n)
    old, new = np.full(shape, np.nan, dtype="float32"), np.full(shape, np.nan, dtype="float32")
    turn = np.full(shape, np.nan, dtype="float32")   # log of old turnover / new turnover
    lost = np.zeros(shape, dtype=bool)               # a turnover value the new basis leaves missing
    base = np.zeros(shape, dtype=bool)               # passes every universe rule except dollar volume
    lat_s = np.zeros(shape, dtype="float32")
    code, total = np.zeros(n, dtype=np.int8), np.zeros(n)
    events = []
    for a in range(0, n, chunk):
        cols = slice(a, min(n, a + chunk))
        close = panel.close.iloc[:, cols].to_numpy(dtype="float64")
        raw = panel.close_raw.iloc[:, cols].to_numpy(dtype="float64")
        vol = panel.volume.iloc[:, cols].to_numpy(dtype="float64")
        step = splits.steps(close, raw)
        lat = splits.later(step)
        if panel.volume_traded is not None:
            traded = panel.volume_traded.iloc[:, cols].to_numpy(dtype="float64")
        else:
            traded = splits.traded(close, raw, vol)[0]
        ev = splits.evidence(step, vol, min_size=splits.SPLIT_MIN)
        ev["col"] += a
        events.append(ev)
        code[cols] = basis_used(vol, traded, lat)
        total[cols] = np.abs(step).sum(axis=0)
        mp = max(1, int(w * 0.75))
        old[:, cols] = _rolling(close * vol, w, mp)[days]
        new[:, cols] = _rolling(raw * traded, w, mp)[days]
        with np.errstate(invalid="ignore", divide="ignore"):
            t_old, t_new = _rolling(vol, 21, 13)[days], _rolling(traded * np.exp(lat), 21, 13)[days]
            turn[:, cols] = np.log(t_old / t_new)
            lost[:, cols] = np.isfinite(t_old) & ~np.isfinite(t_new)
        has = np.isfinite(close)
        with np.errstate(invalid="ignore"):
            base[:, cols] = (has & (raw > u["min_price"]) & (np.cumsum(has, axis=0) >= u["min_history_days"]))[days]
        base[:, cols] &= eligible[cols]
        lat_s[:, cols] = lat[days]
    has = np.isfinite(panel.close.to_numpy())
    last = n_days - 1 - np.argmax(has[::-1], axis=0)
    return {"days": days, "old": old, "new": new, "turnover": turn, "turnover_lost": lost, "base": base,
            "later": lat_s, "code": code, "split_total": total, "events": pd.concat(events, ignore_index=True),
            "delisted": (last < n_days - 6) | ~has.any(axis=0)}


def memberships(adv: np.ndarray, base: np.ndarray, floor: float) -> tuple[np.ndarray, np.ndarray]:
    """(universe, liquid half) on each sampled day for one version of dollar volume."""
    from analyst import neutral

    with np.errstate(invalid="ignore"):
        uni = base & (adv > floor)
    return uni, np.stack([neutral.liquid_half(adv[i], uni[i]) for i in range(len(adv))])


def by_year(dates: pd.DatetimeIndex, old: tuple, new: tuple) -> pd.DataFrame:
    (u0, l0), (u1, l1) = old, new
    d = pd.DataFrame({"year": dates.year, "u": u0.sum(axis=1), "u_out": (u0 & ~u1).sum(axis=1),
                      "u_in": (u1 & ~u0).sum(axis=1), "l": l0.sum(axis=1), "l_out": (l0 & ~l1).sum(axis=1),
                      "l_in": (l1 & ~l0).sum(axis=1)}).groupby("year").sum()
    u, half = d["u"].where(d["u"] > 0), d["l"].where(d["l"] > 0)
    return pd.DataFrame({"universe rows, old": d["u"], "leave": d["u_out"] / u, "join": d["u_in"] / u,
                         "liquid-half rows, old": d["l"], "leave ": d["l_out"] / half, "join ": d["l_in"] / half})


def slopes(events: pd.DataFrame, delisted: np.ndarray) -> pd.DataFrame:
    """How share volume moved across splits, by group. Slope 0: the vendor's volume is split-adjusted.
    Slope 1: it's the volume as traded. (Least squares through zero of the volume jump on the split's
    log ratio; `spread` is the typical size of a jump not explained by it.)"""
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


def ticker_table(panel, m: dict, old: tuple, new: tuple) -> pd.DataFrame:
    """Per ticker that ever passes the other universe rules: how far the old dollar volume was from
    the as-traded one at its worst, and the days its membership differs."""
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.log(m["old"].astype("float64") / m["new"])
    ratio = np.where(m["base"] & np.isfinite(ratio), ratio, np.nan)
    seen = m["base"].any(axis=0)
    measured = np.isfinite(ratio).any(axis=0)
    worst_i = np.where(measured, np.argmax(np.where(np.isfinite(ratio), np.abs(ratio), -1.0), axis=0), 0)
    cols = np.arange(ratio.shape[1])
    dates = panel.dates[m["days"]]
    t = pd.DataFrame({"old / as traded, at worst": np.where(measured, np.exp(ratio[worst_i, cols]), np.nan),
                      "on": dates[worst_i].date,
                      "today's shares per share then": np.exp(m["later"][worst_i, cols].astype("float64")),
                      "all splits together": np.exp(m["split_total"]),
                      "volume basis": [splits.BASIS_NAMES[c] for c in m["code"]],
                      "days in universe, old": old[0].sum(axis=0) * STEP, "days in universe, new": new[0].sum(axis=0) * STEP,
                      "days in liquid half, old": old[1].sum(axis=0) * STEP,
                      "days in liquid half, new": new[1].sum(axis=0) * STEP},
                     index=pd.Index(panel.tickers, name="ticker"))
    if panel.assets is not None:
        for i, c in enumerate(("name", "type")):
            if c in panel.assets:
                t.insert(i, c, panel.assets[c].reindex(t.index).to_numpy())
    t = t[seen]
    order = t["old / as traded, at worst"].map(lambda r: abs(np.log(r)) if np.isfinite(r) and r > 0 else -1.0)
    return t.reindex(order.sort_values(ascending=False).index)


def run(settings: dict, panel=None) -> dict:
    from analyst.data.panel import data_stamp, load_panel
    from analyst.diagnostics import md_table, save_report

    panel = panel if panel is not None else load_panel(settings, verbose=False)
    if panel.close_raw is None:
        text = ("# Volume check\n\nThis data has no unadjusted close (synthetic data doesn't), so there are no "
                "splits or dividends to check. Nothing to report.\n")
        save_report(settings, "diagnostic", "volume_check", text, None)
        return {"skipped": True}
    m = measure(panel)
    floor = panel.settings["universe"]["min_dollar_volume"]
    old, new = memberships(m["old"], m["base"], floor), memberships(m["new"], m["base"], floor)
    dates = panel.dates[m["days"]]
    years = by_year(dates, old, new)
    tickers = ticker_table(panel, m, old, new)
    r = tickers["old / as traded, at worst"]
    over, under = int((r > 2).sum()), int((r < 0.5).sum())
    ev = m["events"]
    slope = slopes(ev, m["delisted"])
    code, seen = m["code"], m["base"].any(axis=0)
    counts = {name: int(((code == c) & seen).sum()) for c, name in splits.BASIS_NAMES.items()}
    untested = int((seen & (code == splits.ADJUSTED) & (m["split_total"] >= np.log(4))).sum())
    in_half = new[1] | old[1]
    t = m["turnover"][in_half]
    off = float((np.abs(t[np.isfinite(t)]) > np.log(2)).mean()) if np.isfinite(t).any() else np.nan
    lost = float(m["turnover_lost"][in_half].mean()) if in_half.any() else np.nan
    share, share1 = "{:.1%}".format, "{:.0%}".format
    times = lambda v: f"{v:,.2f}x" if 0.01 <= v < 1000 else f"{v:,.3g}x"  # noqa: E731
    tfmt = {"old / as traded, at worst": times, "today's shares per share then": times, "all splits together": times,
            **{c: "{:,.0f}".format for c in tickers.columns if c.startswith("days in")}}
    lines = ["# Volume check: is dollar volume measured as it traded?", "",
             "A data check with no returns in it; nothing is logged. \"Old\" is adjusted close x the vendor's "
             "volume, which every run before 2026-12-04 used (tests 39 and 40 included). \"New\" is raw close x "
             "shares as traded, which the universe filter, the liquid half and the turnover feature use now. "
             + data_stamp(panel), "",
             "## 1. What basis is the vendor's volume on?", "",
             f"Read from {len(ev):,} splits. Across a split, share volume as traded jumps by the split ratio "
             f"(slope 1, score 1); split-adjusted volume runs straight through (slope 0, score 0). Volume is "
             f"compared over the {splits.WINDOW} trading days before and after.", "",
             md_table(slope, {"splits": "{:,.0f}".format, "slope": "{:.2f}".format, "median score": "{:.2f}".format,
                              "spread": "{:.2f}".format, "score under 0.4": share1, "score over 0.6": share1}), "",
             f"How each ticker was treated (of {int(seen.sum()):,} that ever pass the other universe rules): "
             f"**{counts['split-adjusted']:,} split-adjusted** (the vendor's documented basis; later splits undone), "
             f"**{counts['as traded']:,} as traded** (their own large splits say the vendor didn't adjust them; "
             f"volume used as it is), **{counts['unclear']:,} unclear** (large splits, mixed evidence: dollar volume "
             f"is left missing before the last split, so they're out of the universe there rather than guessed). "
             f"A ticker is read on its own evidence only when its splits are big enough to tell (about 12-for-1 "
             f"in one split, or more across several). {untested:,} tickers have splits worth 4x or more in total "
             f"but not enough to test alone; they stay on the documented basis, and the \"2x to 10x\" row above "
             f"says whether that's right for splits of their size (it is if the slope is near 0).", ""]
    odd = tickers[tickers["volume basis"] != "split-adjusted"].sort_values("all splits together",
                                                                          key=lambda s: np.abs(np.log(s)), ascending=False)
    if len(odd):
        lines += [f"Tickers not on the documented basis (largest splits first, up to 40 of {len(odd):,}):", "",
                  md_table(odd.head(40), tfmt), ""]
    if "AAPL" in panel.tickers:
        j = panel.tickers.get_loc("AAPL")
        y = np.asarray(panel.dates.year == 2010)
        if y.any():
            v = float(np.nanmedian(panel.volume.iloc[:, j].to_numpy()[y]))
            di = int(np.flatnonzero(y)[0])
            step = splits.steps(panel.close.iloc[:, [j]].to_numpy(), panel.close_raw.iloc[:, [j]].to_numpy())
            s = float(np.exp(splits.later(step)[di, 0]))
            lines += [f"One clean case: Apple's median volume in 2010 is {v / 1e6:,.0f}M shares a day in the vendor's "
                      f"data, with {s:,.0f} of today's shares per 2010 share. It really traded about 20-30M shares "
                      f"a day then, so several hundred million means split-adjusted, and 20-30M means as traded.", ""]
    lines += ["## 2. Old against new: rows that change, by year", "",
              f"Every {STEP}th trading day. \"Leave\" are rows in the old universe (or liquid half) that aren't in "
              f"the new one; \"join\" are the other way round; both as a share of the old rows. Tests 39 and 40 "
              f"ran on the old columns.", "",
              md_table(years, {"universe rows, old": "{:,.0f}".format, "liquid-half rows, old": "{:,.0f}".format,
                               "leave": share, "join": share, "leave ": share, "join ": share}), "",
              "## 3. Tickers whose old dollar volume was off by more than 2x", "",
              f"**{over:,} were overstated by more than 2x** on some day (the old number was too big, so they could "
              f"get into the past liquid half by hindsight) and **{under:,} were understated by more than 2x** "
              f"(later dividends scale the adjusted close down). The 20 worst:", "",
              md_table(tickers[(r > 2) | (r < 0.5)].head(20), tfmt), "",
              "## 4. The turnover feature", "",
              f"Turnover is share volume over shares outstanding, both in today's shares. Among liquid-half rows, "
              f"**{'n/a' if not np.isfinite(off) else share(off)} of turnover values were off by more than 2x** on the "
              f"old volume, and {'n/a' if not np.isfinite(lost) else share(lost)} are now left missing (unclear basis).", ""]
    text = "\n".join(lines)
    ev_out = ev.assign(ticker=panel.tickers[ev["col"].to_numpy()], date=panel.dates[ev["day"].to_numpy()].date,
                       ratio=np.exp(ev["step"])).drop(columns=["day", "col"]) if len(ev) else ev
    save_report(settings, "diagnostic", "volume_check", text,
                {"tickers.csv": tickers.reset_index(), "splits.csv": ev_out, "by_year.csv": years.reset_index()})
    return {"by_year": years, "tickers": tickers, "slopes": slope, "basis": counts, "overstated": over,
            "understated": under, "turnover_off": off, "turnover_missing": lost}
