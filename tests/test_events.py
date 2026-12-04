"""R10-1 fast-event log: forward-only, append-only, and the before/after-fill returns."""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd

from analyst import events


def test_anchors_follow_the_close():
    dates = pd.bdate_range("2026-11-30", "2026-12-04")
    t = pd.Series(pd.to_datetime(["2026-12-01 10:00", "2026-12-01 17:00", "2026-12-01 08:00",
                                  "2026-11-29 12:00"]).tz_localize(events.NY))
    k, prev = events.anchors(dates, t)
    # during the session -> that day's close; after 4 pm -> next day; pre-market -> that day; Sunday -> Monday
    assert k.tolist() == [1, 2, 1, 0] and prev.tolist() == [0, 1, 0, -1]


def test_returns_split_at_our_fill(panel):
    log = pd.DataFrame({"event_id": ["e1"], "kind": ["news"], "type": ["news:product"],
                        "ticker": [str(panel.tickers[0])],
                        "time": [pd.Timestamp(panel.dates[-40]).tz_localize(events.NY) + pd.Timedelta(hours=11)],
                        "time_known": [True], "direction": [1.0], "surprise": [2.0], "detail": [""], "logged_at": [None]})
    r = events.compute_returns(panel, log).iloc[0]
    j, k = 0, len(panel.dates) - 40
    C, O = panel.close.to_numpy(), panel.open.to_numpy()
    raw_to_fill = O[k + 1, j] / C[k - 1, j] - 1
    raw_5d = C[k + 5, j] / O[k + 1, j] - 1
    assert np.isfinite(r).all()
    assert abs(r["to_fill"] - raw_to_fill) < 0.05 and abs(r["fill_5d"] - raw_5d) < 0.1  # market-adjusted
    late = log.assign(time=[pd.Timestamp(panel.dates[-3]).tz_localize(events.NY) + pd.Timedelta(hours=11)])
    r2 = events.compute_returns(panel, late).iloc[0]
    assert np.isfinite(r2["to_fill"]) and np.isnan(r2["fill_21d"])  # not enough days yet


def test_log_is_forward_only_and_append_only(settings, panel, monkeypatch, tmp_path):
    s = copy.deepcopy(settings)
    s["data_dir"] = str(tmp_path)
    (tmp_path / "events").mkdir()
    (tmp_path / "events" / "start.txt").write_text(str(panel.dates[-10].date()))
    t = str(panel.tickers[0])
    ev = pd.DataFrame({"event_id": ["old", "new"], "kind": "news", "type": "news:legal", "ticker": t,
                       "time": [pd.Timestamp(panel.dates[-50]), pd.Timestamp(panel.dates[-5])],
                       "time_known": True, "direction": -1.0, "surprise": 1.0, "detail": ""})
    ev["time"] = ev["time"].dt.tz_localize(events.NY) + pd.Timedelta(hours=12)
    empty = pd.DataFrame(columns=events.COLUMNS[:-1])
    monkeypatch.setattr(events, "news_events", lambda s: ev)
    monkeypatch.setattr(events, "filing_events", lambda s: empty)
    monkeypatch.setattr(events, "insider_events", lambda s: empty)
    monkeypatch.setattr("analyst.data.panel.load_panel", lambda *a, **k: panel)
    full = events.update(s)
    assert full["event_id"].tolist() == ["new"]  # before the log started: never logged
    events.update(s)
    assert len(list((tmp_path / "events" / "log").glob("*.parquet"))) == 1  # nothing new, nothing written
    table = events.report(s)
    assert table.loc["news:legal", "events"] == 1
