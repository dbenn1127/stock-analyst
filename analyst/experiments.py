"""Experiments: screen one indicator, test a rule-based setup, or run a full model.

Every run is logged with its test number, a pass/fail on each gate from the design
doc, and a markdown report under runs/<run id>/.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from sklearn.metrics import roc_auc_score

from analyst import runlog
from analyst.backtest import build_dataset, date_windows, fit_predict, folds
from analyst.data.panel import load_panel
from analyst.features import clear_memo, feature
from analyst.indicators import parse_spec
from analyst.labels import compute_labels
from analyst.metrics import (block_bootstrap, by_group, calibration_table, daily_mean, fmt_p, pct,
                             pick_mask, sidak_alpha)

OPS = {">": np.greater, ">=": np.greater_equal, "<": np.less, "<=": np.less_equal, "==": np.equal}
MIN_REGIME_DAYS = 60


@dataclass
class Result:
    kind: str
    name: str
    headline: str
    p_value: float
    bar: float
    test_no: int
    gates: list = field(default_factory=list)   # (label, passed: bool | None, detail)
    metrics: dict = field(default_factory=dict)
    tables: dict = field(default_factory=dict)  # title -> DataFrame
    features: list = field(default_factory=list)
    record: dict = field(default_factory=dict)  # what was run, saved with the report


# --- loading ---------------------------------------------------------------------------
def load_experiment(path: str | Path) -> dict:
    exp = yaml.safe_load(Path(path).read_text())
    exp.setdefault("name", Path(path).stem)
    exp.setdefault("type", "model")
    if exp["type"] == "model" and not exp.get("features"):
        raise SystemExit(f"{path}: a model experiment needs a `features` list.")
    if exp["type"] == "setup" and not exp.get("conditions"):
        raise SystemExit(f"{path}: a setup experiment needs a `conditions` list.")
    if exp["type"] == "score":
        if not exp.get("feature"):
            raise SystemExit(f"{path}: a score experiment needs a `feature` (the score to trade, higher = buy).")
        parse_spec(exp["feature"])
    for f in exp.get("features", []):
        parse_spec(f)  # fail fast on typos
    for c in exp.get("conditions", []):
        parse_spec(c["feature"])
        if c["op"] not in OPS and c["op"] != "between":
            raise SystemExit(f"{path}: unknown op {c['op']}; use > >= < <= == between")
    return exp


def _context(settings: dict):
    panel = load_panel(settings, verbose=False)
    labels = compute_labels(panel)
    return panel, labels, runlog.holdout_start(settings, panel.dates)


# --- shared evaluation -------------------------------------------------------------------
def _tests(n: int) -> str:
    return f"{n} test" if n == 1 else f"{n} tests"


def _regime_gate(daily: pd.Series, panel, need: int):
    reg = by_group(daily, panel.regime).rename_axis("regime")
    reg = reg[reg["days"] >= MIN_REGIME_DAYS]
    positive = int((reg["mean"] > 0).sum())
    detail = ", ".join(f"{g} {pct(m)}" for g, m in reg["mean"].items()) or "not enough days"
    return reg, (f"Positive in at least {need} of 3 market regimes", positive >= need, detail)


def liquidity_third(panel, di: np.ndarray, tj: np.ndarray, chunk: int = 256, with_adv: bool = False):
    """1 (least liquid) to 3 (most liquid) for each row: its average dollar volume ranked within
    that day's universe. Only the days asked for are ranked, a block of days at a time.
    with_adv=True also returns each row's average dollar volume."""
    adv = panel.avg_dollar_volume.to_numpy()
    uni = panel.universe.to_numpy()
    days = np.unique(di)
    out = np.full(len(di), np.nan, dtype="float32")
    order = np.argsort(di, kind="stable")
    sdi = di[order]
    for c0 in range(0, len(days), chunk):
        block = days[c0:c0 + chunk]
        ranks = pd.DataFrame(np.where(uni[block], adv[block], np.nan)).rank(axis=1, pct=True).to_numpy("float32")
        lo, hi = np.searchsorted(sdi, block[0]), np.searchsorted(sdi, block[-1], side="right")
        rows = order[lo:hi]
        out[rows] = ranks[np.searchsorted(block, di[rows]), tj[rows]]
    third = np.clip(np.ceil(out * 3), 1, 3)
    return (third, adv[di, tj]) if with_adv else third


STRESS_YEARS = (2008, 2020)


def _robustness_tables(panel, date, excess, cost, picks, di, tj) -> tuple[dict, dict]:
    """Picks by liquidity third, and the net result with each stress year left out."""
    m, tables = {}, {}
    net = excess - cost
    if di is not None and tj is not None and picks.any():
        third, adv = liquidity_third(panel, di[picks], tj[picks], with_adv=True)
        d = pd.DataFrame({"date": date[picks], "third": third, "gross": excess[picks], "net": net[picks],
                          "cost": cost[picks], "adv": adv})
        per_day = d.groupby(["third", "date"])[["gross", "net", "cost"]].mean()
        t = per_day.groupby(level="third").agg(gross=("gross", "mean"), cost=("cost", "mean"), net=("net", "mean"),
                                               days=("net", "size"))
        t["picks per day"] = d.groupby("third").size() / t["days"]
        t["median $ volume (M)"] = d.groupby("third")["adv"].median() / 1e6
        t.index = t.index.map({1.0: "1 (least liquid)", 2.0: "2", 3.0: "3 (most liquid)"}).rename("liquidity third")
        tables["By liquidity third (picks; 20-day dollar volume ranked within the day's universe)"] = t
        for i, (_, row) in enumerate(t.iterrows(), 1):
            m[f"net_liq{i}"] = float(row["net"])
            m[f"gross_liq{i}"] = float(row["gross"])
            m[f"cost_liq{i}"] = float(row["cost"])
        b = d.assign(bps=(d["cost"] * 1e4).round(0)).groupby("bps").agg(
            picks=("cost", "size"), median_adv=("adv", "median"), gross=("gross", "mean"))
        b["share of picks"] = b["picks"] / b["picks"].sum()
        b["median $ volume (M)"] = b.pop("median_adv") / 1e6
        tables["Cost buckets charged (picks; round trip in basis points, from settings costs.buckets)"] = (
            b.rename_axis("round trip (bps)"))
    d_net = daily_mean(net[picks], date[picks])
    year = pd.DatetimeIndex(d_net.index).year
    rows = {"all years": d_net}
    for y in STRESS_YEARS:
        rows[f"without {y}"] = d_net[year != y]
    rows["without " + " and ".join(map(str, STRESS_YEARS))] = d_net[~np.isin(year, STRESS_YEARS)]
    t = pd.DataFrame({"net": [v.mean() for v in rows.values()], "days": [len(v) for v in rows.values()]},
                     index=pd.Index(list(rows), name="period"))
    tables["Leaving out the stress years (picks, after costs)"] = t
    for y in STRESS_YEARS:
        m[f"net_ex_{y}"] = float(rows[f"without {y}"].mean())
    return m, tables


def _evaluate_picks(panel, exp, date, excess, cost, picks, horizon, test_no, prob=None, score=None,
                    holdout=False, di=None, tj=None) -> tuple[dict, list, dict]:
    s = panel.settings
    g = s["gates"]
    win = excess > 0
    net = excess - cost
    d_net = daily_mean(net[picks], date[picks])
    d_2x = daily_mean((excess - 2 * cost)[picks], date[picks])
    d_gross = daily_mean(excess[picks], date[picks])
    boot = block_bootstrap(d_net, block=horizon, n=s["backtest"]["bootstrap_samples"])
    bar = g["alpha"] if holdout else sidak_alpha(g["alpha"], test_no)
    reg, regime_gate = _regime_gate(d_net, panel, g["min_regimes_positive"])
    years = d_net.groupby(pd.DatetimeIndex(d_net.index).year).agg(["mean", "size"])
    years.columns = ["mean", "days"]
    years = years.rename_axis("year")

    m = {
        "rows": int(len(date)), "days": int(boot["days"]), "picks_per_day": float(picks.sum() / max(1, boot["days"])),
        "base_rate": float(win.mean()), "pick_win_rate": float(win[picks].mean()) if picks.any() else np.nan,
        "net_mean": boot["mean"], "net_lo": boot["lo"], "net_hi": boot["hi"], "p": boot["p"],
        "gross_mean": float(d_gross.mean()), "net_2x_mean": float(d_2x.mean()),
        "avg_cost": float(cost[picks].mean()) if picks.any() else np.nan,
    }
    gates = [
        ("Positive excess return after costs", m["net_mean"] > 0, pct(m["net_mean"])),
        ("Still positive with costs doubled", m["net_2x_mean"] > 0, pct(m["net_2x_mean"])),
        regime_gate,
        (("Significant on the holdout" if holdout else f"Significant after {_tests(test_no)}")
         + f" (p < {bar:.4f})", bool(np.isfinite(m["p"]) and m["p"] < bar), f"p = {fmt_p(m['p'])}"),
    ]
    tables = {"By market regime (picks, after costs)": reg, "By year (picks, after costs)": years}
    rm, rt = _robustness_tables(panel, date, excess, cost, picks, di, tj)
    m.update(rm)
    tables.update(rt)
    if prob is not None:
        cal, ece = calibration_table(prob, win)
        m["calibration_error"] = ece
        m["auc"] = float(roc_auc_score(win, score)) if 0 < win.mean() < 1 else np.nan
        brier = float(np.mean((prob - win) ** 2))
        m["brier"] = brier
        m["brier_skill"] = 1 - brier / float(np.mean((win.mean() - win) ** 2))
        gates.append((f"Calibrated within {g['max_calibration_error'] * 100:.0f} points",
                      ece <= g["max_calibration_error"], f"{ece * 100:.1f} points"))
        tables["Calibration (predicted vs actual win rate)"] = cal
    gates.append(("Reason written down (`hypothesis:`)", bool(exp.get("hypothesis")),
                  "yes" if exp.get("hypothesis") else "add a one-line hypothesis"))
    return m, gates, tables


# --- model --------------------------------------------------------------------------------
def score_predictions(panel, labels, hstart, exp: dict, holdout: bool = False) -> pd.DataFrame:
    """A pre-registered score traded as it is, with no model fitted (experiment `type: score`).

    Same test days as the walk-forward of a model. Conviction is the score's percentile among the
    day's scored names x 100, and ev is the score itself, so the portfolio buys the highest scores.
    Nothing is learned from the data, so no fold can flip the score's sign."""
    from analyst.conviction import tiers

    s = panel.settings
    spec = parse_spec(exp["feature"])
    dev, hold = date_windows(panel, labels, hstart)
    if holdout:
        test_dates = panel.dates[hold.to_numpy()]
    else:
        dev_dates = panel.dates[dev.to_numpy()]
        test_dates = pd.DatetimeIndex(np.concatenate(
            [t for _, t in folds(dev_dates, panel.dates, labels.horizon, s["backtest"]["first_test_year_after"])]
            or [np.array([], dtype="datetime64[ns]")]))
    if not len(test_dates):
        raise SystemExit("Not enough history for a walk-forward test. Fetch more data or lower first_test_year_after.")
    mask = pd.Series(panel.dates.isin(test_dates), index=panel.dates)
    ds = build_dataset(panel, [spec], labels, mask)
    score = ds.X[spec.id].to_numpy(dtype="float64")
    ok = np.isfinite(score)
    date = ds.date[ok]
    score = score[ok]
    pctile = pd.Series(score).groupby(date).rank(pct=True).to_numpy()
    f32 = lambda a: np.asarray(a, dtype="float32")  # noqa: E731
    n = int(ok.sum())
    pred = pd.DataFrame({
        "date": date, "di": ds.di[ok], "tj": ds.tj[ok], "excess": ds.excess[ok], "cost": ds.cost[ok],
        "score": f32(score), "prob": f32(pctile), "ev": f32(score), "agreement": np.ones(n, dtype="float32"),
        "uncertainty": np.zeros(n, dtype="float32"), "conviction": f32(pctile * 100),
        "base_rate": np.float32(0.5)})
    del ds
    pred["ticker"] = pd.Categorical.from_codes(pred["tj"].to_numpy(), categories=panel.tickers)
    pred["tier"] = pd.Categorical(tiers(pred["conviction"].to_numpy(), s))
    pred.attrs.update({"kind": "score", "target": "none", "features": [spec.id], "folds": []})
    return pred


def walk_forward(panel, labels, hstart, exp: dict, holdout: bool = False) -> pd.DataFrame:
    """Out-of-sample predictions for every test day: one row per stock per day."""
    from analyst.conviction import tiers

    if exp.get("type") == "score":
        return score_predictions(panel, labels, hstart, exp, holdout)
    s = panel.settings
    h = labels.horizon
    specs = [parse_spec(f) for f in exp["features"]]
    model_cfg = exp.get("model") or {}
    kind, params = model_cfg.get("kind", "linear"), model_cfg.get("params") or {}
    target = model_cfg.get("target", "excess")
    dev, hold = date_windows(panel, labels, hstart)
    n = len(panel.dates)
    pos = lambda d: panel.dates.get_indexer(d)  # noqa: E731

    if holdout:
        ds = build_dataset(panel, specs, labels, dev | hold)
        splits = [(np.flatnonzero(dev.to_numpy()), np.flatnonzero(hold.to_numpy()))]
    else:
        ds = build_dataset(panel, specs, labels, dev)
        splits = [(pos(a), pos(b)) for a, b in folds(panel.dates[dev.to_numpy()], panel.dates, h,
                                                     s["backtest"]["first_test_year_after"])]
    if not splits:
        raise SystemExit("Not enough history for a walk-forward test. Fetch more data or lower first_test_year_after.")
    frames, fold_info = [], []
    for train_pos, test_pos in splits:  # one fold at a time, so only one training copy is in memory
        train, test = ds.on_dates(train_pos, n), ds.on_dates(test_pos, n)
        out = fit_predict(train, test, kind, params, s, h, target)
        del train
        info = {"test": "holdout" if holdout else str(pd.Timestamp(panel.dates[test_pos[0]]).year), **out["fold"]}
        fold_info.append(info)
        if info["flat_or_inverted"]:
            print(f"  WARNING: test {info['test']}: calibration on {info['cal_from']} to {info['cal_to']} is "
                  f"flat or inverted (AUC {info['cal_auc']:.3f}, {info['cal_levels']} levels), so few or no "
                  "stocks can clear the conviction bar that year.")
        f32 = lambda a: np.asarray(a, dtype="float32")  # noqa: E731
        frames.append(pd.DataFrame({
            "date": test.date, "di": test.di, "tj": test.tj, "excess": test.excess, "cost": test.cost,
            "score": f32(out["score"]), "prob": f32(out["prob"]), "ev": f32(out["ev"]),
            "agreement": f32(out["agreement"]), "uncertainty": f32(out["uncertainty"]),
            "conviction": f32(out["conviction"]), "base_rate": np.float32(out["base_rate"]),
        }))
        del test, out
    del ds
    pred = pd.concat(frames, ignore_index=True)
    del frames
    pred["ticker"] = pd.Categorical.from_codes(pred["tj"].to_numpy(), categories=panel.tickers)
    pred["tier"] = pd.Categorical(tiers(pred["conviction"].to_numpy(), s))
    pred.attrs.update({"kind": kind, "target": target, "features": [sp.id for sp in specs], "folds": fold_info})
    return pred


def _tier_table(pred: pd.DataFrame, panel) -> tuple[pd.DataFrame, tuple]:
    net = pred["excess"] - pred["cost"]
    rows = []
    for tier in ("High", "Medium", "None"):
        m = (pred["tier"] == tier).to_numpy()
        daily = daily_mean(net[m], pred["date"][m]) if m.any() else pd.Series(dtype=float)
        rows.append({"tier": tier, "avg per day": float(m.sum() / max(1, pred["date"].nunique())),
                     "days": int(len(daily)), "mean after costs": float(daily.mean()) if len(daily) else np.nan,
                     "win rate": float((pred["excess"][m] > 0).mean()) if m.any() else np.nan})
    table = pd.DataFrame(rows).set_index("tier")
    hi, med = table.loc["High"], table.loc["Medium"]
    if hi["days"] < MIN_REGIME_DAYS or med["days"] < MIN_REGIME_DAYS:
        gate = ("Conviction tiers line up (High beats Medium, High positive)", None, "not enough High/Medium days")
    else:
        ok = bool(hi["mean after costs"] > med["mean after costs"] and hi["mean after costs"] > 0)
        gate = ("Conviction tiers line up (High beats Medium, High positive)", ok,
                f"High {pct(hi['mean after costs'])}, Medium {pct(med['mean after costs'])}")
    return table, gate


def run_model(panel, labels, hstart, exp: dict, test_no: int, holdout: bool = False,
              pred: pd.DataFrame | None = None) -> Result:
    s = panel.settings
    h = labels.horizon
    pred = walk_forward(panel, labels, hstart, exp, holdout) if pred is None else pred
    date, excess, cost = pred["date"].to_numpy(), pred["excess"].to_numpy(), pred["cost"].to_numpy()
    score, prob = pred["score"].to_numpy(), pred["prob"].to_numpy()
    picks = pick_mask(score, date, s["backtest"]["top_quantile"])
    m, gates, tables = _evaluate_picks(panel, exp, date, excess, cost, picks, h, test_no, prob, score, holdout,
                                       di=pred["di"].to_numpy(), tj=pred["tj"].to_numpy())
    tier_table, tier_gate = _tier_table(pred, panel)
    gates.insert(-1, tier_gate)
    tables["Conviction tiers (realized, after costs)"] = tier_table
    if pred.attrs.get("folds"):
        tables["Walk-forward folds: calibration window and base rate"] = pd.DataFrame(pred.attrs["folds"]).set_index("test")
        m["flat_folds"] = int(sum(f["flat_or_inverted"] for f in pred.attrs["folds"]))
    m["model"] = f"{pred.attrs['kind']} ({pred.attrs['target']})"
    m["high_per_day"] = float(tier_table.loc["High", "avg per day"])
    m["high_mean"] = float(tier_table.loc["High", "mean after costs"])
    m["test_years"] = "holdout" if holdout else f"{pd.Timestamp(date.min()).year}-{pd.Timestamp(date.max()).year}"
    q = s["backtest"]["top_quantile"]
    headline = (f"Top {q:.0%} picks: {pct(m['net_mean'])} vs market per {h} days after costs "
                f"(90% CI {pct(m['net_lo'])} to {pct(m['net_hi'])}); win rate {m['pick_win_rate']:.1%} "
                f"vs base {m['base_rate']:.1%}; AUC {m['auc']:.3f}; High conviction {pct(m['high_mean'])}")
    bar = s["gates"]["alpha"] if holdout else sidak_alpha(s["gates"]["alpha"], test_no)
    return Result("holdout" if holdout else "model", exp["name"], headline, m["p"], bar, test_no,
                  gates, m, tables, pred.attrs["features"], exp)


# --- setup ---------------------------------------------------------------------------------
def _condition(values: np.ndarray, op: str, value) -> np.ndarray:
    with np.errstate(invalid="ignore"):
        if op == "between":
            lo, hi = value
            return (values >= lo) & (values <= hi)
        return OPS[op](values, value)


def setup_matches(panel, labels, hstart, exp: dict, holdout: bool = False):
    """The setup's dataset and which rows match every condition."""
    conds = exp["conditions"]
    specs = [parse_spec(c["feature"]) for c in conds]
    dev, hold = date_windows(panel, labels, hstart)
    ds = build_dataset(panel, specs, labels, hold if holdout else dev)
    match = np.ones(len(ds), dtype=bool)
    for c, spec in zip(conds, specs):
        match &= _condition(ds.X[spec.id].to_numpy(dtype=float), c["op"], c["value"])
    return ds, match


def run_setup(panel, labels, hstart, exp: dict, test_no: int, holdout: bool = False) -> Result:
    h = labels.horizon
    ds, match = setup_matches(panel, labels, hstart, exp, holdout)
    if match.sum() == 0:
        raise SystemExit("The setup never matched. Loosen a condition.")
    m, gates, tables = _evaluate_picks(panel, exp, ds.date, ds.excess, ds.cost, match, h, test_no, holdout=holdout,
                                       di=ds.di, tj=ds.tj)
    m["matches"] = int(match.sum())
    m["signal_days"] = int(len(np.unique(ds.date[match])))
    headline = (f"{m['matches']:,} matches on {m['signal_days']:,} days: {pct(m['net_mean'])} vs market per {h} days "
                f"after costs (90% CI {pct(m['net_lo'])} to {pct(m['net_hi'])}); win rate {m['pick_win_rate']:.1%} "
                f"vs base {m['base_rate']:.1%}")
    bar = panel.settings["gates"]["alpha"] if holdout else sidak_alpha(panel.settings["gates"]["alpha"], test_no)
    return Result("holdout" if holdout else "setup", exp["name"], headline, m["p"], bar, test_no,
                  gates, m, tables, [parse_spec(c["feature"]).id for c in exp["conditions"]], exp)


# --- screen ----------------------------------------------------------------------------------
def run_screen(panel, labels, hstart, spec_text: str, test_no: int) -> Result:
    s = panel.settings
    h = labels.horizon
    spec = parse_spec(spec_text)
    if isinstance(feature(panel, spec), pd.Series):
        raise ValueError(f"{spec.id} is market-wide (same value for every stock), so it can't rank stocks. "
                         "Use it in a model, a setup condition, or through macro_exposure.")
    dev, _ = date_windows(panel, labels, hstart)
    ds = build_dataset(panel, [spec], labels, dev)
    df = pd.DataFrame({"date": ds.di.astype("int32"), "v": ds.X[spec.id].to_numpy(dtype="float32"),
                       "x": ds.excess.astype("float32")})
    del ds
    coverage = float(df["v"].notna().mean())
    df = df.dropna()
    g = df.groupby("date")
    df["decile"] = np.clip(np.ceil(g["v"].rank(pct=True) * 10), 1, 10).astype(int)
    by_dec = df.groupby(["date", "decile"])["x"].mean().unstack()
    dec_means = by_dec.mean()
    spread = (by_dec[10] - by_dec[1]).dropna()
    spread.index = panel.dates[spread.index.to_numpy()]
    boot = block_bootstrap(spread, block=h, n=s["backtest"]["bootstrap_samples"], two_sided=True)

    # information coefficient: daily rank correlation between the feature and the outcome
    df["rv"] = g["v"].rank()
    df["rx"] = g["x"].rank()
    df["rv"] -= df.groupby("date")["rv"].transform("mean")
    df["rx"] -= df.groupby("date")["rx"].transform("mean")
    num = (df["rv"] * df["rx"]).groupby(df["date"]).sum()
    den = np.sqrt((df["rv"] ** 2).groupby(df["date"]).sum() * (df["rx"] ** 2).groupby(df["date"]).sum())
    ic = (num / den.replace(0, np.nan)).dropna()
    del df
    mono = float(pd.Series(dec_means.values).corr(pd.Series(np.arange(1, len(dec_means) + 1)), method="spearman"))

    bar = sidak_alpha(s["gates"]["alpha"], test_no)
    sign = np.sign(boot["mean"]) or 1
    reg = by_group(spread * sign, panel.regime).rename_axis("regime")
    reg = reg[reg["days"] >= MIN_REGIME_DAYS]
    m = {"spread": boot["mean"], "spread_lo": boot["lo"], "spread_hi": boot["hi"], "p": boot["p"],
         "ic": float(ic.mean()), "ic_ir": float(ic.mean() / ic.std()) if ic.std() > 0 else np.nan,
         "monotonicity": mono, "coverage": coverage, "days": boot["days"]}
    gates = [
        (f"Significant after {_tests(test_no)} (p < {bar:.4f})", bool(np.isfinite(m["p"]) and m["p"] < bar),
         f"p = {fmt_p(m['p'])}"),
        ("Deciles line up in order (|monotonicity| >= 0.7)", abs(mono) >= 0.7, f"{mono:+.2f}"),
        ("Same direction in at least 2 of 3 regimes", int((reg["mean"] > 0).sum()) >= 2,
         ", ".join(f"{k} {pct(v * sign)}" for k, v in reg["mean"].items())),
        ("Available for at least 80% of the universe", coverage >= 0.8, f"{coverage:.0%}"),
    ]
    dec_table = pd.DataFrame({"decile": dec_means.index, "mean excess (gross)": dec_means.values})
    headline = (f"Top minus bottom decile: {pct(m['spread'])} per {h} days before costs "
                f"(90% CI {pct(m['spread_lo'])} to {pct(m['spread_hi'])}); IC {m['ic']:+.3f}")
    return Result("screen", spec.id, headline, m["p"], bar, test_no, gates, m,
                  {"Deciles (1 = lowest value)": dec_table, "Spread by regime (in the signal's direction)": reg},
                  [spec.id], {"type": "screen", "feature": spec.id})


# --- logging and reports ----------------------------------------------------------------------
def _md_table(df: pd.DataFrame) -> str:
    df = df.reset_index() if df.index.name or not isinstance(df.index, pd.RangeIndex) else df
    fmt = lambda v: f"{v:.4f}" if isinstance(v, (float, np.floating)) else str(v)  # noqa: E731
    lines = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + "---|" * len(df.columns)]
    lines += ["| " + " | ".join(fmt(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join(lines)


def finish(settings: dict, res: Result, data_version: str, note: str = "", quiet: bool = False,
           extra_md: list | None = None, write_extra=None) -> str:
    run_id = runlog.new_run_id(res.name)
    out = Path(settings["runs_dir"]) / run_id
    out.mkdir(parents=True, exist_ok=True)
    passed = sum(1 for _, ok, _ in res.gates if ok)
    total = sum(1 for _, ok, _ in res.gates if ok is not None)

    lines = [f"# {res.kind}: {res.name}", "", f"Test #{res.test_no} · run `{run_id}`" if res.kind != "holdout"
             else f"Holdout evaluation · run `{run_id}`", "", res.headline, "",
             f"## Gates: {passed} of {total} passed", ""]
    lines += [f"- [{'x' if ok else ' '}] {label}: {detail}" for label, ok, detail in res.gates]
    lines += extra_md or []
    lines += ["", "## Numbers", "", _md_table(pd.DataFrame({"metric": list(res.metrics),
                                                             "value": list(res.metrics.values())}))]
    for title, table in res.tables.items():
        lines += ["", f"## {title}", "", _md_table(table)]
    lines += ["", "## What was run", "", "```yaml", yaml.safe_dump(res.record, sort_keys=False).strip(), "```"]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    if write_extra is not None:
        write_extra(out)

    clean = {k: (None if isinstance(v, float) and not np.isfinite(v) else v) for k, v in res.metrics.items()}
    runlog.append(settings, {
        "run_id": run_id, "time": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"), "kind": res.kind,
        "name": res.name, "test_no": res.test_no if res.kind != "holdout" else "", "headline": res.headline,
        "p_value": f"{res.p_value:.5f}", "bar": f"{res.bar:.5f}", "gates_passed": passed, "gates_total": total,
        "features": ";".join(res.features), "data_version": data_version, "code_hash": runlog.code_hash(),
        "feature_code": runlog.feature_code(res.features),
        "note": note, "metrics": json.dumps(clean, default=str),
    })
    if not quiet:
        print_summary(res, passed, total, out / "report.md")
    return run_id


# --- portfolio ------------------------------------------------------------------------------------
def _parse_vary(items: list[str] | None) -> list[dict]:
    import itertools

    if not items:
        return [{}]
    keys, values = [], []
    for item in items:
        k, _, v = item.partition("=")
        keys.append(k.strip())
        values.append([yaml.safe_load(x) for x in v.split(",")])
    return [dict(zip(keys, combo)) for combo in itertools.product(*values)]


def _risk_md(sim) -> list[str]:
    from analyst.portfolio import money

    r = sim.risk_now
    lines = ["", "## Risk now (last day of the test)", "",
             f"- **Exposure:** {r['invested']:.0%} invested, {r['positions']} positions "
             f"(about {r['effective_positions']:.1f} equal-sized), largest {r['largest']:.1%}, "
             f"biggest sector {r['top_sector']:.0%}, leveraged/inverse {r['leveraged']:.0%}",
             f"- **Market risk:** beta {r['beta']:.2f}, expected volatility {r['volatility']:.0%}/yr, "
             f"drawdown {r['drawdown']:.1%}"]
    if r["macro_dollars"]:
        lines.append("- **Macro sensitivity:** " + "; ".join(f"{k}: {money(v)}" for k, v in r["macro_dollars"].items()))
    lines.append("- **Alerts:** " + (" ".join(sim.alerts) if sim.alerts else "none"))
    if sim.breaches:
        lines += ["", "Days over each limit during the test: "
                  + ", ".join(f"{k} {v}" for k, v in sim.breaches.items())]
    lines += ["", "![Account value, drawdown and exposure](portfolio.png)"]
    return lines


def run_portfolio(settings: dict, path: str, vary: list[str] | None = None, note: str = "",
                  holdout: bool = False, force: bool = False, book_for: int | None = None,
                  offsets: int = 4) -> list[Result]:
    from analyst import portfolio
    from analyst.portfolio import money

    exp = load_experiment(path)
    if exp["type"] not in ("model", "score"):
        raise SystemExit("portfolio needs a model or score experiment (it trades on conviction scores).")
    if book_for is not None and (holdout or vary):
        raise SystemExit("--book-for logs one test's economics: no --holdout, no --vary.")
    if book_for is not None and not 0 < book_for <= runlog.tests_so_far(settings):
        raise SystemExit(f"--book-for {book_for}: no such test in the run log yet (log the G1 test first).")
    if holdout:
        looks = runlog.holdout_looks(settings)
        if looks and not force:
            print("The holdout has already been used; rerun with --force to accept another look.")
            return []
    panel, labels, hstart = _context(settings)
    print("Scoring every test day (walk-forward)...")
    pred = walk_forward(panel, labels, hstart, exp, holdout)
    variants = _parse_vary(vary)
    plan = portfolio.plan_overrides(exp)
    results = []
    for ov in variants:
        by_offset = None
        if book_for is not None and offsets > 1:  # R12-3: average staggered start days, logged as one book
            sim, by_offset = portfolio.staggered(panel, labels, pred, settings, {**plan, **ov}, offsets)
        else:
            sim = portfolio.simulate(panel, labels, pred, settings, {**plan, **ov})
        m = sim.metrics
        test_no = 0 if holdout else book_for or runlog.tests_so_far(settings) + 1
        bar = settings["gates"]["alpha"] if holdout else sidak_alpha(settings["gates"]["alpha"], test_no)
        gates = portfolio.gates(m, settings, bar, bool(exp.get("hypothesis")))
        label = ", ".join(f"{k}={v}" for k, v in ov.items())
        name = exp["name"] + (f" [{label}]" if label else "")
        headline = (f"{money(settings['portfolio']['starting_equity'])} became {money(m['final_equity'])} "
                    f"({m['start']} to {m['end']}): {m['cagr']:.1%}/yr vs market {m['bench_cagr']:.1%}; "
                    f"Sharpe {m['sharpe']:.2f} vs {m['bench_sharpe']:.2f}; worst drawdown "
                    f"{m['max_drawdown']:.1%} vs {m['bench_max_drawdown']:.1%}")
        if np.isfinite(m.get("spy_cagr", np.nan)):
            headline += f"; SPY buy and hold {m['spy_cagr']:.1%}/yr, Sharpe {m['spy_sharpe']:.2f}"
        tables = {"Benchmarks": portfolio.benchmark_table(m, settings["portfolio"]["starting_equity"])}
        if by_offset is not None:
            headline += (f"; average of {len(by_offset)} staggered start days (best {m['offset_cagr_best']:.1%}/yr, "
                         f"worst {m['offset_cagr_worst']:.1%}/yr)")
            tables["Each start day on its own"] = by_offset.round(4)
        if len(sim.holdings):
            tables["Holdings on the last day"] = sim.holdings.set_index("ticker")
        if len(sim.trades):
            tables["Last 15 trades"] = sim.trades.tail(15).set_index("date")
            exits = sim.trades[sim.trades["side"] == "sell"].groupby("reason")["pnl"].agg(["count", "sum", "mean"])
            tables["Exits by reason ($)"] = exits.round(0)
        res = Result("holdout" if holdout else "book" if book_for else "portfolio", name, headline, m["p"], bar, test_no, gates,
                     {k: v for k, v in m.items() if k != "regimes"}, tables, pred.attrs["features"],
                     {**exp, "portfolio_overrides": {**plan, **ov}, "portfolio_settings": sim.params})

        def write_extra(out, sim=sim):
            portfolio.charts(sim, out / "portfolio.png")
            sim.daily.to_csv(out / "daily.csv")
            sim.trades.to_csv(out / "trades.csv", index=False)
            sim.holdings.to_csv(out / "holdings.csv", index=False)

        run_id = finish(settings, res, panel.version, note, quiet=len(variants) > 1,
                        extra_md=_risk_md(sim), write_extra=write_extra)
        if holdout:
            runlog.record_look(settings, run_id, name)
        if len(variants) == 1:
            r = sim.risk_now
            print(f"Risk now: {r['invested']:.0%} invested in {r['positions']} positions, beta {r['beta']:.2f}, "
                  f"volatility {r['volatility']:.0%}/yr, drawdown {r['drawdown']:.1%}")
            for k, v in r["macro_dollars"].items():
                print(f"  if {k}: {money(v)}")
            for a in sim.alerts:
                print(f"  ALERT: {a}")
        results.append(res)

    if len(results) > 1:
        width = max(len(", ".join(f"{k}={v}" for k, v in ov.items())) for ov in variants)
        print(f"\n{'variant':<{width}} {'per yr':>7} {'market':>7} {'Sharpe':>7} {'max DD':>7} {'turnover':>9} "
              f"{'p':>7}  gates")
        for r, ov in zip(results, variants):
            m = r.metrics
            g = sum(1 for _, ok, _ in r.gates if ok)
            label = ", ".join(f"{k}={v}" for k, v in ov.items())
            print(f"{label:<{width}} {m['cagr']:>7.1%} {m['bench_cagr']:>7.1%} {m['sharpe']:>7.2f} "
                  f"{m['max_drawdown']:>7.1%} {m['turnover']:>8.1f}x {fmt_p(r.p_value):>7}  {g}/{len(r.gates)}")
        first = results[0].test_no
        if first:
            print(f"\nThose were tests #{first}-#{first + len(results) - 1}: every setting you try counts.")
    return results


def print_summary(res: Result, passed: int, total: int, report: Path) -> None:
    tag = "holdout" if res.kind == "holdout" else f"test #{res.test_no}"
    print(f"\n== {res.kind}: {res.name}  ({tag})")
    print(res.headline)
    print(f"Gates {passed}/{total}:")
    for label, ok, detail in res.gates:
        mark = "-" if ok is None else ("PASS" if ok else "fail")
        print(f"  {mark:>4}  {label}: {detail}")
    print(f"Report: {report}")


# --- commands -----------------------------------------------------------------------------------
def run(settings: dict, path: str, note: str = "") -> Result:
    exp = load_experiment(path)
    panel, labels, hstart = _context(settings)
    test_no = runlog.tests_so_far(settings) + 1
    runner = run_setup if exp["type"] == "setup" else run_model
    res = runner(panel, labels, hstart, exp, test_no)
    finish(settings, res, panel.version, note)
    return res


def holdout(settings: dict, path: str, force: bool = False, note: str = "") -> Result | None:
    looks = runlog.holdout_looks(settings)
    if looks and not force:
        print("The holdout has already been used:")
        for lk in looks:
            print(f"  {lk['time']}  {lk['name']}  ({lk['run_id']})")
        print("Every extra look makes it less trustworthy. Rerun with --force if you accept that; "
              "it will be recorded.")
        return None
    exp = load_experiment(path)
    panel, labels, hstart = _context(settings)
    runner = run_setup if exp["type"] == "setup" else run_model
    res = runner(panel, labels, hstart, exp, test_no=0, holdout=True)
    run_id = finish(settings, res, panel.version, note or ("forced extra look" if looks else ""))
    runlog.record_look(settings, run_id, exp["name"])
    return res


def screen(settings: dict, specs: list[str], note: str = "") -> list[Result]:
    panel, labels, hstart = _context(settings)
    results = []
    for spec in specs:
        try:
            res = run_screen(panel, labels, hstart, spec, runlog.tests_so_far(settings) + 1)
        except ValueError as e:
            print(f"\n{spec}: {e}")
            continue
        finish(settings, res, panel.version, note, quiet=len(specs) > 1)
        results.append(res)
        clear_memo()  # free this indicator before the next one
    if len(results) > 1:
        print(f"\n{'feature':<36} {'spread':>9} {'IC':>7} {'p':>8} {'bar':>8}  gates")
        for r in sorted(results, key=lambda r: r.p_value):
            g = sum(1 for _, ok, _ in r.gates if ok)
            print(f"{r.name:<36} {pct(r.metrics['spread']):>9} {r.metrics['ic']:>+7.3f} "
                  f"{fmt_p(r.p_value):>8} {r.bar:>8.4f}  {g}/{len(r.gates)}")
    return results


def _previous_result(settings: dict, exp: dict, data_version: str) -> Result | None:
    """The last logged run of this exact experiment on the same data and code, if any."""
    log = runlog.read(settings)
    if log.empty:
        return None
    feats = ";".join(parse_spec(f).id for f in exp["features"])
    same = log[(log["kind"] == "model") & (log["name"] == exp["name"]) & (log["features"] == feats)
               & (log["data_version"] == data_version) & (log["code_hash"] == runlog.code_hash())
               & (log["feature_code"] == runlog.feature_code(feats.split(";")))]
    if same.empty:
        return None
    row = same.iloc[-1]
    rec = json.loads(row["metrics"])
    metrics = {k: (np.nan if v is None else v) for k, v in rec.items()}
    gates = [("", True, "")] * int(row["gates_passed"]) + [("", False, "")] * int(row["gates_total"] - row["gates_passed"])
    return Result("model", f"{exp['name']} (from log)", row["headline"], float(row["p_value"]), float(row["bar"]),
                  int(row["test_no"]), gates, metrics, {}, feats.split(";"), exp)


def _sweep_worker(settings: dict, exp: dict, test_no: int) -> Result:
    panel, labels, hstart = _context(settings)
    return run_model(panel, labels, hstart, exp, test_no)


def sweep(settings: dict, base_path: str, candidates: list[str], note: str = "") -> list[Result]:
    from joblib import Parallel, delayed

    base = load_experiment(base_path)
    if base["type"] != "model":
        raise SystemExit("sweep works on model experiments.")
    have = {parse_spec(f).id for f in base["features"]}
    exps = [base]
    for cand in candidates:
        cid = parse_spec(cand).id
        if cid in have:
            print(f"Skipping {cid}: already in {base['name']}.")
            continue
        exps.append({**base, "name": f"{base['name']} + {cid}", "features": list(base["features"]) + [cand]})

    panel, labels, _ = _context(settings)
    previous = _previous_result(settings, base, panel.version)
    if previous is not None:
        print(f"Baseline unchanged since its last run; reusing that result instead of spending a test.")
        exps = exps[1:]
    print("Preparing features...")
    for spec in {parse_spec(f) for e in exps for f in e["features"]}:
        feature(panel, spec, verbose=True)
    first = runlog.tests_so_far(settings) + 1
    n_jobs = int(settings["backtest"]["n_jobs"])
    print(f"Running {len(exps)} backtests on {n_jobs} worker(s)...")
    results = Parallel(n_jobs=n_jobs)(delayed(_sweep_worker)(settings, e, first + i) for i, e in enumerate(exps))
    for res in results:
        finish(settings, res, panel.version, note, quiet=True)
    if previous is not None:
        results = [previous] + results

    b = results[0].metrics
    print(f"\n{'experiment':<44} {'picks':>8} {'vs base':>8} {'AUC':>6} {'calib':>6} {'p':>7}  gates")
    for r in results:
        m = r.metrics
        g = sum(1 for _, ok, _ in r.gates if ok)
        delta = "" if r is results[0] else pct(m["net_mean"] - b["net_mean"])
        print(f"{r.name[:44]:<44} {pct(m['net_mean']):>8} {delta:>8} {m['auc']:>6.3f} "
              f"{m['calibration_error'] * 100:>5.1f}p {fmt_p(r.p_value):>7}  {g}/{len(r.gates)}")
    n_new = len(results) - (previous is not None)
    span = f"test #{first}" if n_new == 1 else f"tests #{first}-#{first + n_new - 1}"
    print(f"\nThat was {span}. Details: `python -m analyst log`.")
    return results
