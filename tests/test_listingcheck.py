"""Listing check: labels and numbers that don't fit a US listing, and the exclusions file."""
from __future__ import annotations

import pandas as pd

from analyst.data import listingcheck, panel as panel_mod


def test_texas_exchange_is_us_and_foreign_labels_are_flagged():
    m = pd.DataFrame({"exchange": ["NYSE", "TXSE", "LSE", "NASDAQ"], "currency": ["USD", "USD", "GBX", "EUR"]},
                     index=["A", "TXCP", "B", "C"])
    assert listingcheck.flag(m).tolist() == [False, False, True, True]


def test_numbers_that_dont_fit_a_us_label():
    m = pd.DataFrame({"type": ["stock", "stock", "stock", "etf", "stock"],
                      "median $ volume (M)": [193_600.0, 2_500.0, 2_500.0, 30_000.0, 800.0],
                      "isin": [None, "", "US0378331005", "", ""],
                      "sec id": [False, False, True, False, False]},
                     index=["HSBA", "FOREIGN", "BIGUS", "SPY", "SMALL"])
    why = listingcheck.suspects(m)
    assert "beyond any US stock" in why["HSBA"] and "no ISIN" in why["FOREIGN"]
    assert why["BIGUS"] == "" and why["SPY"] == "" and why["SMALL"] == ""
    assert "beyond" in listingcheck.suspects(m.drop(columns=["isin", "sec id"]))["HSBA"]  # the volume rule alone


def test_excluded_tickers_never_enter_the_universe(panel, settings, monkeypatch):
    t = str(panel.universe.any()[lambda s: s].index[0])
    monkeypatch.setattr(panel_mod, "universe_exclusions", lambda s: {t: "test"})
    assets = panel_mod._load_assets(settings)
    assert assets.loc[assets["ticker"] == t, "type"].iloc[0] == "excluded"
    assert "excluded" not in settings["universe"].get("include_types", ["stock", "etf"])
    assert (assets.loc[assets["ticker"] != t, "type"] != "excluded").all()


def test_exclusions_file_is_read(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "universe_exclusions.yaml").write_text("HSBA: London pence under a US label\n")
    assert panel_mod.universe_exclusions({"root": str(tmp_path)}) == {"HSBA": "London pence under a US label"}
    assert panel_mod.universe_exclusions({"root": str(tmp_path / "nowhere")}) == {}
