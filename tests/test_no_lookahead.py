"""Every registered indicator must give the same values for past dates whether or not
future data exists. Add an indicator and it is tested automatically."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from analyst.features import feature
from analyst.indicators import all_indicators, parse_spec


def _same(a, b) -> bool:
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    both_nan = np.isnan(a) & np.isnan(b)
    close = np.isclose(a, b, rtol=1e-9, atol=1e-12)
    return bool(np.all(both_nan | close))


@pytest.mark.parametrize("name", sorted(all_indicators()))
def test_indicator_has_no_lookahead(panel, name):
    cut = panel.dates[int(len(panel.dates) * 0.6)]
    early = panel.truncate(cut)
    market_wide = isinstance(feature(panel, name), pd.Series)
    for transform in (None, "z252" if market_wide else "rank"):
        spec = parse_spec(name if transform is None else f"{name}@{transform}")
        full = feature(panel, spec)
        part = feature(early, spec)
        full_past = full.loc[:cut]
        assert _same(full_past.to_numpy(), part.reindex_like(full_past).to_numpy()), (
            f"{spec.id} changes past values when future data is added (lookahead)")


def test_universe_has_no_lookahead(panel):
    cut = panel.dates[int(len(panel.dates) * 0.6)]
    early = panel.truncate(cut)
    assert panel.universe.loc[:cut].equals(early.universe.reindex_like(panel.universe.loc[:cut]))
