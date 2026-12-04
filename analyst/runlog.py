"""Append-only experiment log (runs/log.csv) and the holdout lock (runs/holdout.json).

Every screen, setup and model run is written here automatically, including the ones
that fail. The number of tests run so far sets how strict the significance bar is,
so the log is what keeps "cycle through indicators until one works" honest.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import secrets
from datetime import datetime
from pathlib import Path

import pandas as pd

COLUMNS = ["run_id", "time", "kind", "name", "test_no", "headline", "p_value", "bar",
           "gates_passed", "gates_total", "features", "data_version", "code_hash", "feature_code", "note", "metrics"]
TEST_KINDS = ("screen", "setup", "model", "portfolio", "neutral")
# kind "book": a test's economics (G4), logged with that test's number; it doesn't count as a new test


def _runs(settings: dict) -> Path:
    p = Path(settings["runs_dir"])
    p.mkdir(parents=True, exist_ok=True)
    return p


def log_path(settings: dict) -> Path:
    return _runs(settings) / "log.csv"


def read(settings: dict) -> pd.DataFrame:
    path = log_path(settings)
    if not path.exists():
        return pd.DataFrame(columns=COLUMNS)
    return pd.read_csv(path)


def tests_so_far(settings: dict) -> int:
    df = read(settings)
    return int(df["kind"].isin(TEST_KINDS).sum()) if len(df) else 0


def new_run_id(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", name).strip("-")[:40] or "run"
    return f"{datetime.now():%Y%m%d-%H%M%S}-{slug}-{secrets.token_hex(2)}"


def append(settings: dict, row: dict) -> None:
    path = log_path(settings)
    new = not path.exists()
    with path.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in COLUMNS})


def code_hash() -> str:
    """Engine code version. Indicator files are excluded: each run also records the
    source of the exact indicators it used (feature_code), so adding a new indicator
    doesn't make every earlier result look stale."""
    h = hashlib.sha1()
    root = Path(__file__).parent
    for p in sorted(root.rglob("*.py")):
        if "indicators" not in p.relative_to(root).parts:
            h.update(p.read_bytes())
    return h.hexdigest()[:10]


def feature_code(spec_ids: list[str]) -> str:
    from analyst.indicators import get, parse_spec, source_fingerprint

    parts = sorted({parse_spec(s).name for s in spec_ids})
    return hashlib.sha1("".join(source_fingerprint(get(n).fn) for n in parts).encode()).hexdigest()[:10]


# --- holdout lock ------------------------------------------------------------------------
def _lock_path(settings: dict) -> Path:
    return _runs(settings) / "holdout.json"


def holdout_start(settings: dict, dates: pd.DatetimeIndex) -> pd.Timestamp:
    cfg = settings["backtest"]
    if str(cfg["holdout_start"]).lower() != "auto":
        return pd.Timestamp(cfg["holdout_start"])
    path = _lock_path(settings)
    if path.exists():
        return pd.Timestamp(json.loads(path.read_text())["holdout_start"])
    start = (dates[-1] - pd.DateOffset(years=int(cfg["holdout_years"]))).normalize()
    path.write_text(json.dumps({"holdout_start": str(start.date()), "looks": []}, indent=2))
    print(f"Holdout locked: everything from {start.date()} on is off limits until `holdout`.")
    return start


def holdout_looks(settings: dict) -> list[dict]:
    path = _lock_path(settings)
    return json.loads(path.read_text()).get("looks", []) if path.exists() else []


def record_look(settings: dict, run_id: str, name: str) -> None:
    path = _lock_path(settings)
    data = json.loads(path.read_text())
    data["looks"].append({"run_id": run_id, "name": name, "time": f"{datetime.now():%Y-%m-%d %H:%M}"})
    path.write_text(json.dumps(data, indent=2))
