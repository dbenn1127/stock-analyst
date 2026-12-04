"""R7-4 live news: anonymising, de-duplicating, batch requests, collecting, knowable days, features."""
from __future__ import annotations

import copy
import json
import sys
import types

import numpy as np
import pandas as pd
import pytest

from analyst import news


def test_anonymise_hides_name_and_ticker():
    t = news.anonymise("Apple Inc. beat estimates; AAPL rose and $AAPL.US options jumped. Apple's CEO spoke.",
                       "AAPL", "Apple Inc")
    assert "Apple" not in t and "AAPL" not in t and t.count("Company A") == 4


def test_dedupe_drops_syndicated_copies_and_caps_tickers():
    t0 = pd.Timestamp("2026-12-01 14:00", tz="UTC")
    rows = [
        ("a1", t0, "Acme wins big contract", "ACME"),
        ("a2", t0 + pd.Timedelta(hours=3), "ACME wins BIG contract!", "ACME"),   # syndicated copy
        ("a3", t0 + pd.Timedelta(hours=30), "Acme wins big contract", "ACME"),   # a day later: kept
        ("a1", t0, "Acme wins big contract", "ACME"),                            # same article twice
    ] + [("m", t0, "Market wrap", t) for t in ["A", "B", "C", "D", "E"]]
    a = pd.DataFrame(rows, columns=["article_id", "published", "title", "queried"]).assign(content="x")
    d = news.dedupe(a)
    assert sorted(d.loc[d["ticker"] == "ACME", "article_id"]) == ["a1", "a3"]
    assert (d["article_id"] == "m").sum() == news.MAX_TICKERS_PER_ARTICLE


def test_requests_are_anonymised_structured_and_cheap():
    pairs = pd.DataFrame({"article_id": ["x1"], "ticker": ["ACME"], "title": ["Acme Corp recalls product"],
                          "content": ["ACME shares fell."], "published": [pd.Timestamp("2026-12-01", tz="UTC")]})
    reqs = news.requests_for(pairs, {"ACME": "Acme Corp"}, news.LIVE_MODEL)
    p = reqs[0]["params"]
    assert p["model"] == "claude-haiku-5-5" and p["output_config"]["format"]["schema"] == news.SCHEMA
    assert "Acme" not in p["messages"][0]["content"] and "ACME" not in p["messages"][0]["content"]
    assert reqs[0]["custom_id"] == "x1-ACME"
    tokens, usd = news.estimate_usd(reqs * 10_000)
    assert 0 < usd < 2  # 10,000 short articles on Haiku batch cost about a dollar or less


def test_knowable_day_uses_the_new_york_close():
    dates = pd.bdate_range("2026-11-30", "2026-12-04")
    pub = pd.Series(pd.to_datetime(["2026-12-01 15:00", "2026-12-01 21:30", "2026-12-05 12:00"], utc=True))
    # 10 am NY -> that day; 4:30 pm NY -> next day; Saturday -> past the panel's end
    assert news.knowable_day(dates, pub).tolist() == [1, 2, 5]


def _fake_anthropic(monkeypatch, outputs):
    class Batches:
        def __init__(self):
            self.sent = []

        def create(self, requests):
            self.sent.append(requests)
            return types.SimpleNamespace(id=f"b{len(self.sent)}")

        def retrieve(self, bid):
            return types.SimpleNamespace(processing_status="ended",
                                         request_counts=types.SimpleNamespace(processing=0))

        def results(self, bid):
            reqs = self.sent[int(bid[1:]) - 1]
            for r in reversed(reqs):  # any order
                msg = types.SimpleNamespace(stop_reason="end_turn", usage=types.SimpleNamespace(input_tokens=300, output_tokens=30),
                                            content=[types.SimpleNamespace(type="text", text=json.dumps(outputs))])
                yield types.SimpleNamespace(custom_id=r["custom_id"],
                                            result=types.SimpleNamespace(type="succeeded", message=msg))

    batches = Batches()
    client = types.SimpleNamespace(messages=types.SimpleNamespace(batches=batches))
    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=lambda: client))
    return batches


def test_score_collect_and_features(settings, panel, monkeypatch, tmp_path):
    s = copy.deepcopy(settings)
    s["data_dir"] = str(tmp_path)
    monkeypatch.setattr("analyst.data.panel.load_panel", lambda *a, **k: panel)
    t = str(panel.tickers[0])
    day = panel.dates[-5]
    arts = pd.DataFrame({"article_id": ["n1", "n2"], "published": [day.tz_localize("America/New_York") + pd.Timedelta(hours=10)] * 2,
                         "title": ["Good news", "Other news"], "content": ["up", "down"], "link": ["l1", "l2"],
                         "symbols": [t, t], "queried": [t, t]})
    (tmp_path / "news" / "articles").mkdir(parents=True)
    arts.to_parquet(tmp_path / "news" / "articles" / "x.parquet")
    batches = _fake_anthropic(monkeypatch, {"direction": 1, "surprise": 2, "type": "product", "horizon": "months"})
    assert news.score(s, None) == [None, None] and not batches.sent  # estimate only: nothing sent
    with pytest.raises(SystemExit):
        news.score(s, 0.0)  # above the cap: refused
    assert news.score(s, 5.0) == ["b1", None]
    assert news.score(s, 5.0) == [None, None]  # already pending: not sent twice
    assert news.collect(s) == 2
    assert news.score(s, 5.0) == [None, None]  # already scored
    sc = news.load_scores(s)
    assert set(sc["ticker"]) == {t} and (sc["prompt_version"] == news.PROMPT_VERSION).all()
    p2 = copy.copy(panel)
    p2.settings = s
    from analyst.indicators import library
    tone = library.news_tone(p2)
    assert tone[t].iloc[-5] == 2.0 and np.isnan(tone[t].iloc[-6])  # before the first scored day: unknown
    assert library.news_long_horizon(p2)[t].iloc[-1] == 1.0
    other = str(panel.tickers[1])
    assert np.isnan(tone[other].iloc[-1])  # no news: missing, not zero
