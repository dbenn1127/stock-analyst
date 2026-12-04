"""Live scoring and the prediction log.

`score_latest` trains the chosen experiment on every day that has a known outcome and
scores the most recent day. `log_predictions` writes that day's scores once and never
overwrites them, so the scorecard and the paper portfolio are graded on what the system
actually said at the time.

Each version of an experiment (its features, model and horizon) gets its own folder, so
editing an experiment starts a fresh track record instead of mixing two models' picks.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from analyst import runlog, store
from analyst.backtest import Dataset, build_dataset, fit_predict
from analyst.conviction import tiers
from analyst.data.panel import as_array
from analyst.features import feature
from analyst.indicators import parse_spec

DISPLAY = ["ret:window=20", "atr_pct"]  # shown next to each pick for context


def score_latest(panel, labels, exp: dict) -> pd.DataFrame:
    s = panel.settings
    h = labels.horizon
    specs = [parse_spec(f) for f in exp["features"]]
    model = exp.get("model") or {}
    kind, params, target = model.get("kind", "linear"), model.get("params") or {}, model.get("target", "excess")
    n = len(panel.dates)
    d = n - 1
    has_label = pd.Series(np.arange(n) + h < n, index=panel.dates)
    train = build_dataset(panel, specs, labels, has_label)

    members = np.flatnonzero(panel.universe.iloc[d].to_numpy())
    shape = panel.close.shape
    X = pd.DataFrame({sp.id: as_array(feature(panel, sp), shape)[d, members] for sp in specs})
    cost = labels.cost.to_numpy()[d, members]
    ok = np.isfinite(cost)
    members, X, cost = members[ok], X[ok].reset_index(drop=True), cost[ok]
    today = Dataset(X=X, date=np.repeat(panel.dates.to_numpy()[d], len(members)),
                    di=np.full(len(members), d, dtype=np.int32), tj=members.astype(np.int32),
                    excess=np.full(len(members), np.nan, dtype="float32"), cost=cost,
                    names=panel.tickers.to_numpy())
    out = fit_predict(train, today, kind, params, s, h, target)
    del train

    price = (panel.close_raw if panel.close_raw is not None else panel.close).iloc[d, members].to_numpy()
    df = pd.DataFrame({
        "date": panel.dates[d], "di": d, "tj": members, "ticker": panel.tickers[members], "price": price,
        "score": out["score"], "prob": out["prob"], "ev": out["ev"], "agreement": out["agreement"],
        "uncertainty": out["uncertainty"], "conviction": out["conviction"], "base_rate": out["base_rate"],
        "cost": cost,
    })
    df["tier"] = tiers(df["conviction"].to_numpy(), s)
    df.attrs.update({"experiment": exp["name"], "features": [sp.id for sp in specs], "kind": kind,
                     "target": target, "version": version(exp, h)})
    return enrich(df.sort_values(["conviction", "ev"], ascending=False).reset_index(drop=True), panel,
                  [sp.id for sp in specs])


def enrich(df: pd.DataFrame, panel, features: list[str]) -> pd.DataFrame:
    """Add names, sectors and the feature values behind each score, for display."""
    a = panel.assets.reindex(df["ticker"].astype(str))
    df = df.assign(name=a["name"].to_numpy(), type=a["type"].to_numpy(), sector=a["sector"].to_numpy(),
                   leveraged=(a["leveraged"] | a["inverse"]).to_numpy())
    di, tj = df["di"].to_numpy(), df["tj"].to_numpy()
    shape = panel.close.shape
    for name in list(features) + DISPLAY:
        key = ("f:" if name in features else "x:") + name
        if key not in df.columns:
            df[key] = as_array(feature(panel, name), shape)[di, tj]
    return df


# Bump when the scoring rules change (how scores turn into probabilities and conviction), so the
# paper track record starts fresh instead of mixing two rules.
#   2: the conviction bar compares probabilities with the calibration window's base rate
SCORING_RULES = 2


def version(exp: dict, horizon: int) -> str:
    """Short id for what makes two runs of an experiment the same model."""
    model = exp.get("model") or {}
    parts = [sorted(exp.get("features", [])), model.get("kind", "linear"), model.get("target", "excess"),
             model.get("params") or {}, horizon]
    if SCORING_RULES > 1:  # rule 1 keeps its original ids, so earlier logs stay readable
        parts.append(f"scoring-{SCORING_RULES}")
    return store.stable_hash(*parts)[:8]


# --- the write-once log ------------------------------------------------------------------
def log_dir(settings: dict, name: str, ver: str) -> Path:
    return Path(settings["data_dir"]) / "paper" / f"{name}-{ver}"


def logged_day(settings: dict, name: str, ver: str, date) -> pd.DataFrame | None:
    """The scores already logged for this day, if any."""
    return store.load(log_dir(settings, name, ver) / str(pd.Timestamp(date).date()))


def log_predictions(settings: dict, scores: pd.DataFrame, force: bool = False,
                    replay: bool = False) -> tuple[Path, bool]:
    """Save the day's scores once. Returns (path, written). An existing day is left alone.
    `replay` marks a day scored after the fact (brief --as-of) rather than on the evening itself."""
    day = str(pd.Timestamp(scores["date"].iloc[0]).date())
    folder = log_dir(settings, scores.attrs["experiment"], scores.attrs["version"])
    folder.mkdir(parents=True, exist_ok=True)
    stem = folder / day
    if store.exists(stem) and not force:
        return stem, False
    keep = [c for c in scores.columns if c in ("date", "ticker", "score", "prob", "ev", "agreement",
                                                 "uncertainty", "conviction", "tier", "base_rate", "cost", "price")]
    store.save(scores[keep].assign(tier=scores["tier"].astype(str)).reset_index(drop=True), stem)
    meta = {k: scores.attrs.get(k) for k in ("experiment", "version", "features", "kind", "target")}
    meta["code_hash"] = runlog.code_hash()
    meta["written_at"] = pd.Timestamp.now().isoformat(timespec="seconds")
    meta["replay"] = bool(replay)
    (folder / f"{day}.json").write_text(json.dumps(meta, indent=2))
    return stem, True


def load_log(settings: dict, panel, name: str, ver: str) -> pd.DataFrame:
    """Every logged prediction for this experiment version, with date and ticker positions in the panel."""
    files = store.data_files(log_dir(settings, name, ver))
    if not files:
        return pd.DataFrame()
    frames = []
    for p in files:
        meta = p.with_suffix(".json")
        replay = bool(json.loads(meta.read_text()).get("replay")) if meta.exists() else False
        frames.append(store.load(p.with_suffix("")).assign(replay=replay))
    df = pd.concat(frames, ignore_index=True)
    df["date"] = pd.to_datetime(df["date"])
    df["di"] = panel.dates.get_indexer(pd.DatetimeIndex(df["date"]))
    df["tj"] = panel.tickers.get_indexer(df["ticker"].astype(str))
    return df[(df["di"] >= 0) & (df["tj"] >= 0)].reset_index(drop=True)


def scorecard(log: pd.DataFrame, panel, labels) -> dict:
    """Grade every logged prediction whose holding period has ended."""
    if log.empty:
        return {"graded_days": 0}
    ex = labels.excess.to_numpy()[log["di"].to_numpy(), log["tj"].to_numpy()]
    g = log.assign(realized=ex - log["cost"].to_numpy()).dropna(subset=["realized"])
    if g.empty:
        return {"graded_days": 0, "logged_days": int(log["date"].nunique())}
    by_tier = (g.groupby("tier")["realized"].agg(["count", "mean"])
               .reindex(["High", "Medium", "None"]).dropna(how="all"))
    win = g["realized"] + g["cost"] > 0
    g = g.assign(win=win, bin=pd.cut(g["prob"], [0, 0.45, 0.5, 0.55, 0.6, 1.0]))
    calib = g.groupby("bin", observed=True).agg(predicted=("prob", "mean"), actual=("win", "mean"),
                                                n=("win", "size"))
    return {"graded_days": int(g["date"].nunique()), "logged_days": int(log["date"].nunique()),
            "replayed_days": int(log.loc[log["replay"], "date"].nunique()) if "replay" in log else 0,
            "by_tier": by_tier, "calibration": calib, "rows": int(len(g))}
