from __future__ import annotations

import numpy as np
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
    last = panel.close.apply(lambda s: s.last_valid_index())
    gone = last[last < panel.dates[-30]]
    assert len(gone), "synthetic data should contain delistings"
    t, end = gone.index[0], gone.iloc[0]
    i = panel.dates.get_loc(end) - 3  # signal 3 days before the stock disappears
    expected = panel.close[t].loc[end] / panel.open[t].iloc[i + 1] - 1
    assert np.isclose(L.fwd[t].iloc[i], expected), "exit should be the last traded price"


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
