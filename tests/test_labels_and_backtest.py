from __future__ import annotations

import numpy as np
import pytest
import pandas as pd

from analyst import experiments, runlog
from analyst.backtest import date_windows, folds
from analyst.labels import compute_labels


def test_label_enters_next_open_and_exits_after_horizon(panel):
    L = compute_labels(panel)
    h = L.horizon
    t = panel.tickers[0]
    i = 400
    expected = panel.close[t].ffill().iloc[i + h] / panel.open[t].iloc[i + 1] - 1
    if np.isfinite(panel.close[t].iloc[i]):
        assert np.isclose(L.fwd[t].iloc[i], expected)


def test_delisted_stocks_keep_their_final_loss(panel):
    L = compute_labels(panel)
    d = panel.delisting
    pen = panel.settings["delisting"]["penalty"]
    checked = set()
    for t in d.index[d["gone"]]:
        end = int(d.loc[t, "last"])
        i = end - 3  # signal 3 days before the stock disappears
        if i < 300:
            continue
        keep = 1 - pen if d.loc[t, "distress"] else 1.0
        expected = panel.close[t].iloc[end] * keep / panel.open[t].iloc[i + 1] - 1
        assert np.isclose(L.fwd[t].iloc[i], expected, rtol=1e-5), t
        checked.add(bool(d.loc[t, "distress"]))
    assert checked == {True, False}, "sample should hold both buyouts and collapses"


def test_distress_flags_collapses_not_buyouts(panel):
    d = panel.delisting
    gone = d[d["gone"]]
    assert len(gone)
    for t, row in gone.iterrows():
        end = int(row["last"])
        drop = panel.close[t].iloc[end] / panel.close[t].iloc[max(0, end - 60)] - 1
        assert row["distress"] == bool(drop < -0.5 or panel.close[t].iloc[end] < 1.0), t


def test_excess_is_zero_on_average_for_the_benchmark(panel):
    L = compute_labels(panel)
    daily = L.excess.where(panel.benchmark_members).mean(axis=1).dropna()
    assert np.allclose(daily, 0, atol=1e-6)  # float32 storage


def test_walk_forward_is_purged(panel, settings):
    L = compute_labels(panel)
    hstart = runlog.holdout_start(settings, panel.dates)
    dev, hold = date_windows(panel, L, hstart)
    dev_dates = panel.dates[dev.to_numpy()]
    n = 0
    for train, test in folds(dev_dates, panel.dates, L.horizon, 2):
        gap = panel.dates.get_loc(test[0]) - panel.dates.get_loc(train[-1])
        assert gap > L.horizon, "training labels must end before the test year starts"
        n += 1
    assert n >= 1
    # no development label may reach into the holdout
    last_dev = panel.dates.get_loc(dev_dates[-1])
    assert panel.dates[last_dev + L.horizon] < hstart
    assert not (dev & hold).any()


def test_runs_are_logged_and_holdout_is_guarded(settings, tmp_path):
    exp = tmp_path / "exp.yaml"
    exp.write_text("name: t\ntype: model\nhypothesis: test\nfeatures: ['ret:window=5@rank', 'ret:window=60@rank']\n")
    before = runlog.tests_so_far(settings)
    res = experiments.run(settings, str(exp))
    assert res.test_no == before + 1
    assert runlog.tests_so_far(settings) == before + 1
    assert experiments.holdout(settings, str(exp)) is not None
    assert experiments.holdout(settings, str(exp)) is None  # second look refused
    log = runlog.read(settings)
    assert {"model", "holdout"} <= set(log["kind"])


def test_screen_and_setup_run(settings, tmp_path):
    out = experiments.screen(settings, ["rsi@rank"])
    assert out and np.isfinite(out[0].metrics["ic"])
    setup = tmp_path / "setup.yaml"
    setup.write_text("name: s\ntype: setup\nconditions:\n  - {feature: 'ret:window=5@rank', op: '<', value: 0.2}\n")
    res = experiments.run(settings, str(setup))
    assert res.metrics["matches"] > 0


def test_thin_days_are_left_out():
    from analyst.data.panel import _drop_thin_days

    idx = pd.bdate_range("2024-01-01", periods=60)
    close = pd.DataFrame(1.0, index=idx, columns=[f"T{i}" for i in range(100)])
    vol = close * 1000
    close.iloc[30, 6:] = np.nan   # a holiday where 6 tickers carry stray prices
    close.iloc[-1, 6:] = np.nan   # a last day downloaded before it was finished
    out = _drop_thin_days({"close": close, "volume": vol}, verbose=False)
    assert idx[30] not in out["close"].index and out["close"].index[-1] == idx[-2]
    assert len(out["close"]) == 58


def test_one_missing_day_does_not_empty_the_universe(panel):
    import copy

    from analyst.data.panel import Panel

    fields = {f: getattr(panel, f).copy() for f in ("open", "high", "low", "close", "volume")}
    day = panel.dates[800]
    for f in fields:
        fields[f].loc[day, fields[f].columns[5:]] = np.nan  # most stocks missing for one day
    hurt = Panel(copy.deepcopy(panel.settings), fields, panel.macro, panel.version + "-gap", panel.assets)
    after = panel.dates[805]
    assert hurt.universe.loc[after].sum() >= 0.9 * panel.universe.loc[after].sum()


def test_liquidity_thirds_split_each_day_evenly(panel):
    from analyst.experiments import liquidity_third
    di = 700
    tj = np.flatnonzero(panel.universe.iloc[di].to_numpy())
    third = liquidity_third(panel, np.full(len(tj), di), tj)
    counts = np.bincount(third.astype(int), minlength=4)[1:]
    assert counts.sum() == len(tj) and counts.max() - counts.min() <= 1
    adv = panel.avg_dollar_volume.iloc[di].to_numpy()[tj]
    assert adv[third == 3].min() > adv[third == 1].max()


def test_conviction_base_rate_comes_from_the_calibration_window(panel, settings, tmp_path):
    exp_path = tmp_path / "e.yaml"
    exp_path.write_text("name: b\ntype: model\nfeatures: ['ret:window=5@rank', 'atr_pct@rank']\n")
    labels = compute_labels(panel)
    pred = experiments.walk_forward(panel, labels, runlog.holdout_start(settings, panel.dates),
                                    experiments.load_experiment(exp_path))
    folds_info = pred.attrs["folds"]
    assert folds_info and all({"cal_auc", "cal_levels", "cal_base_rate", "flat_or_inverted"} <= set(f) for f in folds_info)
    for f in folds_info:
        rows = pred[pd.DatetimeIndex(pred["date"]).year == int(f["test"])]
        assert np.allclose(rows["base_rate"].to_numpy(), f["cal_base_rate"])


def test_book_for_logs_economics_without_a_new_test(settings, tmp_path):
    exp = tmp_path / "score.yaml"
    exp.write_text("name: sc\ntype: score\nfeature: 'ret:window=20'\nplan: {buy_rank: 10, rebalance_days: 10}\n")
    res = experiments.run(settings, str(exp))
    before = runlog.tests_so_far(settings)
    assert res.test_no == before
    out = experiments.run_portfolio(settings, str(exp), book_for=res.test_no)
    assert out[0].kind == "book" and out[0].test_no == res.test_no
    assert out[0].metrics["offsets"] == [0, 2, 5, 8]  # R12-3: four start days across a 10-day cycle
    assert out[0].metrics["offset_cagr_worst"] <= out[0].metrics["cagr"] <= out[0].metrics["offset_cagr_best"] + 0.01
    assert "Each start day on its own" in out[0].tables
    assert runlog.tests_so_far(settings) == before
    with pytest.raises(SystemExit):
        experiments.run_portfolio(settings, str(exp), book_for=before + 5)
