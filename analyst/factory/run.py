"""The nightly loop: refresh the registry, run queued specs through the gates, update the
dashboard and write the morning brief. Unattended-safe: it only runs specs that are already
written down in config/factory/, at most `max_new_per_night`, and never touches the holdout."""
from __future__ import annotations

from datetime import datetime

from analyst.data.panel import load_panel
from analyst.factory import gates, registry


def queue(settings: dict) -> tuple[list[dict], list[str]]:
    """Specs still to run, and notes about specs that can't run."""
    todo, notes = [], []
    weak = [r for r in gates.all_results(settings) if r["verdict"] == "not testable here"]
    # lower `priority` runs first (default 50), then by id. Priority is not part of the frozen spec.
    for spec in sorted(gates.load_specs(settings), key=lambda x: (x.get("priority", 50), str(x.get("id")))):
        done = gates.load_result(settings, spec.get("id", ""))
        if done is None or done["verdict"] == "not run":
            held = False
            # ledger rule: a not-testable idea may not come back with only a higher expected Sharpe
            for r in weak:
                if r["id"] != spec.get("id") and r["spec"]["rule"] == spec.get("rule") \
                        and sorted(r["spec"]["tickers"]) == sorted(spec.get("tickers") or []):
                    if spec.get("testing_cleared"):
                        continue
                    notes.append(f"{spec['id']} uses the same rule and tickers as {r['id']}, which was not testable here "
                                 f"(expected {r['power']['expected']:.2f}, needed {r['power']['needed']:.2f}). The ledger "
                                 f"allows a return only with a changed rule or instrument and new evidence; raising the "
                                 f"expected Sharpe alone counts as a spent trial. It is held until the testing lead clears it "
                                 f"(`testing_cleared: true` in the spec file).")
                    held = not spec.get("testing_cleared")
            if not held:
                todo.append(spec)
        elif done["spec_hash"] != gates.spec_hash(spec):
            notes.append(f"{spec['id']}: the spec file changed after it was tested. The recorded result stands; "
                         f"to test the new version, copy it under a new id (it counts as a new trial).")
    return todo, notes


def nightly(settings: dict, max_new: int | None = None, only: list[str] | None = None, seed: int | None = None,
            size_checks: bool = True) -> dict:
    from analyst.factory import paper, report

    cfg = settings["factory"]
    panel = load_panel(settings, verbose=False)
    specs = gates.load_specs(settings)
    reg = registry.refresh(settings, panel, extra=[t for s in specs for t in (s.get("tickers") or [])])
    print(f"Asset registry: {int(reg['ok'].sum())} of {len(reg)} instruments ok (runs/factory/registry.csv)")
    todo, notes = queue(settings)
    if only:
        todo = [s for s in todo if s["id"] in only]
    cap = cfg["max_new_per_night"] if max_new is None else max_new
    # honesty check of the shuffle test, once per instrument the queued specs trade (no trial)
    checks = gates.load_size_checks(settings)
    ok = set(reg.loc[reg["ok"], "ticker"])
    for t in dict.fromkeys(t for s in todo for t in (s.get("tickers") or [])):
        if t in ok and (t not in checks or checks[t].get("gate_config") != gates.gate_config_hash(settings)):
            if size_checks:
                gates.size_check(settings, panel, ticker=t)
    tonight, waiting = todo[:cap], todo[cap:]
    ran = []
    for spec in tonight:
        ran.append(gates.run_spec(settings, panel, spec, reg,
                                  seed=seed if seed is not None else int(gates.spec_hash(spec), 16) % 2**32))
    paper_state = paper.update(settings, panel)
    out = {"date": f"{datetime.now():%Y-%m-%d %H:%M}", "ran": [r["id"] for r in ran],
           "waiting": [s["id"] for s in waiting], "notes": notes, "paper": paper_state,
           "data_date": str(panel.dates[-1].date()), "synthetic": registry.is_synthetic(panel)}
    out["size_check"] = gates.load_size_checks(settings)
    report.dashboard(settings, out)
    report.brief(settings, out)
    return out
