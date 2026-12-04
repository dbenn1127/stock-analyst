"""Strategy factory: causality, shuffles, plateau choice, and the gates on planted and empty data."""
import numpy as np
import pandas as pd
import pytest

from analyst.factory import engine, gates
from analyst.factory.permute import permute
from analyst.factory.rules import RULES, Bars


def make_bars(n=2600, assets=1, drift=0.0003, ar=0.0, seed=0, vol=0.01):
    """Random-walk prices; ar > 0 plants momentum (today's move tends to continue tomorrow)."""
    rng = np.random.default_rng(seed)
    eps = rng.normal(0, vol, (n, assets))
    r = np.zeros_like(eps)
    for t in range(1, n):
        r[t] = ar * r[t - 1] + eps[t]
    c = 100 * np.exp(np.cumsum(r + drift, axis=0))
    o = np.vstack([c[:1], c[:-1]]) * np.exp(rng.normal(0, vol / 5, (n, assets)))
    h = np.maximum(o, c) * np.exp(np.abs(rng.normal(0, vol / 3, (n, assets))))
    l = np.minimum(o, c) * np.exp(-np.abs(rng.normal(0, vol / 3, (n, assets))))
    dates = pd.bdate_range("2010-01-04", periods=n)
    macro = pd.DataFrame({"VIXCLS": 15 + rng.normal(0, 2, n), "VXVCLS": 17 + rng.normal(0, 1, n)}, index=dates)
    return Bars(dates, [f"T{i}" for i in range(assets)], o, h, l, c, macro)


PARAMS = {"trend_ma": dict(lookback=50, band=0.01), "tsmom": dict(lookback=20, threshold=0.0),
          "rsi_pullback": dict(rsi_window=3, entry=30, trend=100, exit_ma=5),
          "breakout": dict(lookback=40, exit_frac=0.5), "vix_curve": dict(lookback=5, threshold=0.9),
          "rotation": dict(lookback=60, top=2), "random_entry": dict(hold=5, variant=1, seed=3),
          "month_end": dict(last_days=4, first_days=1), "vol_target": dict(lookback=20, target=0.12), "tsmom_volscaled": dict(lookback=40, vol_window=30)}


@pytest.mark.parametrize("rule", sorted(RULES))
def test_rules_do_not_see_the_future(rule):
    bars = make_bars(n=600, assets=3, seed=1)
    w = RULES[rule](bars, **PARAMS[rule])
    assert w.shape == bars.c.shape and (w >= 0).all() and (w.sum(axis=1) <= 1 + 1e-9).all()
    cut = 400
    w_cut = RULES[rule](bars.head(cut), **PARAMS[rule])
    np.testing.assert_allclose(w[:cut], w_cut)


def test_every_rule_is_covered():
    assert set(PARAMS) == set(RULES)


@pytest.mark.parametrize("mode", ["vol", "block", "plain"])
def test_shuffle_keeps_the_moves_and_the_start(mode):
    bars = make_bars(n=800, assets=2, seed=2)
    p = permute(bars, 300, 800, np.random.default_rng(0), mode)
    np.testing.assert_allclose(p.c[:300], bars.c[:300], rtol=1e-9)        # history before the region untouched
    np.testing.assert_allclose(p.c[-1], bars.c[-1], rtol=1e-9)            # same total move
    assert not np.allclose(p.c[300:-1], bars.c[300:-1])                   # but another path
    assert (p.h >= np.maximum(p.o, p.c) - 1e-9).all() and (p.l <= np.minimum(p.o, p.c) + 1e-9).all()
    real, shuf = np.diff(np.log(bars.c), axis=0)[299:], np.diff(np.log(p.c), axis=0)[299:]
    if mode == "block":  # whole days move together, so the set of daily moves is identical
        np.testing.assert_allclose(np.sort(real, axis=0), np.sort(shuf, axis=0), atol=1e-9)
        # both instruments got the same re-ordering: a day's pair of moves stays a pair
        assert {tuple(np.round(x, 9)) for x in real} == {tuple(np.round(x, 9)) for x in shuf}


def test_returns_use_the_next_open_and_charge_costs():
    bars = make_bars(n=50, seed=3)
    fwd = engine.next_open_returns(bars)
    assert fwd[10, 0] == pytest.approx(np.log(bars.o[12, 0] / bars.o[11, 0]))
    w = np.zeros((50, 1))
    w[10:20] = 1.0
    r = engine.strategy_returns(w, fwd, cost_bps=10)
    assert r[10] == pytest.approx(fwd[10, 0] - 0.001) and r[20] == pytest.approx(-0.001) and r[5] == 0


def test_choose_prefers_a_plateau_over_a_spike():
    scores = np.array([[0.0, 0.0, 0.0, 0.0, 0.0],
                       [0.0, 3.0, 0.0, 0.0, 0.0],      # lone spike
                       [0.0, 0.0, 0.0, 1.0, 1.0],
                       [0.0, 0.0, 0.0, 1.0, 1.0],
                       [0.0, 0.0, 0.0, 1.0, 1.0]]).ravel()
    i, _ = engine.choose(scores, (5, 5))
    assert divmod(i, 5) in {(3, 4), (4, 4), (3, 3), (4, 3)}
    spike = np.zeros(25)
    spike[12] = 3.0
    assert not engine.plateau_check(spike - 0.1, (5, 5), 0.5, 0.5)["plateau"]
    assert engine.plateau_check(np.full(25, 1.0), (5, 5), 0.5, 0.5)["plateau"]


def test_walk_forward_only_uses_the_past():
    rng = np.random.default_rng(4)
    R = rng.normal(0, 0.01, (6, 900))
    out, picks = engine.walk_forward(R, (6,), 500, 900, 300, 21)
    R2 = R.copy()
    R2[:, 700:] = rng.normal(0, 0.01, (6, 200))      # rewrite the future
    out2, picks2 = engine.walk_forward(R2, (6,), 500, 900, 300, 21)
    early = [p for p in picks if p[0] <= 700]
    assert early == picks2[:len(early)]
    np.testing.assert_allclose(out[:200], out2[:200])


def test_perm_counts_scale_with_the_bar():
    cfg = {"max_perms": 20000, "perms_per_bar": 3}
    assert gates.n_perms(1000, 0.01, cfg) == 1000
    assert gates.n_perms(1000, 0.001, cfg) == 3000
    assert gates.n_perms(200, 0.005, cfg) == 600
    assert gates.sidak(1) == pytest.approx(0.05) and gates.sidak(50) < 0.00103


# --- the gates end to end ----------------------------------------------------------------------------
class FakePanel:
    version = "test"


def _run(tmp_path, bars, spec, monkeypatch, size_ok=True, **cfg):
    from analyst.config import load_settings
    from analyst.factory import registry

    settings = load_settings(root=tmp_path)
    settings["factory"].update(warmup_days=130, train_years=3, is_perms=150, wf_perms=100, perms_per_bar=0.5, **cfg)
    monkeypatch.setattr(registry, "load_bars", lambda *a, **k: bars)
    monkeypatch.setattr(gates.runlog, "holdout_start", lambda *a, **k: pd.Timestamp("2100-01-01"))
    reg = pd.DataFrame({"ticker": spec["tickers"], "ok": True, "problem": ""})
    panel = FakePanel()
    panel.dates = bars.dates
    if size_ok is not None:   # the honesty check's result for this instrument
        (registry.folder(settings) / "size_check.json").write_text(
            __import__("json").dumps({t: {"watch": not size_ok} for t in spec["tickers"]}))
    return settings, gates.run_spec(settings, panel, spec, reg, seed=1)


SPEC = {"id": "t1", "title": "t", "idea": "i", "edge": "e", "who_loses": "w", "rule": "tsmom", "tickers": ["T0"],
        "grid": {"lookback": [1, 2, 3, 5, 8], "threshold": [-0.002, 0.0, 0.002]}, "expected_sharpe": 3.0}


def test_planted_momentum_passes_all_gates_and_is_logged(tmp_path, monkeypatch):
    bars = make_bars(n=2600, ar=0.25, drift=0.0, seed=5)
    settings, res = _run(tmp_path, bars, SPEC, monkeypatch, cost_bps=1)
    assert res["verdict"] == "passed all 4 gates", res["reason"]
    assert res["gates"]["g2"]["p"] < 0.01 and res["gates"]["g4"]["p"] < 0.01
    log = gates.runlog.read(settings)
    assert list(log["kind"]) == ["factory"] and gates.family_count(settings) == 1
    assert gates.runlog.tests_so_far(settings) == 0          # the alpha family's count is untouched
    # the next spec is trial 2 with a stricter bar
    _, res2 = _run(tmp_path, bars, dict(SPEC, id="t2"), monkeypatch, cost_bps=1)
    assert res2["family"]["trial"] == 2 and res2["family"]["sidak_bar"] < 0.0254
    assert "gate_config_changed" not in res2 and res2["gate_config"] == res["gate_config"]
    assert res["vs_holding"] == "ahead of holding on return or Sharpe"
    # changing a gate setting between trials is flagged
    _, res3 = _run(tmp_path, bars, dict(SPEC, id="t3"), monkeypatch, cost_bps=2)
    assert "gate settings changed" in res3["gate_config_changed"]


def test_a_pass_on_a_flagged_instrument_is_held(tmp_path, monkeypatch):
    bars = make_bars(n=2600, ar=0.25, drift=0.0, seed=5)
    for size_ok in (False, None):          # flagged, or never checked
        settings, res = _run(tmp_path / str(size_ok), bars, SPEC, monkeypatch, size_ok=size_ok, cost_bps=1)
        assert res["verdict"] == "passed all 4 gates (held for the testing lead)" and res["held"] == ["T0"]
        from analyst.factory import paper

        class P(FakePanel):
            dates = bars.dates
        assert paper.update(settings, P())["strategies"] == []     # no paper trading while held


def test_beating_luck_is_not_beating_holding(tmp_path, monkeypatch):
    # strong uptrend plus weak planted momentum: the timing rule may pass, but holding earns more
    bars = make_bars(n=2600, ar=0.25, drift=0.004, seed=5)
    _, res = _run(tmp_path, bars, SPEC, monkeypatch, cost_bps=1, power_check=False)
    if "walk_forward" in res:
        wf = res["walk_forward"]
        trails = wf["summary"]["cagr"] < wf["buy_hold"]["cagr"] and wf["summary"]["sharpe"] < wf["buy_hold"]["sharpe"]
        assert (res["vs_holding"] == "beat luck, did not beat holding") == trails
    assert "walk_forward" in res


def test_a_random_walk_is_rejected(tmp_path, monkeypatch):
    bars = make_bars(n=2600, ar=0.0, drift=0.0005, seed=6)     # rising market, no pattern
    _, res = _run(tmp_path, bars, SPEC, monkeypatch, min_sharpe=-9, min_positive_share=0, min_plateau_ratio=-9)
    assert res["verdict"].startswith("rejected"), res
    assert "g4" not in res["gates"] or not res["gates"]["g4"]["pass"]


def test_bad_specs_are_not_run_and_cost_no_trial(tmp_path, monkeypatch):
    bars = make_bars(n=2600, seed=7)
    bad = dict(SPEC, id="t3", grid={"lookback": [5, 500]})
    settings, res = _run(tmp_path, bars, bad, monkeypatch)
    assert res["verdict"] == "not run" and "at least 3 values" in res["reason"]
    assert gates.family_count(settings) == 0


def test_vol_shuffle_keeps_stormy_spells_in_place_but_kills_momentum():
    rng = np.random.default_rng(8)
    n = 3000
    vol = np.where((np.arange(n) // 250) % 2 == 0, 0.004, 0.02)       # calm year, stormy year, ...
    eps = rng.normal(0, 1, n) * vol
    r = np.zeros(n)
    for t in range(1, n):
        r[t] = 0.3 * r[t - 1] + eps[t]
    c = (100 * np.exp(np.cumsum(r)))[:, None]
    o = np.vstack([c[:1], c[:-1]])
    bars = Bars(pd.bdate_range("2010-01-04", periods=n), ["T0"], o, np.maximum(o, c), np.minimum(o, c), c)
    p = permute(bars, 1, n, np.random.default_rng(1), "vol")
    pr = np.diff(np.log(p.c[:, 0]))
    calm, stormy = (np.arange(n - 1) // 250) % 2 == 0, (np.arange(n - 1) // 250) % 2 == 1
    assert pr[stormy].std() > 3 * pr[calm].std()                       # clustering survives
    assert abs(np.corrcoef(pr[1:], pr[:-1])[0, 1]) < 0.08              # day-to-day momentum is gone
    b = permute(bars, 1, n, np.random.default_rng(1), "block")
    br = np.diff(np.log(b.c[:, 0]))
    assert np.corrcoef(br[1:], br[:-1])[0, 1] > 0.2                    # block shuffle keeps it (no power)


def garch_bars(n, drift, seed):
    """No edge by construction, but realistic: stormy spells cluster and big days are common."""
    rng = np.random.default_rng(seed)
    r, v = np.zeros(n), 1e-4
    for t in range(1, n):
        r[t] = np.sqrt(v) * rng.standard_t(5) / np.sqrt(5 / 3) + drift
        v = 2e-6 + 0.88 * v + 0.10 * (r[t] - drift) ** 2
    c = 100 * np.exp(np.cumsum(r))
    o = np.concatenate([c[:1], c[:-1] * np.exp(rng.normal(0, 0.002, n - 1))])
    return Bars(pd.bdate_range("2010-01-04", periods=n), ["T"], o[:, None], (np.maximum(o, c) * 1.002)[:, None],
                (np.minimum(o, c) * 0.998)[:, None], c[:, None])


def test_shuffle_test_is_honest_on_independent_no_edge_histories():
    """The strict size check: a real price rule, swept and selected exactly as gate 2 does, on many
    separate histories with no edge. An honest test gives p <= 0.10 about 10% of the time.
    (Measured with 150 histories x 59 shuffles: 3-4% at p <= 0.05, 9-11% at p <= 0.10.)"""
    combos, shape, _ = engine.expand_grid({"lookback": [5, 10, 20, 40], "threshold": [-0.01, 0.0, 0.01]})
    win = slice(200, 898)
    rng = np.random.default_rng(0)

    def score(b):
        return engine.choose(engine.sharpe(engine.grid_returns(b, "tsmom", combos, 5)[:, win]), shape)[1]

    ps = []
    for k in range(60):
        b = garch_bars(900, (-0.0006, 0.0004)[k % 2], 500 + k)
        real = score(b)
        ps.append((sum(score(permute(b, 200, 900, rng, "vol")) >= real for _ in range(19)) + 1) / 20)
    ps = np.array(ps)
    assert (ps <= 0.10).mean() <= 0.25 and 0.35 <= ps.mean() <= 0.65


def test_size_check_command_reports_the_spread(tmp_path, monkeypatch):
    from analyst.config import load_settings
    from analyst.factory import registry

    bars = make_bars(n=1500, drift=0.0004, seed=9)
    settings = load_settings(root=tmp_path)
    settings["factory"].update(warmup_days=100, train_years=3)
    monkeypatch.setattr(registry, "load_bars", lambda *a, **k: bars)
    monkeypatch.setattr(gates.runlog, "holdout_start", lambda *a, **k: pd.Timestamp("2100-01-01"))
    panel = FakePanel()
    panel.dates = bars.dates
    out = gates.size_check(settings, panel, "T0", runs=40, perms=19, seed=2)
    assert 0.3 <= out["mean_p"] <= 0.7 and "watch" in out
    assert (registry.folder(settings) / "size_check.json").exists()


def test_deflated_sharpe_marks_down_for_the_number_of_tries():
    rng = np.random.default_rng(10)
    noise = rng.normal(0, 0.01, (40, 1000))
    best = int(np.argmax(noise.mean(axis=1)))
    d = engine.deflated_sharpe(noise, best)                 # best of 40 no-edge settings: nothing special
    assert d["trials"] == 40 and d["dsr"] < 0.9 and d["luck_sharpe"] > 0
    edge = noise.copy()
    edge[3] += 0.002                                        # one setting with a large real edge
    assert engine.deflated_sharpe(edge, 3)["dsr"] > 0.99
    assert engine.deflated_sharpe(np.zeros((5, 100)), 0)["dsr"] == 0.0


def test_vol_rules_size_by_risk():
    bars = make_bars(n=600, assets=3, seed=12)
    bars.c[:, 2] = 100 * np.exp(np.cumsum(np.diff(np.log(bars.c[:, 2]), prepend=np.log(bars.c[0, 2])) * 4))  # 4x as bumpy
    w = RULES["vol_target"](bars, lookback=20, target=0.10)
    assert w[300:, 0].mean() > 2 * w[300:, 2].mean() and w.max() <= 1 / 3 + 1e-9
    w = RULES["tsmom_volscaled"](bars, lookback=5, vol_window=30)
    held = (w[300:] > 0)
    assert w[300:, 0][held[:, 0]].mean() > 2 * w[300:, 2][held[:, 2]].mean()


def test_queue_runs_lower_priority_number_first(tmp_path):
    import yaml
    from analyst.config import load_settings
    from analyst.factory import run

    folder = tmp_path / "config" / "factory"
    folder.mkdir(parents=True)
    for sid, extra in (("f001", {}), ("f002", {"priority": 10}), ("f003", {})):
        (folder / f"{sid}.yaml").write_text(yaml.safe_dump(dict(SPEC, id=sid, **extra)))
    todo, _ = run.queue(load_settings(root=tmp_path))
    assert [x["id"] for x in todo] == ["f002", "f001", "f003"]


def test_every_spec_in_the_repo_is_valid():
    from analyst.config import load_settings, project_root

    settings = load_settings(root=project_root())
    specs = gates.load_specs(settings)
    assert len({s["id"] for s in specs}) == len(specs) >= 3
    for spec in specs:
        # specs written before the power check have no expected_sharpe; they can't run until it is added
        problems = [p for p in gates.validate(spec, settings, None) if "expected_sharpe" not in p]
        assert problems == [], spec["id"]


def test_month_end_counts_days_from_the_calendar():
    from analyst.factory.rules import month_position

    dates = pd.DatetimeIndex(["2024-11-22", "2024-11-25", "2024-11-26", "2024-11-27", "2024-11-29",
                              "2024-12-02", "2024-12-03", "2024-12-04"])       # Nov 28 2024: Thanksgiving
    left, number = month_position(dates)
    assert list(left[:5]) == [4, 3, 2, 1, 0] and list(number[5:]) == [1, 2, 3]
    one = np.ones((len(dates), 1))
    bars = Bars(dates, ["T"], one, one, one, one)
    assert list(RULES["month_end"](bars, last_days=3, first_days=0)[:, 0]) == [0, 1, 1, 1, 0, 0, 0, 0]
    # first_days=2: still holding over the first two trading days of December
    # (the weight at a close is held from the next open to the open after)
    assert list(RULES["month_end"](bars, last_days=3, first_days=2)[:, 0]) == [0, 1, 1, 1, 1, 1, 0, 0]
    # a date missing from the price data (a halt) does not shift the count
    left2, _ = month_position(dates.delete(2))
    assert list(left2[:4]) == [4, 3, 1, 0]


def test_power_check_spends_no_trial_on_an_idea_that_could_not_pass(tmp_path, monkeypatch):
    bars = make_bars(n=2600, ar=0.25, drift=0.0, seed=5)        # a real planted edge, but research expects little
    settings, res = _run(tmp_path, bars, dict(SPEC, id="weak", expected_sharpe=0.3), monkeypatch, cost_bps=1)
    assert res["verdict"] == "not testable here" and res["gates"] == {} and "sweep" not in res
    assert res["power"]["needed"] > 0.3 and gates.family_count(settings) == 0
    assert not (tmp_path / "runs" / "factory" / "trials.csv").exists()
    # with an honest expectation the same idea runs, and gate 2 reuses the power check's shuffles
    _, res2 = _run(tmp_path, bars, dict(SPEC, id="strong"), monkeypatch, cost_bps=1)
    assert res2["verdict"] == "passed all 4 gates" and res2["family"]["trial"] == 1
    assert res2["gates"]["g2"]["perms"] == res2["power"]["shuffles"] and not res2["gates"]["g2"]["stopped_early"]
    assert res2["power"]["needed"] == pytest.approx(gates.needed_to_pass(res2["gates"]["g2"]["values"], 0.01), abs=1e-3)


def test_power_check_needs_an_expectation_written_down(tmp_path, monkeypatch):
    bars = make_bars(n=2600, seed=7)
    spec = {k: v for k, v in SPEC.items() if k != "expected_sharpe"}
    settings, res = _run(tmp_path, bars, dict(spec, id="t9"), monkeypatch)
    assert res["verdict"] == "not run" and "expected_sharpe" in res["reason"] and gates.family_count(settings) == 0
    assert gates.spec_hash(spec) != gates.spec_hash(SPEC)         # the expectation is part of the frozen spec


def test_needed_to_pass_matches_the_p_value_rule():
    null = list(np.linspace(0, 1, 999))
    need = gates.needed_to_pass(null, 0.01)
    assert gates._perm_result(need + 1e-6, null, 0.01)["pass"] and not gates._perm_result(need, null, 0.01)["pass"]
    assert gates.needed_to_pass(null[:50], 0.01) == float("inf")      # too few shuffles to ever reach p < 1%


def test_a_not_testable_idea_coming_back_under_a_new_id_is_flagged(tmp_path, monkeypatch):
    import yaml
    from analyst.factory import run

    bars = make_bars(n=2600, ar=0.25, drift=0.0, seed=5)
    settings, res = _run(tmp_path, bars, dict(SPEC, id="weak", expected_sharpe=0.3), monkeypatch, cost_bps=1)
    assert res["verdict"] == "not testable here"
    folder = tmp_path / "config" / "factory"
    folder.mkdir(parents=True)
    (folder / "weak2.yaml").write_text(yaml.safe_dump(dict(SPEC, id="weak2", expected_sharpe=9.0)))
    (folder / "other.yaml").write_text(yaml.safe_dump(dict(SPEC, id="other", tickers=["T1"])))
    todo, notes = run.queue(settings)
    assert {x["id"] for x in todo} == {"other"}                      # weak2 is held, not run
    assert len(notes) == 1 and notes[0].startswith("weak2 uses the same rule and tickers as weak")
    (folder / "weak2.yaml").write_text(yaml.safe_dump(dict(SPEC, id="weak2", expected_sharpe=9.0, testing_cleared=True)))
    todo, notes = run.queue(settings)
    assert {x["id"] for x in todo} == {"weak2", "other"} and notes == []
