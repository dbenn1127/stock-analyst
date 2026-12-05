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
    # rule C counts every universe row of a missing ticker, name 2 in the old liquid half as well as name 5
    assert np.allclose(y["every missing ticker's universe rows"], [4 / 12, 4 / 12])
    assert np.allclose(y["rule C: specially treated, together"], [2 / 8 + 4 / 12, 2 / 6 + 4 / 12])
    # rule F counts every pinned universe row: name 0 (old liquid half) in 2010, name 9 in 2011
    assert np.allclose(y["rule F: every pinned universe row"], [2 / 12, 2 / 12])
    # description: the part the old number itself put in this half
    assert np.allclose(y["of the missing rows: put in this half by the old number"], [2 / 12, 2 / 12])   # name 5 only
    assert np.allclose(y["of the pinned rows: put in this half by the old number"], [0, 2 / 12])         # name 9 only
    names = lesstraded.names_by_year(dates, pd.Index(list("abcdefghij")), old, new, code, pinned)
    here, there = lesstraded.HERE, lesstraded.THERE
    got = {(r.rule, r.year, r.ticker, r._5): r.rows for r in names.itertuples()}
    assert names.columns[4] == "half the dollar volume put it in"
    assert got == {("C", 2010, "e", here): 2, ("C", 2011, "e", here): 2, ("C", 2010, "f", here): 2, ("C", 2011, "f", here): 2,
                   ("C", 2010, "c", there): 2, ("C", 2011, "c", there): 2, ("F", 2010, "a", there): 2, ("F", 2011, "j", here): 2}
    c = names[names["rule"] == "C"].groupby("year")["share of the half's rows"].sum()
    assert np.allclose(c, y["rule C: specially treated, together"])                    # the names add up to the rule
    f = names[names["rule"] == "F"].groupby("year")["share of the half's rows"].sum()
    assert np.allclose(f, y["rule F: every pinned universe row"])


def test_the_rules_are_read_as_written():
    years = pd.DataFrame({"less-traded-half rows, old": [100, 1000, 1000, 1000, 0, 1000],
                          "rule C: specially treated, together": [0.9, 0.004, 0.005, 0.002, np.nan, 0.9],
                          "rule F: every pinned universe row": [0.9, 0.001, 0.0061, 0.0051, np.nan, 0.9]},
                         index=[2008, 2009, 2013, 2024, 2020, 2025])
    slope = pd.DataFrame({"splits": [50, 20, 12, 30, 8], "slope": [0.9, 0.9, 0.10, 0.15, -0.3]},
                         index=["all", "reverse", "under 2x", "2x to 10x", "over 100x"])
    r = lesstraded.read_rules(years, slope, undocumented=0)
    assert r["years judged"] == 3                                      # 2008 and 2025 are outside; 2020 has no rows
    assert r["C"] == {"largest": 0.005, "year": 2013, "missed in": [], "holds": True}       # exactly at the limit holds
    assert r["F"]["holds"] is False and r["F"]["missed in"] == [2013, 2024] and r["F"]["year"] == 2013
    assert r["A"] == {"largest": 0.15, "group": "2x to 10x", "splits": 30, "holds": True}  # the size groups only
    assert r["D"] == {"count": 0, "holds": True}
    assert lesstraded.missed(r) == ["F (pinned rows: 0.61% in 2013, over the limit in 2 of 3 years)"]
    # a miss of A or of D blocks too, and A's line names the group and how many splits it has
    slope.loc["10x to 100x"] = [7, 0.16]
    years["rule F: every pinned universe row"] = 0.001
    worse = lesstraded.read_rules(years, slope, undocumented=2)
    assert worse["A"]["holds"] is False and worse["A"]["group"] == "10x to 100x" and worse["D"]["holds"] is False
    assert lesstraded.missed(worse) == ["A (splits 10x to 100x: slope +0.16 over 7 splits)",
                                        "D (2 tickers specially treated without tripping a level test)"]
    fine = lesstraded.read_rules(years, slope.drop(index="10x to 100x"), undocumented=0)
    assert lesstraded.missed(fine) == []
    empty = lesstraded.read_rules(years.iloc[:1], slope.iloc[:2], 0)
    assert empty["C"]["holds"] is None and empty["F"]["holds"] is None and empty["A"]["holds"] is None
    assert lesstraded.missed(empty) == []                              # nothing to read is not a miss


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
    """Ten names: an as-traded reverse splitter and a pinned one among the less traded, six ordinary
    ones, and two that the old dollar volume put in the liquid half: one left missing, one pinned."""
    from analyst import neutral
    from analyst.data import clean

    monkeypatch.setattr(neutral, "MIN_BUCKET", 1)
    tickers = [_ticker({150: 1 / 400}, "raw", seed=1, dollars=20e6),            # REV: read as traded, $20M a day
               _pinned_ticker(dollars=40e6)]                                     # PIN: about $8M a day on the old number
    tickers += [_ticker({}, "adjusted", seed=10 + i, dollars=d) for i, d in enumerate([7e6, 11e6, 60e6, 80e6, 120e6, 200e6])]
    tickers[3] = _ticker({100: 2}, "adjusted", seed=11, dollars=11e6)            # B: a 2-for-1 in the less-traded half
    tickers[6] = _ticker({100: 3}, "raw", seed=14, dollars=120e6)                # E: a 3-for-1 in the liquid half, volume as traded
    tickers += [_ticker({250: 1 / 20}, "raw", seed=31, dollars=6e9),             # BOTH: neither reading possible, left missing
                _pinned_ticker(seed=8, dollars=600e6)]                           # BIG: about $120M a day on the old number
    names = ["REV", "PIN", "A", "B", "C", "D", "E", "F", "BOTH", "BIG"]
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
    here, there, where = lesstraded.HERE, lesstraded.THERE, "half the dollar volume put it in"
    assert panel.volume_basis.loc["BOTH", "dollar volume"] == "missing"
    # rule C: REV is read as traded and sits below the median; BOTH is left missing, and its old rows sat in the
    # liquid half ($120B a day on the old number) but count against this half all the same
    c = names[names["rule"] == "C"]
    assert set(zip(c["ticker"], c["why"], c[where])) == {("REV", "read as traded", here), ("BOTH", "left missing", there)}
    assert rules["C"]["holds"] is False and rules["C"]["largest"] > 0.4 and rules["C"]["missed in"] == [2020, 2021]
    assert np.allclose(years["rule C: specially treated, together"],
                       years["on as-traded tickers"] + years["every missing ticker's universe rows"])
    assert (years["every missing ticker's universe rows"] > 0.1).all()
    assert (years["of the missing rows: put in this half by the old number"] == 0).all()
    # rule F: PIN's pinned days were in the old less-traded half, BIG's in the old liquid half; both count
    f = names[names["rule"] == "F"]
    assert set(zip(f["ticker"], f[where])) == {("PIN", here), ("BIG", there)} and rules["F"]["holds"] is False
    assert years.loc[2020, "rule F: every pinned universe row"] > 1.8 * years.loc[2020, "of the pinned rows: put in this half by the old number"] > 0
    assert f["rows"].sum() * volumecheck.STEP > 250
    # any miss blocks, and the sentence names each rule that is missed
    assert out["blocked"] and "nothing is run on returns for R19-1" in text
    assert "**Missed: A (splits over 100x: slope +" in text and "; C (specially treated tickers: " in text
    assert "; F (pinned rows: " in text and "; D (" not in text
    assert "Rule C, 2020: 2 tickers. " in text and "BOTH (" in text and f", {there})" in text and f", {here})" in text
    assert "Rule F, 2020: 2 tickers. " in text
    table = text.split("### Rule C: the specially treated tickers")[1].split("###")[0]
    assert "| BOTH | BOTH | left missing | liquid half |" in table and "| REV | REV | read as traded | less-traded half |" in table
    # rule A is read on this half's splits only: B's adjusted 2-for-1 and REV's 1-for-400, whose volume is as traded
    # (slope 1, so the rule is missed); E's as-traded 3-for-1 is in the liquid half and the pinned names' cliffs and
    # BOTH's split have no row of the half near them
    assert out["near"]["less-traded half"] == 2 and out["near"]["liquid half"] >= 1
    assert rules["A"]["holds"] is False and rules["A"]["group"] == "over 100x" and 0.9 < rules["A"]["largest"] < 1.1
    assert abs(out["slopes"].loc["2x to 10x", "slope"]) < 0.15 and out["slopes"].loc["2x to 10x", "splits"] == 1
    everything = volumecheck.slopes(volumecheck.measure(panel)["events"], np.zeros(10, dtype=bool))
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
                 "Rule F: tickers with pinned universe rows", "Description only: bars missing", "Description only: rows with no spread",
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
