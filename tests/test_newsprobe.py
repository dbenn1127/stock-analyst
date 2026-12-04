"""R7-1 news-depth probe: counts per ticker-year and sentiment coverage, with the API faked."""
from __future__ import annotations

import copy

from analyst.data import newsprobe


def test_probe_counts_and_caps(settings, monkeypatch):
    s = copy.deepcopy(settings)
    monkeypatch.setenv(s["eodhd"]["api_key_env"], "fake-key")

    def fake_call(session, cfg, key, path, params=None, limiter=None):
        t = params["s"].split(".")[0]
        if t == "BAD_old":
            raise newsprobe.http.RequestFailed("422 from eodhd.com/api/news: not a valid ticker")
        if path == "/sentiments":
            return {params["s"]: [{"date": "2015-03-02", "count": 4, "normalized": 0.2}]}
        year = int(params["from"][:4])
        if t == "OLD" and year > 2012:
            return []
        n = 2500 if (t == "BIG" and year == 2020) else 3
        start = params["offset"]
        page = max(0, min(1000, n - start))
        return [{"sentiment": {"polarity": 0.1} if (year >= 2015) else None} for _ in range(page)]

    monkeypatch.setattr(newsprobe, "_call", fake_call)
    out = newsprobe.run(s, ["BIG", "BAD_old", "OLD"], max_pages=2)
    a = out["articles"]
    assert a.loc["BIG", 2020] == 2000 and a.loc["BIG", 2019] == 3  # capped at 2 pages
    assert a.loc["OLD", 2013] == 0 and a.loc["OLD", 2010] == 3
    summ = out["summary"]
    assert summ.loc["OLD", "first year with news"] == 2008
    assert "BAD_old" not in a.index
