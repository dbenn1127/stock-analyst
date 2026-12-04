"""R9-1 wide model: rows, the bucket-neutral rank target, the purged yearly walk-forward, and the
noise-only report (which must not show the result)."""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd
import pytest

from analyst import neutral, runlog, wide
from analyst.data.panel import load_panel
from analyst.labels import compute_labels

SMALL = {"min_samples_leaf": 40, "max_iter": 60}  # the test market has about 60 stocks


@pytest.fixture(scope="module")
def ctx(settings):
    s = copy.deepcopy(settings)
    s["labels"]["horizon"] = wide.HORIZON
    panel = load_panel(s, verbose=False)
    labels = compute_labels(panel)
    hstart = runlog.holdout_start(s, panel.dates)
    return s, panel, labels, hstart


@pytest.fixture()
def small_buckets(monkeypatch):
    monkeypatch.setattr(neutral, "MIN_BUCKET", 3)


def test_rows_are_the_liquid_half_with_a_bucket_neutral_rank(ctx, small_buckets):
    _, panel, labels, hstart = ctx
    grid, periods = wide.row_days(panel, hstart, start="2017-06-01")
    assert (np.diff(grid) == wide.STEP).all() and (np.diff(periods) == wide.HORIZON).all()
    assert panel.dates[max(grid[-1], periods[-1]) + wide.HORIZON + 1] < hstart  # labels end before the holdout
    rows = wide.build_rows(panel, labels, grid[:40])
    day = rows[rows["di"] == rows["di"].iloc[0]]
    adv = panel.avg_dollar_volume.iloc[day["di"].iloc[0]]
    uni = panel.universe.iloc[day["di"].iloc[0]]
    assert adv.to_numpy()[day["tj"].to_numpy()].min() >= np.nanmedian(adv.to_numpy()[uni.to_numpy()])
    ok = day[day["y"].notna()]
    assert np.allclose(ok.groupby("bucket")["y"].mean(), 0, atol=1e-6)  # the bucket average is taken out
    assert ok["y_rank"].between(0, 1).all() and np.isclose(ok["y_rank"].max(), 1)


def test_walk_forward_is_purged_and_finds_a_planted_signal(ctx, small_buckets):
    _, panel, labels, hstart = ctx
    grid, periods = wide.row_days(panel, hstart, start="2017-01-02")
    rows = wide.build_rows(panel, labels, np.union1d(grid, periods))
    rng = np.random.default_rng(1)
    leak = rows["y_rank"].to_numpy() + rng.normal(0, 0.5, len(rows))
    F = pd.DataFrame({"leak": leak.astype("float32"), "noise": rng.normal(size=len(rows)).astype("float32")})
    pred, folds = wide.walk_forward(panel, rows, F, grid, periods, SMALL, min_years=1, verbose=False)
    for year, f in folds.iterrows():
        start = panel.dates.searchsorted(pd.Timestamp(year=year, month=1, day=1))
        last_train = panel.dates.get_loc(pd.Timestamp(f["train to"]))
        assert last_train + wide.HORIZON + wide.EMBARGO < start  # purge and embargo before each test year
    assert set(panel.dates[pred["di"]].year) == set(folds.index)
    good = wide.spreads(panel, labels, pred, "forecast")["neutral"]
    assert good.mean() > 0.01 and (good > 0).mean() > 0.8
    F["leak"] = rng.normal(size=len(rows)).astype("float32")  # no information at all
    pred, _ = wide.walk_forward(panel, rows, F, grid, periods, SMALL, min_years=1, verbose=False)
    blind = wide.spreads(panel, labels, pred, "forecast")["neutral"]
    assert abs(neutral.stats(blind)["t"]) < 3


def test_composite_averages_signed_ranks():
    F = pd.DataFrame({"gross_profitability": [0.9, 0.1, np.nan], "accruals": [0.2, 0.8, np.nan],
                      "roe": [0.8, 0.3, 0.5], "leverage": [0.1, 0.9, np.nan], "sue": [np.nan, 0.2, np.nan]})
    c = wide.composite(F)
    assert np.isclose(c[0], np.mean([0.9, 0.8, 0.8, 0.9])) and np.isclose(c[1], np.mean([0.1, 0.2, 0.3, 0.1, 0.2]))
    assert c[2] == 0.5  # fewer than four of the parts: the neutral rank, kept in the cross-section


def test_noise_only_run_hides_the_result(ctx, small_buckets, monkeypatch, capsys):
    s, panel, _, _ = ctx
    monkeypatch.setattr(wide, "START", "2017-01-02")
    monkeypatch.setattr(wide, "MIN_TRAIN_YEARS", 1)
    before = runlog.tests_so_far(s)
    out = wide.run(s, se_only=True, model=SMALL)
    text = capsys.readouterr().out
    assert "Mean, t and p are hidden" in text and "t = 2.5" in text
    assert "mean" not in text.lower().replace("mean, t and p are hidden", "")
    assert out["model"]["periods"] >= 12 and out["model"]["se"] > 0 and "mean" not in out["model"]
    assert len(out["coverage"]) == len(wide.FEATURES)
    assert "What the training rows hold, by year" in text
    by_year = out["by_year"]
    assert (by_year["insider data"] == 1).all() and (by_year["at least one XBRL feature"] == 0).all()  # synthetic
    assert runlog.tests_so_far(s) == before  # nothing logged
    assert "Survivor check" in text and out["dropped"] == []
    sv = out["survivorship"]
    assert {"rows, survivors", "rows, later delisted", "8-K, later delisted", "XBRL, survivors"} <= set(sv.columns)
    with pytest.raises(SystemExit):
        wide.run(s, se_only=False, log=False)  # no unlogged look at the result


def test_survivor_rule_drops_a_family_with_uneven_coverage(ctx, small_buckets, monkeypatch):
    _, panel, labels, hstart = ctx
    grid, periods = wide.row_days(panel, hstart, start="2017-01-02")
    rows = wide.build_rows(panel, labels, grid)
    gone = wide.later_delisted(panel)
    assert gone.any() and not gone.all()
    F = pd.DataFrame({"roe": np.where(gone[rows["tj"].to_numpy()], np.nan, 0.5).astype("float32")})
    feats = [("roe", "fundamental", "rank")]
    monkeypatch.setattr(wide, "MIN_DELISTED_ROWS", 5)
    table, dropped = wide.survivorship_check(panel, rows, F, grid, feats)
    assert dropped == ["fundamental"]  # only survivors have it: the model could learn who disappears
    assert (table["XBRL, survivors"].dropna() == 1).all() and (table["XBRL, later delisted"].dropna() == 0).all()
    F["roe"] = np.float32(0.5)
    assert wide.survivorship_check(panel, rows, F, grid, feats)[1] == []


def test_logged_run_counts_two_tests(ctx, small_buckets, monkeypatch, capsys):
    s, _, _, _ = ctx
    monkeypatch.setattr(wide, "START", "2017-01-02")
    monkeypatch.setattr(wide, "MIN_TRAIN_YEARS", 1)
    before = runlog.tests_so_far(s)
    wide._state_path(s).unlink(missing_ok=True)
    with pytest.raises(SystemExit, match="no `wide --se-only` run"):
        wide.run(s, se_only=False, log=True, model=SMALL)  # the test must follow a noise run
    wide.run(s, se_only=True, model=SMALL)
    assert runlog.tests_so_far(s) == before
    out = wide.run(s, se_only=False, log=True, model=SMALL)
    assert runlog.tests_so_far(s) == before + 2 and out["tests"] == [before + 1, before + 2]
    from pathlib import Path
    reports = sorted(Path(s["runs_dir"]).glob("*r13-6-composite*/report.md"))
    assert reports and "matched_only: false" in reports[-1].read_text()  # the decision is in the run record


def test_match_check_sees_a_planted_gap_and_leaves_funds_out(ctx, small_buckets, monkeypatch):
    _, panel, labels, hstart = ctx
    _, periods = wide.row_days(panel, hstart, start="2017-01-02")
    stock = wide.is_stock(panel)
    assert stock.any() and not stock.all()  # the test market has funds too
    rng = np.random.default_rng(0)
    matched = rng.random(len(panel.tickers)) < 0.5
    rows = wide.match_spreads(panel, labels, periods, matched, min_names=3)
    assert (rows["matched"] + rows["unmatched"]).max() <= stock.sum()
    assert abs(neutral.stats(rows["spread"])["t"]) < 3  # a random split shows no gap
    # plant a gap: unmatched stocks lose 2% over the next 21 days
    planted = labels.excess.copy()
    planted.loc[:, ~matched] -= 0.02
    fake = type(labels)(fwd=labels.fwd, bench=labels.bench, excess=planted, cost=labels.cost, horizon=labels.horizon)
    gap = wide.match_spreads(panel, labels=fake, periods=periods, matched=matched, min_names=3)["spread"]
    # buckets of two or three names absorb part of it, so compare with the unplanted spread
    lift = gap - rows["spread"]
    assert (lift >= -1e-9).all() and lift.mean() > 0.005


def test_plan_setting_and_stocks_only_survivor_table(ctx, small_buckets, tmp_path):
    s, panel, labels, hstart = ctx
    assert wide.plan(s) == {"train_start": wide.START}
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "r9_1_wide.yaml").write_text('train_start: "2011-01-03"\n')
    assert wide.plan({"root": str(tmp_path)}) == {"train_start": "2011-01-03"}
    (tmp_path / "config" / "r9_1_wide.yaml").write_text("min_leaf: 5\n")
    with pytest.raises(SystemExit):
        wide.plan({"root": str(tmp_path)})  # only the start can be set: the rest is frozen
    grid, _ = wide.row_days(panel, hstart, start="2017-01-02")
    rows = wide.build_rows(panel, labels, grid)
    F = pd.DataFrame({"roe": np.float32(0.5)}, index=rows.index)
    feats = [("roe", "fundamental", "rank")]
    everyone, _ = wide.survivorship_check(panel, rows, F, grid, feats)
    stocks, _ = wide.survivorship_check(panel, rows, F, grid, feats, stocks_only=True)
    assert stocks["rows, survivors"].sum() < everyone["rows, survivors"].sum()  # funds are mostly survivors


def _table(years, xbrl_sv, xbrl_dl, delisted_rows=500):
    n = len(years)
    return pd.DataFrame({"rows, survivors": 5000.0, "rows, later delisted": delisted_rows,
                         "XBRL, survivors": xbrl_sv, "XBRL, later delisted": xbrl_dl,
                         "8-K, survivors": [0.9] * n, "8-K, later delisted": [0.85] * n,
                         "insider, survivors": [0.9] * n, "insider, later delisted": [0.8] * n},
                        index=pd.Index(years, name="year"))


def test_phase_in_rule_is_read_off_the_survivor_table():
    years = [2009, 2010, 2011, 2012, 2013]
    # the real case: uneven only while the data was being phased in -> blank through the last tripped year
    t = _table(years, [0.18, 0.54, 0.80, 0.85, 0.90], [0.13, 0.42, 0.75, 0.80, 0.88])
    assert wide.survivor_rule(t) == ({"fundamental": 2010}, [])
    # a trip in a later year, alone or after a gap: the family is left out
    t = _table(years, [0.80, 0.80, 0.80, 0.80, 0.80], [0.75, 0.75, 0.75, 0.50, 0.75])
    assert wide.survivor_rule(t) == ({}, ["fundamental"])
    t = _table(years, [0.18, 0.80, 0.80, 0.80, 0.80], [0.13, 0.75, 0.50, 0.75, 0.75])
    assert wide.survivor_rule(t) == ({}, ["fundamental"])
    # uneven in every year: nothing would be left to learn from
    t = _table(years, [0.8] * 5, [0.1] * 5)
    assert wide.survivor_rule(t) == ({}, ["fundamental"])
    # a year where nobody has the data can't trip and doesn't break the run at the start
    t = _table(years, [0.0, 0.54, 0.80, 0.85, 0.90], [0.0, 0.42, 0.75, 0.80, 0.88])
    assert wide.survivor_rule(t) == ({"fundamental": 2010}, [])
    # even coverage, or too few later-delisted rows to judge: nothing happens
    t = _table(years, [0.18, 0.54, 0.80, 0.85, 0.90], [0.13, 0.42, 0.75, 0.80, 0.88], delisted_rows=50)
    assert wide.survivor_rule(t) == ({}, [])


def test_masked_dates_are_blank_for_every_row(ctx, small_buckets):
    _, panel, labels, hstart = ctx
    grid, periods = wide.row_days(panel, hstart, start="2017-01-02")
    rows = wide.build_rows(panel, labels, np.union1d(grid, periods))
    # every name has financial data on every day
    F = pd.DataFrame({"roe": np.float32(0.5), "sue": np.float32(0.2), "near_high": np.float32(0.7)}, index=rows.index)
    feats = [("roe", "fundamental", "rank"), ("sue", "fundamental", "rank"), ("near_high", "price", "rank")]
    first = int(panel.dates[rows["di"].min()].year)
    F = wide.mask_rows(panel, rows, F, {"fundamental": first}, feats)
    early = (panel.dates.year[rows["di"].to_numpy()] <= first)
    assert early.any() and not early.all()
    assert F.loc[early, ["roe", "sue"]].isna().all().all()  # blank for everyone, data or not
    assert F.loc[~early, ["roe", "sue"]].notna().all().all()  # and back in from the next year on
    assert F["near_high"].notna().all() and F["roe"].dtype == np.float32  # other families untouched


def _with_fundamentals(monkeypatch, uneven, start="2017-01-02"):
    """The synthetic market has no financial statements, so plant some: every name has a value, except
    that later-delisted names have none in the years `uneven` picks."""
    real = wide.add_features

    def planted(panel, rows, features=None, verbose=True, delay=0):
        F = real(panel, rows, features, verbose, delay=delay)
        gone = wide.later_delisted(panel)[rows["tj"].to_numpy()]
        year = panel.dates.year.to_numpy()[rows["di"].to_numpy()]
        for c in ("roe", "sue", "book_to_market", "leverage"):
            F[c] = np.where(gone & uneven(year), np.nan, 0.5).astype("float32")
        return F

    monkeypatch.setattr(wide, "add_features", planted)
    monkeypatch.setattr(wide, "START", start)
    monkeypatch.setattr(wide, "MIN_TRAIN_YEARS", 1)
    monkeypatch.setattr(wide, "MIN_DELISTED_ROWS", 5)


def test_run_blanks_the_phase_in_years_and_keeps_the_family(ctx, small_buckets, monkeypatch, capsys):
    s, _, _, _ = ctx
    # 2018 is the first training year here (the synthetic market has no later-delisted names in the liquid half before it)
    _with_fundamentals(monkeypatch, lambda year: year == 2018, start="2018-01-01")
    out = wide.run(s, se_only=True, model=SMALL)
    text = capsys.readouterr().out
    assert out["masked"] == {"fundamental": 2018} and out["dropped"] == []
    assert "blanked in the phase-in years: fundamental through 2018-12-31; left out: none" in text
    by_year = out["by_year"]["at least one XBRL feature"]
    assert by_year[2018] == 0 and (by_year[by_year.index > 2018] == 1).all()
    used = out["folds"]["features used"]
    assert used[2020] - used[2019] == 4  # the 2019 model saw only blanked years; the four planted features come back in 2020


def test_the_counted_test_is_refused_when_a_family_is_left_out(ctx, small_buckets, monkeypatch):
    s, _, _, _ = ctx
    _with_fundamentals(monkeypatch, lambda year: year >= 2018)  # uneven after the start: not a phase-in
    before = runlog.tests_so_far(s)
    with pytest.raises(SystemExit, match="not run"):
        wide.run(s, se_only=False, log=True, model=SMALL)
    assert runlog.tests_so_far(s) == before
    assert wide.run(s, se_only=True, model=SMALL)["dropped"] == ["fundamental"]  # the noise run still reports it


def _half_matched(panel):
    stock = wide.is_stock(panel)
    return stock & (np.arange(len(panel.tickers)) % 2 == 0)  # every other stock has an SEC match; no fund does


def test_restricted_rows_drop_unmatched_stocks_and_keep_funds(ctx, small_buckets):
    _, panel, labels, hstart = ctx
    grid, periods = wide.row_days(panel, hstart, start="2017-01-02")
    matched, stock = _half_matched(panel), wide.is_stock(panel)
    assert wide.allowed(panel, False) is None
    full = wide.build_rows(panel, labels, grid[:60])
    keep = ~(stock & ~matched)
    rows = wide.build_rows(panel, labels, grid[:60], keep)
    tj = rows["tj"].to_numpy()
    assert not (stock[tj] & ~matched[tj]).any()  # no unmatched stock in any row
    assert (~stock[tj]).sum() == (~stock[full["tj"].to_numpy()]).sum() > 0  # every fund row is still there
    assert rows.attrs["rows_before"] == len(full) > len(rows)
    ok = rows[rows["y"].notna()]
    assert np.allclose(ok.groupby(["di", "bucket"])["y"].mean(), 0, atol=1e-6)  # buckets formed inside the kept set
    signal = rows[["di", "tj"]].assign(v=np.random.default_rng(0).random(len(rows)))
    signal = signal[np.isin(signal["di"], periods)]
    inside = wide.spreads(panel, labels, signal, "v", keep)
    everyone = wide.spreads(panel, labels, signal, "v")
    assert len(inside) and (inside["names"].to_numpy() < everyone["names"].to_numpy()[:len(inside)]).all()


def test_the_match_rule_restricts_the_run_and_the_test_must_match_it(ctx, small_buckets, monkeypatch, capsys):
    s, panel, _, _ = ctx
    monkeypatch.setattr(wide, "START", "2017-01-02")
    monkeypatch.setattr(wide, "MIN_TRAIN_YEARS", 1)
    monkeypatch.setattr(neutral, "MIN_MATCHED", 3)
    monkeypatch.setattr(wide, "sec_matched", _half_matched)
    monkeypatch.setattr(wide, "MATCH_GAP", 0.0)  # any gap at all trips the rule
    out = wide.run(s, se_only=True, model=SMALL)
    text = capsys.readouterr().out
    m = out["match"]
    assert m["restricted"] and m["rows_after"] < m["rows_before"] and m["stocks_removed"] > 0
    assert "Rows: RESTRICTED" in text and f"after: {m['rows_after']:,}" in text
    assert wide.last_noise_setup(s)["matched_only"] is True
    # the counted test refuses a setup that differs from the last noise run
    before = runlog.tests_so_far(s)
    monkeypatch.setattr(wide, "MATCH_GAP", 1.0)  # now the rule says unrestricted
    with pytest.raises(SystemExit, match="differs from the last"):
        wide.run(s, se_only=False, log=True, model=SMALL)
    monkeypatch.setattr(wide, "MATCH_GAP", 0.0)
    monkeypatch.setattr(wide, "exclusions_id", lambda settings: "changed")
    with pytest.raises(SystemExit, match="exclusions"):
        wide.run(s, se_only=False, log=True, model=SMALL)
    assert runlog.tests_so_far(s) == before
    # an unrestricted noise run says so
    monkeypatch.undo()
    monkeypatch.setattr(wide, "START", "2017-01-02")
    monkeypatch.setattr(wide, "MIN_TRAIN_YEARS", 1)
    monkeypatch.setattr(neutral, "MIN_BUCKET", 3)
    out = wide.run(s, se_only=True, model=SMALL)
    assert not out["match"]["restricted"] and "Rows: every liquid-half name" in capsys.readouterr().out
    assert wide.last_noise_setup(s)["matched_only"] is False


def test_fund_rule_reads_the_count_and_is_part_of_the_setup(ctx, small_buckets, monkeypatch, capsys):
    from analyst.data import listingcheck

    s, panel, labels, hstart = ctx
    ever = panel.universe.any(axis=0).to_numpy()
    fund = (~wide.is_stock(panel)) & ever
    assert fund.sum() >= 4
    blank = np.flatnonzero(fund)[:3]  # three funds the symbol list has no ISIN for
    meta = pd.DataFrame({"isin": "US0000000000"}, index=panel.tickers)
    meta.iloc[blank, 0] = ""
    meta.iloc[np.flatnonzero(wide.is_stock(panel))[:5], 0] = ""  # stocks without an ISIN don't count
    assert wide.fund_decision(panel)["rule"] == "not checked"  # no symbol list stored
    monkeypatch.setattr(listingcheck, "stored_meta", lambda settings: meta)
    kept = wide.fund_decision(panel)
    assert kept["rule"] == "kept" and kept["count"] == 3  # 25 or fewer: they stay, the testing lead reviews
    monkeypatch.setattr(wide, "FUND_LIMIT", 2)
    gone = wide.fund_decision(panel)
    assert gone["rule"] == "removed" and set(np.flatnonzero(gone["tickers"])) == set(blank)
    monkeypatch.setattr(wide, "START", "2017-01-02")
    monkeypatch.setattr(wide, "MIN_TRAIN_YEARS", 1)
    out = wide.run(s, se_only=True, model=SMALL)
    text = capsys.readouterr().out
    assert "no ISIN ever in the universe: 3. That is more than 2" in text
    assert out["setup"]["fund_rule"] == "removed" and out["match"]["rows_after"] < out["match"]["rows_before"]
    monkeypatch.setattr(wide, "FUND_LIMIT", 25)  # the rule would now keep them: not the setup the noise run saw
    before = runlog.tests_so_far(s)
    with pytest.raises(SystemExit, match="fund_rule"):
        wide.run(s, se_only=False, log=True, model=SMALL)
    assert runlog.tests_so_far(s) == before


def test_delay_reads_every_feature_a_day_late(ctx, small_buckets):
    from analyst.features import feature

    _, panel, labels, hstart = ctx
    grid, _ = wide.row_days(panel, hstart, start="2017-01-02")
    rows = wide.build_rows(panel, labels, grid[:30])
    feats = [("rel_strength:window=21", "price", "raw"), ("market_return:window=21", "market", "raw"),
             ("rel_strength:window=5", "price", "rank")]
    now, late = wide.add_features(panel, rows, feats, verbose=False), wide.add_features(panel, rows, feats, verbose=False, delay=1)
    di, tj = rows["di"].to_numpy(), rows["tj"].to_numpy()
    full = feature(panel, "rel_strength:window=21").to_numpy()
    assert np.array_equal(late["rel_strength:window=21"], full[di - 1, tj].astype("float32"), equal_nan=True)
    assert np.array_equal(now["rel_strength:window=21"], full[di, tj].astype("float32"), equal_nan=True)
    market = feature(panel, "market_return:window=21").to_numpy(dtype="float32")
    assert np.array_equal(late["market_return:window=21"], market[di - 1], equal_nan=True)
    ranked = late["rel_strength:window=5"]
    assert ranked.between(0, 1).all() and np.isclose(ranked.groupby(di).max(), 1).all()  # ranked within the row's own day
    assert not np.array_equal(now["rel_strength:window=5"], ranked)


def _leaky(monkeypatch, ctx):
    """Plant a feature that sees one day ahead. News comes out the day after each decision day and
    gives away that stock's next month; the leaky feature stamps it on the decision day itself.
    Read a day late, the feature is empty on decision days, as it should have been."""
    from analyst import features

    _, panel, labels, hstart = ctx
    monkeypatch.setattr(wide, "START", "2017-01-02")
    monkeypatch.setattr(wide, "MIN_TRAIN_YEARS", 1)
    days = np.union1d(*wide.row_days(panel, hstart, wide.START))
    days = days[~np.isin(days + 1, days)]                    # the day before a decision day stays empty
    leak = pd.DataFrame(np.nan, index=panel.dates, columns=panel.tickers, dtype="float32")
    leak.iloc[days] = labels.excess.iloc[days].to_numpy()
    real = features.feature
    monkeypatch.setattr(features, "feature",
                        lambda panel, spec, verbose=False: leak if spec == "leak" else real(panel, spec, verbose))
    return [("leak", "price", "rank"), ("rel_strength:window=21", "price", "rank")]


def test_a_one_day_leak_shows_at_delay_0_and_is_gone_at_delay_1(ctx, small_buckets, monkeypatch):
    s = ctx[0]
    feats = _leaky(monkeypatch, ctx)
    leaked = neutral.stats(wide.build(s, feats, SMALL, verbose=False)["model_spread"]["neutral"])
    delayed = neutral.stats(wide.build(s, feats, SMALL, verbose=False, delay=1)["model_spread"]["neutral"])
    assert leaked["t"] > 6 and leaked["mean"] > 0.03          # the answer is in the feature: a large spread
    assert abs(delayed["t"]) < 3 and abs(delayed["mean"]) < leaked["mean"] / 4   # read a day late, it's gone
    assert delayed["periods"] == leaked["periods"]            # same rows, same periods


def test_delay_check_is_never_a_test(ctx, small_buckets, monkeypatch, capsys):
    s, _, _, _ = ctx
    monkeypatch.setattr(wide, "START", "2017-01-02")
    monkeypatch.setattr(wide, "MIN_TRAIN_YEARS", 1)
    wide._state_path(s).unlink(missing_ok=True)
    with pytest.raises(SystemExit, match="no `wide --se-only` setup"):
        wide.run(s, se_only=False, delay=1, model=SMALL)          # nothing to show it matches the counted run
    wide.run(s, se_only=True, model=SMALL)
    saved = wide._state_path(s).read_text()
    before = runlog.tests_so_far(s)
    for kind in ({"log": True, "se_only": False}, {"se_only": True}):
        with pytest.raises(SystemExit, match="not a test"):
            wide.run(s, delay=1, model=SMALL, **kind)
    capsys.readouterr()
    out = wide.run(s, se_only=False, delay=1, model=SMALL)
    text = capsys.readouterr().out
    assert text.count("DELAY CHECK, not a test") == 2 and "read 1 trading day late" in text and "Counted as tests" not in text
    assert "By year" in text and "After 2015" in text and "Survivor check" in text   # the counted run's report
    assert out["delay"] == 1 and out["tests"] == [] and np.isfinite(out["model"]["mean"])
    assert runlog.tests_so_far(s) == before and wide._state_path(s).read_text() == saved   # nothing logged or rewritten
    import json

    wide._state_path(s).write_text(json.dumps(json.loads(saved) | {"fund_rule": "removed"}))  # not the counted run's setup
    with pytest.raises(SystemExit, match="setup differs"):
        wide.run(s, se_only=False, delay=1, model=SMALL)
    wide._state_path(s).write_text(saved)
    assert runlog.tests_so_far(s) == before
