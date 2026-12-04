"""R20 company screen: size, volume, split-adjusted share counts, insider clusters, log checks."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from analyst import companies


def _market():
    dates = pd.bdate_range("2023-01-02", periods=300)
    t = ["SMALL", "BIG", "SPLIT", "THIN"]
    raw = pd.DataFrame(10.0, index=dates, columns=t)
    raw["SPLIT"] = np.where(dates >= dates[250], 10.0, 20.0)  # 2-for-1 split on day 250
    adj = raw.copy()
    adj["SPLIT"] = 10.0
    dv = pd.DataFrame(1e6, index=dates, columns=t)
    dv["THIN"] = 1e4
    ciks = {"SMALL": "1", "BIG": "2", "SPLIT": "3", "THIN": "4"}
    rows = []
    for cik, sh in [("1", 20e6), ("2", 500e6), ("3", 10e6), ("4", 20e6)]:
        rows.append({"cik": cik, "field": "shares", "end": "2023-09-30", "filed": "2023-11-01", "value": sh})
        rows.append({"cik": cik, "field": "equity", "end": "2023-09-30", "filed": "2023-11-01", "value": 400e6})
    rows.append({"cik": "1", "field": "shares", "end": "2020-09-30", "filed": "2020-11-01", "value": 25e6})
    facts = pd.DataFrame(rows)
    buys = pd.DataFrame({"cik": ["0001", "1", "2"], "owner": ["a", "b", "c"], "value": [80e3, 60e3, 1e6],
                         "trans_date": [dates[-20]] * 3, "filing_date": [dates[-18]] * 3})
    return raw, adj, dv, ciks, facts, buys


def test_snapshot_zone_and_tags():
    raw, adj, dv, ciks, facts, buys = _market()
    snap = companies.snapshot(raw, adj, dv, raw.index[-1], ciks, facts, buys)
    assert snap.loc["SMALL", "market_cap"] == 200e6
    assert snap.loc["SPLIT", "market_cap"] == pytest.approx(200e6)  # 10M shares before a 2-for-1 split = 20M now at $10
    assert bool(snap.loc["SPLIT", "split_adjusted"])
    zone = companies.in_zone(snap)
    assert zone["SMALL"] and zone["SPLIT"] and not zone["BIG"] and not zone["THIN"]
    hints = companies.tags(snap)
    assert "insider_cluster" in hints["SMALL"] and "below_book" in hints["SMALL"]
    assert "shrinking_share_count" in hints["SMALL"]
    assert "insider_cluster" not in hints["BIG"]  # one buyer is not a cluster
    assert snap.loc["SMALL", "cost_tier_pct"] == 1.0


def test_no_lookahead_in_facts():
    raw, adj, dv, ciks, facts, buys = _market()
    early = companies.snapshot(raw, adj, dv, "2023-10-31", ciks, facts, buys)
    assert np.isnan(early.loc["SMALL", "shares"])  # 2023 filing not yet public; the 2020 count is too old to trust
    assert bool(early.loc["SMALL", "shares_stale"])


def test_check_logs(tmp_path):
    for name, header in [("picks.csv", "pick_id,written_date,ticker,decision_close,kill_criteria,note_file,supersedes"),
                         ("passes.csv", "pass_id,written_date,ticker,stage,reason"),
                         ("closes.csv", "pick_id,close_date,reason")]:
        (tmp_path / name).write_text(header + "\n")
    assert companies.check_logs(tmp_path, base=None) == []
    (tmp_path / "picks.csv").write_text((tmp_path / "picks.csv").read_text()
                                        + "1,2026-12-05,AAA,10,x,n.md,\n2,2026-12-06,AAA,11,y,n.md,\n")
    (tmp_path / "passes.csv").write_text((tmp_path / "passes.csv").read_text() + "1,2026-12-05,BBB,maybe,r\n")
    p = companies.check_logs(tmp_path, base=None)
    assert any("more than one open pick" in x for x in p) and any("unknown stage" in x for x in p)


def test_share_change_across_a_reverse_split():
    dates = pd.bdate_range("2020-01-01", periods=900)
    raw = pd.DataFrame({"R": np.where(dates >= dates[800], 10.0, 1.0)})  # 1-for-10 reverse split
    raw.index = dates
    adj = pd.DataFrame({"R": 10.0}, index=dates)
    dv = pd.DataFrame({"R": 1e6}, index=dates)
    facts = pd.DataFrame([
        {"cik": "9", "field": "shares", "end": str(dates[100].date()), "filed": str(dates[110].date()), "value": 100e6},
        {"cik": "9", "field": "shares", "end": str(dates[700].date()), "filed": str(dates[710].date()), "value": 100e6}])
    snap = companies.snapshot(raw, adj, dv, dates[-1], {"R": "9"}, facts)
    assert snap.loc["R", "shares"] == pytest.approx(10e6)
    assert abs(snap.loc["R", "share_change_3y"]) < 1e-9  # a reverse split is not a buyback


def test_screen_runs_on_synthetic_data(settings, tmp_path):
    out = companies.screen(settings=settings, out_dir=tmp_path)  # synthetic: no SEC data, so the zone is empty
    assert out.exists()
