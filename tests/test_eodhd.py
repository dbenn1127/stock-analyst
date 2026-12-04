"""EODHD and SEC downloaders against fake servers: no network, no key needed."""
from __future__ import annotations

import json
from urllib.parse import urlparse

import numpy as np
import pandas as pd
import pytest
import yaml

from analyst import store
from analyst.config import load_settings
from analyst.data import eodhd, sectors
from analyst.data.panel import load_panel

LAST = pd.Timestamp("2024-06-28")


def _history(n, price, vol, split_at=None, end=LAST, drift=0.0):
    dates = pd.bdate_range(end=end, periods=n)
    raw = price * np.cumprod(np.full(n, 1 + drift))
    adj = raw.copy()
    volume = np.full(n, float(vol))
    if split_at is not None:  # 2-for-1 split: raw price halves; adjusted and volume are restated
        raw[split_at:] = raw[split_at:] / 2
        adj = raw.copy()
        adj[:split_at] = raw[:split_at] / 2
        volume[:split_at] = volume[:split_at] * 2
    return [{"date": str(d.date()), "open": float(r), "high": float(r * 1.01), "low": float(r * 0.99),
             "close": float(r), "adjusted_close": float(a), "volume": float(v)}
            for d, r, a, v in zip(dates, raw, adj, volume)]


class FakeResp:
    def __init__(self, data, status=200):
        self._data, self.status_code, self.text = data, status, json.dumps(data)[:200]

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeServer:
    def __init__(self):
        self.calls = []
        self.split_seen = False

    def session(self):
        server = self

        class S:
            def get(self, url, params=None, timeout=None, headers=None):
                return server.route(url, params or {}, headers or {})
        return S()

    def route(self, url, params, headers):
        path = urlparse(url).path
        self.calls.append((path, dict(params)))
        if path.endswith("/exchange-symbol-list/US"):
            key = (int(params["delisted"]), params["type"])
            return FakeResp({
                (0, "common_stock"): [
                    {"Code": "AAA", "Name": "Alpha Corp", "Exchange": "NYSE", "Type": "Common Stock"},
                    {"Code": "TINY", "Name": "Tiny Co", "Exchange": "NASDAQ", "Type": "Common Stock"},
                    {"Code": "OTCX", "Name": "Pink Co", "Exchange": "PINK", "Type": "Common Stock"}],
                (0, "etf"): [{"Code": "LEV3", "Name": "Direxion Daily Bull 3X Shares", "Exchange": "NYSE ARCA",
                              "Type": "ETF"}],
                (1, "common_stock"): [{"Code": "GONE", "Name": "Gone Inc", "Exchange": "NYSE", "Type": "Common Stock"},
                                      {"Code": "AAA", "Name": "Old Alpha", "Exchange": "NYSE", "Type": "Common Stock"}],
                (1, "etf"): [],
            }[key])
        if "/eod/" in path:
            t = path.rsplit("/", 1)[-1].split(".")[0]
            if t == "AAA":
                end = pd.Timestamp("2024-07-03") if self.split_seen else LAST
                return FakeResp(_history(300, 100, 2e6, split_at=150, end=end))
            if t == "GONE":
                return FakeResp(_history(280, 20, 1e6, end=pd.Timestamp("2024-03-01"), drift=-0.001))
            if t == "TINY":
                return FakeResp(_history(300, 2, 1e5))
            if t == "LEV3":
                return FakeResp(_history(300, 40, 5e5))
            raise AssertionError(f"should not download {t}")
        if path.endswith("/eod-bulk-last-day/US"):
            d = params["date"]
            shown = "2024-07-03" if d == "2024-07-04" else d  # holiday returns the previous day
            if params.get("type") == "splits":
                if d == "2024-07-03":
                    self.split_seen = True
                    return FakeResp([{"code": "AAA", "exchange": "US", "date": d, "split": "2.000000/1.000000"}])
                return FakeResp([])
            if params.get("type") == "dividends":
                return FakeResp([])
            rows = []
            for code, px in (("AAA", 51.0), ("LEV3", 40.0), ("OTCX", 3.0)):
                rows.append({"code": code, "exchange_short_name": "US", "date": shown, "open": px, "high": px,
                             "low": px, "close": px, "adjusted_close": px, "volume": 1e6})
            return FakeResp(rows)
        if path.endswith("company_tickers.json"):
            return FakeResp({"0": {"cik_str": 1, "ticker": "AAA", "title": "Alpha"}})
        if "submissions" in path:
            return FakeResp({"sic": "3571", "sicDescription": "Electronic Computers"})
        raise AssertionError(f"unexpected URL {url}")


@pytest.fixture()
def env(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.yaml").write_text(yaml.safe_dump({
        "source": "eodhd",
        "eodhd": {"start_date": "2023-01-01", "threads": 2, "requests_per_minute": 1e9},
        "sec": {"user_agent": "Test Person test@example.com"},
        "universe": {"min_history_days": 50, "min_dollar_volume": 1_000_000},
    }))
    monkeypatch.setenv("EODHD_API_KEY", "fake")
    server = FakeServer()
    monkeypatch.setattr(eodhd.requests, "Session", server.session)
    monkeypatch.setattr(sectors.requests, "Session", server.session)
    return load_settings(root=tmp_path), server


def test_reference_labels(env):
    s, _ = env
    df = eodhd.fetch_reference(s).set_index("ticker")
    assert df.loc["OTCX", "type"] == "otc"
    assert df.loc["LEV3", "type"] == "etf" and df.loc["LEV3", "leveraged"]
    assert df.loc["AAA", "active"]  # the reused symbol keeps its active listing


def test_backfill_update_and_panel(env):
    s, server = env
    eodhd.fetch_reference(s)
    budget = eodhd.Budget(s["eodhd"]["daily_call_budget"])
    assert eodhd.backfill(s, budget)
    downloaded = {p[0].rsplit("/", 1)[-1] for p in server.calls if "/eod/" in p[0]}
    assert downloaded == {"AAA.US", "GONE.US", "TINY.US", "LEV3.US"}, "OTC tickers are skipped"

    root = eodhd._root(s)
    (root / "manifest.json").write_text(json.dumps({"through": str(LAST.date())}))
    eodhd.update(s, budget, end="2024-07-05")
    daily = sorted(p.stem for p in store.data_files(root / "daily"))
    assert daily == ["2024-07-01", "2024-07-02", "2024-07-03", "2024-07-05"], "the holiday is skipped"
    assert sum(1 for p, _ in server.calls if p.endswith("/eod/AAA.US")) == 2, "split triggers a fresh history"
    assert json.loads((root / "manifest.json").read_text())["through"] == "2024-07-05"

    panel = load_panel(s, rebuild=True, verbose=False)
    assert set(panel.tickers) == {"AAA", "GONE", "LEV3"}, "never-tradable and OTC tickers are dropped"
    assert panel.close_raw is not None
    aaa = panel.close["AAA"].dropna()
    assert (aaa.pct_change().abs().dropna() < 0.05).all(), "adjusted prices have no split cliff"
    assert np.isclose(panel.close_raw["AAA"].dropna().iloc[0], 100, rtol=1e-3), "raw close kept for the $5 filter"
    assert panel.dates[-1] == pd.Timestamp("2024-07-05")
    # dollar volume is the money that changed hands: the vendor restates volume before the split (4M of today's
    # shares at $50 adjusted), which is the 2M shares at $100 that really traded
    split_day = aaa.index[150]
    assert np.isclose(panel.volume["AAA"].loc[:split_day].iloc[-20:-1].median(), 4e6)
    assert (panel.volume_basis["dollar volume"] == "documented").all() and list(panel.volume_basis.index) == list(panel.tickers)
    dv = panel.dollar_volume["AAA"].dropna()
    assert np.isclose(dv.loc[:split_day].iloc[-2], 100 * 2e6, rtol=0.01) and np.isclose(dv.loc[split_day:].iloc[1], 50 * 2e6, rtol=0.01)
    assert panel.assets.loc["LEV3", "leveraged"]


def test_sec_sectors(env):
    s, _ = env
    eodhd.fetch_reference(s)
    out = sectors.fetch(s)
    assert out.set_index("ticker").loc["AAA", "sector"] == "Technology"


def test_sic_mapping_examples():
    assert sectors.sic_to_sector("2834") == "Health Care"     # pharmaceuticals
    assert sectors.sic_to_sector("6022") == "Financials"      # banks
    assert sectors.sic_to_sector("6798") == "Real Estate"     # REITs
    assert sectors.sic_to_sector("1311") == "Energy"          # oil and gas
    assert sectors.sic_to_sector("4911") == "Utilities"
    assert sectors.sic_to_sector("7372") == "Technology"      # software
    assert sectors.sic_to_sector("5812") == "Consumer Discretionary"  # restaurants
    assert sectors.sic_to_sector(None) is None


def test_errors_never_show_the_key(monkeypatch):
    import requests

    from analyst.data import http

    monkeypatch.setenv("EODHD_API_KEY", "SUPERSECRET42")
    monkeypatch.setattr(http.time, "sleep", lambda s: None)

    class Broken:
        def get(self, url, params=None, timeout=None, headers=None):
            raise requests.ConnectionError("Max retries exceeded with url: /api/eod/X.US?api_token=SUPERSECRET42")

    with pytest.raises(http.RequestFailed) as err:
        http.get(Broken(), "https://eodhd.com/api/eod/X.US", {"api_token": "SUPERSECRET42"}, quiet=True)
    assert "SUPERSECRET42" not in str(err.value)
    assert http.scrub("token=SUPERSECRET42") == "token=***"


def test_final_bulk_day_replaces_half_finished_history_bar(env):
    import os
    import time

    s, _ = env
    eodhd.fetch_reference(s)
    root = eodhd._root(s)
    hist = root / "history"
    rows = pd.DataFrame(_history(300, 100, 2e6))
    rows["date"] = pd.to_datetime(rows["date"])
    half = rows.copy()
    half.loc[half.index[-1], ["volume"]] = np.nan  # a bar caught mid-session
    store.save(half[eodhd.COLUMNS], hist / "AAA")
    old = time.time() - 3600
    for f in hist.iterdir():
        os.utime(f, (old, old))
    final = rows.tail(1).assign(ticker="AAA")[["ticker"] + eodhd.COLUMNS]
    store.save(final.reset_index(drop=True), root / "daily" / str(rows["date"].iloc[-1].date()))
    long = eodhd.load_long(s)
    last = long[long["ticker"] == "AAA"].sort_values("date").iloc[-1]
    assert last["volume"] == pytest.approx(2e6), "the bulk file's final bar wins"


def test_load_long_since_keeps_only_recent_rows(env):
    s, _ = env
    eodhd.fetch_reference(s)
    assert eodhd.backfill(s, eodhd.Budget(s["eodhd"]["daily_call_budget"]))
    full = eodhd.load_long(s)
    cut = full["date"].sort_values().iloc[len(full) // 2]
    recent = eodhd.load_long(s, since=cut)
    assert recent["date"].min() >= cut and len(recent) < len(full)


def test_company_screen_prices_use_looser_rules(env):
    from analyst import companies

    s, _ = env
    eodhd.fetch_reference(s)
    assert eodhd.backfill(s, eodhd.Budget(s["eodhd"]["daily_call_budget"]))
    px = companies.recent_prices(s, years=10)
    assert "AAA" in px.tickers and "TINY" not in px.tickers  # TINY trades about $200k a day, under the zone floor
    assert px.dollar_volume.shape == px.close_raw.shape
