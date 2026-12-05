"""Sleeve B: five funds, each held for a month when it is above the average of its last 10
month-end prices, otherwise in cash. One logged run, fixed settings, on made-up prices."""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd
import pytest

from analyst import runlog, sleeve_a2, sleeve_b
from analyst.labels import _cost_frame

CASH = 0.02 / 252
NAMES = ["UP", "DOWN", "TURN", "NEW", "FLAT"]


def market(n: int = 900, gap: float = 0.0):
    """Five made-up funds: one always rising, one always falling, one that rises and then turns
    down for good, one that only starts trading later, one that never moves."""
    days = pd.bdate_range("2015-01-01", periods=n)
    t = np.arange(n)
    close = pd.DataFrame({
        "UP": 100 * 1.0006 ** t,
        "DOWN": 100 * 0.9994 ** t,
        "TURN": 100 * 1.0006 ** np.minimum(t, 500) * 0.9990 ** np.maximum(t - 500, 0),
        "NEW": np.where(t >= 300, 50 * 1.0006 ** (t - 300), np.nan),
        "FLAT": 100.0}, index=days)
    open_ = close.shift(1).fillna(close.iloc[0]) * (1 + gap)
    cost = pd.DataFrame(0.0002, index=days, columns=close.columns)
    return open_, close, cost, pd.Series(CASH, index=days)


def after_month_end(ends: np.ndarray) -> np.ndarray:
    i = np.flatnonzero(ends) + 1
    return i[i < len(ends)]


def test_a_fund_is_held_only_while_above_its_ten_month_average():
    o, c, cost, cash = market()
    ends = sleeve_b.month_ends(c.index)
    assert ends.sum() == len(c.index.to_period("M").unique()) - 1 + int(ends[-1])       # one per month
    assert all(c.index[i + 1].month != c.index[i].month for i in np.flatnonzero(ends)[:-1])
    up = sleeve_b.signals(c, ends)
    assert not up.iloc[:sleeve_b.MONTHS - 1].any().any() and up["UP"].iloc[sleeve_b.MONTHS - 1:].all()   # needs 10 month-ends
    assert not up["DOWN"].any() and not up["FLAT"].any()                                # at or below its average: cash
    new_first = up.index[up["NEW"].to_numpy().argmax()]
    assert (c["NEW"][:new_first].dropna().index.to_period("M").nunique()) in (10, 11)   # ten month-ends of its own
    monthly = c.ffill()[ends]
    d0 = monthly.index[20]
    assert up.loc[d0, "TURN"] == (monthly.loc[d0, "TURN"] > monthly["TURN"].loc[:d0].iloc[-10:].mean())

    start = c.index[260]
    d = sleeve_b.simulate(o, c, cost, cash, start)
    assert (d["DOWN"] == 0).all() and (d["FLAT"] == 0).all() and (d["UP"] > 0).all()
    assert (d["cash share"] > -1e-12).all() and np.allclose(d[NAMES].sum(axis=1) + d["cash share"], 1.0)   # never borrows
    assert d["funds held"].max() == 3 and d["funds held"].min() == 1 + int(d["UP"].min() > 0)
    # the fund that turns down is sold at the open after the month-end it falls below its average, not before
    turn_off = up.index[(~up["TURN"]) & (up.index > c.index[500])][0]
    after = c.index[c.index.get_loc(turn_off) + 1]
    assert d.loc[turn_off, "TURN"] > 0.15 and d.loc[after, "TURN"] == 0 and d.loc[after, "traded"] > 0
    assert c["TURN"].loc[turn_off] < c["TURN"].iloc[500] * 0.99                          # it had been falling for a while
    # and the new fund is bought at the open after its first signal
    buy = c.index[c.index.get_loc(new_first) + 1]
    assert d.loc[new_first, "NEW"] == 0 and d.loc[buy, "NEW"] > 0.15
    # trades only on the morning after a month-end
    mornings = set(c.index[after_month_end(ends)]) | {start}
    assert set(d.index[d["traded"] != 0]) <= mornings and (d["traded"] != 0).sum() > 15


def test_held_funds_are_reset_to_an_equal_fifth_at_the_next_open():
    o, c, cost, cash = market(gap=0.003)
    start = c.index[260]
    d = sleeve_b.simulate(o, c, cost, cash, start)
    day = d.index[(d["traded"] != 0) & (d["funds held"] == 3)][2]
    i = c.index.get_loc(day)
    prev = d.iloc[d.index.get_loc(day) - 1]
    held = (prev[NAMES] * prev["equity"] / c.iloc[i - 1]).fillna(0.0)                    # shares before the open
    at_open = float((held * o.iloc[i]).sum() + prev["cash share"] * prev["equity"])
    now = d.loc[day]
    shares = now[NAMES] * now["equity"] / c.iloc[i]
    left = at_open - now["fee"]
    for f in ("UP", "TURN", "NEW"):
        assert np.isclose(shares[f] * o.iloc[i][f], left / 5)                            # a fifth each, after the cost
    assert np.isclose(now["fee"], ((shares.fillna(0) - held).abs() * o.iloc[i]).sum() * 0.0002) and now["fee"] > 0
    assert np.isclose(now["equity"], (shares.fillna(0) * c.iloc[i]).sum() + (left - 3 * left / 5) * (1 + CASH))
    # all five in an uptrend: nothing in cash, nothing borrowed; none: the cash rate exactly
    days = c.index
    rising = pd.DataFrame({f: 100 * (1.0003 + 0.0001 * k) ** np.arange(len(days)) for k, f in enumerate(NAMES)}, index=days)
    full = sleeve_b.simulate(rising.shift(1).fillna(100.0), rising, cost, cash, start)
    assert (full["funds held"] == 5).all() and (full["cash share"] == 0).all() and (full["interest earned"] == 0).all()
    falling = 200 - rising * 0 - np.arange(len(days))[:, None] * 0.05
    falling = pd.DataFrame(falling, index=days, columns=NAMES)
    none = sleeve_b.simulate(falling.shift(1).fillna(200.0), falling, cost, cash, start)
    assert (none["funds held"] == 0).all() and (none["traded"] == 0).all()
    assert np.allclose(none["equity"].pct_change().dropna(), CASH)


def test_the_mix_is_reset_each_month():
    days = pd.bdate_range("2020-01-01", "2020-03-31")
    rng = np.random.default_rng(0)
    spy = pd.Series(rng.normal(0, 0.01, len(days)), index=days)
    assert np.allclose(sleeve_b.mix(spy, spy), spy)                                      # the same thing mixed with itself
    flat = pd.Series(0.0, index=days)
    m = sleeve_b.mix(flat, spy, 0.30)
    jan = spy["2020-01"]
    assert np.isclose((1 + m["2020-01"]).prod(), 0.3 + 0.7 * (1 + jan).prod())           # 70% rides, 30% sits still
    assert np.isclose(m["2020-02"].iloc[0], 0.7 * spy["2020-02"].iloc[0])                # back to 70/30 on the first day
    assert not np.isclose(m["2020-01"].iloc[-1], 0.7 * jan.iloc[-1])                     # having drifted inside the month


def test_the_slice_rule_scores_a_cash_sleeve_as_the_cash_mix():
    days = pd.bdate_range("2017-01-02", "2020-12-31")
    rng = np.random.default_rng(1)
    spy = pd.Series(rng.normal(0.0004, 0.011, len(days)), index=days)
    cash = pd.Series(np.where(days < "2019-01-01", 0.01, 0.03) / 252, index=days)
    k = sleeve_b.judge_slice(cash.copy(), spy, "2019-01-01", cash)                       # a sleeve that is pure cash
    assert k["mix"] == k["cash mix"]                                                     # the cash mix exactly
    assert k["mix"]["worst drawdown"] == k["cash mix"]["worst drawdown"] and k["checks"][3][1]   # same worst fall: allowed
    for part in ("whole", "first half", "second half"):                                  # 70/30 with cash scores SPY's Sharpe,
        assert abs(k["gap"][part]) < 0.02                                                # but for the drift inside each month
    assert np.isclose(k["give_up"], k["mix"]["per yr"] - k["spy"]["per yr"]) and len(k["checks"]) == 4
    assert (sleeve_b.SLICE_ALL, sleeve_b.SLICE_HALF, sleeve_b.MIX, sleeve_b.VERDICT) == (0.0, -0.075, 0.30, "slice")
    # a sleeve that falls with SPY, only harder, makes the mix's worst fall deeper than cash would: not met
    worse = sleeve_b.judge_slice(1.5 * spy, spy, "2019-01-01", cash)
    assert not worse["checks"][3][1] and not worse["passed"]
    # a sleeve that earns a steady premium over cash lifts the mix's Sharpe and softens its falls: met
    better = sleeve_b.judge_slice(cash + 0.0003, spy, "2019-01-01", cash)
    assert better["passed"] and better["gap"]["whole"] > 0 and not better["flag"]
    assert abs(better["mix"]["worst drawdown"]) < abs(better["cash mix"]["worst drawdown"])


@pytest.fixture()
def b(settings, panel, monkeypatch):
    s = copy.deepcopy(settings)
    s["portfolio"]["second_benchmark"] = "XSMKT"
    funds = ["XSMKT"] + [c for c in panel.close.columns if c.startswith("XS") and "MKT" not in c and "3X" not in c][:4]
    monkeypatch.setattr(sleeve_b, "FUNDS", tuple(funds))
    for name, value in (("START", "2017-01-03"), ("END", "2020-11-30"), ("SPLIT", "2019-01-01")):
        monkeypatch.setattr(sleeve_b, name, value)         # the made-up market runs 2016 to 2021
    path = runlog.log_path(s)
    if path.exists():
        log = pd.read_csv(path)
        log[log["name"] != sleeve_b.NAME].to_csv(path, index=False)
    return s, funds


def test_one_logged_run(b, panel, monkeypatch, capsys):
    s, funds = b
    assert sleeve_b.FUNDS != ("SPY", "EFA", "IEF", "GLD", "VNQ") and sleeve_b.MONTHS == 10 and sleeve_b.MIX == 0.30
    with pytest.raises(SystemExit, match="no unlogged look"):
        sleeve_b.run(s)
    monkeypatch.setattr(sleeve_b, "END", "2021-06-30")
    with pytest.raises(SystemExit, match="reach into the holdout"):
        sleeve_b.run(s, log=True)
    monkeypatch.setattr(sleeve_b, "END", "2020-11-30")
    monkeypatch.setattr(sleeve_b, "FUNDS", tuple(funds[:4]) + ("GLD",))
    with pytest.raises(SystemExit, match="GLD not in the data"):
        sleeve_b.run(s, log=True)
    monkeypatch.setattr(sleeve_b, "FUNDS", tuple(funds))
    monkeypatch.setattr(sleeve_b, "VERDICT", "stand-alone")  # this test reads the report under the stand-alone rule
    real = sleeve_a2._dff
    monkeypatch.setattr(sleeve_a2, "_dff", lambda settings: real(settings)[:"2020-06-01"])
    with pytest.raises(SystemExit, match="Sleeve B is not run: the cash rate"):
        sleeve_b.run(s, log=True)
    monkeypatch.setattr(sleeve_a2, "_dff", real)
    before, rows_before = runlog.tests_so_far(s), len(runlog.read(s))
    capsys.readouterr()

    out = sleeve_b.run(s, log=True)
    text = capsys.readouterr().out
    row = runlog.read(s).iloc[-1]
    assert row["name"] == "b_trend" and row["kind"] == "sleeve" and runlog.tests_so_far(s) == before   # not an alpha test
    assert len(runlog.read(s)) == rows_before + 1
    j, d = out["judge"], out["daily"]
    assert len(j["checks"]) == 5 and out["passed"] == all(ok for _, ok, _ in j["checks"])              # the risk-tool rule
    spy = panel.close["XSMKT"].dropna()["2017-01-03":"2020-11-30"].pct_change().dropna()
    assert out["returns"].index.equals(spy.index) and j["first"] > pd.Timestamp("2017-01-03")
    assert (d["cash share"] > -1e-12).all() and d["funds held"].max() <= 5 and d[funds].max().max() < 0.30
    # decisions come from month-end closes only, and the trades pay the cost model
    ends = sleeve_b.month_ends(panel.dates)
    mornings = set(panel.dates[after_month_end(ends)]) | {d.index[0]}
    traded = d.index[d["traded"] != 0]
    assert set(traded) <= mornings and len(traded) > 20
    side = (_cost_frame(panel)[funds].astype(float).ffill() / 2).shift(1).reindex(d.index)
    assert (d.loc[traded, "fee"] <= d.loc[traded, "traded"] * side.loc[traded].max(axis=1) + 1e-12).all()
    assert (d.loc[traded, "fee"] >= d.loc[traded, "traded"] * side.loc[traded].min(axis=1) - 1e-12).all()
    up = sleeve_b.signals(panel.close[funds].reindex(panel.close["XSMKT"].dropna().index), ends)
    for day in list(traded[1:6]):
        decided = up.loc[panel.dates[panel.dates.get_loc(day) - 1]]
        assert ((d.loc[day, funds] > 0) == decided).all()                                # held exactly the funds in an uptrend
    for part in ("Sleeve B:", "Rule 1, stand-alone (the risk-tool rule)", "· THE VERDICT", "Rule 2, as a slice", "· not the verdict",
                 "Sharpe above cash", "Funds held:", "Share of days each fund was held", "70% XSMKT and 30% sleeve B",
                 "70% XSMKT and 30% cash", "Worst single day", "The verdict is the **stand-alone** rule"):
        assert part in text
    k = out["slice"]
    assert len(k["checks"]) == 4 and out["passed"] == j["passed"] and out["verdict_rule"] == "stand-alone"
    assert text.index("Rule 1, stand-alone") < text.index("· THE VERDICT") < text.index("Rule 2, as a slice")
    import json
    saved = json.loads(row["metrics"])
    assert saved["verdict_rule"] == "stand-alone" and saved["passed"] == j["passed"] and saved["passed_slice"] == k["passed"]
    assert int(row["gates_total"]) == 5
    assert "| Sharpe |" not in text
    with pytest.raises(SystemExit, match="already in the run log"):
        sleeve_b.run(s, log=True)
    assert len(runlog.read(s)) == rows_before + 1


def test_the_verdict_rule_is_one_constant(b, monkeypatch, capsys):
    s, funds = b
    monkeypatch.setattr(sleeve_b, "VERDICT", "something else")
    with pytest.raises(SystemExit, match="VERDICT"):
        sleeve_b.run(s, log=True)
    monkeypatch.setattr(sleeve_b, "VERDICT", "slice")
    out = sleeve_b.run(s, log=True)
    text = capsys.readouterr().out
    row = runlog.read(s).iloc[-1]
    assert out["verdict_rule"] == "slice" and out["passed"] == out["slice"]["passed"] and int(row["gates_total"]) == 4
    assert text.index("Rule 2, as a slice") < text.index("· THE VERDICT") and "The verdict is the **slice** rule" in text
    assert len(out["judge"]["checks"]) == 5 and "Rule 1, stand-alone (the risk-tool rule)" in text   # both still printed
