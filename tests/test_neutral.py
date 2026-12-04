"""Style-neutral spread (R6-0): buckets are big enough and the spread sees a real signal."""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd

from analyst import neutral, runlog
from analyst.data.panel import load_panel
from analyst.labels import compute_labels


def test_buckets_hold_at_least_the_minimum():
    rng = np.random.default_rng(0)
    n = 1000
    liquid = rng.random(n) < 0.6
    vol = rng.random(n)
    sectors = rng.choice(12, n, p=np.r_[np.full(10, 0.098), 0.01, 0.01]).astype(np.int32)
    b = neutral.buckets_row(liquid, vol, sectors)
    assert (b[~liquid] == -1).all() and (b[liquid] >= 0).all()
    sizes = pd.Series(b[b >= 0]).value_counts()
    assert sizes.min() >= neutral.MIN_BUCKET


def test_spread_sees_foresight_and_not_noise(settings, monkeypatch):
    monkeypatch.setattr(neutral, "MIN_BUCKET", 3)  # the test market has only about 60 stocks
    s = copy.deepcopy(settings)
    s["labels"]["horizon"] = 21
    panel = load_panel(s, verbose=False)
    labels = compute_labels(panel)
    idx = neutral.period_dates(panel, runlog.holdout_start(s, panel.dates), 21, start="2016-01-01")
    cheat = labels.excess  # knows the future: a perfect signal
    good = neutral.measure(panel, labels, cheat, idx)
    assert good["neutral"].mean() > 0.02 and good["raw"].mean() > 0.02
    noise = pd.DataFrame(np.random.default_rng(1).random(cheat.shape), index=cheat.index, columns=cheat.columns)
    bad = neutral.measure(panel, labels, noise, idx)
    assert abs(bad["neutral"].mean()) < 0.01
    flag = (cheat > cheat.quantile(0.9, axis=1).to_numpy()[:, None]).astype(float)
    sel = neutral.measure(panel, labels, flag, idx, select=True)
    assert sel["raw"].mean() > 0.02


def test_avoid_list_flags_the_top_decile_of_the_liquid_half(panel):
    from analyst.indicators import library
    flag = library.avoid_list(panel)
    liquid = library._liquid_half(panel)
    share = flag.where(liquid).stack().mean()
    assert 0.1 <= share <= 0.3  # the union of three top deciles


def test_composite_ranks_inside_buckets_without_lookahead(panel):
    from analyst.indicators import library
    full = library.composite_r6_2(panel, min_bucket=3)
    vals = full.to_numpy()
    ok = np.isfinite(vals)
    assert ok.mean() > 0.1 and (vals[ok] > 0).all() and (vals[ok] <= 1).all()
    liquid = library._liquid_half(panel).to_numpy()
    assert not (ok & ~liquid).any()  # only the liquid half is scored
    parts = library.composite_parts(panel)
    assert [n for n, _, _ in parts] == ["momentum_x_turnover", "smoothness", "near_52w_high",
                                         "reversal_5d", "minus_max", "calm_volume_shock"]
    cut = panel.dates[int(len(panel.dates) * 0.6)]
    part = library.composite_r6_2(panel.truncate(cut), min_bucket=3)
    a, b = full.loc[:cut].to_numpy(), part.reindex_like(full.loc[:cut]).to_numpy()
    assert np.array_equal(np.isnan(a), np.isnan(b)) and np.allclose(a[~np.isnan(a)], b[~np.isnan(b)])
