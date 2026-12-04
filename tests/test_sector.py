"""R11-7 sector bubble signs: one value per sector per date, the same for every member."""
import numpy as np

from analyst.indicators import library as lib


def test_sector_signs_are_shared_within_a_sector(panel):
    sectors = panel.assets["sector"].reindex(panel.tickers)
    name = sectors.dropna().value_counts().index[0]
    cols = list(sectors[sectors == name].index)
    for f in (lib.sector_runup, lib.sector_acceleration, lib.sector_vol_change):
        x = f(panel)
        block = x[cols].dropna(how="all")
        assert len(block) > 100, f.__name__
        spread = (block.max(axis=1) - block.min(axis=1)).dropna()
        assert (spread < 1e-12).all(), f.__name__
        assert not np.isinf(block.to_numpy()).any(), f.__name__


def test_sector_runup_is_relative_to_the_universe(panel):
    x = lib.sector_runup(panel)
    sectors = panel.assets["sector"].reindex(panel.tickers)
    per_sector = x.T.groupby(sectors).first().T.dropna(how="all")
    # some sectors beat the universe and some lag it on the same day
    assert ((per_sector.max(axis=1) > 0) & (per_sector.min(axis=1) < 0)).mean() > 0.5


def test_dividend_days_reads_ex_dates_not_splits():
    import pandas as pd
    idx = pd.bdate_range("2020-01-01", periods=6)
    raw = pd.DataFrame({"A": [50.0, 50, 49, 49, 24.5, 24.5]}, index=idx)
    # adjusted: a $0.50 dividend on day 2, a 2-for-1 split on day 4, back-adjusted to today's basis
    adj = pd.DataFrame({"A": [50 * 0.99 / 2, 50 * 0.99 / 2, 49 / 2, 49 / 2, 24.5, 24.5]}, index=idx)
    ex = lib.dividend_days(raw, adj)["A"].tolist()
    assert ex == [False, False, True, False, False, False]
