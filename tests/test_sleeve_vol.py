"""The two volatility-targeted SPY sleeves (A at most 100%, R23-2 at most 150%): one rule, two
logged runs, fixed settings. The checks the testing lead asked for, on made-up prices."""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd
import pytest

from analyst import runlog, sleeve_a2, sleeve_vol
from analyst.labels import _cost_frame

FUND = "XSMKT"  # the made-up market's index fund stands in for SPY
CASH = 0.02 / 252


def prices(yearly_vol: float, n: int = 1300, shock: tuple[int, float] | None = None, gap: float = 0.0):
    """Closes that move up and down by the same amount every day, so the volatility is constant;
    opens at the last close (or `gap` away from it). `shock` puts one large move on one day."""
    days = pd.bdate_range("2015-01-01", periods=n)
    x = yearly_vol / np.sqrt(252)
    r = np.where(np.arange(n) % 2 == 0, x, -x)
    r[0] = 0.0
    if shock:
        r[shock[0]] = shock[1]
    close = pd.Series(100 * np.cumprod(1 + r), index=days)
    open_ = close.shift(1).fillna(100.0) * (1 + gap)
    return open_, close, pd.Series(0.0001, index=days), pd.Series(CASH, index=days)


def shares(d: pd.DataFrame, close: pd.Series) -> pd.Series:
    return d["share"] * d["equity"] / close.reindex(d.index)


def test_constant_volatility_holds_a_constant_share_and_never_trades():
    o, c, cost, cash = prices(0.20)
    start = c.index[400]
    for ceiling in (1.00, 1.50):
        d = sleeve_vol.simulate(o, c, cost, cash, ceiling, start)
        assert d.index[0] == start and np.allclose(d["target"], 0.15 / 0.20, atol=1e-9)   # 15% over 20% = three quarters
        assert d["traded"].iloc[0] > 0 and (d["traded"].iloc[1:] == 0).all()                # bought once, never again
        assert (d["share"] - 0.75).abs().max() < 0.03 and (d["fee"].iloc[1:] == 0).all()
        assert (d["interest paid"] == 0).all() and (d["interest earned"] > 0).all()
    vol = sleeve_vol.volatility(c)
    assert vol.iloc[:sleeve_vol.MIN_HISTORY - 1].isna().all() and vol.iloc[sleeve_vol.MIN_HISTORY - 1:].notna().all()
    with pytest.raises(SystemExit, match="fewer than 252 trading days"):
        sleeve_vol.simulate(o, c, cost, cash, 1.0, c.index[sleeve_vol.MIN_HISTORY - 1])
    # the weighting: a day 20 trading days back counts half as much as today
    r2 = c.pct_change().pow(2).iloc[1:]
    w = 0.5 ** (np.arange(len(r2))[::-1] / sleeve_vol.HALF_LIFE)
    assert np.isclose(vol.iloc[-1], np.sqrt((r2 * w).sum() / w.sum() * 252))


def test_a_volatility_spike_cuts_the_share_at_the_next_open_not_the_same_day():
    k = 600
    o, c, cost, cash = prices(0.20, shock=(k, -0.08), gap=-0.004)
    calm = prices(0.20, gap=-0.004)
    start = c.index[400]
    d, quiet = sleeve_vol.simulate(o, c, cost, cash, 1.50, start), sleeve_vol.simulate(*calm, 1.50, start)
    day, after = c.index[k], c.index[k + 1]
    held = shares(d, c)
    assert d.loc[day, "traded"] == 0 and np.isclose(held[day], held[c.index[k - 1]])       # the day of the fall: nothing sold
    assert d.loc[day, "target"] < d.loc[c.index[k - 1], "target"] - 0.2                     # the target fell at that close
    assert d.loc[after, "traded"] < 0 and held[after] < held[day] * 0.8                     # sold the next morning
    # at that open's price, to the target decided the night before, after the trading cost
    cash_before_interest = (d.loc[after, "equity"] - held[after] * c[after]) / (1 + CASH)
    at_open = held[after] * o[after]
    assert np.isclose(at_open / (cash_before_interest + at_open), d.loc[day, "target"])
    assert np.isclose(d.loc[after, "fee"], abs(d.loc[after, "traded"]) * 0.0001) and d.loc[after, "fee"] > 0
    # nothing that happens later changes what was held or decided before
    pd.testing.assert_frame_equal(d.loc[:c.index[k - 1]], quiet.loc[:c.index[k - 1]])
    assert d.loc[day, "share"] != quiet.loc[day, "share"]
    # a small wobble in the target inside the band is not traded
    small = sleeve_vol.simulate(*prices(0.20, shock=(k, -0.02)), 1.50, start)
    assert (small["target"].loc[day:].min() < 0.74) and (small["traded"].iloc[1:] == 0).all()


def test_borrowing_costs_show_only_above_100_percent():
    o, c, cost, cash = prices(0.08)                        # very calm: 15% over 8% is far above either ceiling
    start = c.index[400]
    a, more = sleeve_vol.simulate(o, c, cost, cash, 1.00, start), sleeve_vol.simulate(o, c, cost, cash, 1.50, start)
    assert np.allclose(a["target"], 1.0) and np.allclose(more["target"], 1.5)
    assert (a["interest paid"] == 0).all() and (a["spread paid"] == 0).all() and (a["share"] <= 1 + 1e-12).all()
    assert (a["interest earned"] == 0).all() and np.allclose(a["share"], 1.0)                # all of it in the fund
    assert (more["interest paid"] > 0).all() and (more["share"] > 1.4).all()
    borrowed = more["share"].shift(1).fillna(1.5) - 1                                        # per dollar of the money
    held = shares(more, c)
    quiet = more["traded"] == 0
    step = (more["equity"].diff() - held * c.diff().reindex(more.index))[quiet].iloc[1:]     # days with no trade
    assert np.allclose(step, -more["interest paid"][quiet].iloc[1:])                         # the fund's move less the interest
    assert np.allclose(more["spread paid"] / more["interest paid"], (0.01 / 252) / (CASH + 0.01 / 252))
    owed = (held * c.reindex(more.index) - more["equity"]).shift(1)                           # borrowed at yesterday's close
    assert np.allclose(more["interest paid"][quiet].iloc[1:], (owed * (CASH + 0.01 / 252))[quiet].iloc[1:], rtol=1e-6)
    assert borrowed.min() > 0.4
    # with money both sides of 100%: interest is paid exactly on the days more than 100% is held
    o, c, cost, cash = prices(0.11, shock=(700, -0.06))
    mixed = sleeve_vol.simulate(o, c, cost, cash, 1.50, start)
    assert (mixed["share"] > 1).any() and (mixed["share"] < 1).any()
    assert ((mixed["interest paid"] > 0) == (mixed["share"] > 1)).all()
    assert ((mixed["interest earned"] > 0) == (mixed["share"] < 1)).all()
    d = sleeve_vol.describe(mixed)
    assert 0 < d["days above 100%"] < 1 and d["borrowing cost a year"] > d["of which the 1% spread"] > 0


def test_at_a_ceiling_of_100_percent_the_two_sleeves_are_the_same():
    start = pd.Timestamp("2016-08-01")
    stormy = prices(0.30, shock=(700, -0.07))             # 15% over 30%: the target never reaches 100%
    pd.testing.assert_frame_equal(sleeve_vol.simulate(*stormy, 1.00, start), sleeve_vol.simulate(*stormy, 1.50, start))
    calm = prices(0.11, shock=(700, -0.06))
    a, more = sleeve_vol.simulate(*calm, 1.00, start), sleeve_vol.simulate(*calm, 1.50, start)
    assert not a["equity"].equals(more["equity"]) and (a["share"] <= 1 + 1e-12).all() and more["share"].max() > 1.2
    assert [(n, c, r) for n, _, c, r in sleeve_vol.SLEEVES] == [("a_voltarget", 1.00, "risk tool"),
                                                                ("r23_2_voltarget", 1.50, "more return")]
    assert (sleeve_vol.TARGET, sleeve_vol.HALF_LIFE, sleeve_vol.BAND, sleeve_vol.BORROW_SPREAD) == (0.15, 20, 0.10, 0.01)
    assert (sleeve_vol.START, sleeve_vol.END, sleeve_vol.SPLIT) == (sleeve_a2.START, sleeve_a2.END, sleeve_a2.SPLIT)


@pytest.fixture()
def vol(settings, panel, monkeypatch):
    s = copy.deepcopy(settings)
    s["portfolio"]["second_benchmark"] = FUND
    for name, value in (("START", "2017-03-01"), ("END", "2020-11-30"), ("SPLIT", "2019-01-01"),
                        ("DESCRIBED_FROM", "2018-06-01")):
        monkeypatch.setattr(sleeve_vol, name, value)       # the made-up market runs 2016 to 2021

    def forget(names=tuple(n for n, *_ in sleeve_vol.SLEEVES)):
        path = runlog.log_path(s)
        if path.exists():
            log = pd.read_csv(path)
            log[~log["name"].isin(names)].to_csv(path, index=False)

    forget()
    return s, forget


def test_one_command_logs_both_once(vol, panel, monkeypatch, capsys):
    s, forget = vol
    with pytest.raises(SystemExit, match="no unlogged look"):
        sleeve_vol.run(s)
    monkeypatch.setattr(sleeve_vol, "END", "2021-06-30")
    with pytest.raises(SystemExit, match="reach into the holdout"):
        sleeve_vol.run(s, log=True)
    monkeypatch.setattr(sleeve_vol, "END", "2020-11-30")
    monkeypatch.setattr(sleeve_vol, "START", "2016-06-01")
    with pytest.raises(SystemExit, match="the volatility estimate needs 252"):
        sleeve_vol.run(s, log=True)
    monkeypatch.setattr(sleeve_vol, "START", "2017-03-01")
    real = sleeve_a2._dff
    monkeypatch.setattr(sleeve_a2, "_dff", lambda settings: real(settings)[:"2020-06-01"])
    with pytest.raises(SystemExit, match="The volatility sleeves are not run: the cash rate"):
        sleeve_vol.run(s, log=True)
    monkeypatch.setattr(sleeve_a2, "_dff", real)
    before, rows_before = runlog.tests_so_far(s), len(runlog.read(s))
    capsys.readouterr()

    out = sleeve_vol.run(s, log=True)
    text = capsys.readouterr().out
    log = runlog.read(s)
    assert len(log) == rows_before + 2 and runlog.tests_so_far(s) == before             # two sleeve rows, no alpha test
    assert list(log["name"].iloc[-2:]) == ["a_voltarget", "r23_2_voltarget"] and (log["kind"].iloc[-2:] == "sleeve").all()
    a, more = out["a_voltarget"], out["r23_2_voltarget"]
    assert len(a["checks"]) == 5 and len(more["checks"]) == 6                            # the risk-tool rule; R23-2's own
    assert [label for label, _, _ in a["checks"]] == [label for label, _, _ in sleeve_a2.judge(
        a["returns"], a["returns"], sleeve_vol.SPLIT, sleeve_a2.cash_rate(s, a["returns"].index))["checks"]]
    assert more["checks"][0][0] == "Yearly return above SPY's" and "no deeper than SPY's" in more["checks"][4][0]
    for res in (a, more):
        j = res["judge"]
        assert j["first"] > pd.Timestamp("2017-03-01") and j["last"] <= pd.Timestamp("2020-11-30")
        assert res["passed"] == all(ok for _, ok, _ in res["checks"])
        assert res["headline"] in text and "Description (no verdict follows" in text
    # both against the fund with dividends, Sharpe above cash, on the same days
    spy = panel.close[FUND].dropna()["2017-03-01":"2020-11-30"].pct_change().dropna()
    cash = sleeve_a2.cash_rate(s, spy.index)
    x = spy - cash
    assert np.isclose(a["judge"]["measures"]["whole"][1]["Sharpe"], x.mean() / x.std() * np.sqrt(252))
    assert a["returns"].index.equals(spy.index) and more["returns"].index.equals(spy.index)
    # the fund's trades pay the cost model, one side at a time
    side = (_cost_frame(panel)[FUND].astype(float).ffill() / 2).shift(1).reindex(a["daily"].index)
    traded = a["daily"]["traded"] != 0
    assert traded.sum() > 3 and np.allclose(a["daily"]["fee"][traded], (a["daily"]["traded"].abs() * side)[traded])
    assert (a["daily"]["share"] <= 1 + 1e-12).all() and (a["daily"]["interest paid"] == 0).all()
    assert a["describe"]["days above 100%"] == 0 and a["describe"]["borrowing cost a year"] == 0
    assert more["daily"]["share"].max() <= 1.5 + 0.2                                    # the ceiling, plus drift inside the band
    for part in ("Sleeve A:", "R23-2:", "at most 100%", "at most 150%", "Sharpe above cash", "Trades:", "Worst single day",
                 "Interest paid on borrowed money", "From 2018 on", "never \"edge\"", "PASSED the risk-tool rule"
                 if a["passed"] else "DID NOT MEET the risk-tool rule"):
        assert part in text
    assert "| Sharpe |" not in text
    with pytest.raises(SystemExit, match="already in the run log"):
        sleeve_vol.run(s, log=True)
    assert len(runlog.read(s)) == rows_before + 2

    # the same settings for both at a ceiling of 100%: one sleeve, twice
    forget()
    monkeypatch.setattr(sleeve_vol, "SLEEVES", (sleeve_vol.SLEEVES[0], ("r23_2_voltarget", "R23-2", 1.00, "more return")))
    same = sleeve_vol.run(s, log=True)
    capsys.readouterr()
    pd.testing.assert_frame_equal(same["a_voltarget"]["daily"], same["r23_2_voltarget"]["daily"])
    pd.testing.assert_frame_equal(same["a_voltarget"]["daily"], a["daily"])
    assert same["r23_2_voltarget"]["judge"]["measures"] == a["judge"]["measures"]
