"""The morning report keeps each step's output whole."""
from __future__ import annotations

from analyst import morning


def test_step_output_is_kept_whole_and_a_cut_is_announced():
    text = "start " + "x" * 50_000 + " end"
    assert morning._whole(text) == text                      # the volume check alone prints more than 20,000 characters
    cut = morning._whole(text, limit=1000)
    assert cut.startswith("start ") and cut.endswith(" end") and "CHARACTERS CUT FROM THE MIDDLE" in cut
