"""The daily brief end to end on synthetic data, plus its building blocks."""
from __future__ import annotations

import os

import numpy as np
import pandas as pd
import pytest
import yaml

from analyst import brief, live, macro, store
from analyst.data.panel import load_panel
from analyst.experiments import load_experiment
from analyst.labels import compute_labels
from analyst.portfolio import simulate


@pytest.fixture(scope="module")
def exp_file(tmp_path_factory):
    path = tmp_path_factory.mktemp("exp") / "brief_test.yaml"
    path.write_text(yaml.safe_dump({"name": "brief_test", "type": "model",
                                    "features": ["ret:window=5@rank", "atr_pct@rank"],
                                    "model": {"kind": "linear"}}))
    return path


@pytest.fixture(scope="module")
def replayed(settings, exp_file):
    """Three evenings replayed with --as-of, then tonight's brief."""
    panel = load_panel(settings, verbose=False)
    for d in panel.dates[-4:-1]:
        brief.build(settings, str(exp_file), as_of=str(d.date()))
    path = brief.build(settings, str(exp_file))
    return panel, path


def test_brief_page_has_every_section(replayed):
    _, path = replayed
    page = path.read_text()
    for text in ("Market check", 'id="picks"', "10y +0.25", "Paper portfolio", "Orders for the next open",
                 "Scorecard", "Unproven"):
        assert text in page, text
    for gone in ("Sector rotation", "Macro landscape", "Who the latest macro moves help"):
        assert gone not in page  # left to the research pack
    assert (path.parent / "latest.html").read_text() == page


def test_log_is_written_once_and_marks_replays(settings, exp_file, replayed):
    panel, _ = replayed
    exp = load_experiment(exp_file)
    ver = live.version(exp, int(settings["labels"]["horizon"]))
    log = live.load_log(settings, panel, exp["name"], ver)
    assert log["date"].nunique() == 4
    assert log.groupby("date")["replay"].first().tolist() == [True, True, True, False]

    stem = live.log_dir(settings, exp["name"], ver) / str(panel.dates[-1].date())
    before = store.load(stem)
    brief.build(settings, str(exp_file))  # same evening again: reuses the log, doesn't rescore
    pd.testing.assert_frame_equal(before, store.load(stem))


def test_paper_portfolio_trades_the_logged_picks(settings, exp_file, replayed):
    panel, _ = replayed
    exp = load_experiment(exp_file)
    labels = compute_labels(panel)
    log = live.load_log(settings, panel, exp["name"], live.version(exp, labels.horizon))
    sim = simulate(panel, labels, log, settings)
    first = log["date"].min()
    assert len(sim.trades) and (pd.to_datetime(sim.trades["date"]) > first).all()  # fills come after a decision
    assert len(sim.daily) == log["date"].nunique()
    if len(sim.orders):
        assert set(sim.orders["action"]) <= {"BUY", "SELL"}


def test_editing_an_experiment_starts_a_new_track_record():
    a = {"features": ["ret:window=5@rank"], "model": {"kind": "linear"}}
    b = {"features": ["ret:window=5@rank", "rsi@rank"], "model": {"kind": "linear"}}
    assert live.version(a, 10) != live.version(b, 10)
    assert live.version(a, 10) == live.version(dict(a), 10)


def test_as_of_must_be_inside_the_data(settings, exp_file):
    with pytest.raises(SystemExit):
        brief.build(settings, str(exp_file), as_of="1990-01-01")


def test_market_check_explains_the_brake(panel):
    brake = {"enabled": True, "size": 0.5, "vix_term_above": 0.0, "credit_change_20d_above": 0.5}
    on = macro.market_check(panel, stress_today=True, brake=brake)
    assert on[0][0] == "warn" and "brake on" in on[0][1] and "50%" in on[0][1]
    off = macro.market_check(panel, stress_today=False, brake=brake)
    assert all(tone in ("good", "warn", "neutral") for tone, _ in off)
    assert not any("brake on" in text for _, text in off)
    assert any("10-year" in text for _, text in off)


def test_latest_beta_matches_the_indicator(panel):
    from analyst.features import feature

    d = len(panel.dates) - 30
    full = feature(panel, "macro_beta:series=DGS10").to_numpy()[d]
    np.testing.assert_allclose(macro.latest_beta(panel, "DGS10", d), full, rtol=1e-4, equal_nan=True)


def test_prune_keeps_the_newest_entries(tmp_path):
    for i, stem in enumerate(["window=5-aaa", "window=5-bbb", "window=5-ccc", "window=50-ddd"]):
        f = tmp_path / f"{stem}.pkl"
        f.write_text("x")
        os.utime(f, (1000 + i, 1000 + i))
    removed = store.prune(tmp_path, lambda s: s.rsplit("-", 1)[0] == "window=5", keep=2)
    assert removed == 1
    assert sorted(p.stem for p in tmp_path.iterdir()) == ["window=5-bbb", "window=5-ccc", "window=50-ddd"]
