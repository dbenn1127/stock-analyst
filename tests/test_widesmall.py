"""R19-1: the R9-1-type model in the less-traded half. The checks the testing lead asked for before
the noise run may be used on real data, on a made-up market large enough for the pool."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from analyst import neutral, runlog, spread, wide, widesmall
from analyst.config import load_settings
from analyst.data import synthetic
from analyst.data.panel import load_panel
from analyst.labels import compute_labels

pytest.importorskip("bidask")
SMALL = {"min_samples_leaf": 200, "max_iter": 60}
FUND = "XSMKT"  # the made-up market's index fund stands in for SPY


@pytest.fixture(scope="module")
def market(tmp_path_factory):
    root = tmp_path_factory.mktemp("smallproject")
    (root / "config").mkdir()
    (root / "config" / "settings.yaml").write_text(yaml.safe_dump({
        "backtest": {"holdout_years": 1, "first_test_year_after": 2, "bootstrap_samples": 200, "n_jobs": 1},
        "portfolio": {"second_benchmark": FUND}}))
    s = load_settings(root=root)
    synthetic.generate(s, n_tickers=1200, start="2016-01-01", end="2021-12-31", seed=7)
    s["labels"]["horizon"] = wide.HORIZON
    panel = load_panel(s, rebuild=True, verbose=False)
    return s, panel, compute_labels(panel)


@pytest.fixture()
def setup(market, monkeypatch):
    """The made-up market has no SEC links, so every seventh ticker is called unmatched; the model
    starts in 2017 with one training year, as the other made-up-market tests do."""
    s, panel, labels = market
    matched = np.ones(len(panel.tickers), dtype=bool)
    matched[::7] = False
    monkeypatch.setattr(wide, "sec_matched", lambda p: matched)
    monkeypatch.setattr(wide, "START", "2017-01-02")
    monkeypatch.setattr(wide, "MIN_TRAIN_YEARS", 1)
    hstart = runlog.holdout_start(s, panel.dates)
    grid, periods = wide.row_days(panel, hstart, "2017-01-02")
    return s, panel, labels, matched, grid, periods


def _plant(mp, labels, strength: float, seed: int = 0):
    """Every feature flat except one: noise plus `strength` x the stock's own coming 21-day return."""
    x = labels.excess.to_numpy()
    signal = strength * np.nan_to_num(x) / np.nanstd(x) + np.random.default_rng(seed).normal(size=x.shape)
    real = wide.add_features

    def planted(panel, rows, features=None, verbose=True, delay=0):
        F = real(panel, rows, features, False, delay=delay)
        for c in F.columns:
            F[c] = np.float32(0.5)
        F[F.columns[0]] = signal[rows["di"].to_numpy(), rows["tj"].to_numpy()].astype("float32")
        return F

    mp.setattr(wide, "add_features", planted)


# --- R9-1's own path is unchanged by the pool argument ------------------------------------------------
def test_r9_1_is_unchanged_when_the_pool_is_left_out(setup):
    s, panel, labels, matched, grid, periods = setup
    uni, adv = panel.universe.to_numpy(), panel.avg_dollar_volume.to_numpy()
    liquid = lambda di: neutral.liquid_half(adv[di], uni[di])  # noqa: E731
    days = np.union1d(grid, periods)
    for keep in (None, matched):
        a, b = wide.build_rows(panel, labels, days, keep), wide.build_rows(panel, labels, days, keep, liquid)
        pd.testing.assert_frame_equal(a, b, check_exact=True)
        assert a.attrs["rows_before"] == b.attrs["rows_before"]
    rows = wide.build_rows(panel, labels, days)
    rng = np.random.default_rng(2)
    F = pd.DataFrame({"a": rows["y_rank"].to_numpy() + rng.normal(0, 0.5, len(rows)).astype("float32"),
                      "b": rng.normal(size=len(rows)).astype("float32")})
    pred, _ = wide.walk_forward(panel, rows, F, grid, periods, SMALL, verbose=False)
    again, _ = wide.walk_forward(panel, wide.build_rows(panel, labels, days, None, liquid), F, grid, periods, SMALL,
                                 verbose=False)
    pd.testing.assert_frame_equal(pred, again, check_exact=True)          # identical forecasts
    tops = {}
    for keep in (None, matched):
        pd.testing.assert_frame_equal(wide.spreads(panel, labels, pred, "forecast", keep),
                                      wide.spreads(panel, labels, pred, "forecast", keep, liquid, tops), check_exact=True)
    assert set(tops) == set(int(d) for d in pred["di"].unique()) and all(len(v) for v in tops.values())
    pd.testing.assert_frame_equal(wide.match_spreads(panel, labels, periods, matched),
                                  wide.match_spreads(panel, labels, periods, matched, pool=liquid), check_exact=True)


# --- the pool ---------------------------------------------------------------------------------------
def test_the_pool_is_matched_stocks_below_the_median_with_an_estimate(setup):
    s, panel, labels, matched, grid, periods = setup
    cand = widesmall.candidates(panel)
    stock = wide.is_stock(panel)
    assert not cand[~matched].any() and not cand[~stock].any() and (~stock).sum() >= 10    # funds and unmatched out
    days = periods[:6]
    est = widesmall.estimates(panel, days, days[:3], cand, verbose=False)
    pool = widesmall.Pool(panel, est, cand)
    uni, adv = panel.universe.to_numpy(), panel.avg_dollar_volume.to_numpy()
    for k, di in enumerate(days):
        members, half, liquid = pool(di), pool.half(di), neutral.liquid_half(adv[di], uni[di])
        everyone = uni[di] & np.isfinite(adv[di])
        assert not (half & liquid).any() and ((half | liquid) == everyone).all()           # the two halves, nothing else
        assert adv[di][half].max() < np.nanmedian(adv[di][everyone]) <= adv[di][liquid].min()
        assert 200 < members.sum() < half.sum() and not (members & ~half).any()
        assert not members[~matched].any() and not members[~stock].any()
        assert np.isfinite(pool.spreads(di)[members]).all()
        c = pool.counts(di)
        assert c == {"half": int(half.sum()), "matched stocks": int((half & cand).sum()),
                     "no spread estimate": int((half & cand).sum()) - int(members.sum()), "pool": int(members.sum())}
        # estimates for the liquid half exist only on the days asked for
        assert bool(pool.liquid(di).any()) == (k < 3)
    again = widesmall.estimates(panel, days, days[:3], cand, verbose=False)                # read back from disk
    pd.testing.assert_frame_equal(est, again)
    # an estimate is the spread module's own, from the bars up to the day
    di = int(days[2])
    names = np.flatnonzero(pool.half(di) & cand)[:5]
    O, H, L, C = (getattr(panel, f).to_numpy() for f in ("open", "high", "low", "close"))
    assert np.allclose(pool.spreads(di)[names], spread.on_day(O, H, L, C, di, names), equal_nan=True)


def test_the_pool_uses_nothing_after_the_day(setup):
    s, panel, labels, matched, grid, periods = setup
    di = int(periods[10])
    cand = widesmall.candidates(panel)
    full = widesmall.Pool(panel, widesmall.estimates(panel, np.array([di]), np.array([di]), cand, verbose=False), cand)
    past = panel.truncate(panel.dates[di])                                 # the data as it stood that evening
    assert len(past.dates) == di + 1
    then = widesmall.Pool(past, widesmall.estimates(past, np.array([di]), np.array([di]), cand, verbose=False), cand)
    assert (full(di) == then(di)).all() and (full.liquid(di) == then.liquid(di)).all() and full(di).sum() > 200
    assert np.allclose(full.spreads(di), then.spreads(di), equal_nan=True)
    # and with everything after the day turned upside down
    O, H, L, C = (getattr(panel, f).to_numpy().copy() for f in ("open", "high", "low", "close"))
    for x in (O, H, L, C):
        x[di + 1:] = x[di + 1:][::-1] * 3
    names = np.flatnonzero(full.half(di) & cand)
    assert np.allclose(spread.on_day(O, H, L, C, di, names), full.spreads(di)[names], equal_nan=True)


def test_funds_unmatched_and_uncosted_names_are_out_of_rows_buckets_and_periods(setup):
    s, panel, labels, matched, grid, periods = setup
    cand = widesmall.candidates(panel)
    days = np.union1d(grid[:30], periods[:8])
    est = widesmall.estimates(panel, days, periods[:8], cand, verbose=False).copy()
    uncosted = est["tj"].to_numpy() % 11 == 0                               # call every eleventh name "no estimate"
    est.loc[uncosted, "spread"] = np.nan
    pool = widesmall.Pool(panel, est, cand)
    rows = wide.build_rows(panel, labels, days, None, pool)
    stock = wide.is_stock(panel)
    tj = rows["tj"].to_numpy()
    assert matched[tj].all() and stock[tj].all() and (tj % 11 != 0).all() and len(rows) > 5000
    assert rows.attrs["rows_before"] == len(rows)                           # nobody is taken out after the pool
    for di, day in rows.groupby("di"):
        assert set(day["tj"]) == set(np.flatnonzero(pool(int(di))))         # the rows are the pool, all of it
        assert pool.counts(int(di))["no spread estimate"] > 10
    # buckets: each label is the return less the average of the pool's own names in its bucket
    day = rows[rows["di"] == rows["di"].iloc[0]]
    ok = day[day["y"].notna()]
    assert np.allclose(ok["excess"] - ok.groupby("bucket")["excess"].transform("mean"), ok["y"], atol=1e-6)
    x = labels.excess.to_numpy()[int(day["di"].iloc[0])]
    outsider = np.flatnonzero(pool.half(int(day["di"].iloc[0])) & ~pool(int(day["di"].iloc[0])) & np.isfinite(x))
    assert len(outsider) > 20                                               # funds, unmatched and uncosted names exist there
    # periods: the measure counts the pool only, and its top groups hold pool names only
    pred = rows.loc[np.isin(rows["di"], periods[:8]), ["di", "tj"]].assign(forecast=lambda d: np.sin(d["tj"] * 1.7))
    tops = {}
    measured = wide.spreads(panel, labels, pred, "forecast", None, pool, tops)
    for date, names, top in zip(measured["date"], measured["names"], measured["top"]):
        di = panel.dates.get_loc(date)
        assert names == pool(di).sum() and top == len(tops[di]) and pool(di)[tops[di]].all()


# --- costs ------------------------------------------------------------------------------------------
def test_cost_drag_is_share_replaced_times_the_cost_of_names_sold_and_bought():
    # five names held; next period two are replaced (names 3, 4 out; 7, 8 in); the period after, nothing changes
    tops = {10: np.array([0, 1, 2, 3, 4]), 31: np.array([0, 1, 2, 7, 8]), 52: np.array([0, 1, 2, 7, 8]), 73: np.array([])}
    cost = {10: np.full(10, 0.004), 31: np.array([.003, .003, .003, .010, np.nan, 0, 0, .006, .008, 0]),
            52: np.full(10, 0.005)}
    cost[10][4] = 0.012                                                     # name 4 has no estimate on day 31: its last one
    d = widesmall.cost_drag(tops, lambda di: cost[di]).set_index("di")
    assert list(d.index) == [31, 52]                                        # no drag for the first period or an empty one
    assert d.loc[31, "share replaced"] == 2 / 5 and (d.loc[31, "bought"], d.loc[31, "sold"]) == (2, 2)
    average = np.mean([0.006, 0.008, 0.010, 0.012])                         # bought 7 and 8, sold 3 and 4
    assert np.isclose(d.loc[31, "round-trip cost of names traded"], average)
    assert np.isclose(d.loc[31, "cost drag"], 0.4 * average) and np.isclose(d.loc[31, "cost drag"], 0.0036)
    assert np.isclose(d.loc[31, "median round-trip cost, top group"], 0.003)
    assert d.loc[52, "share replaced"] == 0 and d.loc[52, "cost drag"] == 0
    # the round trip itself is the spread module's rule
    assert np.allclose(spread.round_trip(np.array([0.0005, 0.004, np.nan])), [0.0025, 0.005, np.nan], equal_nan=True)


def test_the_gate_is_read_as_written():
    assert (widesmall.EXPECTED, widesmall.LOW_END, widesmall.TEST_AT) == (0.0055, 0.0035, 2.5)
    yes = widesmall.gate(se=0.0012, drag=0.0020)
    assert np.isclose(yes["ratio"], 0.0035 / 0.0012) and "a counted test may be run" in yes["reading"]
    no = widesmall.gate(se=0.0016, drag=0.0020)
    assert no["ratio"] < 2.5 and "no counted test" in no["reading"]
    low = widesmall.gate(se=0.0001, drag=0.0036)                            # clears 2.5 but the low end is under water
    assert low["ratio"] > 2.5 and low["low end"] < 0 and "parked" in low["reading"] and "counted test may" not in low["reading"]
    assert "no noise figure" in widesmall.gate(np.nan, 0.002)["reading"]


# --- the yardstick ----------------------------------------------------------------------------------
def test_the_level_is_open_to_open_and_chains(setup):
    s, panel, labels, matched, grid, periods = setup
    di = int(periods[5])
    O = panel.open.to_numpy()
    fwd = labels.fwd.to_numpy()
    alive = np.flatnonzero(np.isfinite(O[di + 22]) & np.isfinite(fwd[di]))[:50]
    r = widesmall.held_return(panel, labels, di, alive)
    assert np.allclose(r, O[di + 22, alive] / O[di + 1, alive] - 1)
    nxt = widesmall.held_return(panel, labels, di + 21, alive)             # the next period starts where this one ends
    both = np.isfinite(nxt)
    assert np.allclose((1 + r[both]) * (1 + nxt[both]), O[di + 43, alive[both]] / O[di + 1, alive[both]], equal_nan=True)
    stopped = np.flatnonzero(np.isfinite(fwd[di]) & ~np.isfinite(O[di + 22]))
    if len(stopped):                                                        # a name that stops trading: the labels' return
        assert np.allclose(widesmall.held_return(panel, labels, di, stopped), fwd[di, stopped])
    fund = panel.tickers.get_loc(FUND)
    cand = widesmall.candidates(panel)
    pool = widesmall.Pool(panel, widesmall.estimates(panel, periods[:6], periods[:6], cand, verbose=False), cand)
    lv = widesmall.level(panel, labels, pool, periods[4:6], FUND)
    assert np.isclose(lv[FUND].iloc[1], O[di + 22, fund] / O[di + 1, fund] - 1)
    members = np.flatnonzero(pool(di))
    assert np.isclose(lv["this pool"].iloc[1], np.nanmean(widesmall.held_return(panel, labels, di, members)))
    assert lv["liquid half, same filters: names"].iloc[1] == pool.liquid(di).sum() > 200
    # by year: the periods that start in the year, compounded; the last line is a yearly rate
    made = pd.DataFrame({"date": pd.to_datetime(["2012-01-03", "2012-06-01", "2013-01-03", "2013-06-03", "2025-01-02"]),
                         "a": [0.10, 0.10, -0.50, 0.0, 9.0], "b": [0.0, np.nan, 0.0, 0.0, 0.0]})
    y = widesmall.level_by_year(made, ["a", "b"])
    assert np.isclose(y.loc[2012, "a"], 0.21) and np.isclose(y.loc[2013, "a"], -0.5) and y.loc[2012, "periods"] == 2
    assert np.isnan(y.loc[2012, "b"]) and y.loc[2013, "b"] == 0
    last = y.loc["2012 to 2024, a year"]
    assert last["periods"] == 4 and np.isclose(last["a"], (1.21 * 0.5) ** (12 / 4) - 1) and np.isnan(last["b"])


# --- the run ----------------------------------------------------------------------------------------
def _numbers(obj):
    """Every number anywhere inside a returned object."""
    if isinstance(obj, dict):
        for v in obj.values():
            yield from _numbers(v)
    elif isinstance(obj, (pd.DataFrame, pd.Series)):
        yield from pd.to_numeric(pd.Series(np.asarray(obj).ravel()), errors="coerce").dropna().tolist()
    elif isinstance(obj, (list, tuple, np.ndarray)):
        for v in obj:
            yield from _numbers(v)
    elif isinstance(obj, (int, float, np.integer, np.floating)) and not isinstance(obj, bool):
        yield float(obj)


def test_the_noise_run_hides_the_average_and_logs_nothing(setup, monkeypatch, capsys):
    s, panel, labels, matched, grid, periods = setup
    _plant(monkeypatch, labels, 0.3)
    seen = {}
    real = wide.spreads

    def watched(*args, **kwargs):                                           # test only: what the run measured inside
        seen["measured"] = real(*args, **kwargs)
        return seen["measured"].copy()

    monkeypatch.setattr(wide, "spreads", watched)
    log = runlog.log_path(s)
    before, log_before = runlog.tests_so_far(s), (log.read_text() if log.exists() else None)
    reports = Path(s["runs_dir"]) / "diagnostic"
    old = set(reports.glob("*")) if reports.exists() else set()
    out = widesmall.run(s, model=SMALL)
    text = capsys.readouterr().out
    m = seen["measured"]
    assert len(m) >= 24 and m["neutral"].mean() > 0.005                    # the planted edge is there, and large
    hidden = [float(m["neutral"].mean()), float(m["raw"].mean())]
    hidden += [h / se for h, se in zip(hidden, (out["noise"]["se"], out["plain"]["se"]))]      # and their t-values
    folder = (set(reports.glob("*")) - old).pop()
    saved = {f.name: f.read_text() for f in folder.iterdir()}
    assert set(saved) == {"report.md", "counts.csv", "level_by_year.csv"}
    for h in hidden[:2]:
        for shown in (f"{h:.2%}", f"{h:.3%}", f"{h:+.2%}", f"{h:.4f}", f"{h:.5f}"):
            assert shown not in text and all(shown not in body for body in saved.values())
    numbers = np.array(list(_numbers({k: v for k, v in out.items() if k != "text"})))
    for h in hidden:
        assert not np.isclose(numbers, h, rtol=1e-6, atol=0).any()          # not returned in any form
    per_period = np.concatenate([m["neutral"].to_numpy(), m["raw"].to_numpy()])
    assert not np.isin(np.round(numbers, 10), np.round(per_period, 10)).any()   # nor any single period's value
    assert set(out["noise"]) == {"periods", "sd", "se"} == set(out["plain"])
    assert np.isclose(out["noise"]["sd"], m["neutral"].std(ddof=1)) and out["noise"]["periods"] == len(m)
    assert np.isclose(out["noise"]["se"], out["noise"]["sd"] / np.sqrt(len(m)))
    assert list(pd.read_csv(folder / "counts.csv").columns) == [
        "date", "pool", "with a forecast", "top group", "half", "matched stocks", "no spread estimate",
        "median daily dollar volume, pool", "median round-trip cost, pool", "bought", "sold", "share replaced",
        "round-trip cost of names traded", "cost drag", "median round-trip cost, top group"]
    assert runlog.tests_so_far(s) == before and (log.read_text() if log.exists() else None) == log_before
    # what it does print
    assert text.startswith("R19-1 noise run. Expected: about ") and "Peak memory about " in text.splitlines()[0]
    for part in ("Noise only, no result", "Nothing was logged", "## Noise", "## Costs (not the model's result)",
                 "Average cost drag per period", "## The gate, by research's written rule", "## Counts",
                 "## The pool's own level (the yardstick, not the model)", FUND, "liquid half, same filters",
                 "## Matched check", "## Survivor check", "Run time about ", "peak memory "):
        assert part in text
    c = out["counts"]
    assert (c["pool"] == c["matched stocks"] - c["no spread estimate"]).all() and (c["half"] > c["matched stocks"]).all()
    assert (c["top group"] > 20).all() and c["share replaced"].iloc[1:].between(0.3, 1).all()
    assert np.isclose(out["drag"], c["cost drag"].mean()) and out["drag"] >= 0.5 * c["share replaced"].mean() * spread.FLOOR
    assert np.isclose(out["gate"]["ratio"], (widesmall.EXPECTED - out["drag"]) / out["noise"]["se"])
    assert f"{out['drag']:.3%}" in text and out["gate"]["reading"] in text
    lv = out["level"]
    assert {"this pool", "liquid half, same filters", FUND} <= set(lv.columns) and lv["periods"].iloc[0] >= 10
    assert out["match"]["periods"] >= 10                                    # the matched check is R9-1's, in this half


def test_a_dropped_family_stops_the_run_before_any_model_is_fitted(setup, monkeypatch, capsys):
    s, panel, labels, matched, grid, periods = setup
    _plant(monkeypatch, labels, 0.0)
    real = wide.survivorship_check
    monkeypatch.setattr(wide, "survivorship_check", lambda *a, **k: (real(*a, **k)[0], ["fundamental"]))
    monkeypatch.setattr(wide, "walk_forward", lambda *a, **k: pytest.fail("a model was fitted"))
    with pytest.raises(SystemExit, match="leaves out fundamental"):
        widesmall.run(s, model=SMALL)
    assert "Noise only" not in capsys.readouterr().out
