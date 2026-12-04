"""Dollar volume as it traded: splits read from the two closes, the vendor's volume basis read per
ticker, and the old-against-new volume check."""
from __future__ import annotations

import numpy as np
import pandas as pd

from analyst.data import splits, volumecheck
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


def test_volume_as_traded_is_recovered_whatever_the_vendor_did():
    documented = _ticker({100: 2, 200: 1 / 20}, "adjusted", dividend_at=50, seed=1)
    unadjusted = _ticker({150: 1 / 20}, "raw", seed=2)       # a big reverse split the vendor never adjusted
    partly = _ticker({150: 1 / 400}, "half", seed=3)         # only part of it undone
    small = _ticker({150: 2}, "raw", seed=4)                 # too small a split to tell on its own
    plain = _ticker({}, "adjusted", seed=5)
    adj, raw, vol, true = _block(documented, unadjusted, partly, small, plain)
    traded, code, ev = splits.traded(adj, raw, vol)
    assert list(code) == [splits.ADJUSTED, splits.AS_TRADED, splits.UNCLEAR, splits.ADJUSTED, splits.ADJUSTED]
    assert np.allclose(traded[:, 0], true[:, 0], rtol=1e-6)   # later splits undone
    assert np.allclose(traded[:, 1], true[:, 1], rtol=1e-6)   # used as it is: undoing it again would be 20x off
    assert np.isnan(traded[:150, 2]).all() and np.isfinite(traded[150:, 2]).all()  # not guessed before the split
    assert np.allclose(traded[:, 4], true[:, 4])
    # dollar volume is the money that changed hands: no cliff at a split, and the dividend doesn't move it
    dollars = raw * traded
    assert 0.8 < np.median(dollars[:100, 0]) / np.median(dollars[210:, 0]) < 1.25
    old = adj * vol
    assert np.median(old[:140, 1]) / np.median(old[160:, 1]) > 15  # the old number: 20x too big before the split


def _panel(tmp_path, tickers, names):
    adj, raw, vol, true = _block(*tickers)
    dates = pd.bdate_range("2020-01-01", periods=N)
    frame = lambda x: pd.DataFrame(x.astype("float32"), index=dates, columns=names)  # noqa: E731
    traded = splits.traded(adj, raw, vol)[0]
    fields = {"open": frame(adj), "high": frame(adj), "low": frame(adj), "close": frame(adj), "volume": frame(vol),
              "close_raw": frame(raw), "volume_traded": frame(traded)}
    settings = {"universe": {"min_price": 5, "min_dollar_volume": 5e6, "dollar_volume_window": 20,
                             "min_history_days": 30}, "runs_dir": str(tmp_path / "runs"), "source": "eodhd",
                "root": str(tmp_path)}
    assets = pd.DataFrame({"ticker": names, "name": names, "type": "stock", "sector": None, "leveraged": False,
                           "inverse": False})
    return Panel(settings, fields, pd.DataFrame(index=dates), "test", assets), true


def test_panel_dollar_volume_is_as_traded(tmp_path):
    panel, true = _panel(tmp_path, [_ticker({150: 1 / 20}, "raw", seed=2), _ticker({100: 2}, "adjusted", dividend_at=50, seed=1)],
                         ["REV", "FWD"])
    dv = panel.dollar_volume.to_numpy()
    assert np.allclose(dv, panel.close_raw.to_numpy() * true, rtol=1e-4)
    assert np.allclose(panel.dollar_volume_of("REV").to_numpy(), dv[:, 0])
    adv = panel.avg_dollar_volume["REV"]
    assert 0.7 < adv.iloc[100] / adv.iloc[250] < 1.4  # the same $20M a day before and after the reverse split


def test_volume_check_reports_old_against_new(tmp_path, monkeypatch, capsys):
    from analyst import neutral

    monkeypatch.setattr(neutral, "MIN_BUCKET", 1)
    tickers = [_ticker({150: 1 / 50}, "raw", seed=1, dollars=6e6)]          # in the old liquid half only by hindsight
    tickers += [_ticker({}, "adjusted", seed=10 + i, dollars=d) for i, d in enumerate([8e6, 20e6, 30e6, 40e6, 60e6])]
    tickers += [_ticker({120: 3}, "adjusted", seed=30, dollars=25e6), _ticker({150: 1 / 400}, "half", seed=31)]
    names = ["REV", "A", "B", "C", "D", "E", "FWD", "MIX"]
    panel, _ = _panel(tmp_path, tickers, names)
    out = volumecheck.run(panel.settings, panel)
    text = capsys.readouterr().out
    t = out["tickers"]
    assert t.index[0] == "REV" and 30 < t.loc["REV", "old / as traded, at worst"] < 80  # about 50x overstated
    assert t.loc["REV", "volume basis"] == "as traded" and t.loc["MIX", "volume basis"] == "unclear"
    assert t.loc["REV", "days in liquid half, old"] > t.loc["REV", "days in liquid half, new"]
    assert out["overstated"] >= 1 and out["basis"]["as traded"] == 1 and out["basis"]["unclear"] == 1
    assert t.loc["MIX", "days in universe, new"] < t.loc["MIX", "days in universe, old"]  # missing before its split
    years = out["by_year"]
    assert years["leave "].max() > 0 and (years["universe rows, old"] > 0).all()
    assert out["slopes"].loc["reverse", "splits"] == 2 and out["slopes"].loc["forward", "slope"] < 0.4
    assert out["turnover_off"] > 0  # REV's old turnover was 50x too small before its split
    assert "Old against new" in text and "tests 39 and 40" in text.lower()


def test_volume_check_has_nothing_to_do_on_synthetic_data(settings, panel):
    assert panel.volume_traded is None and volumecheck.run(settings, panel) == {"skipped": True}
