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
    "eodhd": {
        "base_url": "https://eodhd.com/api",
        "api_key_env": "EODHD_API_KEY",
        "exchange": "US",
        "start_date": "2005-01-01",
        "threads": 8,
        "requests_per_minute": 900,
        "daily_call_budget": 90_000,
    },
    "sec": {"user_agent": ""},
    "massive": {
        "base_url": "https://api.massive.com",
        "api_key_env": "MASSIVE_API_KEY",
        "calls_per_minute": 5,
        "start_date": "2024-12-01",
    },
    "fred": {"api_key_env": "FRED_API_KEY", "series": {}},
    "universe": {
        "include_types": ["stock", "etf"],
        "include_leveraged": True,
        "include_inverse": True,
        "min_price": 5,
        "min_dollar_volume": 5_000_000,
        "dollar_volume_window": 20,
        "min_history_days": 252,
    },
    "labels": {"horizon": 10, "benchmark": "universe", "winsorize": 0.005},
    "panel": {"start_date": None},
    "delisting": {"penalty": 0.5, "distress_drop": 0.5, "distress_price": 1.0, "lookback": 60, "gone_after": 10},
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
    "conviction": {"weights": {"expected_value": 0.5, "agreement": 0.25, "certainty": 0.25},
                   "high": 80, "medium": 60, "bags": 8},
    "portfolio": {
        "starting_equity": 385_000, "max_positions": 20, "min_conviction": 60, "medium_size": 0.6,
        "vol_scale": [0.5, 2.0], "max_position_pct": 0.10, "max_sector_pct": 0.30, "max_leveraged_pct": 0.10,
        "swap_margin": 15, "max_swaps_per_day": 3, "min_days_before_swap": 5, "stop_atr": 2.0, "hold_days": None, "extend_if_high": True,
        "exit_conviction": None, "benchmark": "universe",
        "brake": {"enabled": True, "size": 0.5, "vix_term_above": 0.0, "credit_change_20d_above": 0.5},
        "limits": {"max_beta": 1.3, "max_volatility": 0.25, "drawdown_alert": 0.15},
    },
    "gates": {"max_calibration_error": 0.03, "min_regimes_positive": 2, "alpha": 0.05},
    "brief": {"experiment": "config/experiments/baseline.yaml", "top_n": 25},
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
