"""Price cleaning, break handling and p-values."""
from __future__ import annotations

import numpy as np
import pandas as pd

from analyst.data.clean import clean_block
from analyst.labels import _drop_break_windows
from analyst.metrics import block_bootstrap


def _block(close, opens=None):
    c = np.array(close, dtype="float32")[:, None]
    o = (np.array(opens, dtype="float32") if opens is not None else c[:, 0].copy())[:, None]
    h, lo, v = c * 1.01, c * 0.99, np.full_like(c, 1e6)
    return o, h, lo, c, v


def test_spike_and_bad_open_are_removed():
    close = [100, 101, 102, 900, 103, 104, 105]           # one-day spike to 900
    opens = [100, 101, 102, 101, 0.001, 104, 105]           # an impossible open
    o, h, lo, c, v = _block(close, opens)
    out, stats = clean_block(o, h, lo, c, v)
    assert np.isnan(c[3, 0]) and stats["spikes"] == 1
    assert np.isnan(o[4, 0]) and stats["bad_opens"] == 1
    assert np.isfinite(c[4, 0]) and not out["breaks"].any()


def test_tenfold_jump_that_stays_is_a_break():
    o, h, lo, c, v = _block([5, 5.1, 5.2, 520, 525, 530])
    out, stats = clean_block(o, h, lo, c, v)
    assert out["breaks"][3, 0] and stats["breaks"] == 1


def test_labels_skip_windows_across_breaks():
    idx = pd.bdate_range("2024-01-01", periods=30)
    fwd = pd.DataFrame(0.01, index=idx, columns=["A"], dtype="float32")
    breaks = pd.DataFrame(False, index=idx, columns=["A"])
    breaks.iloc[15] = True
    out = _drop_break_windows(fwd, breaks, 10)
    assert out["A"].iloc[5:15].isna().all()      # windows whose days t+1..t+10 include day 15
    assert out["A"].iloc[:5].notna().all() and out["A"].iloc[15:].notna().all()


def test_p_values_have_no_floor():
    rng = np.random.default_rng(0)
    strong = pd.Series(0.01 + rng.normal(0, 0.01, 2000))
    weak = pd.Series(rng.normal(0, 0.01, 2000))
    assert block_bootstrap(strong, block=10)["p"] < 1e-6
    assert block_bootstrap(weak, block=10)["p"] > 0.01


def test_rel_strength_is_not_just_the_return_ranking(panel):
    from analyst.features import feature

    a = feature(panel, "rel_strength@rank")
    b = feature(panel, "ret:window=20@rank")
    day = panel.dates[1000]
    corr = pd.concat([a.loc[day], b.loc[day]], axis=1).dropna().corr(method="spearman").iloc[0, 1]
    assert corr < 0.99, "sector-relative strength should differ from the plain return ranking"


def test_market_average_ignores_bad_prints():
    from analyst.data.clean import winsorized_row_mean

    idx = pd.bdate_range("2024-01-01", periods=5)
    vals = pd.DataFrame(np.random.default_rng(1).normal(0.0005, 0.01, (5, 1000)), index=idx)
    members = pd.DataFrame(True, index=idx, columns=vals.columns)
    clean = winsorized_row_mean(vals, members)
    vals.iloc[2, 0] = 9.0  # one stock "gains" 900% on a bad print
    dirty = winsorized_row_mean(vals, members)
    assert abs(dirty.iloc[2] - clean.iloc[2]) < 0.0005


def test_unused_cache_files_are_removed_and_used_ones_kept(tmp_path):
    import os
    import time

    import pandas as pd

    from analyst import store

    old, used, fresh = tmp_path / "features" / "a" / "old", tmp_path / "features" / "a" / "used", tmp_path / "labels" / "fresh"
    for stem in (old, used, fresh):
        store.save(pd.DataFrame({"x": [1.0]}), stem)
    week_ago = time.time() - 7 * 86400
    for stem in (old, used):
        for p in store._paths(stem):
            if p.exists():
                os.utime(p, (week_ago, week_ago))
    store.touch(used)  # read again today
    n, freed = store.prune_unused(tmp_path, days=5)
    assert n == 1 and freed > 0
    assert not store.exists(old) and store.exists(used) and store.exists(fresh)
    store.save(pd.DataFrame({"x": [1.0]}), tmp_path / "gone" / "only")
    for p in store._paths(tmp_path / "gone" / "only"):
        if p.exists():
            os.utime(p, (week_ago, week_ago))
    store.prune_unused(tmp_path, days=5)
    assert not (tmp_path / "gone").exists()  # empty folders go too
