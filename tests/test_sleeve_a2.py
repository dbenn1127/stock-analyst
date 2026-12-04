"""Sleeve A2: the covered-call index judged by the risk-tool rule, one logged run, fixed window."""
from __future__ import annotations

import copy
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from analyst import runlog, sleeve_a2

FUND = "XSMKT"  # the made-up market's index fund stands in for SPY


@pytest.fixture()
def a2(settings, panel, monkeypatch):
    s = copy.deepcopy(settings)
    s["portfolio"]["second_benchmark"] = FUND
    for name, value in (("START", "2016-06-01"), ("END", "2020-11-30"), ("SPLIT", "2018-07-01"),
                        ("SHOWN_FROM", "2017-01-03"), ("FUND_FROM", "2017-06-01")):
        monkeypatch.setattr(sleeve_a2, name, value)   # the made-up market runs 2016 to 2021
    market = panel.close[FUND].dropna()

    def write(symbol, share, extra=0.0, since=None):
        r = market.pct_change().fillna(0.0) * share + extra
        level = 100 * (1 + r).cumprod()
        level = level[since:] if since else level
        folder = Path(s["data_dir"]) / "raw" / "reference" / "cboe"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{symbol}.csv").write_text(
            f"DATE,{symbol}\n" + "\n".join(f"{d:%m/%d/%Y},{v:.4f}" for d, v in level.items()) + "\n")

    def forget():
        path = runlog.log_path(s)
        if path.exists():
            log = pd.read_csv(path)
            log[log["name"] != sleeve_a2.NAME].to_csv(path, index=False)

    forget()
    return s, market, write, forget


def test_measures_on_a_known_series():
    days = pd.bdate_range("2020-01-01", periods=60)
    r = pd.Series(0.0, index=days)
    r.iloc[5], r.iloc[30], r.iloc[31] = 0.10, -0.20, -0.10
    m = sleeve_a2.measures(r)
    assert np.isclose(m["worst drawdown"], 0.8 * 0.9 - 1)                 # two falls in a row from the peak
    assert np.isclose(m["worst month"], 0.8 * 0.9 - 1) and m["days"] == 60
    assert np.isclose(m["per yr"], (1.1 * 0.8 * 0.9) ** (252 / 60) - 1)


def test_rows_prints_counts_only(a2, capsys):
    s, market, write, _ = a2
    write("BXM", 0.5)
    write("PUT", 0.5, since="2017-01-03")
    table = sleeve_a2.rows(s)
    text = capsys.readouterr().out
    assert list(table.columns) == ["BXM", "PUT", FUND] and table.loc[2016, "PUT"] == 0 and table.loc[2018, "BXM"] > 240
    assert "counts only" in text and "%" not in text and "have no BXM value" in text


def test_one_logged_run_inside_the_window(a2, monkeypatch, capsys):
    s, market, write, forget = a2
    write("BXM", 0.5, extra=0.0002)                                        # half the market's swings plus a premium
    write("PUT", 0.5, extra=0.0001, since="2017-01-03")
    with pytest.raises(SystemExit, match="no unlogged look"):
        sleeve_a2.run(s)
    monkeypatch.setattr(sleeve_a2, "END", "2021-06-30")
    with pytest.raises(SystemExit, match="reach into the holdout"):
        sleeve_a2.run(s, log=True)
    monkeypatch.setattr(sleeve_a2, "END", "2020-11-30")
    monkeypatch.setattr(sleeve_a2, "START", "2015-01-05")
    with pytest.raises(SystemExit, match="not the rule's window"):
        sleeve_a2.run(s, log=True)                                         # the data doesn't reach the window's start
    monkeypatch.setattr(sleeve_a2, "START", "2016-06-01")
    before = runlog.tests_so_far(s)
    capsys.readouterr()
    out = sleeve_a2.run(s, log=True)
    text = capsys.readouterr().out
    assert out["passed"] and "PASSED the risk-tool rule" in out["headline"]
    j = out["judge"]
    assert j["first"] >= pd.Timestamp("2016-06-01") and j["last"] <= pd.Timestamp("2020-11-30")
    whole, spy = j["measures"]["whole"]
    assert abs(whole["worst drawdown"]) < abs(spy["worst drawdown"]) * 2 / 3 and whole["worst month"] > spy["worst month"]
    raw = sleeve_a2.measures(sleeve_a2._returns(sleeve_a2.load_index(s, "BXM"), market["2016-06-01":"2020-11-30"].index))
    assert np.isclose(raw["per yr"] - whole["per yr"], 0.005, atol=0.001)   # the haircut: half a point a year
    assert "description only, no verdict" in text and "PUT less 0.5%" in text and "isn't in the data" in text
    assert j["range"][0] < j["gap"]["whole"] < j["range"][1]
    row = runlog.read(s).iloc[-1]
    assert row["name"] == sleeve_a2.NAME and row["kind"] == "sleeve" and runlog.tests_so_far(s) == before  # not an alpha test
    with pytest.raises(SystemExit, match="already in the run log"):
        sleeve_a2.run(s, log=True)


def test_a_riskier_series_fails_and_the_fund_can_overrule_the_haircut(a2, panel, monkeypatch, capsys):
    s, market, write, forget = a2
    write("BXM", 1.3)                                                      # more than the market's swings: no risk cut
    write("PUT", 0.5, since="2017-01-03")
    window = panel.close.loc["2017-06-01":"2020-11-30", ["XSMKT3X", "XSMKT3INV"]]
    monkeypatch.setattr(sleeve_a2, "FUND", (window.iloc[-1] / window.iloc[0]).idxmin())   # a fund that does far worse
    out = sleeve_a2.run(s, log=True)
    text = capsys.readouterr().out
    assert not out["passed"] and "DID NOT MEET" in out["headline"]
    failed = [label for label, ok, _ in out["judge"]["checks"] if not ok]
    assert any("drawdown" in f for f in failed) and any("Worst month" in f for f in failed)
    assert out["fund"]["gap"] < -0.01 and "haircut was too small" in text and "own" in out["fund"]
