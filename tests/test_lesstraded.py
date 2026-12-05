"""The data rules A to F restated for the less-traded half of the universe (R19-1)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from analyst.data import dollarvolume, lesstraded, volumecheck
from analyst.data.panel import Panel
from test_volume import N, UNIVERSE, _block, _pinned_ticker, _ticker

D, T, M = dollarvolume.DOCUMENTED, dollarvolume.AS_TRADED, dollarvolume.MISSING


def _members(rows: int, n: int, uni_cols, liquid_cols):
    """A membership pair (universe, liquid half) that is the same on every one of `rows` days."""
    u, half = np.zeros((rows, n), dtype=bool), np.zeros((rows, n), dtype=bool)
    u[:, list(uni_cols)], half[:, list(liquid_cols)] = True, True
    return u, half


def test_rules_c_and_f_are_shares_of_the_less_traded_half():
    # 4 sampled days, two in each year; 10 names. Names 0-3 are the liquid half; 4-9 the less-traded half.
    dates = pd.DatetimeIndex(["2010-03-01", "2010-09-01", "2011-03-01", "2011-09-01"])
    code = np.array([D, D, M, D, T, M, D, D, D, D])
    old = _members(4, 10, range(10), range(4))                        # name 2 (missing) sat in the old liquid half
    new = _members(4, 10, [0, 1, 3, 4, 6, 7, 8, 9], [0, 1, 3, 6])      # the missing names 2 and 5 have no new rows
    pinned = np.zeros((4, 10), dtype=bool)
    pinned[2:, 9] = True                                               # name 9: pinned in 2011, in the old less-traded half
    pinned[:2, 0] = True                                               # name 0: pinned in 2010, but in the old liquid half
    new[0][2:, 9] = False
    y = lesstraded.by_year(dates, old, new, code, pinned)
    assert list(y["less-traded-half rows, old"]) == [12, 12] and list(y["less-traded-half rows, new"]) == [8, 6]
    assert np.allclose(y["on as-traded tickers"], [2 / 8, 2 / 6])                      # name 4, of the new rows
    assert np.allclose(y["old rows on tickers now missing"], [2 / 12, 2 / 12])         # name 5 only: name 2 was liquid
    assert np.allclose(y["rule C: specially treated, together"], [2 / 8 + 2 / 12, 2 / 6 + 2 / 12])
    assert np.allclose(y["rule F: old rows on pinned days"], [0, 2 / 12])              # name 9; name 0 was liquid
    assert np.allclose(y["at most: every missing ticker's universe rows"], [4 / 12, 4 / 12])   # names 2 and 5
    assert np.allclose(y["at most: every pinned universe row"], [2 / 12, 2 / 12])      # names 0 and 9
    names = lesstraded.names_by_year(dates, pd.Index(list("abcdefghij")), old, new, code, pinned)
    got = {(r.rule, r.year, r.ticker): r.rows for r in names.itertuples()}
    assert got == {("C", 2010, "e"): 2, ("C", 2011, "e"): 2, ("C", 2010, "f"): 2, ("C", 2011, "f"): 2, ("F", 2011, "j"): 2}
    c = names[names["rule"] == "C"].groupby("year")["share of the half's rows"].sum()
    assert np.allclose(c, y["rule C: specially treated, together"])                    # the names add up to the rule
    f = names[names["rule"] == "F"].groupby("year")["share of the half's rows"].sum()
    assert np.isclose(f.loc[2011], y.loc[2011, "rule F: old rows on pinned days"])


def test_the_rules_are_read_as_written():
    years = pd.DataFrame({"less-traded-half rows, old": [100, 1000, 1000, 1000, 0, 1000],
                          "rule C: specially treated, together": [0.9, 0.004, 0.005, 0.002, np.nan, 0.9],
                          "rule F: old rows on pinned days": [0.9, 0.001, 0.0061, 0.0051, np.nan, 0.9]},
                         index=[2008, 2009, 2013, 2024, 2020, 2025])
    slope = pd.DataFrame({"slope": [0.9, 0.9, 0.10, 0.15, -0.3]}, index=["all", "reverse", "under 2x", "2x to 10x", "over 100x"])
    r = lesstraded.read_rules(years, slope, undocumented=0)
    assert r["years judged"] == 3                                      # 2008 and 2025 are outside; 2020 has no rows
    assert r["C"] == {"largest": 0.005, "year": 2013, "missed in": [], "holds": True}       # exactly at the limit holds
    assert r["F"]["holds"] is False and r["F"]["missed in"] == [2013, 2024] and r["F"]["year"] == 2013
    assert r["A"] == {"largest": 0.15, "group": "2x to 10x", "holds": True}                # the size groups only
    assert r["D"] == {"count": 0, "holds": True}
    slope.loc["10x to 100x", "slope"] = 0.16
    worse = lesstraded.read_rules(years, slope, undocumented=2)
    assert worse["A"]["holds"] is False and worse["A"]["group"] == "10x to 100x" and worse["D"]["holds"] is False
    empty = lesstraded.read_rules(years.iloc[:1], slope.iloc[:2], 0)
    assert empty["C"]["holds"] is None and empty["F"]["holds"] is None and empty["A"]["holds"] is None


def test_a_split_counts_when_its_name_was_in_the_half_around_it():
    days = np.arange(0, 100, 5)                                        # sampled days 0, 5, ..., 95
    half = np.zeros((len(days), 3), dtype=bool)
    half[8, 0] = True                                                  # name 0: in the half on day 40 only
    half[:, 2] = True                                                  # name 2: always
    events = pd.DataFrame({"day": [61, 62, 19, 18, 50, 50], "col": [0, 0, 0, 0, 1, 2]})
    near = lesstraded.near_half(events, half, days)
    assert list(near) == [True, False, True, False, False, True]       # 21 days either side of day 40: 19 to 61
    assert len(lesstraded.near_half(events.iloc[:0], half, days)) == 0


def test_bars_missing_ahead_tell_a_hole_from_a_name_that_stops():
    close = np.ones((60, 4))
    close[30, 1] = np.nan                                              # a one-day hole
    close[45:, 2] = np.nan                                             # stops for good on day 45
    close[:10, 3] = np.nan                                             # no bars at the start: nothing ahead of later rows
    days = np.array([5, 9, 10, 24, 30, 38, 39])
    gap, gone, known = lesstraded.missing_ahead(close, days, ahead=21)
    assert list(known) == [True, True, True, True, True, True, False]  # day 39 + 21 is past the last day (59)
    assert list(gap[:, 0]) == [False] * 7
    assert list(gap[:, 1]) == [False, True, True, True, False, False, False]    # day 30 is within 21 days of days 9 to 29
    assert not gone[:, 1].any()                                        # the hole is not a stop
    assert list(gap[:, 2]) == [False, False, False, True, True, True, True] and list(gone[:, 2]) == list(gap[:, 2])
    assert list(gap[:, 3]) == [True, False, False, False, False, False, False] and not gone[:, 3].any()
    dates = pd.DatetimeIndex(["2012-01-02"] * 4 + ["2013-01-02"] * 3)
    half = np.zeros((7, 4), dtype=bool)
    half[:, [1, 2]] = True
    liquid = np.zeros((7, 4), dtype=bool)
    liquid[:, 0] = True
    t = lesstraded.ahead_by_year(dates, half, liquid, gap, gone, known)
    assert list(t["rows read"]) == [8, 4]                              # the last day of 2013 isn't read
    assert np.allclose(t["a bar missing in the next 21 days"], [4 / 8, 2 / 4])
    assert np.allclose(t["of which: the name stops trading for good"], [1 / 8, 2 / 4])
    assert np.allclose(t["of which: a hole, trading resumes"], [3 / 8, 0]) and (t["liquid half, for comparison"] == 0).all()


def _made_up_panel(tmp_path, monkeypatch):
    """Eight names: an as-traded reverse splitter and a pinned one among the less traded, six ordinary ones."""
    from analyst import neutral
    from analyst.data import clean

    monkeypatch.setattr(neutral, "MIN_BUCKET", 1)
    tickers = [_ticker({150: 1 / 400}, "raw", seed=1, dollars=20e6),            # REV: read as traded, $20M a day
               _pinned_ticker(dollars=40e6)]                                     # PIN: about $8M a day on the old number
    tickers += [_ticker({}, "adjusted", seed=10 + i, dollars=d) for i, d in enumerate([7e6, 11e6, 60e6, 80e6, 120e6, 200e6])]
    tickers[3] = _ticker({100: 2}, "adjusted", seed=11, dollars=11e6)            # B: a 2-for-1 in the less-traded half
    tickers[6] = _ticker({100: 3}, "raw", seed=14, dollars=120e6)                # E: a 3-for-1 in the liquid half, volume as traded
    names = ["REV", "PIN", "A", "B", "C", "D", "E", "F"]
    adj, raw, vol, _ = _block(*tickers)
    for block in (adj, raw, vol):
        block[120:123, 2] = np.nan                                               # A: a three-day hole
        block[280:, 3] = np.nan                                                  # B: stops trading for good on day 280
    dates = pd.bdate_range("2020-01-01", periods=N)
    frame = lambda x: pd.DataFrame(x.astype("float32"), index=dates, columns=names)  # noqa: E731
    fields = {"open": frame(adj), "high": frame(adj * 1.01), "low": frame(adj * 0.99), "close": frame(adj),
              "volume": frame(vol), "close_raw": frame(raw)}
    gone = clean.blank_pinned(fields, chunk=3, verbose=False)
    settings = {"universe": dict(UNIVERSE), "runs_dir": str(tmp_path / "runs"), "source": "eodhd", "root": str(tmp_path)}
    assets = pd.DataFrame({"ticker": names, "name": names, "type": "stock", "sector": None, "leveraged": False,
                           "inverse": False})
    fields["dollar_volume"], fields["volume_basis"] = dollarvolume.build(fields, assets, settings["universe"], chunk=3)
    fields["pinned"] = gone
    return Panel(settings, fields, pd.DataFrame(index=dates), "test", assets)


def test_the_less_traded_half_report(tmp_path, monkeypatch, capsys):
    pytest.importorskip("bidask")
    panel = _made_up_panel(tmp_path, monkeypatch)
    assert panel.volume_basis.loc["REV", "dollar volume"] == "as traded"
    out = lesstraded.run(panel.settings, panel, spread_step=2)
    text = capsys.readouterr().out
    rules, years, names = out["rules"], out["by_year"], out["names"]
    # REV is read as traded and sits below the median: rule C counts it, names it, and is missed (1 name in 4)
    c = names[names["rule"] == "C"]
    assert set(c["ticker"]) == {"REV"} and set(c["why"]) == {"read as traded"}
    assert rules["C"]["holds"] is False and rules["C"]["largest"] > 0.1 and rules["C"]["missed in"]
    assert np.isclose(years["on as-traded tickers"].max(), rules["C"]["largest"])
    # PIN's 200 pinned days were in the old less-traded half: rule F counts them and names PIN
    f = names[names["rule"] == "F"]
    assert set(f["ticker"]) == {"PIN"} and rules["F"]["holds"] is False and rules["F"]["year"] == 2020
    assert f["rows"].sum() * volumecheck.STEP > 100
    assert (years["at most: every pinned universe row"] >= years["rule F: old rows on pinned days"] - 1e-12).all()
    assert out["blocked"] and "nothing is run on returns for R19-1" in text
    assert "Rule C, 2020: 1 ticker. REV (" in text and "Rule F, 2020: 1 ticker. PIN (" in text
    # rule A is read on this half's splits only: B's adjusted 2-for-1 and REV's 1-for-400, whose volume is as traded
    # (slope 1, so the rule is missed); E's as-traded 3-for-1 is in the liquid half and PIN's cliff has no row near it
    assert out["near"] == {"less-traded half": 2, "liquid half": 1}
    assert rules["A"]["holds"] is False and rules["A"]["group"] == "over 100x" and 0.9 < rules["A"]["largest"] < 1.1
    assert abs(out["slopes"].loc["2x to 10x", "slope"]) < 0.15 and out["slopes"].loc["2x to 10x", "splits"] == 1
    everything = volumecheck.slopes(volumecheck.measure(panel)["events"], np.zeros(8, dtype=bool))
    assert everything.loc["2x to 10x", "splits"] == 2 and everything.loc["2x to 10x", "slope"] > 0.5
    assert rules["D"] == {"count": 0, "holds": True}
    # the description tables: A's hole in 2020 and B's stop in 2021 show up in the days ahead of their rows
    ahead = out["ahead"]
    assert ahead.loc[2020, "of which: a hole, trading resumes"] > 3 * ahead.loc[2020, "of which: the name stops trading for good"] > 0
    assert ahead.loc[2021, "of which: the name stops trading for good"] > 0.2 and ahead.loc[2021, "of which: a hole, trading resumes"] == 0
    assert np.allclose(ahead["a bar missing in the next 21 days"], ahead["of which: a hole, trading resumes"]
                       + ahead["of which: the name stops trading for good"])
    assert (ahead["liquid half, for comparison"] == 0).all()
    est = out["no_estimate"]
    assert est is not None and (est["rows read"] > 0).all() and est["no spread estimate"].between(0, 1).all()
    assert (est["no spread estimate"] >= est["of which: fewer than 126 bars"]).all()
    for part in ("# Data rules A to F for the less-traded half", "nothing is logged", "2024: MISSED.**", "Rule C: the specially",
                 "Rule F: tickers with pinned days", "Description only: bars missing", "Description only: rows with no spread",
                 "B. Unchanged", "E. Does not carry over"):
        assert part in text
    for word in ("Sharpe", "per yr", "drawdown", "excess", "forecast", "profit"):
        assert word not in text
    assert not (tmp_path / "runs" / "log.csv").exists()                # nothing is logged


def test_without_the_spread_package_the_rules_are_still_read(tmp_path, monkeypatch, capsys):
    import importlib.util

    panel = _made_up_panel(tmp_path, monkeypatch)
    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: None if name == "bidask" else real(name, *a))
    out = lesstraded.run(panel.settings, panel)
    assert out["no_estimate"] is None and "isn't installed" in capsys.readouterr().out and out["rules"]["C"]["holds"] is False


def test_nothing_to_do_on_synthetic_data(settings, panel):
    assert lesstraded.run(settings, panel) == {"skipped": True}
