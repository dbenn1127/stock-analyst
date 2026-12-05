"""R9-1's book (G4): the checks the testing lead asked for before it may run on real data.

They run the frozen design as it is, on a made-up market large enough for it (the shared 60-stock
market has about 25 names in the liquid half, and the buy bar lets through about 2% of them)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from analyst import runlog, wide, widebook, widepool
from analyst.config import load_settings
from analyst.data import synthetic
from analyst.data.panel import Panel, load_panel
from analyst.labels import compute_labels

SMALL = {"min_samples_leaf": 200, "max_iter": 60}
FUND = "XSMKT"  # the made-up market's index fund stands in for SPY


@pytest.fixture(scope="module")
def big(tmp_path_factory):
    root = tmp_path_factory.mktemp("bookproject")
    (root / "config").mkdir()
    (root / "config" / "settings.yaml").write_text(yaml.safe_dump({
        "backtest": {"holdout_years": 1, "first_test_year_after": 2, "bootstrap_samples": 200, "n_jobs": 1},
        "portfolio": {"second_benchmark": FUND}}))
    s = load_settings(root=root)
    synthetic.generate(s, n_tickers=1200, start="2016-01-01", end="2021-12-31", seed=5)
    s["labels"]["horizon"] = wide.HORIZON
    panel = load_panel(s, rebuild=True, verbose=False)
    return s, panel, compute_labels(panel)


def _plant(mp, big, strength: float, seed: int = 0):
    """Every feature flat except one: noise plus `strength` x the stock's own coming 21-day return
    (in standard deviations). strength 0 gives forecasts that know nothing."""
    _, panel, labels = big
    mp.setattr(wide, "START", "2017-01-02")
    mp.setattr(wide, "MIN_TRAIN_YEARS", 1)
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


def _forget(s, names=(widebook.NAME, widebook.G1_NAME)):
    """Test housekeeping only: start from a run log without earlier book or G1 rows."""
    path = runlog.log_path(s)
    if path.exists():
        log = pd.read_csv(path)
        log[~log["name"].isin(names)].to_csv(path, index=False)
    for f in (Path(s["runs_dir"]) / "neutral").glob(f"*-{widebook.G1_NAME}") if widebook.G1_NAME in names else ():
        for g in f.iterdir():
            g.unlink()
        f.rmdir()


def _counted(s):
    """The counted G1 run the book builds on: the noise run, then the logged test."""
    _forget(s)
    wide.run(s, se_only=True, model=SMALL)
    wide.run(s, se_only=False, log=True, model=SMALL)


@pytest.fixture(scope="module")
def edge(big):
    """One build with a planted edge, shared by the tests that drive the simulator directly."""
    s, panel, labels = big
    with pytest.MonkeyPatch.context() as mp:
        _plant(mp, big, 0.3)
        wide._state_path(s).unlink(missing_ok=True)
        b = wide.build(s, None, SMALL, verbose=False, book=True, bars=widebook.BARS_SHOWN)
        plain = wide.build(s, None, SMALL, verbose=False)
    by_day, anchor, bars = widebook.inputs(panel, b)
    return b, plain, by_day, anchor, bars, widebook.market(panel, labels, b["settings"])


def test_the_book_needs_the_counted_run_and_runs_once(big, monkeypatch, capsys):
    s, panel, _ = big
    _plant(monkeypatch, big, 0.3)
    _forget(s)
    with pytest.raises(SystemExit, match="no unlogged look"):
        widebook.run(s, model=SMALL)
    wide.run(s, se_only=True, model=SMALL)
    for command in (lambda: widebook.run(s, log=True, model=SMALL), lambda: widebook.counts(s, model=SMALL)):
        with pytest.raises(SystemExit, match="no counted R9-1 result"):
            command()
    _counted(s)
    before, log_before = runlog.tests_so_far(s), runlog.log_path(s).read_text()
    saved = sorted((Path(s["runs_dir"]) / "neutral").glob("*-r9_1_wide"))[-1] / "periods.csv"
    kept = saved.read_text()
    other = pd.read_csv(saved)
    other["neutral"] = other["neutral"].sample(frac=1, random_state=1).to_numpy()  # same average, different periods
    other.to_csv(saved, index=False)
    with pytest.raises(SystemExit, match="forecasts are not test"):
        widebook.run(s, log=True, model=SMALL)
    saved.write_text(kept)
    state = wide._state_path(s).read_text()
    wide._state_path(s).write_text(json.dumps(json.loads(state) | {"fund_rule": "removed"}))
    with pytest.raises(SystemExit, match="setup differs"):
        widebook.run(s, log=True, model=SMALL)
    wide._state_path(s).write_text(state)
    capsys.readouterr()

    # the count check: counts only, nothing logged
    c = widebook.counts(s, model=SMALL)
    text = capsys.readouterr().out
    assert runlog.log_path(s).read_text() == log_before            # none of the refusals or the count check logged anything
    assert "No returns here" in text and "The reset rule" in text and list(c["table"].index) == list(widebook.BARS_SHOWN)
    for word in ("per yr", "Sharpe", "$", "a year", "drawdown", "spread"):
        assert word not in text.split("Rows:")[0]                  # no return, price or dollar figure anywhere
    assert c["table"]["median over the bar"].is_monotonic_decreasing and (c["table"]["max"] <= widebook.CAP).all()
    assert c["bar"] in widebook.BARS_SHOWN and len(c["checks"]) > 100

    out = widebook.run(s, log=True, model=SMALL)
    text = capsys.readouterr().out
    assert runlog.tests_so_far(s) == before + 1 and out["test_no"] == before + 1   # four start days, one test
    row = runlog.read(s).iloc[-1]
    assert row["name"] == widebook.NAME and row["kind"] == "portfolio"
    same = out["identity"]
    assert same["ok"] and same["same_dates"] and same["largest_gap"] < 1e-6        # test 41's forecasts, exactly
    for part in ("The comparisons", "Each start day on its own", "Matched blend", "Stock part per dollar invested",
                 "## Holdings", "Up and down months", "By year", "## Exits", "The buy bar by test year",
                 "Names over the buy bar against the whole top fifth (description only)",
                 "Same forecasts as the counted G1 run", "in stocks", "in SPY"):
        assert part in text
    o = out["by_offset"]
    assert list(o.index) == [0, 5, 10, 16]
    # a planted edge shows after costs on every start day, in each of the three comparisons
    assert (o["stock part vs universe"] > 0.03).all() and (o["vs blend"] > 0).all() and (o["vs SPY"] > 0).all()
    assert (o["stock part before costs"] > o["stock part per yr"]).all()
    assert np.allclose(o["stock part vs universe"], o["stock part per yr"] - o["universe those days"])
    assert (o["book before costs"] > o["book per yr"]).all() and (o["days in stocks"] > 0.5).all()
    mt = out["metrics"]                                                            # the cost rule, on the whole book
    gain = out["all4"]["book before costs"] - out["all4"]["blend per yr"]
    assert gain > 0 and np.isclose(mt["cost_share_whole_book"], 1 - out["all4"]["vs blend"] / gain)
    assert 0 < mt["cost_share_whole_book"] < 0.5 and 0 < mt["cost_share_of_gross"] < 0.5
    assert "Costs as a share of that gain before costs (the cost rule)" in text and "Description: costs as a share" in text
    assert "Days with money in stocks" in text and "universe, same days" in text
    assert out["description"]["over the bar"]["mean"] > 0 and out["description"]["top fifth"]["mean"] > 0
    assert np.isclose(out["description"]["top fifth"]["mean"], same["mean_now"])   # (b) is G1's own number
    with pytest.raises(SystemExit, match="already in the run log"):
        widebook.run(s, log=True, model=SMALL)                                     # one design, run once
    assert runlog.tests_so_far(s) == before + 1
    print(text[text.index("# portfolio"):text.index("## Numbers")])


def test_forecasts_that_know_nothing_only_pay_costs(big, edge, monkeypatch, capsys):
    """No leak in fills or timing: stocks picked at random earn what the ranked names earn, before
    costs, and less than that after them."""
    s, panel, _ = big
    b, _, by_day, anchor, bars, mk = edge
    idx = panel.dates[anchor:max(by_day) + 1]
    ranked = widebook._yearly(widebook.ranking_set(panel, b, idx))
    gross, net, held = [], [], []
    for seed in range(5):                      # 5 shuffles x 4 start days, about 25 names clearing a constant bar
        rng = np.random.default_rng(seed)
        blind = {d: (tj, rng.random(len(tj)), widebook.top_fifth(rng.random(len(tj)), np.zeros(len(tj), dtype="int64")))
                 for d, (tj, f, top) in by_day.items()}
        bar = pd.Series(0.95, index=bars.index)
        for sim in widebook.trade_all(mk, blind, bar, anchor):
            gross.append(widebook._yearly(widebook.stock_part(sim["daily"], gross=True)))
            net.append(widebook._yearly(widebook.stock_part(sim["daily"])))
            held.append(sim["daily"]["positions"].median())
    gross, net = np.array(gross), np.array(net)
    note = (f"random picks, 20 books: stock part before costs minus the ranked names {gross.mean() - ranked:+.4f} a year "
            f"(spread across books {gross.std():.4f}), costs {np.mean(gross - net):.4f} a year, median holdings {np.median(held):.0f}")
    assert abs(gross.mean() - ranked) < 0.03 and (net < gross).all() and 0.002 < np.mean(gross - net) < 0.05

    # the same through the whole command: forecasts from features that hold nothing
    _plant(monkeypatch, big, 0.0)
    _counted(s)
    _forget(s, names=(widebook.NAME,))
    out = widebook.run(s, log=True, model=SMALL)
    capsys.readouterr()
    o = out["by_offset"]
    print(note)
    print("blind features, per start day:", o[["vs SPY", "vs blend", "stock part vs universe"]].round(4).to_dict("list"))
    assert (o["vs blend"].abs() < 0.04).all() and o["vs blend"].mean() < 0.01      # the whole book: the blend, less costs
    assert (o["stock part vs universe"].abs() < 0.25).all()
    assert not out["description"]["difference"]["t"] > 3


def test_a_book_that_is_often_empty_is_read_on_the_days_it_held_stocks(big, edge):
    """Reporting only. Random picks in a book that holds nothing about half the time read about
    minus their costs against the names they were drawn from, not minus what that group earned
    while the book was empty: both sides are counted on the invested days, per year invested."""
    _, panel, _ = big
    b, _, by_day, anchor, bars, mk = edge
    idx = panel.dates[anchor:max(by_day) + 1]
    ranked = widebook.ranking_set(panel, b, idx)
    bar = pd.Series(0.95, index=bars.index)
    rows = []
    for empty in (0, 1):                       # the book sits out the even half years, then the odd ones
        for seed in range(8):
            rng = np.random.default_rng(100 + seed)
            blind = {}
            for d, (tj, f, top) in by_day.items():
                if ((d - anchor) // 126) % 2 == empty:   # nothing clears the bar, nothing is in a top fifth
                    blind[d] = (tj, np.zeros(len(tj)), np.zeros(len(tj), dtype=bool))
                else:
                    blind[d] = (tj, rng.random(len(tj)), widebook.top_fifth(rng.random(len(tj)), np.zeros(len(tj), dtype="int64")))
            for sim in widebook.trade_all(mk, blind, bar, anchor):
                day = sim["daily"]
                inv, on = widebook.invested(day, ranked), widebook.in_stocks(day)
                assert inv["days"] == int(on.sum()) and (widebook.stock_returns(day)[~on] == 0).all()
                assert on.equals((day["stock_before"] + day["bought"]) > 0)
                same = widebook.same_days(day, ranked)
                assert np.isclose(same.iloc[-1] ** (252 / inv["days"]) - 1, inv["universe"])   # the yardstick skips the empty days
                assert np.isclose(widebook.stock_part(day).iloc[-1] ** (252 / inv["days"]) - 1, inv["net"])
                rows.append({"empty": empty, "share of days": inv["days"] / len(day), "net": inv["net"] - inv["universe"],
                             "gross": inv["gross"] - inv["universe"], "costs": inv["gross"] - inv["net"],
                             "empty days counted flat": widebook._yearly(widebook.stock_part(day)) - widebook._yearly(ranked),
                             "group while empty": float((1 + ranked.pct_change().fillna(0.0)[~on]).prod() - 1),
                             "book before costs minus after": widebook._yearly(widebook.before_costs(day)) - widebook._yearly(day["equity"])})
    r = pd.DataFrame(rows)
    print("half-empty books, random picks:", r.drop(columns="empty").mean().round(4).to_dict())
    print(r.groupby("empty").mean().round(4).to_string())
    assert 0.35 < r["share of days"].mean() < 0.65                        # empty about half the time
    assert abs(r["gross"].mean()) < 0.04                                    # before costs: what the group earned on those days
    assert (r["costs"] > 0).all() and 0.002 < r["costs"].mean() < 0.06
    assert abs(r["net"].mean() + r["costs"].mean()) < 0.04                  # after costs: about minus the costs
    # the reading it replaces was off by what the group earned while the book was empty
    worst = r.groupby("empty").mean().sort_values("group while empty").iloc[-1]
    assert worst["group while empty"] > 0.10 and worst["empty days counted flat"] < worst["net"] - 0.03
    assert (r["book before costs minus after"] > 0).all()                   # the whole book: fees added back

    # with no trading costs at all, "before costs" is the book itself, for the stock part and the whole book
    free = widebook.trade({**mk, "cost": np.zeros_like(mk["cost"])}, by_day, bars[f"bar {widebook.BAR:g}"], anchor, 0)["daily"]
    assert (free["fee_stock"] == 0).all() and (free["fee_fund"] == 0).all()
    assert np.allclose(widebook.before_costs(free), free["equity"])
    assert np.allclose(widebook.stock_returns(free), widebook.stock_returns(free, gross=True))
    # and with them, the fees added back are exactly the gap between the two books, day by day
    paid = widebook.trade(mk, by_day, bars[f"bar {widebook.BAR:g}"], anchor, 0)["daily"]
    step = widebook.before_costs(paid).pct_change().iloc[1:] - paid["equity"].pct_change().iloc[1:]
    assert np.allclose(step, ((paid["fee_stock"] + paid["fee_fund"]) / paid["equity"].shift(1)).iloc[1:])


def test_decisions_use_the_close_and_fill_at_the_next_open(big, edge):
    s, panel, labels = big
    b, plain, by_day, anchor, bars, mk = edge
    for col in ("di", "tj", "forecast"):  # the extra decision days change nothing on the G1 period days
        assert np.array_equal(b["pred"][col].to_numpy(), plain["pred"][col].to_numpy())
    assert np.array_equal(b["model_spread"]["neutral"].to_numpy(), plain["model_spread"]["neutral"].to_numpy())
    assert b["folds"]["train rows"].equals(plain["folds"]["train rows"])
    days = np.array(sorted(by_day))
    assert set((days - anchor) % wide.HORIZON) == {0, 5, 10, 16} and anchor == days[0]
    assert np.array_equal(days[(days - anchor) % wide.HORIZON == 0], np.unique(b["pred"]["di"].to_numpy()))
    assert panel.dates[days[-1] + 1] < runlog.holdout_start(s, panel.dates)          # never trades in the holdout
    bar = bars[f"bar {widebook.BAR:g}"]
    assert bars.shape[1] == len(widebook.BARS_SHOWN) and (bars.diff(axis=1).iloc[:, 1:] >= 0).all().all()
    fitted_share = np.mean([(f >= bar[panel.dates[d].year]).mean() for d, (tj, f, top) in by_day.items()])
    assert 0.005 < fitted_share < 0.06                                                 # about 2% of names clear the bar

    sim = widebook.trade(mk, by_day, bar, anchor, 5)
    t, pos = sim["trades"], {d: i for i, d in enumerate(panel.dates)}
    filled = np.array([pos[pd.Timestamp(d)] for d in t["date"]])
    planned = t["reason"].isin(["entry", "left the top fifth", "no longer ranked", "time limit"]).to_numpy()
    assert planned.sum() > 100 and ((filled[planned] - 1 - anchor) % wide.HORIZON == 5).all()   # decided at the close before
    opens = panel.open.to_numpy()[filled, panel.tickers.get_indexer(t["ticker"])]
    ok = planned & ~t["no_open"].to_numpy(dtype=bool)
    assert np.allclose(t["price"].to_numpy()[ok], opens[ok])                           # filled at that day's open
    buys = t[t["side"] == "buy"]
    decided = filled[(t["side"] == "buy").to_numpy()] - 1
    for (_, row), d in list(zip(buys.iterrows(), decided))[:200]:                      # every buy cleared the bar that day
        tj, f, top = by_day[int(d)]
        assert f[tj == panel.tickers.get_loc(row["ticker"])][0] >= bar[panel.dates[d].year]
    for _, row in t[t["reason"] == "left the top fifth"].head(200).iterrows():         # sold only when both tests fail
        d = pos[pd.Timestamp(row["date"])] - 1
        tj, f, top = by_day[d]
        i = np.flatnonzero(tj == panel.tickers.get_loc(row["ticker"]))[0]
        assert not top[i] and f[i] < bar[panel.dates[d].year]
    eq = sim["daily"]
    assert np.allclose(eq["equity"], eq["stock"] + eq["fund"] + eq["cash"]) and (eq["fund"] > -1e-6).all()   # no borrowing
    assert (eq["cash"].iloc[1:].abs() < 1e-6).all() or (t["reason"].str.startswith("delisted")).any()

    # nothing after the close of day t changes what was decided on day t
    cut = int(days[(days - anchor) % wide.HORIZON == 5][12])
    upto = panel.dates[cut + 1]
    early = t[t["date"] <= upto].reset_index(drop=True)
    assert len(early) > 30
    rng = np.random.default_rng(2)
    later = {d: (v if d <= cut else (v[0], rng.permutation(v[1]), rng.permutation(v[2]))) for d, v in by_day.items()}
    fields = dict(panel._fields)
    for name in ("open", "close"):
        x = getattr(panel, name)
        v = x.to_numpy().copy()
        v[cut + 2:] *= rng.uniform(0.5, 1.5, size=v[cut + 2:].shape).astype(v.dtype)
        fields[name] = pd.DataFrame(v, index=x.index, columns=x.columns)
    moved = Panel(panel.settings, fields, panel.macro, panel.version, panel.assets)
    sim2 = widebook.trade(widebook.market(moved, labels, b["settings"]), later, bar, anchor, 5)
    early2 = sim2["trades"][sim2["trades"]["date"] <= upto].reset_index(drop=True)
    pd.testing.assert_frame_equal(early, early2)
    assert not sim["trades"].equals(sim2["trades"])


def test_time_limit_and_the_cap(big, edge):
    """A name that never leaves the band is sold at the 13th check after the buy decision and not
    bought back that day; the book never holds more than the cap."""
    _, panel, _ = big
    b, _, by_day, anchor, bars, mk = edge
    always = {d: (tj, np.where(np.arange(len(tj)) < 80, 0.9, 0.1), np.arange(len(tj)) < 80) for d, (tj, f, top) in by_day.items()}
    first = by_day[anchor][0][:80]
    always = {d: (first, np.linspace(0.99, 0.9, 80), np.ones(80, dtype=bool)) for d in by_day}   # the same 80 names, always strong
    sim = widebook.trade(mk, always, pd.Series(0.5, index=bars.index), anchor, 0)
    t, c = sim["trades"], sim["checks"]
    assert sim["daily"]["positions"].max() <= widebook.CAP and (c["no free slot"] > 0).any()
    limit = t[t["reason"] == "time limit"]
    assert len(limit) and (limit["days_from_decision"] == widebook.MAX_DAYS).all() and widebook.MAX_DAYS == 273
    again = t[t["side"] == "buy"].merge(limit, on=["date", "ticker"])
    assert again.empty                                                                # not re-bought the same day
    assert set(t.loc[t["side"] == "sell", "reason"]) <= {"time limit", "delisted", "delisted (distress)", "data break"}


def test_with_no_picks_the_book_is_the_fund(big, edge):
    _, panel, labels = big
    _, _, by_day, anchor, bars, mk = edge
    sim = widebook.trade(mk, by_day, pd.Series(np.inf, index=bars.index), anchor, 0)
    d = sim["daily"]
    assert sim["trades"].empty and (d["stock"] == 0).all() and (d["positions"] == 0).all()
    j = mk["fund"]
    entry_cost = labels.cost.ffill().to_numpy()[anchor, j] / 2
    path = mk["equity0"] * (1 - entry_cost) * panel.close.to_numpy()[anchor + 1:max(by_day) + 1, j] / panel.open.to_numpy()[anchor + 1, j]
    assert d["equity"].iloc[0] == mk["equity0"] and np.allclose(d["equity"].iloc[1:], path)   # the fund, less one purchase
    assert np.isclose(d["fee_fund"].sum(), mk["equity0"] * entry_cost)


def test_a_price_100_times_higher_is_bought_like_any_other(big, edge):
    """Fractional shares: a stock whose adjusted price is inflated (a later reverse split) costs
    more than a slot per share, and is still bought for the same dollars."""
    _, panel, labels = big
    b, _, by_day, anchor, bars, mk = edge
    bar = bars[f"bar {widebook.BAR:g}"]
    base = widebook.trade(mk, by_day, bar, anchor, 0)
    first = base["trades"][base["trades"]["side"] == "buy"].iloc[0]
    times = 100 if first["price"] * 100 > mk["equity0"] / widebook.CAP else 1000   # at least 100x, and dearer than a slot
    fields = dict(panel._fields)
    for name in ("open", "high", "low", "close"):
        x = getattr(panel, name)
        v = x.to_numpy().copy()
        v[:, x.columns.get_loc(first["ticker"])] *= times
        fields[name] = pd.DataFrame(v, index=x.index, columns=x.columns)
    pricey = Panel(panel.settings, fields, panel.macro, panel.version, panel.assets)
    sim = widebook.trade(widebook.market(pricey, labels, b["settings"]), by_day, bar, anchor, 0)
    same = sim["trades"][(sim["trades"]["side"] == "buy") & (sim["trades"]["ticker"] == first["ticker"])].iloc[0]
    assert same["price"] > mk["equity0"] / widebook.CAP                 # one share costs more than a whole slot
    assert same["date"] == first["date"] and np.isclose(same["value"], first["value"])
    assert np.isclose(same["value"], mk["equity0"] / widebook.CAP, rtol=0.02) and 0 < same["shares"] < 1
    assert np.allclose(sim["daily"]["equity"], base["daily"]["equity"])  # and the book is worth the same every day


def test_the_reset_rule_is_exact():
    cols = ["median holdings", "cap binds"]
    t = pd.DataFrame([[40, 0.9], [34, 0.8], [27, 0.6], [22, 0.3], [9, 0.0], [4, 0.0]], index=widebook.BARS_SHOWN, columns=cols)
    assert widebook.reset_rule(t)[0] == 98.0                             # 22 holdings, cap binds at 30%: stays
    t.loc[98.0] = [8, 0.0]
    assert widebook.reset_rule(t)[0] == 97.0                             # under 10: the listed bar closest to 25
    t.loc[98.0] = [48, 0.7]
    t.loc[97.0] = [49, 0.8]
    assert widebook.reset_rule(t)[0] == 96.0                             # cap binds too often: 34 is the closest to 25
    t.loc[96.0], t.loc[99.0] = [30, 0.5], [20, 0.1]
    assert widebook.reset_rule(t)[0] == 99.0                             # a tie goes to the higher percentile


# --- R23-1: the same forecasts among the most-traded matched stocks; noise only --------------------------
def _matched(monkeypatch, panel):
    """The made-up market has no SEC links, so every seventh ticker is called unmatched."""
    matched = np.ones(len(panel.tickers), dtype=bool)
    matched[::7] = False
    monkeypatch.setattr(wide, "sec_matched", lambda p: matched)
    monkeypatch.setattr(widepool, "POOL", 150)             # the made-up liquid half is about 500 names a day
    monkeypatch.setattr(widepool, "TOP", 30)
    return matched


def test_the_pool_is_the_most_traded_matched_stocks_as_of_the_day(big, edge, monkeypatch):
    s, panel, labels = big
    b = edge[0]
    assert (widepool.POOL, widepool.TOP, widepool.WINDOW, widepool.MIN_DAYS) == (500, 100, 63, 47)
    matched = _matched(monkeypatch, panel)
    pred = b["pred"]
    dv = panel.dollar_volume.to_numpy()
    di = int(np.unique(pred["di"])[10])
    g = pred[pred["di"] == di]
    names = g["tj"].to_numpy()[matched[g["tj"].to_numpy()] & wide.is_stock(panel)[g["tj"].to_numpy()]]
    pool = widepool.pool_of(dv, di, names)
    typical = pd.DataFrame(dv[di - 62:di + 1, :][:, names], columns=names).median()
    assert len(pool) == 150 and set(pool) == set(typical.sort_values(ascending=False).index[:150])
    assert typical[pool].is_monotonic_decreasing and typical[pool].min() >= typical.drop(pool).max()
    assert matched[pool].all() and wide.is_stock(panel)[pool].all() and set(pool) <= set(g["tj"])
    later = dv.copy()                                      # nothing after the day changes the pool
    later[di + 1:] = later[di + 1:][:, ::-1]
    assert np.array_equal(widepool.pool_of(later, di, names), pool)
    thin = dv.copy()                                       # a name with too few traded days in the window is not ranked
    thin[di - 40:di + 1, pool[0]] = np.nan
    assert pool[0] not in widepool.pool_of(thin, di, names) and len(widepool.pool_of(thin, di, names)) == 150

    t = widepool.measure(panel, labels, pred)
    row = t[t["date"] == panel.dates[di]].iloc[0]
    f = g.set_index("tj")["forecast"].reindex(pool)
    best = f.sort_values(ascending=False, kind="stable").index[:30]
    x = labels.excess.to_numpy()[di]
    assert np.isclose(row["measure"], np.nanmean(x[best]) - np.nanmean(x[pool]))   # top 30 less the whole pool
    assert row["pool"] == 150 and row["top"] == 30 and row["matched stocks among them"] == len(names)
    assert len(t) == pred["di"].nunique() and t["measure"].notna().all()
    assert t["measure"].mean() > 0.01                      # the planted edge shows among the most-traded names too
    blind = pred.assign(forecast=np.random.default_rng(0).random(len(pred)))
    noise = widepool.measure(panel, labels, blind)["measure"]
    assert abs(noise.mean()) < 3 * noise.std() / np.sqrt(len(noise))                 # forecasts that know nothing: nothing
    short = widepool.measure(panel, labels, pred, pool=5000)                        # no full pool: the period isn't measured
    assert short["measure"].isna().all() and (short["pool"] < 5000).all()


def test_the_pool_noise_run_hides_the_average_and_logs_nothing(big, monkeypatch, capsys):
    s, panel, labels = big
    _plant(monkeypatch, big, 0.3)
    _matched(monkeypatch, panel)
    _forget(s)
    wide._state_path(s).unlink(missing_ok=True)
    with pytest.raises(SystemExit, match="no `wide --se-only` setup"):
        widepool.run(s, model=SMALL)
    wide.run(s, se_only=True, model=SMALL)
    with pytest.raises(SystemExit, match="no counted R9-1 result"):
        widepool.run(s, model=SMALL)
    _counted(s)
    saved = sorted((Path(s["runs_dir"]) / "neutral").glob("*-r9_1_wide"))[-1] / "periods.csv"
    kept = saved.read_text()
    other = pd.read_csv(saved)
    other["neutral"] = other["neutral"].sample(frac=1, random_state=1).to_numpy()
    other.to_csv(saved, index=False)
    with pytest.raises(SystemExit, match="forecasts are not test"):
        widepool.run(s, model=SMALL)
    saved.write_text(kept)
    log_before = runlog.log_path(s).read_text()
    capsys.readouterr()

    out = widepool.run(s, model=SMALL)
    text = capsys.readouterr().out
    assert runlog.log_path(s).read_text() == log_before                              # nothing logged
    truth = widepool.measure(panel, labels, wide.build(s, None, SMALL, verbose=False)["pred"])["measure"]
    capsys.readouterr()
    assert np.isclose(out["noise"]["sd"], truth.std()) and out["noise"]["periods"] == len(truth)
    assert np.isclose(out["noise"]["se"], truth.std() / np.sqrt(len(truth)))
    assert np.isclose(out["ratio"], 0.0020 / out["noise"]["se"])
    # the average appears nowhere: not in what is printed, returned or saved
    assert "measure" not in out["counts"].columns and "mean" not in out["noise"] and truth.mean() > 0.01
    for shown in (f"{truth.mean() * 100:.2f}", f"{truth.mean() * 100:.3f}", f"{truth.mean() * 100:.1f}%"):
        assert shown not in text
    folder = sorted((Path(s["runs_dir"]) / "diagnostic").glob("*-r23_1_pool_noise"))[-1]
    assert "measure" not in pd.read_csv(folder / "counts.csv").columns
    for part in ("Noise only, no result", "The average is hidden", "Periods measured", "(SD)", "(SE)",
                 "Read by the written rule", "## Counts", "Same forecasts as the counted G1 run", "correlation 1.0000"):
        assert part in text
    assert out["identity"]["ok"] and out["identity"]["largest_gap"] < 1e-6
    print(text)
