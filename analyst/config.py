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
    # strategy factory (analyst/factory): override any of these under `factory:` in settings.yaml
    "factory": {
        "specs_dir": "config/factory",
        "warmup_days": 320,            # history kept for indicators before the development window (longest lookback allowed)
        "train_years": 4,              # development window, and the walk-forward's training window
        "step_days": 21,               # walk-forward: re-pick the setting every 21 trading days (~30 days)
        "cost_bps": 5,                 # one-side cost per unit traded (liquid ETFs); results also shown at 2x
        "min_sharpe": 0.5,             # gate 1: plateau-middle Sharpe on the development window
        "min_positive_share": 0.5,     # gate 1: share of the grid with a positive Sharpe
        "min_plateau_ratio": 0.5,      # gate 1: plateau average / best single cell
        "is_perms": 1000, "is_alpha": 0.01,           # gate 2 (article)
        "wf_perms": 200, "wf_alpha_1y": 0.05, "wf_alpha_2y": 0.01,  # gate 4 (article)
        "power_check": True,           # testing lead: shuffle first; spend a trial only if expected_sharpe could pass
        "perms_per_bar": 3,            # testing lead: at least 3 / threshold permutations
        "max_perms": 20000,
        "shuffle": "vol",              # vol | block | plain (see analyst/factory/permute.py)
        "block_days": 20,              # run length for shuffle: block
        "wf_min_sharpe": 0.0, "wf_min_profit_factor": 1.0,  # gate 3
        "max_new_per_night": 3,
        "registry_tickers": ["SPY", "QQQ", "IWM", "DIA", "EFA", "EEM", "TLT", "IEF", "SHY", "GLD", "DBC",
                             "VNQ", "XLK", "XLF", "XLE", "XLV", "XLI", "XLY", "XLP", "XLU", "XLB"],
        "min_dollar_volume": 20_000_000,
        # synthetic data has no real tickers: these stand in for them when the panel is synthetic
        "synthetic_aliases": {"SPY": "XSMKT", "QQQ": "XSTEC", "XLK": "XSTEC", "XLF": "XSFIN", "XLV": "XSHLC",
                              "XLI": "XSIND", "XLY": "XSDIS", "XLP": "XSSTA", "XLE": "XSENE", "XLU": "XSUTL",
                              "XLB": "XSMAT", "XLC": "XSCOM"},
        # risk layer for paper (and, later, live) trading of strategies that passed all 4 gates
        "risk": {
            "account": 385_000,
            "sleeve_pct": 0.10,         # each strategy's share of the account
            "max_risk_per_trade": 0.005,  # a bad day (99%, 2.33 x daily vol) may cost at most 0.5% of the account
            "max_daily_loss": 0.01,     # all factory strategies together, share of the account
            "max_open_positions": 5,
            "drift_percentile": 5,      # stop if paper falls below the walk-forward's 5th percentile
            "paper_days": 10,           # ~2 weeks before the MATCH check
        },
    },
    # paper desk (analyst/desk): a paper account an agent trades by written orders
    "desk": {
        "account": 385_000,
        "benchmark": "SPY",            # what the account is compared with
        "core": "SPY",                 # the one fund with no size cap (where spare money may sit)
        "max_position_pct": 0.10,      # one stock, share of the account
        "max_fund_pct": 0.30,          # one fund other than the core
        "max_positions": 20,
        "min_trade_pct": 0.005,        # smaller changes are skipped (a full exit never is)
        "min_dollar_volume": 5_000_000,
        "cash_rate": "DFF",            # macro series cash earns (percent a year); None for no interest
        "max_daily_loss": 0.04,        # a worse day halts new buys until Derek clears it
        "max_drawdown": 0.15,          # so does a fall this deep from the account's high
        "notes_kept": 5,               # the agent's own notes from this many nights are shown back to it
        "model": "claude-opus-5-5",    # the agent, when it runs through the API (analyst/desk/agent.py)
        "effort": "high",
        "max_tokens": 16000,
        "fallbacks": "default",        # if a safety check declines the request, the API retries on another model; None turns it off
    },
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
