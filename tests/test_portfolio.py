"""Portfolio simulator: fills at the next open, respects caps and cash, sells delisted stocks."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from analyst import runlog
from analyst.experiments import load_experiment, walk_forward
from analyst.labels import compute_labels
from analyst.portfolio import simulate


@pytest.fixture(scope="module")
def pred(panel, settings, tmp_path_factory):
    exp = tmp_path_factory.mktemp("exp") / "e.yaml"
    exp.write_text("name: p\ntype: model\nfeatures: ['ret:window=5@rank', 'ret:window=60@rank', 'atr_pct@rank']\n")
    labels = compute_labels(panel)
    return walk_forward(panel, labels, runlog.holdout_start(settings, panel.dates), load_experiment(exp))


def _hand_made(panel, ticker, signal_day, last_day):
    """One strong signal for `ticker` on `signal_day`, nothing else, scored through `last_day`."""
    dates = panel.dates
    rows = [{"di": di, "ticker": ticker, "conviction": 95.0 if di == signal_day else 0.0, "ev": 0.01}
            for di in range(signal_day, last_day + 1)]
    return pd.DataFrame(rows).assign(date=lambda d: dates[d["di"]])


def test_buys_fill_at_the_next_open(panel, settings):
    labels = compute_labels(panel)
    ticker = panel.universe.iloc[600].idxmax()  # any stock in the universe that day
    sim = simulate(panel, labels, _hand_made(panel, ticker, 600, 630), settings, {"stop_atr": 50})
    buy = sim.trades[sim.trades["side"] == "buy"].iloc[0]
    assert buy["date"] == panel.dates[601]
    assert np.isclose(buy["price"], panel.open[ticker].iloc[601], rtol=1e-6)
    sell = sim.trades[sim.trades["side"] == "sell"].iloc[0]
    assert sell["reason"] == "hold period over"


def test_delisted_holdings_are_sold_at_the_last_price(panel, settings):
    labels = compute_labels(panel)
    last = panel.close.apply(lambda s: s.last_valid_index())
    gone = last[(last < panel.dates[-30]) & (last > panel.dates[400])]
    for ticker, end in gone.items():
        end_di = panel.dates.get_loc(end)
        signal = end_di - 4
        if panel.universe[ticker].iloc[signal]:
            break
    else:
        pytest.skip("no delisting inside the universe in this sample")
    sim = simulate(panel, labels, _hand_made(panel, ticker, signal, end_di + 5), settings,
                   {"stop_atr": 50, "hold_days": 30})
    sells = sim.trades[sim.trades["side"] == "sell"]
    assert len(sells) == 1 and sells.iloc[0]["reason"].startswith("delisted")
    keep = 1 - settings["delisting"]["penalty"] if panel.delisting.loc[ticker, "distress"] else 1.0
    assert np.isclose(sells.iloc[0]["price"], panel.close[ticker].loc[end] * keep, rtol=1e-4)


def test_caps_and_cash_hold(panel, settings, pred):
    labels = compute_labels(panel)
    sim = simulate(panel, labels, pred, settings, {"max_position_pct": 0.05, "max_positions": 10})
    assert (sim.daily["cash"] >= -1e-6).all(), "cash must never go negative"
    buys = sim.trades[sim.trades["side"] == "buy"].merge(
        sim.daily["equity"].shift(1).rename("prev_equity"), left_on="date", right_index=True)
    assert (buys["value"] <= 0.05 * buys["prev_equity"] * 1.10).all(), "entry size must respect the cap"
    assert sim.daily["positions"].max() <= 10


def test_more_positions_means_smaller_slots(panel, settings, pred):
    labels = compute_labels(panel)
    few = simulate(panel, labels, pred, settings, {"max_positions": 5})
    many = simulate(panel, labels, pred, settings, {"max_positions": 15})
    avg = lambda s: s.trades.loc[s.trades["side"] == "buy", "value"].mean()  # noqa: E731
    assert avg(few) > avg(many)


def test_plan_block_sets_exit_rules():
    from analyst.portfolio import plan_overrides
    assert plan_overrides({"plan": {"stop": {"kind": "none"}, "hold_rank": 60}}) == {"stop_atr": None, "hold_rank": 60}
    assert plan_overrides({"plan": {"stop": {"kind": "atr", "atr": 4}}}) == {"stop_atr": 4.0}
    assert plan_overrides({}) == {}
    with pytest.raises(SystemExit):
        plan_overrides({"name": "x", "plan": {"stopp": 3}})


def test_no_stop_means_no_stop_exits(panel, settings, pred):
    labels = compute_labels(panel)
    sim = simulate(panel, labels, pred, settings, {"stop_atr": None})
    assert (sim.trades["reason"] != "stop").all()
    tight = simulate(panel, labels, pred, settings, {"stop_atr": 0.5})
    assert (tight.trades["reason"] == "stop").any()


def test_hold_rank_cuts_swaps(panel, settings, pred):
    labels = compute_labels(panel)
    count = lambda sim: int((sim.trades["reason"] == "swapped out").sum())  # noqa: E731
    base = simulate(panel, labels, pred, settings, {"max_positions": 5})
    gap = simulate(panel, labels, pred, settings, {"max_positions": 5, "hold_rank": 15})
    assert count(gap) < count(base)


def test_crash_only_stop_fires_only_in_stress(panel, settings, pred):
    from analyst.portfolio import plan_overrides
    labels = compute_labels(panel)
    ov = plan_overrides({"plan": {"stop": {"kind": "atr", "atr": 0.5, "only_when": "stress"}}})
    assert ov == {"stop_atr": 0.5, "stop_only_when": "stress"}
    always = simulate(panel, labels, pred, settings, {"stop_atr": 0.5})
    crash = simulate(panel, labels, pred, settings, ov)
    n = lambda sim: int((sim.trades["reason"] == "stop").sum())  # noqa: E731
    assert n(crash) < n(always)


def test_band_exit_sells_when_a_holding_leaves_the_band(panel, settings, pred):
    labels = compute_labels(panel)
    ov = {"max_positions": 5, "hold_rank": 15, "band_exit": True, "hold_days": 20, "extend_if_high": False,
          "stop_atr": None}
    sim = simulate(panel, labels, pred, settings, ov)
    sells = sim.trades[sim.trades["side"] == "sell"]
    assert (sells["reason"] == "left the hold band").any()
    assert sells["days_held"].max() <= 21 + 1  # the time limit still backs it up
    # every band exit was ranked outside the top 15 on its decision day
    p = pred.sort_values(["di", "conviction", "ev"], ascending=[True, False, False])
    p["rank"] = p.groupby("di").cumcount() + 1
    rank = {(int(di), t): r for di, t, r in zip(p["di"], p["ticker"].astype(str), p["rank"])}
    pos = {d: i for i, d in enumerate(panel.dates)}
    for _, s in sells[sells["reason"] == "left the hold band"].head(20).iterrows():
        decided = pos[pd.Timestamp(s["date"])] - 1
        assert rank.get((decided, s["ticker"]), 10**9) > 15


def test_veto_and_buy_rank(panel, settings, pred):
    from analyst.features import feature
    labels = compute_labels(panel)
    sim = simulate(panel, labels, pred, settings, {"veto": ["avoid_list"], "buy_rank": 10})
    flag = feature(panel, "avoid_list")
    pos = {d: i for i, d in enumerate(panel.dates)}
    buys = sim.trades[sim.trades["side"] == "buy"]
    assert len(buys)
    for _, b in buys.iterrows():
        decided = pos[pd.Timestamp(b["date"])] - 1
        assert not flag[b["ticker"]].iloc[decided] > 0.5
    p = pred.sort_values(["di", "conviction", "ev"], ascending=[True, False, False])
    p["rank"] = p.groupby("di").cumcount() + 1
    rank = {(int(di), t): r for di, t, r in zip(p["di"], p["ticker"].astype(str), p["rank"])}
    assert all(rank[(pos[pd.Timestamp(b["date"])] - 1, b["ticker"])] <= 10 for _, b in buys.iterrows())


def test_rebalance_days_trades_only_on_schedule(panel, settings, pred):
    labels = compute_labels(panel)
    sim = simulate(panel, labels, pred, settings, {"rebalance_days": 21, "hold_rank": 40, "band_exit": True,
                                                   "stop_atr": None})
    pos = {d: i for i, d in enumerate(panel.dates)}
    first = int(pred["di"].min())
    t = sim.trades[sim.trades["reason"] != "data break"]
    decided = np.array([pos[pd.Timestamp(d)] - 1 for d in t["date"]])
    assert len(decided) and ((decided - first) % 21 == 0).all()


def test_score_experiment_trades_the_feature_as_is(panel, settings, tmp_path):
    from analyst.features import feature
    f = tmp_path / "s.yaml"
    f.write_text("name: s\ntype: score\nfeature: ret:window=20\nplan: {buy_rank: 5}\n")
    exp = load_experiment(f)
    labels = compute_labels(panel)
    p = walk_forward(panel, labels, runlog.holdout_start(settings, panel.dates), exp)
    raw = feature(panel, "ret:window=20").to_numpy()
    assert np.allclose(p["ev"], raw[p["di"], p["tj"]], rtol=1e-5)
    day = p[p["di"] == p["di"].iloc[0]]
    assert day["conviction"].max() == 100 and day.loc[day["ev"].idxmax(), "conviction"] == 100
    assert p.attrs["kind"] == "score"


def test_second_benchmark_is_buy_and_hold_after_one_round_trip(panel, settings, pred):
    from analyst.portfolio import benchmark_table
    labels = compute_labels(panel)
    sim = simulate(panel, labels, pred, settings, {"second_benchmark": "XSMKT"})
    d, eq0 = sim.daily, settings["portfolio"]["starting_equity"]
    px = panel.close["XSMKT"].reindex(d.index).ffill()
    growth = px / px[px.first_valid_index()]
    implied_cost = (1 - d["spy"] / (growth * eq0)).dropna()
    assert implied_cost.between(0, 0.02).all() and implied_cost.std() < 1e-6
    t = benchmark_table(sim.metrics, eq0)
    assert list(t.index) == ["Strategy", "Equal-weight universe", "XSMKT buy and hold"]
    assert np.isfinite(t.to_numpy(dtype=float)).all()
    assert simulate(panel, labels, pred, settings).daily["spy"].isna().all()  # no SPY in synthetic data
