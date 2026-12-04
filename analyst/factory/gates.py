"""Run one pre-registered spec through the four gates, in order, stopping at the first failure.

Nothing here is decided by a person or a language model after the data is seen: the grid, the
thresholds and the selection rule (`engine.choose`) are fixed before the run, and the same
selection rule is rerun on every shuffled copy, so the p-values account for the search.
"""
from __future__ import annotations

import json
import math
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from analyst import runlog, store
from analyst.factory import engine, registry
from analyst.factory.permute import permute
from analyst.factory.rules import LOOKBACK_PARAMS, RULES

SPEC_FIELDS = ("id", "title", "idea", "edge", "who_loses", "rule", "tickers", "grid", "fixed", "source", "shuffle")


# --- specs ----------------------------------------------------------------------------------------
def load_specs(settings: dict) -> list[dict]:
    folder = Path(settings["root"]) / settings["factory"]["specs_dir"]
    out = []
    for p in sorted(folder.glob("*.yaml")):
        if p.name.startswith("_"):
            continue
        spec = yaml.safe_load(p.read_text())
        spec["_path"] = str(p)
        out.append(spec)
    return out


# every setting that can change a verdict; frozen with each trial (testing lead, 2026-12-04)
GATE_KEYS = ("warmup_days", "train_years", "step_days", "cost_bps", "min_sharpe", "min_positive_share",
             "min_plateau_ratio", "is_perms", "is_alpha", "wf_perms", "wf_alpha_1y", "wf_alpha_2y", "perms_per_bar",
             "max_perms", "shuffle", "block_days", "wf_min_sharpe", "wf_min_profit_factor", "power_check")


def gate_config_hash(settings: dict) -> str:
    return store.stable_hash({k: settings["factory"][k] for k in GATE_KEYS})[:8]


def previous_gate_config(settings: dict) -> str | None:
    p = registry.folder(settings) / "trials.csv"
    if not p.exists():
        return None
    t = pd.read_csv(p, dtype=str)
    return t["gate_config"].iloc[-1] if len(t) and "gate_config" in t else None


def spec_hash(spec: dict) -> str:
    frozen = {k: spec.get(k) for k in SPEC_FIELDS}
    if spec.get("expected_sharpe") is not None:   # added 2026-12-04; older specs keep their hash
        frozen["expected_sharpe"] = spec["expected_sharpe"]
    return store.stable_hash(frozen)[:10]


def results_dir(settings: dict) -> Path:
    p = registry.folder(settings) / "results"
    p.mkdir(parents=True, exist_ok=True)
    return p


def load_result(settings: dict, spec_id: str) -> dict | None:
    p = results_dir(settings) / f"{spec_id}.json"
    return json.loads(p.read_text()) if p.exists() else None


def all_results(settings: dict) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(results_dir(settings).glob("*.json"))]


def validate(spec: dict, settings: dict, reg: pd.DataFrame | None) -> list[str]:
    problems = []
    for k in ("id", "title", "idea", "edge", "who_loses", "rule", "tickers", "grid"):
        if not spec.get(k):
            problems.append(f"missing '{k}'")
    exp = spec.get("expected_sharpe")
    if settings["factory"]["power_check"] and not (isinstance(exp, (int, float)) and not isinstance(exp, bool)):
        problems.append("missing 'expected_sharpe': the development-window Sharpe research expects, written before the run "
                        "(needed for the power check)")
    if spec.get("rule") == "random_entry":
        problems.append("random_entry is for the size check only")
    if spec.get("rule") not in RULES:
        problems.append(f"unknown rule '{spec.get('rule')}' (have: {', '.join(RULES)})")
    grid = spec.get("grid") or {}
    if spec.get("shuffle") not in (None, "vol", "block", "plain"):
        problems.append("shuffle must be vol, block or plain")
    if not 1 <= len(grid) <= 2:
        problems.append("grid needs one or two parameters")
    if any(len(v) < 3 for v in grid.values()):
        problems.append("each grid parameter needs at least 3 values, or a plateau can't be seen")
    longest = max([v for k, vals in grid.items() if k in LOOKBACK_PARAMS for v in vals]
                  + [v for k, v in (spec.get("fixed") or {}).items() if k in LOOKBACK_PARAMS] + [0])
    if longest > settings["factory"]["warmup_days"]:
        problems.append(f"a lookback of {longest} days is longer than the warm-up ({settings['factory']['warmup_days']})")
    if reg is not None and spec.get("tickers"):
        problems += registry.check_tickers(reg, spec["tickers"])
    return problems


# --- the multiple-testing bar -----------------------------------------------------------------------
def family_count(settings: dict) -> int:
    log = runlog.read(settings)
    return int((log["kind"] == "factory").sum()) if len(log) else 0


def sidak(n: int, alpha: float = 0.05) -> float:
    return 1 - (1 - alpha) ** (1 / max(n, 1))


def n_perms(base: int, threshold: float, cfg: dict) -> int:
    return int(min(cfg["max_perms"], max(base, math.ceil(cfg["perms_per_bar"] / threshold))))


def needed_to_pass(null: list[float], threshold: float) -> float:
    """The smallest real result that would get p below `threshold` against these shuffled results.
    p = (shuffles at or above the real result + 1) / (shuffles + 1)."""
    n = len(null)
    max_beats = math.ceil(threshold * (n + 1) - 1 - 1e-9) - 1
    if max_beats < 0:
        return float("inf")
    return float(sorted(null, reverse=True)[max_beats])


def _perm_result(real: float, null: list[float], threshold: float) -> dict:
    """Gate result against shuffles that were already run (the power check's)."""
    beats = int(sum(v >= real for v in null))
    p = (beats + 1) / (len(null) + 1)
    return {"p": p, "beats": beats, "perms": len(null), "planned": len(null), "stopped_early": False,
            "threshold": threshold, "pass": p < threshold, "real": real, "values": [round(float(x), 4) for x in null]}


def _perm_test(real: float, n: int, threshold: float, one, rng, label: str) -> dict:
    """Run up to n shuffles; stop early once more of them beat the real result than a pass allows."""
    allowed = threshold * (n + 1) - 1  # p = (beats + 1) / (n + 1) must stay below threshold
    beats, values, t0 = 0, [], time.time()
    for k in range(n):
        v = one(rng)
        values.append(v)
        beats += v >= real
        if beats > allowed:
            break
        if k and k % 200 == 0:
            print(f"  {label}: {k}/{n} shuffles, {beats} beat the real result ({time.time() - t0:.0f}s)", flush=True)
    done = len(values)
    p = (beats + 1) / (done + 1)
    stopped = done < n
    return {"p": p, "beats": int(beats), "perms": done, "planned": n, "stopped_early": stopped,
            "threshold": threshold, "pass": (not stopped) and p < threshold,
            "real": real, "values": [round(float(x), 4) for x in values]}


# --- the run -----------------------------------------------------------------------------------------
def run_spec(settings: dict, panel, spec: dict, reg: pd.DataFrame, seed: int = 0, log: bool = True) -> dict:
    cfg = settings["factory"]
    t0 = time.time()
    problems = validate(spec, settings, reg)
    res = {"id": spec["id"], "spec_hash": spec_hash(spec), "spec": {k: spec.get(k) for k in SPEC_FIELDS},
           "time": f"{datetime.now():%Y-%m-%d %H:%M}", "data_version": panel.version, "code_hash": runlog.code_hash(),
           "gates": {}, "verdict": "", "reason": ""}
    if spec.get("expected_sharpe") is not None:
        res["spec"]["expected_sharpe"] = spec["expected_sharpe"]
    if problems:
        res.update(verdict="not run", reason="; ".join(problems))
        _save(settings, res)
        return res

    hstart = runlog.holdout_start(settings, panel.dates)
    bars = registry.load_bars(settings, panel, spec["tickers"], end=hstart)
    n, warm, train, step = len(bars), cfg["warmup_days"], int(cfg["train_years"] * 252), cfg["step_days"]
    dev_end, oos_end = warm + train, n - engine.PURGE
    if oos_end - dev_end < 252:
        res.update(verdict="not run", reason=f"only {n} days of history before the holdout; needs warm-up + "
                                             f"{cfg['train_years']} years + 1 year")
        _save(settings, res)
        return res
    fam = family_count(settings) + 1
    bar = sidak(fam)
    res["gate_config"] = gate_config_hash(settings)
    prev = previous_gate_config(settings)
    if prev and prev != res["gate_config"]:
        res["gate_config_changed"] = (f"The gate settings changed since the previous trial ({prev} -> {res['gate_config']}). "
                                      "Thresholds, costs and windows are meant to stay frozen; the testing lead should confirm.")
        print("WARNING:", res["gate_config_changed"], flush=True)
    combos, shape, names = engine.expand_grid(spec["grid"], spec.get("fixed"))
    cost = float(cfg["cost_bps"])
    res["windows"] = {"data_start": str(bars.dates[0].date()), "dev": [str(bars.dates[warm].date()), str(bars.dates[dev_end - 1].date())],
                      "walk_forward": [str(bars.dates[dev_end].date()), str(bars.dates[oos_end - 1].date())],
                      "holdout_start": str(hstart.date()), "filled_days": getattr(bars, "filled_days", 0)}
    res["family"] = {"trial": fam, "sidak_bar": bar}
    res["grid"] = {"names": names, "shape": list(shape), "values": [spec["grid"][k] for k in names]}
    rng = np.random.default_rng(seed)
    mode, block = spec.get("shuffle") or cfg["shuffle"], cfg["block_days"]
    res["shuffle"] = mode
    print(f"\n=== {spec['id']}: {spec['title']} (factory trial {fam}, bar p < {bar:.4f}) ===", flush=True)

    # gate 1: in-sample sweep on the development window, plateau check
    dev = bars.head(dev_end)
    win = slice(warm, dev_end - engine.PURGE)

    def dev_scores(b, cost_bps=cost):
        return engine.sharpe(engine.grid_returns(b, spec["rule"], combos, cost_bps)[:, win])

    def shuffled(r):
        return engine.choose(dev_scores(permute(dev, warm, dev_end, r, mode, block)), shape)[1]

    # power check (testing lead, 2026-12-04): run the gate-2 shuffles BEFORE looking at the real
    # history. They show how good a result luck alone produces here. If the Sharpe research wrote
    # down beforehand could not beat that, the idea is "not testable here" and no trial is spent.
    thr2 = min(cfg["is_alpha"], bar)
    null = None
    if cfg["power_check"]:
        n2 = n_perms(cfg["is_perms"], thr2, cfg)
        null = []
        for k in range(n2):
            null.append(shuffled(rng))
            if k and k % 200 == 0:
                print(f"  power check: {k}/{n2} shuffles", flush=True)
        need = needed_to_pass(null, thr2)
        expected = float(spec["expected_sharpe"])
        res["power"] = {"needed": need, "expected": expected, "shuffles": n2, "threshold": thr2,
                        "luck_median": float(np.median(null))}
        print(f"Power check: luck alone gives a Sharpe of {np.median(null):.2f} typically and {need:.2f} at the level "
              f"needed to pass; research expects {expected:.2f}.", flush=True)
        if expected < need:
            res.pop("family")       # no trial was spent
            res.update(verdict="not testable here",
                       reason=f"to beat luck on this window a development Sharpe of {need:.2f} is needed; research "
                              f"expected {expected:.2f}. The real history was not looked at and no trial was spent.",
                       null_values=[round(float(x), 4) for x in null], minutes=round((time.time() - t0) / 60, 1))
            _save(settings, res)
            print(f"Verdict: not testable here. {res['reason']}", flush=True)
            return res

    scores = dev_scores(dev)
    pc = engine.plateau_check(scores, shape, cfg["min_positive_share"], cfg["min_plateau_ratio"])
    scores2x = dev_scores(dev, 2 * cost)
    dsr = engine.deflated_sharpe(engine.grid_returns(dev, spec["rule"], combos, cost)[:, win], pc["chosen"])
    chosen = combos[pc["chosen"]]
    g1_pass = pc["plateau"] and pc["chosen_value"] >= cfg["min_sharpe"]
    bh = engine.sharpe(engine.next_open_returns(dev)[win].mean(axis=1))
    res["sweep"] = {"deflated_sharpe": dsr, "sharpe": [round(float(x), 3) for x in scores], "sharpe_2x_cost": [round(float(x), 3) for x in scores2x],
                    "chosen": {k: chosen[k] for k in names}, "chosen_index": pc["chosen"],
                    **{k: v for k, v in pc.items() if k != "chosen"}, "buy_hold_sharpe": float(bh)}
    res["gates"]["g1"] = {"pass": bool(g1_pass), "value": pc["chosen_value"],
                          "why": _g1_words(pc, cfg, g1_pass)}
    print(f"Gate 1: {'PASS' if g1_pass else 'FAIL'}: {res['gates']['g1']['why']}", flush=True)
    if not g1_pass:
        return _finish(settings, res, "rejected at gate 1", res["gates"]["g1"]["why"], log, t0)

    # gate 2: in-sample permutation test, whole sweep rerun on every shuffle (the power check's
    # shuffles are reused: they were run without sight of the real result)
    g2 = (_perm_result(pc["chosen_value"], null, thr2) if null is not None else
          _perm_test(pc["chosen_value"], n_perms(cfg["is_perms"], thr2, cfg), thr2, shuffled, rng, "gate 2"))
    res["gates"]["g2"] = g2
    print(f"Gate 2: {'PASS' if g2['pass'] else 'FAIL'}: p = {g2['p']:.4f} from {g2['perms']} shuffles "
          f"(needs < {thr2:.4f})", flush=True)
    if not g2["pass"]:
        return _finish(settings, res, "rejected at gate 2", _perm_words(g2, "development window"), log, t0)

    # gate 3: walk-forward, re-picking the setting every `step` days
    def wf(b):
        W = engine.grid_weights(b, spec["rule"], combos)
        R = engine.grid_returns(b, spec["rule"], combos, cost, weights=W)
        out, picks = engine.walk_forward(R, shape, dev_end, oos_end, train, step, W=W, cost_bps=cost)
        return out, picks

    oos, picks = wf(bars)
    s = engine.summary(oos)
    bh_oos = engine.next_open_returns(bars)[dev_end:oos_end].mean(axis=1)
    sb = engine.summary(bh_oos)
    g3_pass = s["sharpe"] > cfg["wf_min_sharpe"] and s["profit_factor"] > cfg["wf_min_profit_factor"]
    spy = _spy_summary(settings, panel, hstart, bars.dates[dev_end:oos_end])
    trails = [b for b in (sb, spy) if b and s["cagr"] < b["cagr"] and s["sharpe"] < b["sharpe"]]
    n_bench = 1 + (spy is not None)
    res["vs_holding"] = ("beat luck, did not beat holding" if len(trails) == n_bench else
                         "ahead of holding on return or Sharpe")
    eq_dates = bars.dates[dev_end:oos_end]
    weekly = slice(None, None, 5)
    res["walk_forward"] = {"summary": s, "buy_hold": sb, "spy": spy,
                           "dates": [str(d.date()) for d in eq_dates[weekly]],
                           "equity": [round(float(x), 4) for x in np.cumsum(oos)[weekly]],
                           "buy_hold_equity": [round(float(x), 4) for x in np.cumsum(bh_oos)[weekly]],
                           "picks": [[str(bars.dates[d].date()), {k: combos[i][k] for k in names}] for d, i in picks],
                           "returns_tail": [round(float(x), 6) for x in oos]}
    res["gates"]["g3"] = {"pass": bool(g3_pass), "value": s["sharpe"],
                          "why": f"walk-forward Sharpe {s['sharpe']:.2f} (buy and hold {sb['sharpe']:.2f}), "
                                 f"profit factor {s['profit_factor']:.2f}, {s['cagr']:+.1%}/yr, worst drop {s['max_drawdown']:.0%}"}
    print(f"Gate 3: {'PASS' if g3_pass else 'FAIL'}: {res['gates']['g3']['why']}", flush=True)
    if not g3_pass:
        return _finish(settings, res, "rejected at gate 3", res["gates"]["g3"]["why"], log, t0)

    # gate 4: walk-forward permutation test on the data after the first training window
    years = (oos_end - dev_end) / 252
    thr4 = min(cfg["wf_alpha_2y"] if years >= 2 else cfg["wf_alpha_1y"], bar)
    g4 = _perm_test(s["sharpe"], n_perms(cfg["wf_perms"], thr4, cfg), thr4,
                    lambda r: float(engine.sharpe(wf(permute(bars, dev_end, n, r, mode, block))[0])), rng, "gate 4")
    res["gates"]["g4"] = g4
    print(f"Gate 4: {'PASS' if g4['pass'] else 'FAIL'}: p = {g4['p']:.4f} from {g4['perms']} shuffles "
          f"(needs < {thr4:.4f})", flush=True)
    if not g4["pass"]:
        return _finish(settings, res, "rejected at gate 4", _perm_words(g4, "walk-forward years"), log, t0)
    res["final_setting"] = {k: combos[picks[-1][1]][k] for k in names}
    checks = load_size_checks(settings)
    flagged = [t for t in spec["tickers"] if checks.get(t, {}).get("watch", True)]
    if flagged:
        res["held"] = flagged
        return _finish(settings, res, "passed all 4 gates (held for the testing lead)",
                       f"the honesty check of the shuffle test was flagged or missing for {', '.join(flagged)}, so this "
                       f"pass is not counted until the testing lead has looked. No paper trading yet.", log, t0)
    tail = " It beat luck but did not beat simply holding; see the benchmark table." if res["vs_holding"].startswith("beat luck") else ""
    return _finish(settings, res, "passed all 4 gates",
                   "starts the 2-week paper stage (an implementation check); nothing is traded for real without your "
                   "decision." + tail, log, t0)


def _spy_summary(settings: dict, panel, hstart, dates) -> dict | None:
    """Buy and hold SPY over the same walk-forward days (same next-open convention)."""
    try:
        b = registry.load_bars(settings, panel, ["SPY"], end=hstart)
    except Exception:
        return None
    r = pd.Series(engine.next_open_returns(b)[:, 0], index=b.dates).reindex(dates)
    if r.isna().mean() > 0.02:
        return None
    return engine.summary(r.fillna(0.0).to_numpy())


def _g1_words(pc: dict, cfg: dict, ok: bool) -> str:
    parts = [f"middle of the best plateau has Sharpe {pc['chosen_value']:.2f} (needs {cfg['min_sharpe']})",
             f"{pc['positive_share']:.0%} of settings positive (needs {cfg['min_positive_share']:.0%})",
             f"plateau / best cell {pc['ratio']:.2f} (needs {cfg['min_plateau_ratio']})",
             "all neighbours positive" if pc["neighbours_min"] > 0 else "a neighbour is negative"]
    shape = "broad plateau" if pc["plateau"] else "single spike or no plateau"
    return f"{shape}: " + "; ".join(parts)


def _perm_words(g: dict, where: str) -> str:
    if g["stopped_early"]:
        return (f"{g['beats']} of the first {g['perms']} shuffled histories of the {where} did as well, "
                f"so luck explains it (p at least {g['p']:.3f}, needed < {g['threshold']:.4f})")
    return f"p = {g['p']:.4f} from {g['perms']} shuffles, needed < {g['threshold']:.4f}"


def _save(settings: dict, res: dict) -> None:
    (results_dir(settings) / f"{res['id']}.json").write_text(json.dumps(res, indent=1, default=float))


def _finish(settings: dict, res: dict, verdict: str, reason: str, log: bool, t0: float) -> dict:
    res["verdict"], res["reason"] = verdict, reason
    res["minutes"] = round((time.time() - t0) / 60, 1)
    _save(settings, res)
    if log:
        _log(settings, res)
    print(f"Verdict: {verdict}. {reason}", flush=True)
    return res


def _gate_cell(g: dict | None) -> str:
    if not g:
        return ""
    if "p" in g:
        return f"{'pass' if g['pass'] else 'fail'} p={g['p']:.4f} n={g['perms']}"
    return f"{'pass' if g['pass'] else 'fail'} {g['value']:.2f}"


def _log(settings: dict, res: dict) -> None:
    g = res["gates"]
    passed = sum(bool(x.get("pass")) for x in g.values())
    final_p = next((g[k]["p"] for k in ("g4", "g2") if k in g), "")
    cells = {k: _gate_cell(g.get(k)) for k in ("g1", "g2", "g3", "g4")}
    headline = f"{res['verdict']}: " + " | ".join(f"G{i} {cells[f'g{i}']}" for i in range(1, 5) if cells[f"g{i}"])
    runlog.append(settings, {
        "run_id": runlog.new_run_id(f"factory-{res['id']}"), "time": res["time"], "kind": "factory",
        "name": res["id"], "test_no": res["family"]["trial"], "headline": headline, "p_value": final_p,
        "bar": round(res["family"]["sidak_bar"], 5), "gates_passed": passed, "gates_total": 4,
        "features": res["spec"]["rule"], "data_version": res["data_version"], "code_hash": res["code_hash"],
        "feature_code": res["spec_hash"], "note": res["reason"][:300],
        "metrics": json.dumps({**cells, "gate_config": res["gate_config"], "vs_holding": res.get("vs_holding", "")})})
    trials = registry.folder(settings) / "trials.csv"
    row = pd.DataFrame([{"time": res["time"], "trial": res["family"]["trial"], "id": res["id"],
                         "spec_hash": res["spec_hash"], "gate_config": res["gate_config"],
                         "sidak_bar": res["family"]["sidak_bar"], **cells,
                         "verdict": res["verdict"], "reason": res["reason"]}])
    row.to_csv(trials, mode="a", header=not trials.exists(), index=False)


# --- size check (testing lead): is the shuffle test honest when there is no edge? ---------------------
def size_check(settings: dict, panel, ticker: str = "SPY", runs: int = 100, perms: int = 99, seed: int = 0) -> dict:
    """Gate 2 on strategies with no edge by construction: random entries held for a matched
    number of days, swept over a grid like a real spec, on the real history of `ticker`.
    With an honest test the p-values are spread evenly: about 5% below 0.05, 10% below 0.10.
    A pile-up near zero is a warning that the shuffled histories may be too easy to beat.
    Costs no trial; reported in the brief; does not block the nightly run."""
    cfg = settings["factory"]
    hstart = runlog.holdout_start(settings, panel.dates)
    bars = registry.load_bars(settings, panel, [ticker], end=hstart)
    warm, train = cfg["warmup_days"], int(cfg["train_years"] * 252)
    grid = {"hold": [2, 5, 10, 20], "variant": [0, 1, 2]}
    rng = np.random.default_rng(seed)
    ps = []
    for k in range(runs):
        # a different stretch of history each time, so one unusual period can't decide the check
        start = int(rng.integers(warm, max(warm + 1, len(bars) - train)))
        dev = bars.head(start + train)
        win = slice(start, start + train - engine.PURGE)
        combos, shape, _ = engine.expand_grid(grid, {"seed": int(rng.integers(1 << 30))})

        def score(b):
            return engine.choose(engine.sharpe(engine.grid_returns(b, "random_entry", combos, cfg["cost_bps"])[:, win]), shape)[1]

        real = score(dev)
        beats = sum(score(permute(dev, start, start + train, rng, cfg["shuffle"], cfg["block_days"])) >= real
                    for _ in range(perms))
        ps.append((beats + 1) / (perms + 1))
        if (k + 1) % 20 == 0:
            print(f"  {k + 1}/{runs} no-edge strategies tested", flush=True)
    ps = np.array(ps)
    out = {"ticker": ticker, "runs": runs, "perms": perms, "below_0.05": float((ps <= 0.05).mean()),
           "below_0.10": float((ps <= 0.10).mean()), "below_0.50": float((ps <= 0.50).mean()), "mean_p": float(ps.mean())}
    # The runs share one price history, so they are not independent, and a history with real
    # structure (long trends, crashes) gives random strategies more lucky AND more unlucky results
    # than an evenly spread set. So this is a flag for the testing lead, not a pass/fail gate. The
    # strict version, on many independent no-edge histories, is in tests/test_factory.py.
    se = np.sqrt(0.05 * 0.95 / runs)
    out["watch"] = bool(out["below_0.05"] > 0.05 + 2.5 * se)
    words = ("More small p-values than an evenly spread set; flagged for the testing lead to judge (this history "
             "may simply have long trends that random holds catch by luck)." if out["watch"] else "Looks honest.")
    print(f"Size check on {ticker}: {out['below_0.05']:.0%} of p-values at or below 0.05 (honest test: about 5%), "
          f"{out['below_0.10']:.0%} at or below 0.10, {out['below_0.50']:.0%} at or below 0.50 (about 50%). {words}")
    out["gate_config"] = gate_config_hash(settings)
    checks = load_size_checks(settings)
    checks[ticker] = out
    (registry.folder(settings) / "size_check.json").write_text(json.dumps(checks, indent=1))
    return out


def load_size_checks(settings: dict) -> dict:
    """Size-check results by ticker (runs/factory/size_check.json)."""
    p = registry.folder(settings) / "size_check.json"
    return json.loads(p.read_text()) if p.exists() else {}
