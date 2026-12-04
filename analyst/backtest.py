"""Walk-forward backtesting with purging.

Each test year is predicted by a model trained only on earlier data, with a gap of
`horizon` trading days between the last training label and the first test day, so
no training label overlaps the test period. The most recent years are a locked
holdout that `run` never touches.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.neural_network import MLPClassifier, MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from analyst.data.panel import as_array
from analyst.features import feature
from analyst.indicators import FeatureSpec


@dataclass
class Dataset:
    """One row per stock per day in the universe. Tickers are kept as positions into
    `names` (shared, never copied) to save memory on millions of rows."""
    X: pd.DataFrame
    date: np.ndarray      # datetime64
    di: np.ndarray        # position of the date in panel.dates (fast selection)
    tj: np.ndarray        # position of the ticker in panel.tickers
    excess: np.ndarray
    cost: np.ndarray
    names: np.ndarray = None

    @property
    def ticker(self) -> np.ndarray:
        return self.names[self.tj]

    def __len__(self) -> int:
        return len(self.date)

    def subset(self, mask: np.ndarray) -> "Dataset":
        return Dataset(self.X[mask].reset_index(drop=True), self.date[mask], self.di[mask],
                       self.tj[mask], self.excess[mask], self.cost[mask], self.names)

    def on_dates(self, positions: np.ndarray, n_dates: int) -> "Dataset":
        """Rows whose date position is in `positions`."""
        lookup = np.zeros(n_dates + 1, dtype=bool)
        lookup[np.asarray(positions, dtype=int)] = True
        return self.subset(lookup[self.di])

    def unique_di(self) -> np.ndarray:
        di = self.di  # rows are stored in date order
        return di[np.r_[True, np.diff(di) != 0]] if len(di) else di


def date_windows(panel, labels, holdout_start: pd.Timestamp) -> tuple[pd.Series, pd.Series]:
    """Development dates (label window ends before the holdout) and holdout dates."""
    dates = panel.dates
    h = labels.horizon
    exit_pos = np.arange(len(dates)) + h
    exit_date = pd.Series(dates[np.minimum(exit_pos, len(dates) - 1)], index=dates)
    has_label = pd.Series(exit_pos < len(dates), index=dates)
    dev = has_label & (exit_date < holdout_start)
    hold = has_label & (pd.Series(dates, index=dates) >= holdout_start)
    return dev, hold


def build_dataset(panel, specs: list[FeatureSpec], labels, date_mask: pd.Series) -> Dataset:
    shape = panel.close.shape
    rows = (panel.universe.to_numpy()
            & date_mask.reindex(panel.dates, fill_value=False).to_numpy()[:, None]
            & np.isfinite(labels.excess.to_numpy())
            & np.isfinite(labels.cost.to_numpy()))
    ii, jj = np.nonzero(rows)
    del rows
    cols = {spec.id: as_array(feature(panel, spec), shape)[ii, jj] for spec in specs}
    return Dataset(
        X=pd.DataFrame(cols),
        date=panel.dates.to_numpy()[ii],
        di=ii.astype(np.int32),
        tj=jj.astype(np.int32),
        excess=labels.excess.to_numpy()[ii, jj],
        cost=labels.cost.to_numpy()[ii, jj],
        names=panel.tickers.to_numpy(),
    )


def folds(dev_dates: pd.DatetimeIndex, all_dates: pd.DatetimeIndex, horizon: int, first_after_years: int):
    """Yield (train_dates, test_dates) per calendar test year, purged by `horizon` days."""
    first_year = dev_dates[0].year + first_after_years
    for year in sorted(set(dev_dates.year)):
        if year < first_year:
            continue
        test = dev_dates[dev_dates.year == year]
        start_pos = all_dates.searchsorted(test[0])
        cutoff = all_dates[max(0, start_pos - horizon)]
        train = dev_dates[dev_dates < cutoff]
        if len(train) > 250:
            yield train, test


def make_model(kind: str, params: dict | None = None, target: str = "excess"):
    """`target: excess` learns the size of the move (ranks by expected value);
    `target: win` learns only whether the stock beats the market."""
    params = dict(params or {})
    regress = target == "excess"
    if kind == "hgb":
        base = dict(max_iter=150, learning_rate=0.05, max_leaf_nodes=8, min_samples_leaf=1000,
                    l2_regularization=1.0, early_stopping=False, random_state=0)
        cls = HistGradientBoostingRegressor if regress else HistGradientBoostingClassifier
        return cls(**{**base, **params})
    if kind in ("linear", "logistic"):  # ridge regression for excess, logistic regression for win
        last = Ridge(alpha=params.get("alpha", 1.0)) if regress else LogisticRegression(C=params.get("C", 1.0), max_iter=1000)
        return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), last)
    if kind == "mlp":  # a small neural network
        base = dict(hidden_layer_sizes=(32, 16), alpha=1e-3, learning_rate_init=1e-3, max_iter=60,
                    early_stopping=True, n_iter_no_change=5, random_state=0)
        base.update({k: tuple(v) if k == "hidden_layer_sizes" else v for k, v in params.items()})
        net = MLPRegressor(**base) if regress else MLPClassifier(**base)
        return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), net)
    if kind == "lightgbm":
        import lightgbm  # optional dependency
        base = dict(n_estimators=300, learning_rate=0.03, num_leaves=8, min_child_samples=1000, verbose=-1)
        cls = lightgbm.LGBMRegressor if regress else lightgbm.LGBMClassifier
        return cls(**{**base, **params})
    raise ValueError(f"Unknown model kind '{kind}'. Use linear, hgb, mlp or lightgbm.")


def fit_predict(train: Dataset, test: Dataset, kind: str, params: dict, settings: dict,
                horizon: int, target: str = "excess", seed: int = 0) -> dict:
    """Fit on the early part of the training window, calibrate on the late part (purged),
    and score the test rows: model score, calibrated probability of beating the market,
    expected value after costs, and conviction."""
    from analyst import conviction

    cfg = settings["backtest"]
    train_dates = train.unique_di()
    n_all = int(train.di.max()) + 1
    stride = max(1, int(cfg["train_date_stride"]))
    n_cal = max(20, int(len(train_dates) * float(cfg["calibration_fraction"])))
    cal_dates = train_dates[-n_cal:]
    fit_dates = train_dates[: max(0, len(train_dates) - n_cal - horizon)][::stride]
    fit = train.on_dates(fit_dates, n_all)
    cal = train.on_dates(cal_dates, n_all)
    limit = int(cfg["max_train_rows"])
    if kind == "mlp":
        limit = min(limit, 150_000)  # neural networks are slow; more rows rarely help here
    if len(fit) > limit:
        keep = np.random.default_rng(seed).choice(len(fit), limit, replace=False)
        fit = fit.subset(np.isin(np.arange(len(fit)), keep))
    model = make_model(kind, params, target)
    if target == "excess":
        lo, hi = np.quantile(fit.excess, [0.01, 0.99])  # tame outliers so a few huge moves don't dominate
        model.fit(fit.X, np.clip(fit.excess, lo, hi))
        predict = model.predict
    else:
        model.fit(fit.X, fit.excess > 0)
        predict = lambda X: model.predict_proba(X)[:, 1]  # noqa: E731
    cal_score = predict(cal.X)
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
    iso.fit(cal_score, cal.excess > 0)
    score = predict(test.X)
    prob = iso.predict(score)
    base_rate = float((fit.excess > 0).mean())  # sizes win-only expected values (unchanged)
    cal_win = cal.excess > 0
    # The "better than the base rate" test compares calibrated probabilities with the win rate of the
    # same window they were calibrated on, so both sides come from one period.
    cal_base_rate = float(cal_win.mean())
    levels = int(len(np.unique(iso.predict(cal_score))))
    try:
        from sklearn.metrics import roc_auc_score
        cal_auc = float(roc_auc_score(cal_win, cal_score)) if 0 < cal_win.mean() < 1 else np.nan
    except ValueError:
        cal_auc = np.nan
    fold = {"cal_from": str(pd.Timestamp(cal.date.min()).date()) if len(cal) else "",
            "cal_to": str(pd.Timestamp(cal.date.max()).date()) if len(cal) else "",
            "cal_auc": cal_auc, "cal_levels": levels, "cal_base_rate": cal_base_rate, "fit_base_rate": base_rate,
            "flat_or_inverted": bool((np.isfinite(cal_auc) and cal_auc <= 0.5) or levels <= 2)}

    def expected_value(s, p, cost):
        if target == "excess":
            return s - cost
        return (p - base_rate) * float(np.mean(np.abs(fit.excess))) - cost  # rough size for win-only models

    ev = expected_value(score, prob, test.cost)
    cal_ev = expected_value(cal_score, iso.predict(cal_score), cal.cost)
    c = settings["conviction"]
    (agree, unc), (_, cal_unc) = conviction.side_model(fit, [test, cal], n_bags=int(c["bags"]), seed=seed)
    positive = cal_ev > 0  # anchor against the ideas that would have qualified
    conv = conviction.score(ev, prob, cal_base_rate, agree, unc, np.sort(cal_ev[positive]),
                            np.sort(cal_unc[positive]), settings)
    return {"score": score, "prob": prob, "ev": ev, "agreement": agree, "uncertainty": unc,
            "conviction": conv, "base_rate": cal_base_rate, "fold": fold}
