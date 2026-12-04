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


def test_pence_twin_and_more_volume_than_spy():
    import numpy as np
    idx = pd.bdate_range("2020-01-01", periods=100)
    price = pd.DataFrame({"HSBA": 600.0, "HSBC": 40.0, "BRKA": 300_000.0, "BRKB": 200.0, "LONE": 50.0}, index=idx)
    inside = pd.DataFrame(True, index=idx, columns=price.columns)
    m = pd.DataFrame({"name": ["HSBC Holdings PLC", "HSBC Holdings PLC ADR", "Berkshire Hathaway Inc Class A",
                               "Berkshire Hathaway Inc Class B", "Lone Co"],
                      "type": "stock", "median $ volume (M)": [900.0, 80.0, 300.0, 900.0, 5.0],
                      "isin": [None, "US4042804066", "US0846701086", "US0846707026", "US1"],
                      "sec id": [False, True, True, True, True]}, index=price.columns)
    assert listingcheck.name_key("HSBC Holdings PLC ADR") == listingcheck.name_key("HSBC Holdings plc") == "hsbc"
    m["price twin"] = listingcheck.price_twins(m, price, inside)
    assert m["price twin"].tolist() == ["HSBC (15x)", "", "BRKB (1,500x)", "", ""]
    m["volume vs SPY"] = [0.2, 0.01, 0.01, 0.03, 1.4]
    why = listingcheck.suspects(m)
    assert "namesake HSBC" in why["HSBA"] and why["BRKA"] == ""  # a share class has an ISIN and an SEC id
    assert "SPY" in why["LONE"] and why["HSBC"] == "" and why["BRKB"] == ""
    inside["HSBA"] = np.arange(100) < 30  # too few shared days to compare
    assert listingcheck.price_twins(m, price, inside)["HSBA"] == ""


def test_proposed_rule_spots_warrants_units_and_baby_bonds():
    from analyst.data import listingcheck

    members = pd.DataFrame({"name": ["Bank of America Warrants Class A", "Shell Midstream Acquisition Units", "Unit Corporation",
                                     "Berkshire Hathaway Inc Class B", "DTE Energy 2016 Series F 6% Junior Subordinated Debentures",
                                     "QuantumScape Corp", "United Rentals Inc", "Citigroup Inc"]},
                           index=["BAC-WS-A", "SHLL-U", "UNT", "BRK-B", "DTY", "QS-WT", "URI", "C"])
    hit = listingcheck.not_shares(members)
    assert list(hit[hit].index) == ["BAC-WS-A", "SHLL-U", "DTY", "QS-WT"]


def test_warrants_units_and_baby_bonds_are_kept_out_of_the_universe(tmp_path):
    from analyst import store

    names = {"BAC": "Bank of America Corp", "BAC-WS-A": "Bank of America Warrants Class A", "SHLL-U": "Shell Midstream Units",
             "DTY": "DTE Energy 6% Junior Subordinated Debentures", "UNT": "Unit Corporation", "KEEP-U": "Kept By Hand Units",
             "OTCW": "Pink Sheet Warrants", "SPY": "SPDR S&P 500 ETF Trust"}
    kinds = {"OTCW": "otc", "SPY": "etf"}
    store.save(pd.DataFrame({"ticker": list(names), "name": list(names.values()),
                             "type": [kinds.get(t, "stock") for t in names], "sector": None, "leveraged": False,
                             "inverse": False}), tmp_path / "data" / "raw" / "reference" / "assets")
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "asset_overrides.yaml").write_text("KEEP-U: {type: stock}\n")
    settings = {"data_dir": str(tmp_path / "data"), "root": str(tmp_path)}
    kind = panel_mod._load_assets(settings).set_index("ticker")["type"]
    assert kind[["BAC-WS-A", "SHLL-U", "DTY"]].eq(panel_mod.NOT_SHARES).all()
    assert kind[["BAC", "UNT", "KEEP-U"]].eq("stock").all() and kind["SPY"] == "etf" and kind["OTCW"] == "otc"
    assert panel_mod.NOT_SHARES not in ["stock", "etf"]  # the only types the universe takes
