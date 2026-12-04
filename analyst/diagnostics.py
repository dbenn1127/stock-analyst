"""Diagnostics: questions about how the current rules trade, not new strategies.

    stopcheck   did the stop-loss help? (analyst/stopcheck.py)
    swapcheck   did swapping a holding for a "stronger" idea help?
    decay       how a day's top picks do, day by day, from 1 to 30 days after entry

None of these is counted as a test in the run log: they look at rules you already run.
The rule changes they lead to (`portfolio --vary ...`, a `plan:` block) are counted.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from analyst.metrics import block_bootstrap, pct


# --- shared helpers ------------------------------------------------------------------------
class Prices:
    """Prices as the simulator trades them: sells fill at the open; a stock that delists before
    the sale day goes at its last price, cut by the distress penalty when it collapsed."""

    def __init__(self, panel):
        self.panel = panel
        self.dates = panel.dates
        self.n = len(self.dates)
        self._row = pd.Series(np.arange(self.n), index=self.dates)
        self._col = pd.Series(np.arange(len(panel.tickers)), index=panel.tickers)
        self.O = panel.open.to_numpy()
        self.Cf = panel.close.ffill().to_numpy()
        self.last = panel.delisting["last"].to_numpy()
        self.distress = panel.delisting["distress"].to_numpy()
        self.keep = 1 - float(panel.settings["delisting"]["penalty"])
        self.B = panel.breaks.to_numpy() if panel.breaks is not None else None
        self.mkt = panel.market_index.to_numpy()

    def row(self, date) -> int:
        return int(self._row[pd.Timestamp(date)])

    def col(self, ticker) -> int:
        return int(self._col[ticker])

    def broken(self, j: int, a: int, b: int) -> bool:
        return self.B is not None and bool(self.B[a:b + 1, j].any())

    def sale(self, j: int, di: int) -> tuple[float, int, str]:
        """(price, day it was sold, how) for a sale planned at the open of day `di`."""
        if self.last[j] < di:
            how = "delisted (distress)" if self.distress[j] else "delisted"
            return float(self.Cf[self.last[j], j] * (self.keep if self.distress[j] else 1.0)), int(self.last[j]), how
        o = self.O[di, j]
        return float(o if np.isfinite(o) else self.Cf[di, j]), di, "held"

    def market(self, a: int, b: int) -> float:
        """The equal-weight universe's return from day a to day b (close to close)."""
        return float(self.mkt[b] / self.mkt[a] - 1) if b > a else 0.0


def md_table(df: pd.DataFrame, fmt: dict | None = None) -> str:
    df = df.copy()
    for col, f in (fmt or {}).items():
        if col in df:
            df[col] = df[col].map(lambda v, f=f: f(v) if pd.notna(v) else "")
    head = "| " + " | ".join([str(df.index.name or "")] + [str(c) for c in df.columns]) + " |"
    sep = "| " + " | ".join(["---"] * (len(df.columns) + 1)) + " |"
    body = ["| " + " | ".join([str(i)] + [str(v) for v in row]) + " |" for i, row in zip(df.index, df.values)]
    return "\n".join([head, sep, *body])


def save_report(settings: dict, kind: str, name: str, text: str, csvs: dict | None = None) -> Path:
    folder = Path(settings["runs_dir"]) / kind / f"{datetime.now():%Y%m%d-%H%M%S}-{name}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.md").write_text(text)
    for fname, df in (csvs or {}).items():
        df.to_csv(folder / fname, index=False)
    print(text)
    print(f"\nReport: {folder / 'report.md'}")
    return folder


def score_experiment(settings: dict, path: str, what: str):
    from analyst.experiments import _context, load_experiment, walk_forward

    exp = load_experiment(path)
    if exp["type"] != "model":
        raise SystemExit(f"{what} needs a model experiment (it trades on conviction scores).")
    panel, labels, hstart = _context(settings)
    print("Scoring every test day (walk-forward)...")
    return exp, panel, labels, walk_forward(panel, labels, hstart, exp)


def simulate_experiment(settings: dict, path: str, overrides: list[str] | None, what: str):
    """Walk-forward scores, then the portfolio with the experiment's plan and any --set values."""
    from analyst import portfolio
    from analyst.experiments import _parse_vary

    variants = _parse_vary(overrides)
    if len(variants) != 1:
        raise SystemExit(f"{what} takes one value per setting, e.g. --set stop_atr=3")
    exp, panel, labels, pred = score_experiment(settings, path, what)
    ov = {**portfolio.plan_overrides(exp), **variants[0]}
    sim = portfolio.simulate(panel, labels, pred, settings, ov)
    hold_days = int(sim.params.get("hold_days") or labels.horizon)
    return exp, panel, labels, pred, sim, ov, hold_days


def _spells(trades: pd.DataFrame, px: Prices) -> pd.DataFrame:
    """Each holding: ticker column, entry day, entry price, and the day its sale filled (n if still held)."""
    rows, open_ = [], {}
    for t in trades.itertuples(index=False):
        if t.side == "buy":
            open_[t.ticker] = (px.row(t.date), float(t.price))
        elif t.ticker in open_:
            di, price = open_.pop(t.ticker)
            rows.append((px.col(t.ticker), di, price, px.row(t.date)))
    rows += [(px.col(tk), di, price, px.n) for tk, (di, price) in open_.items()]
    return pd.DataFrame(rows, columns=["j", "entry_di", "entry_price", "exit_di"])


# --- swap check ------------------------------------------------------------------------------
def swap_outcomes(panel, labels, trades: pd.DataFrame, hold_days: int, px: Prices | None = None) -> pd.DataFrame:
    """One row per swap. From the swap's fill to the sold stock's planned exit, each vs the market:
    a = the stock sold, b = the stocks bought that day (averaged), c = the holdings kept that day
    (averaged: the expected result of keeping a random other holding instead).

        swap value      = b - a - one round trip of costs   (positive: the swap helped)
        selection value = c - a                              (positive: the wrong holding was sold)
    """
    px = px or Prices(panel)
    if trades.empty:
        return pd.DataFrame()
    one_way = labels.cost.ffill().to_numpy() / 2
    spells = _spells(trades, px)
    buys = trades[trades["side"] == "buy"]
    buys_by_day: dict[int, list] = {}
    for t in buys.itertuples(index=False):
        buys_by_day.setdefault(px.row(t.date), []).append((px.col(t.ticker), float(t.price)))
    S = spells.to_numpy()

    def ret_to(j, start_px, a, b):
        if px.broken(j, a, b):
            return np.nan
        price, _, _ = px.sale(j, b)
        return price / start_px - 1 if start_px > 0 else np.nan

    rows = []
    for t in trades[(trades["side"] == "sell") & (trades["reason"] == "swapped out")].itertuples(index=False):
        j, s_di = px.col(t.ticker), px.row(t.date)
        entry_di = s_di - int(t.days_held)
        planned = entry_di + hold_days + 1
        if planned <= s_di or planned >= px.n:
            continue  # swapped at or after its planned exit, or the window runs past the data
        mk = px.market(s_di - 1, planned - 1)
        a = ret_to(j, float(t.price), s_di, planned) - mk
        bought = [ret_to(jb, p, s_di, planned) - mk for jb, p in buys_by_day.get(s_di, [])]
        b = np.nanmean(bought) if bought and np.isfinite(bought).any() else np.nan
        cost_b = np.nanmean([one_way[s_di - 1, jb] for jb, _ in buys_by_day.get(s_di, [])]) if bought else np.nan
        cost = (one_way[s_di - 1, j] if np.isfinite(one_way[s_di - 1, j]) else 0.0) + np.nan_to_num(cost_b)
        # holdings kept through the swap day
        kept = S[(S[:, 1] < s_di) & (S[:, 3] > s_di) & (S[:, 0] != j)]
        c_vals = [ret_to(int(jc), px.O[s_di, int(jc)], s_di, planned) - mk for jc in kept[:, 0]
                  if np.isfinite(px.O[s_di, int(jc)])]
        c = np.nanmean(c_vals) if c_vals and np.isfinite(c_vals).any() else np.nan
        # was the sold stock the book's best or worst performer since entry, as of the decision close?
        book = S[(S[:, 1] < s_di) & (S[:, 3] >= s_di)]
        gains = px.Cf[s_di - 1, book[:, 0].astype(int)] / book[:, 2] - 1
        mine = gains[book[:, 0].astype(int) == j]
        best = bool(len(mine) and len(gains) > 1 and mine[0] >= np.nanmax(gains))
        worst = bool(len(mine) and len(gains) > 1 and mine[0] <= np.nanmin(gains))
        rows.append({"date": px.dates[s_di].date(), "ticker": t.ticker, "days_held": int(t.days_held),
                     "sold": a, "bought": b, "kept": c, "round_trip": cost,
                     "swap_value": b - a - cost, "selection_value": c - a, "best": best, "worst": worst})
    return pd.DataFrame(rows)


def _stat(df: pd.DataFrame, col: str, block: int) -> dict:
    s = df.dropna(subset=[col]).groupby("date")[col].mean()
    return block_bootstrap(s, block, two_sided=True)


def swap_report(name: str, out: pd.DataFrame, hold_days: int, sim_metrics: dict) -> str:
    lines = [f"# Swap check: {name}", "",
             f"Planned hold {hold_days} days, {sim_metrics.get('start')} to {sim_metrics.get('end')}. "
             "Not counted as a test in the run log.", "",
             "Every return runs from the swap to the sold stock's planned exit, minus the market over the same "
             "days. Swap value = bought − sold − one round trip of costs (positive: swapping helped). Selection "
             "value = kept − sold (positive: the holding sold was the wrong one to sell).", ""]
    if out.empty:
        return "\n".join(lines + ["No swaps to compare."])
    sv, sel = _stat(out, "swap_value", hold_days), _stat(out, "selection_value", hold_days)
    good = sv["hi"] < 0
    lines += [f"**{'Swaps have been costing money.' if good else ('Swaps have been helping.' if sv['lo'] > 0 else 'Swaps neither clearly help nor clearly hurt.')}**", "",
              f"- Swaps compared: {len(out):,} on {sv['days']:,} days",
              f"- Swap value per swap: {pct(sv['mean'])} (90% range {pct(sv['lo'])} to {pct(sv['hi'])})",
              f"- Selection value per swap: {pct(sel['mean'])} (90% range {pct(sel['lo'])} to {pct(sel['hi'])})",
              f"- Sold stock vs market: {pct(out['sold'].mean())}; bought: {pct(out['bought'].mean())}; "
              f"kept: {pct(out['kept'].mean())}; round trip: {pct(out['round_trip'].mean())}",
              f"- The stock sold was the book's best performer {out['best'].mean():.0%} of the time "
              f"and its worst {out['worst'].mean():.0%}", ""]
    agg = {"swaps": ("swap_value", "size"), "swap value": ("swap_value", "mean"),
           "selection value": ("selection_value", "mean"), "sold was best": ("best", "mean")}
    fmt = {"swap value": pct, "selection value": pct, "sold was best": "{:.0%}".format}
    yearly = out.assign(year=pd.to_datetime(out["date"]).dt.year).groupby("year").agg(**agg)
    held = out.assign(d=out["days_held"].clip(upper=hold_days)).groupby("d").agg(**agg).rename_axis("days held")
    lines += ["## By year", "", md_table(yearly, fmt), "", "## By days held before the swap", "",
              md_table(held, fmt), ""]
    return "\n".join(lines)


def run_swapcheck(settings: dict, path: str, overrides: list[str] | None = None) -> pd.DataFrame:
    exp, panel, labels, pred, sim, ov, hold_days = simulate_experiment(settings, path, overrides, "swapcheck")
    out = swap_outcomes(panel, labels, sim.trades, hold_days)
    save_report(settings, "swapcheck", exp["name"], swap_report(exp["name"], out, hold_days, sim.metrics),
                {"swaps.csv": out})
    return out


# --- decay curve -----------------------------------------------------------------------------
def top_picks(pred: pd.DataFrame, top: int) -> pd.DataFrame:
    """Each day's `top` stocks by conviction (expected value breaks ties), as the portfolio ranks them."""
    p = pred.sort_values(["di", "conviction", "ev"], ascending=[True, False, False])
    return p.groupby("di", sort=False).head(top)[["di", "tj", "cost"]]


def decay_curve(panel, labels, picks: pd.DataFrame, days: int = 30, chunk: int = 512) -> pd.DataFrame:
    """Mean excess return of the picks from the next open to the close of day k, k = 1..days.

    Excess = the stock minus the benchmark over the same window, exactly as the labels define it. Each day's returns
    are winsorized at 0.5% / 99.5% like the labels, and windows crossing a data break are dropped.
    Averaged per day, then across days; 90% band from a block bootstrap over days."""
    O = panel.open.to_numpy()
    X = panel.exit_prices().to_numpy()
    U = panel.universe.to_numpy()
    M = panel.benchmark_members.to_numpy()  # the same benchmark the labels use
    n, m = O.shape
    tail = float(panel.settings["labels"].get("winsorize", 0.005))
    br = np.cumsum(panel.breaks.to_numpy(), axis=0, dtype=np.int32) if panel.breaks is not None else None
    pdi, ptj, pcost = picks["di"].to_numpy(), picks["tj"].to_numpy(), picks["cost"].to_numpy()
    results = {}
    for k in range(1, days + 1):
        vals = np.full(len(pdi), np.nan, dtype="float32")
        for r0 in range(0, n, chunk):
            rows = np.arange(r0, min(r0 + chunk, n))
            ok = rows + k < n
            rows = rows[ok]
            if not len(rows):
                continue
            with np.errstate(all="ignore"):
                r = X[rows + k] / O[rows + 1] - 1
            if br is not None:
                r[(br[rows + k] - br[rows]) > 0] = np.nan
            inu = np.where(U[rows], r, np.nan)
            with np.errstate(all="ignore"), __import__("warnings").catch_warnings():
                __import__("warnings").simplefilter("ignore", RuntimeWarning)
                lo, hi = np.nanquantile(inu, [tail, 1 - tail], axis=1)
                r = np.clip(r, lo[:, None], hi[:, None])
                bench = np.nanmean(np.where(M[rows], r, np.nan), axis=1)
            sel = (pdi >= rows[0]) & (pdi <= rows[-1])
            vals[sel] = r[pdi[sel] - rows[0], ptj[sel]] - bench[pdi[sel] - rows[0]]
        daily = pd.Series(vals).groupby(pdi).mean()
        cost = pd.Series(pcost).groupby(pdi).mean()
        g = block_bootstrap(daily, max(k, 10), two_sided=True)
        net = (daily - cost.reindex(daily.index)).mean()
        results[k] = {"gross": g["mean"], "lo": g["lo"], "hi": g["hi"], "net": net, "net per day": net / k,
                      "days": g["days"]}
    return pd.DataFrame.from_dict(results, orient="index").rename_axis("day")


def decay_report(name: str, curve: pd.DataFrame, who: str, picks: pd.DataFrame, panel) -> str:
    peak_g = int(curve["gross"].idxmax())
    peak_n = int(curve["net per day"].idxmax())
    first, last = panel.dates[picks["di"].min()].date(), panel.dates[picks["di"].max()].date()
    lines = [f"# Decay curve: {name}", "",
             f"{who}, {first} to {last}, entered at the next open. "
             "Not counted as a test in the run log.", "",
             f"- Gross excess return peaks on day {peak_g}: {pct(curve.loc[peak_g, 'gross'])}",
             f"- Net of one round trip, return per day held is best on day {peak_n}: "
             f"{pct(curve.loc[peak_n, 'net per day'], 3)} a day ({pct(curve.loc[peak_n, 'net'])} in total)", "",
             "Gross = vs the benchmark the labels use, before costs (90% range from a block bootstrap). "
             "Net = gross minus one round trip. Net per day = net ÷ days held.", "",
             md_table(curve.drop(columns=["days"]), {"gross": pct, "lo": pct, "hi": pct, "net": pct,
                                                     "net per day": lambda v: pct(v, 3)}), ""]
    return "\n".join(lines)


def run_decay(settings: dict, path: str, top: int = 20, days: int = 30) -> pd.DataFrame:
    """A model's top `top` picks each day, or every match of a setup."""
    from analyst.experiments import _context, load_experiment, setup_matches

    exp = load_experiment(path)
    if exp["type"] == "setup":
        panel, labels, hstart = _context(settings)
        ds, match = setup_matches(panel, labels, hstart, exp)
        picks = pd.DataFrame({"di": ds.di[match], "tj": ds.tj[match], "cost": ds.cost[match]})
        del ds
        who = "Every setup match"
    else:
        exp, panel, labels, pred = score_experiment(settings, path, "decay")
        picks = top_picks(pred, top)
        del pred
        who = f"Each day's top {top} by conviction"
    if picks.empty:
        raise SystemExit("No picks to follow.")
    curve = decay_curve(panel, labels, picks, days)
    save_report(settings, "decay", exp["name"], decay_report(exp["name"], curve, who, picks, panel),
                {"curve.csv": curve.reset_index()})
    return curve
