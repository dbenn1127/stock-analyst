"""Dollar volume: the documented reading with the dividend drift taken out, the level tests that
say when it's impossible, and the old-against-new volume check."""
from __future__ import annotations

import numpy as np
import pandas as pd

from analyst.data import dollarvolume, splits, volumecheck
from analyst.data.panel import Panel

N = 300


def _ticker(events, vendor="adjusted", dividend_at=None, seed=0, dollars=20e6):
    """One company trading `dollars` a day. `events` maps a day to the split ratio taking effect then
    (2 = 2-for-1, 1/20 = 1-for-20 reverse). Returns (adjusted close, raw close, the vendor's volume,
    share volume as traded). `vendor` says what the vendor's volume really is: "adjusted" (in
    today's shares, as documented), "raw" (as traded) or "half" (only part of each split undone)."""
    rng = np.random.default_rng(seed)
    shares_per_original = np.ones(N)
    for day, ratio in events.items():
        shares_per_original[day:] *= ratio
    value = 50 * np.exp(np.cumsum(rng.normal(0, 0.01, N)))        # price of one original share
    raw = value / shares_per_original
    later = shares_per_original[-1] / shares_per_original         # today's shares per share on the day
    paid = np.ones(N)
    if dividend_at is not None:
        paid[:dividend_at] = 0.97                                  # a 3% dividend scales earlier adjusted closes
    adj = raw / later * paid
    traded = dollars / raw * np.exp(rng.normal(0, 0.2, N))
    vendor_volume = {"adjusted": traded * later, "raw": traded, "half": traded * np.sqrt(later)}[vendor]
    return adj, raw, vendor_volume, traded


def _block(*tickers):
    return [np.column_stack([t[i] for t in tickers]) for i in range(4)]


def test_splits_are_read_from_the_two_closes_and_dividends_are_not():
    adj, raw, _, _ = _ticker({100: 2, 200: 1 / 20}, dividend_at=50)
    step = splits.steps(adj[:, None], raw[:, None])[:, 0]
    assert set(np.flatnonzero(step)) == {100, 200}
    assert np.isclose(step[100], np.log(2)) and np.isclose(step[200], -np.log(20))
    later = np.exp(splits.later(step[:, None])[:, 0])
    assert np.isclose(later[0], 2 / 20) and np.isclose(later[150], 1 / 20) and later[250] == 1
    # a price so small that the vendor's 4 decimals jump around is noise, not a split
    tiny = np.round(raw * 1e-6, 4).clip(1e-4)
    flat = np.full(N, 40.0)
    assert not splits.steps(tiny[:, None], flat[:, None]).any()
    # the 3% dividend on day 50 is the only small step: earlier adjusted closes sit 3% low because of it
    drift = splits.dividend_drift(adj[:, None], raw[:, None])[:, 0]
    assert np.allclose(drift[:50], -np.log(0.97)) and np.allclose(drift[50:], 0)


UNIVERSE = {"min_price": 5, "min_dollar_volume": 5e6, "dollar_volume_window": 20, "min_history_days": 30}


def test_documented_reading_is_the_money_that_changed_hands():
    adj, raw, vol, true = _block(_ticker({100: 2, 200: 1 / 20}, "adjusted", dividend_at=50, seed=1),
                                 _ticker({}, "adjusted", seed=5))
    doc, traded = dollarvolume.readings(adj, raw, vol)
    assert np.allclose(doc, raw * true, rtol=1e-6)        # no cliff at either split, and the dividend doesn't move it
    old = adj * vol
    assert np.allclose(old[:50, 0] / doc[:50, 0], 0.97) and np.allclose(old[50:, 0], doc[50:, 0])
    assert np.allclose(doc[:, 1], old[:, 1])              # no dividends: exactly adjusted close x volume
    assert np.allclose(traded[200:], doc[200:], rtol=1e-6)  # nothing later: both readings agree
    assert np.allclose(traded[100:200, 0] * 20, doc[100:200, 0], rtol=1e-6)


def _decide(tickers, kinds, spy_dollars=30e9):
    spy = _ticker({}, "adjusted", seed=99, dollars=spy_dollars)
    adj, raw, vol, true = _block(*tickers)
    spy_doc = dollarvolume.readings(spy[0][:, None], spy[1][:, None], spy[2][:, None])[0][:, 0]
    dv, t = dollarvolume.decide(adj, raw, vol, spy_doc, np.array([k == "stock" for k in kinds]), UNIVERSE)
    return dv, t, raw * true


def test_as_traded_only_when_the_documented_number_is_impossible():
    tickers = [
        _ticker({}, "adjusted", seed=1),                          # 0 nothing special
        _ticker({150: 1 / 400}, "raw", seed=2),                   # 1 a 1-for-400 the vendor never adjusted: $8B a day
        _ticker({150: 1 / 20}, "raw", seed=3),                    # 2 a 1-for-20 never adjusted: $400M, possible
        _ticker({150: 1 / 20}, "raw", seed=4, dollars=6e9),       # 3 neither reading possible
        _ticker({250: 1 / 8}, "raw", seed=5, dollars=3e9),        # 4 too small a split for T1, but above SPY
        _ticker({250: 1 / 8}, "raw", seed=5, dollars=3e9),        # 5 the same numbers on a fund: T2 is stocks only
    ]
    dv, t, true = _decide(tickers, ["stock", "stock", "stock", "stock", "stock", "etf"], spy_dollars=10e9)
    assert list(t["dollar volume"]) == ["documented", "as traded", "documented", "missing", "as traded", "documented"]
    assert np.allclose(dv[:, 0], true[:, 0], rtol=1e-6) and np.allclose(dv[:, 1], true[:, 1], rtol=1e-6)
    assert np.isnan(dv[:, 3]).all()                               # left missing on every day, never guessed
    assert np.allclose(dv[:, 4], true[:, 4], rtol=1e-6)
    assert t.loc[1, "exposed days"] == 121 and t.loc[4, "exposed days"] == 0  # from the 30th day to the split: 400x apart
    assert t.loc[1, "documented: median on exposed days"] > dollarvolume.T1_LIMIT > t.loc[1, "as traded: median on exposed days"]
    assert t.loc[4, "documented: median vs SPY"] > 1 > t.loc[4, "as traded: median vs SPY"]
    # the known limit: a never-adjusted split whose documented number is still possible stays documented
    assert np.median(dv[:150, 2] / true[:150, 2]) > 15


def test_real_giants_stay_on_the_documented_reading():
    tickers = [
        _ticker({200: 1 / 20}, "adjusted", seed=1, dollars=1e9),   # AIG: $1B a day ahead of a 1-for-20
        _ticker({200: 1 / 10}, "adjusted", seed=2, dollars=3e9),   # Citi: $3B a day ahead of a 1-for-10
        _ticker({100: 7, 200: 4}, "adjusted", seed=3, dollars=10e9),  # Apple: forward splits, $10B a day
        _ticker({150: 5, 250: 3}, "adjusted", seed=4, dollars=14e9),  # Tesla, Nvidia at their busiest
    ]
    dv, t, true = _decide(tickers, ["stock"] * 4)
    assert (t["dollar volume"] == "documented").all()
    assert np.allclose(dv, true, rtol=1e-6)
    assert t.loc[0, "exposed days"] == 171 and t.loc[1, "exposed days"] == 0


def _panel(tmp_path, tickers, names, kinds=None):
    adj, raw, vol, true = _block(*tickers)
    dates = pd.bdate_range("2020-01-01", periods=N)
    frame = lambda x: pd.DataFrame(x.astype("float32"), index=dates, columns=names)  # noqa: E731
    fields = {"open": frame(adj), "high": frame(adj), "low": frame(adj), "close": frame(adj), "volume": frame(vol),
              "close_raw": frame(raw)}
    settings = {"universe": dict(UNIVERSE), "runs_dir": str(tmp_path / "runs"), "source": "eodhd", "root": str(tmp_path)}
    assets = pd.DataFrame({"ticker": names, "name": names, "type": kinds or "stock", "sector": None, "leveraged": False,
                           "inverse": False})
    fields["dollar_volume"], fields["volume_basis"] = dollarvolume.build(fields, assets, settings["universe"], chunk=3)
    return Panel(settings, fields, pd.DataFrame(index=dates), "test", assets), true


def test_panel_dollar_volume(tmp_path):
    tickers = [_ticker({150: 1 / 400}, "raw", seed=2), _ticker({100: 2}, "adjusted", dividend_at=50, seed=1),
               _ticker({}, "adjusted", seed=7, dollars=30e9), _ticker({150: 1 / 20}, "raw", seed=4, dollars=6e9)]
    panel, true = _panel(tmp_path, tickers, ["REV", "FWD", "SPY", "BOTH"], ["stock", "stock", "etf", "stock"])
    assert list(panel.volume_basis["dollar volume"]) == ["as traded", "documented", "documented", "missing"]
    dv = panel.dollar_volume.to_numpy()
    assert np.allclose(dv[:, :3], (panel.close_raw.to_numpy() * true)[:, :3], rtol=1e-4) and np.isnan(dv[:, 3]).all()
    assert np.allclose(panel.dollar_volume_of("REV").to_numpy(), dv[:, 0])
    adv = panel.avg_dollar_volume["REV"]
    assert 0.7 < adv.iloc[100] / adv.iloc[250] < 1.4  # the same $20M a day before and after the reverse split
    assert not panel.universe["BOTH"].any()            # no dollar volume, so never in the universe
    cut = panel.truncate(panel.dates[200])
    assert np.allclose(cut.dollar_volume.to_numpy()[:, :3], dv[:201, :3]) and cut.volume_basis is not None


def test_volume_check_reports_old_against_new(tmp_path, monkeypatch, capsys):
    from analyst import neutral

    monkeypatch.setattr(neutral, "MIN_BUCKET", 1)
    tickers = [_ticker({150: 1 / 400}, "raw", seed=1, dollars=20e6)]         # $8B a day before its split on the old number
    tickers += [_ticker({}, "adjusted", seed=10 + i, dollars=d) for i, d in enumerate([8e6, 20e6, 30e6, 40e6, 60e6])]
    tickers += [_ticker({120: 3}, "adjusted", dividend_at=200, seed=30, dollars=25e6),
                _ticker({250: 1 / 20}, "raw", seed=31, dollars=6e9),          # neither reading possible
                _ticker({200: 1 / 20}, "adjusted", seed=32, dollars=1e9),     # a real giant ahead of a reverse split
                _ticker({}, "adjusted", seed=33, dollars=30e9)]
    names = ["REV", "A", "B", "C", "D", "E", "FWD", "BOTH", "AIG", "SPY"]
    panel, _ = _panel(tmp_path, tickers, names, ["stock"] * 9 + ["etf"])
    out = volumecheck.run(panel.settings, panel, tickers=["REV", "NOPE"])
    text = capsys.readouterr().out
    t = out["tickers"]
    assert t.index[0] == "REV" and 300 < t.loc["REV", "old / new, at worst"] < 500  # about 400x overstated
    assert t.loc["REV", "dollar volume"] == "as traded" and t.loc["BOTH", "dollar volume"] == "missing"
    assert t.loc["AIG", "dollar volume"] == "documented" and 0.99 < t.loc["AIG", "old / new, at worst"] < 1.01
    assert 0.96 < t.loc["FWD", "old / new, at worst"] < 0.98                  # the dividend, taken out
    assert t.loc["REV", "days in liquid half, old"] > t.loc["REV", "days in liquid half, new"]
    assert t.loc["BOTH", "days in universe, new"] == 0 < t.loc["BOTH", "days in universe, old"]
    assert (out["as_traded"], out["missing"], out["trip_t1"], out["trip_t2"], out["overstated"]) == (1, 1, 2, 1, 1)
    years = out["by_year"]
    assert years["leave "].max() > 0 and (years["universe rows, old"] > 0).all()
    assert years["old liquid half on tickers now missing"].max() > 0
    assert years["liquid half on as-traded tickers"].max() == 0  # REV is too small for the liquid half as traded
    assert out["special_max"] == years["old liquid half on tickers now missing"].max() and "hold at most" in text
    assert out["slopes"].loc["reverse", "splits"] == 3 and out["slopes"].loc["forward", "slope"] < 0.4
    assert "2 trip T1 and 1 trip T2" in text and "1 are read as traded and 1 are left missing" in text
    assert "### REV" in text and "### NOPE" not in text and "tests 39 and 40" in text.lower()
    tl = volumecheck.timeline(panel, "REV")
    assert 300 < tl.loc[2020, "documented $M"] / tl.loc[2020, "as traded $M"] < 500
    assert np.isclose(tl.loc[2020, "used $M"], tl.loc[2020, "as traded $M"], rtol=1e-4)
    assert np.isclose(tl.loc[2020, "later split steps (x)"], 1 / 400) and np.isclose(tl.loc[2020, "adjusted / raw"], 400)


def test_volume_check_has_nothing_to_do_on_synthetic_data(settings, panel):
    assert panel.volume_basis is None and volumecheck.run(settings, panel) == {"skipped": True}


def test_a_break_in_the_adjusted_close_is_told_from_a_real_split():
    real = _ticker({150: 1 / 20}, "raw", seed=2)
    adj, raw, vol, true = _ticker({}, "adjusted", seed=3)
    adj = adj.copy()
    adj[:150] *= 5000                                   # a bad factor: the adjusted close falls 5000x in a day
    a, r, v, _ = _block(real, (adj, raw, vol, true))
    rows = volumecheck.step_rows(a, r, v).set_index("col")
    assert bool(rows.loc[0, "adjusted close steady"]) and not bool(rows.loc[1, "adjusted close steady"])
    summary = volumecheck.steady_summary(rows.reset_index())
    assert summary.loc["reverse, 10x to 100x", "adjusted close steady"] == 1
    assert summary.loc["reverse, over 100x", "adjusted close jumps"] == 1
    # the broken one: $20M a day reads as $100B on the documented reading, so it's read as traded
    dv, t, dollars = _decide([(adj, raw, vol, true)], ["stock"])
    assert t.loc[0, "dollar volume"] == "as traded" and np.allclose(dv[:, 0], dollars[:, 0], rtol=1e-6)


def test_turnover_is_dollar_volume_over_market_value(tmp_path, monkeypatch):
    from analyst.indicators import library

    panel, true = _panel(tmp_path, [_ticker({150: 1 / 400}, "raw", seed=2), _ticker({100: 2}, "adjusted", seed=1)],
                         ["REV", "FWD"])
    shares = pd.DataFrame(1e8, index=panel.dates, columns=panel.tickers)  # as reported on each day
    monkeypatch.setattr(library, "market_cap", lambda p: shares * p.close_raw)
    got = library.turnover(panel).iloc[30:]
    dollars = pd.DataFrame(true, index=panel.dates, columns=panel.tickers) * panel.close_raw
    want = (dollars.rolling(21).mean() / (shares * panel.close_raw)).iloc[30:]
    assert np.allclose(got, want, rtol=1e-3)  # the money that changed hands over the company's value, on either reading


def _pinned_ticker(seed=7, split_at=200, dollars=50e6):
    """A sinking company ahead of a 1-for-100,000 reverse split: one of today's shares was worth
    millions back then, so the vendor's adjusted close sits at its $1,000,000 cap until the split, and
    the vendor's volume is a handful of today's shares."""
    rng = np.random.default_rng(seed)
    raw = 50 * np.exp(np.cumsum(rng.normal(0, 0.01, N)))
    traded = dollars / raw * np.exp(rng.normal(0, 0.2, N))
    before = np.arange(N) < split_at
    adj = np.where(before, np.minimum(raw * 1e5, 1e6), raw)
    return adj, raw, np.where(before, np.round(traded * 1e-5), traded), traded


def test_pinned_adjusted_close_is_found_and_is_not_a_dividend():
    quiet = _ticker({}, "adjusted", seed=8)
    flat_price = np.full(N, 12.0)                                    # an illiquid stock: neither close moves
    tiny_adj, tiny_raw, tiny_vol, tiny_true = _ticker({250: 4000}, "adjusted", seed=9)
    tiny_adj = np.round(tiny_adj, 4)                                 # $0.0125 before the split: 4 decimals bite
    a, r, v, _ = _block(_pinned_ticker(), quiet, (flat_price, flat_price, quiet[2], quiet[3]),
                        (tiny_adj, np.round(tiny_raw, 4), tiny_vol, tiny_true))
    pin = splits.pinned(a, r)
    assert pin[:200, 0].all() and not pin[200:, 0].any()             # to the day before it comes loose, no further
    assert not pin[:, 1:].any()
    assert not splits.dividend_drift(a, r)[:, 0].any()               # the daily wobble in adjusted/raw is no dividend
    assert not splits.steps(a, r)[:200, 0].any()
    doc, traded = dollarvolume.readings(a, r, v)
    assert np.isnan(doc[:200, 0]).all() and np.isnan(traded[:200, 0]).all()   # no bar, no dollar volume
    assert 0.5 < np.median(doc[200:, 0]) / 50e6 < 2 and np.isfinite(doc[:, 1]).all()
    # with fewer than 20 such days in all, nothing is pinned
    short = _pinned_ticker(split_at=15)
    assert not splits.pinned(short[0][:, None], short[1][:, None]).any()


def test_pinned_bars_are_removed_from_the_panel(tmp_path, monkeypatch, capsys):
    from analyst import neutral
    from analyst.data import clean

    monkeypatch.setattr(neutral, "MIN_BUCKET", 1)
    tickers = [_pinned_ticker(dollars=300e6)] + [_ticker({}, "adjusted", seed=10 + i, dollars=d) for i, d in enumerate([8e6, 20e6, 30e6, 40e6])]
    names = ["PIN", "A", "B", "C", "D"]
    adj, raw, vol, true = _block(*tickers)
    dates = pd.bdate_range("2020-01-01", periods=N)
    frame = lambda x: pd.DataFrame(x.astype("float32"), index=dates, columns=names)  # noqa: E731
    fields = {"open": frame(adj), "high": frame(adj), "low": frame(adj), "close": frame(adj), "volume": frame(vol),
              "close_raw": frame(raw)}
    gone = clean.blank_pinned(fields, chunk=2, verbose=False)
    assert len(gone) == 200 and set(gone["ticker"]) == {"PIN"} and (gone["close"] == 1e6).all()
    for f in ("open", "high", "low", "close", "volume"):
        assert fields[f]["PIN"].iloc[:200].isna().all() and fields[f]["PIN"].iloc[200:].notna().all()
        assert fields[f]["A"].notna().all()
    assert fields["close_raw"]["PIN"].notna().all()
    settings = {"universe": dict(UNIVERSE), "runs_dir": str(tmp_path / "runs"), "source": "eodhd", "root": str(tmp_path)}
    assets = pd.DataFrame({"ticker": names, "name": names, "type": "stock", "sector": None, "leveraged": False,
                           "inverse": False})
    fields["dollar_volume"], fields["volume_basis"] = dollarvolume.build(fields, assets, settings["universe"])
    fields["pinned"] = gone
    panel = Panel(settings, fields, pd.DataFrame(index=dates), "test", assets)
    assert not panel.universe["PIN"].iloc[:229].any() and panel.universe["PIN"].iloc[229:].all()  # 30 days of history first
    assert panel.ret["PIN"].iloc[:201].isna().all()                   # no flat returns, and no cliff
    out = volumecheck.run(settings, panel, tickers=["PIN"])
    text = capsys.readouterr().out
    pins = out["pinned"]
    assert list(pins.index) == ["PIN"] and pins.loc["PIN", "pinned days"] == 200
    assert str(pins.loc["PIN", "first"]) == str(dates[0].date()) and str(pins.loc["PIN", "last"]) == str(dates[199].date())
    assert pins.loc["PIN", "adjusted close sat at"] == 1e6 and pins.loc["PIN", "of them in the old liquid half"] > 100
    assert out["pinned_in_universe"] == 0 and out["pinned_max"] > 0.1   # PIN was $60M a day at the cap: old liquid half
    assert out["by_year"]["old liquid half on pinned days"].max() == out["pinned_max"]
    assert "1 tickers have pinned days, 200 bars in all. Universe rows on a pinned day now: 0." in text
    tl = volumecheck.timeline(panel, "PIN")
    assert tl.loc[2020, "pinned days"] == 200 and np.isclose(tl.loc[2020, "adjusted / raw"], 1e6 / tl.loc[2020, "raw close"], rtol=0.2)
