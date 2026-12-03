"""Settings loading. Everything tunable lives in config/settings.yaml."""
from __future__ import annotations

import copy
import os
from pathlib import Path

import yaml

DEFAULTS: dict = {
    "data_dir": "data",
    "cache_dir": "cache",
    "runs_dir": "runs",
    "source": "synthetic",
    "massive": {
        "base_url": "https://api.massive.com",
        "api_key_env": "MASSIVE_API_KEY",
        "calls_per_minute": 5,
        "start_date": "2024-12-01",
    },
    "fred": {"api_key_env": "FRED_API_KEY", "series": {}},
    "universe": {
        "min_price": 5,
        "min_dollar_volume": 5_000_000,
        "dollar_volume_window": 20,
        "min_history_days": 252,
    },
    "labels": {"horizon": 10, "benchmark": "universe"},
    "costs": {"buckets": [[50_000_000, 10], [10_000_000, 25], [0, 50]]},
    "backtest": {
        "holdout_start": "auto",
        "holdout_years": 2,
        "first_test_year_after": 3,
        "calibration_fraction": 0.2,
        "train_date_stride": 3,
        "max_train_rows": 400_000,
        "top_quantile": 0.1,
        "bootstrap_samples": 1000,
        "n_jobs": 2,
    },
    "gates": {"max_calibration_error": 0.03, "min_regimes_positive": 2, "alpha": 0.05},
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def project_root() -> Path:
    return Path(os.environ.get("ANALYST_ROOT", Path.cwd())).resolve()


def load_settings(path: str | Path | None = None, root: str | Path | None = None) -> dict:
    root = Path(root).resolve() if root else project_root()
    path = Path(path) if path else root / "config" / "settings.yaml"
    user = yaml.safe_load(path.read_text()) if path.exists() else {}
    settings = _merge(DEFAULTS, user or {})
    for key in ("data_dir", "cache_dir", "runs_dir"):
        p = Path(settings[key])
        settings[key] = str(p if p.is_absolute() else (root / p).resolve())
    settings["root"] = str(root)
    return settings
