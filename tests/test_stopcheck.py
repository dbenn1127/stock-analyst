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
    out = stop_outcomes(panel, sim.trades, hold)
    assert len(out) == 1
    row = out.iloc[0]
    entry_di = di + 1
    planned = entry_di + hold + 1
    assert pd.Timestamp(row["entry_date"]) == panel.dates[entry_di]
    if row["how"] == "held to plan":
        assert pd.Timestamp(row["planned_exit"]) == panel.dates[planned]
        assert np.isclose(row["held_price"], panel.open[ticker].iloc[planned], rtol=1e-4)
    sell = sim.trades[sim.trades["side"] == "sell"].iloc[0]
    assert np.isclose(row["stop_price"], sell["price"], rtol=1e-6)
    assert np.isclose(row["difference"], (row["held_price"] - row["stop_price"]) / row["entry"], rtol=1e-3)


def test_no_stopouts_means_nothing_to_compare(panel, settings):
    labels = compute_labels(panel)
    ticker = panel.universe.iloc[600].idxmax()
    sim = simulate(panel, labels, _one_signal(panel, ticker, 600, 630), settings, {"stop_atr": 50})
    out = stop_outcomes(panel, sim.trades, int(settings["labels"]["horizon"]))
    assert out.empty and summarize(out, 10) == {"stopouts": 0}
    assert "hold period over" in exits_table(sim.trades).index
