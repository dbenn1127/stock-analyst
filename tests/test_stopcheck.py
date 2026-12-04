"""Stop check: stopped-out trades are compared with holding to the planned exit, correctly timed."""
from __future__ import annotations

import numpy as np
import pandas as pd

from analyst.labels import compute_labels
from analyst.portfolio import simulate
from analyst.stopcheck import exits_table, stop_outcomes, summarize


def _one_signal(panel, ticker, signal_day, last_day):
    dates = panel.dates
    rows = [{"di": di, "ticker": ticker, "conviction": 95.0 if di == signal_day else 0.0, "ev": 0.01}
            for di in range(signal_day, last_day + 1)]
    return pd.DataFrame(rows).assign(date=lambda d: dates[d["di"]])


def _stopped_trade(panel, settings):
    """Find a stock whose tight stop fires inside the hold period."""
    labels = compute_labels(panel)
    for di in range(400, len(panel.dates) - 40, 7):
        for ticker in panel.universe.columns[panel.universe.iloc[di].to_numpy()][:10]:
            sim = simulate(panel, labels, _one_signal(panel, ticker, di, di + 30), settings,
                           {"stop_atr": 0.3, "extend_if_high": False})
            sells = sim.trades[sim.trades["side"] == "sell"]
            if len(sells) and sells.iloc[0]["reason"] == "stop":
                return ticker, di, sim
    raise AssertionError("no stop-out found in the synthetic sample")


def test_held_price_is_the_open_after_the_planned_period(panel, settings):
    ticker, di, sim = _stopped_trade(panel, settings)
    hold = int(settings["labels"]["horizon"])
    out = stop_outcomes(panel, sim.trades, hold + 1)
    assert len(out) == 1
    row = out.iloc[0]
    entry_di = di + 1
    planned = entry_di + hold + 1
    assert pd.Timestamp(row["entry_date"]) == panel.dates[entry_di]
    if row["how"] == "held":
        assert pd.Timestamp(row["held_exit"]) == panel.dates[planned]
        assert np.isclose(row["held_price"], panel.open[ticker].iloc[planned], rtol=1e-4)
    sell = sim.trades[sim.trades["side"] == "sell"].iloc[0]
    assert np.isclose(row["stop_price"], sell["price"], rtol=1e-6)
    assert np.isclose(row["difference"], (row["held_price"] - row["stop_price"]) / row["entry"], rtol=1e-3)


def test_no_stopouts_means_nothing_to_compare(panel, settings):
    labels = compute_labels(panel)
    ticker = panel.universe.iloc[600].idxmax()
    sim = simulate(panel, labels, _one_signal(panel, ticker, 600, 630), settings, {"stop_atr": 50})
    out = stop_outcomes(panel, sim.trades, int(settings["labels"]["horizon"]) + 1)
    assert out.empty and summarize(out, 10) == {"stopouts": 0}
    assert "hold period over" in exits_table(sim.trades).index


def test_verdict_uses_the_market_adjusted_range():
    from analyst.stopcheck import verdict
    m = {"stopouts": 100, "lo": 0.001, "hi": 0.006, "lo_vs_market": -0.001, "hi_vs_market": 0.004}
    assert verdict(m).startswith("Can't tell")
    m.update(lo_vs_market=0.0005)
    assert "costing money" in verdict(m)


def test_swap_values_add_up(panel, settings):
    from analyst import runlog
    from analyst.diagnostics import swap_outcomes
    from analyst.experiments import load_experiment, walk_forward
    import tempfile, pathlib
    labels = compute_labels(panel)
    path = pathlib.Path(tempfile.mkdtemp()) / "e.yaml"
    path.write_text("name: p\ntype: model\nfeatures: ['ret:window=5@rank', 'atr_pct@rank']\n")
    pred = walk_forward(panel, labels, runlog.holdout_start(settings, panel.dates), load_experiment(path))
    sim = simulate(panel, labels, pred, settings, {"max_positions": 5})
    out = swap_outcomes(panel, labels, sim.trades, int(settings["labels"]["horizon"]))
    assert len(out) > 0
    ok = out.dropna()
    assert np.allclose(ok["swap_value"], ok["bought"] - ok["sold"] - ok["round_trip"])
    assert np.allclose(ok["selection_value"], ok["kept"] - ok["sold"])
    assert not (ok["best"] & ok["worst"]).all()


def test_decay_at_the_horizon_matches_the_labels(panel, settings):
    from analyst.diagnostics import decay_curve
    labels = compute_labels(panel)
    h = labels.horizon
    di = 500
    tj = np.flatnonzero(panel.universe.iloc[di].to_numpy() & np.isfinite(labels.excess.iloc[di].to_numpy()))[:10]
    picks = pd.DataFrame({"di": [di] * len(tj), "tj": tj, "cost": [0.002] * len(tj)})
    curve = decay_curve(panel, labels, picks, days=h)
    assert np.isclose(curve.loc[h, "gross"], labels.excess.to_numpy()[di, tj].mean(), atol=1e-5)
    assert np.isclose(curve.loc[h, "net"], curve.loc[h, "gross"] - 0.002, atol=1e-6)
