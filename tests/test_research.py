"""The research ledger stays consistent: scores 0-5, known statuses, kill
rules written before building, and strategies that exist."""
from pathlib import Path

from analyst.research.__main__ import check, score, load, status


def test_research_files_are_consistent():
    assert check(Path("research")) == []


def test_scores_in_range():
    ideas, _ = load(Path("research"))
    s = score(ideas)
    assert s.between(0, 100).all()
    assert not status(Path("research")).empty
