"""A small synthetic market shared by all tests (about 60 stocks, 6 years)."""
from __future__ import annotations

import pytest
import yaml

from analyst.config import load_settings
from analyst.data import synthetic
from analyst.data.panel import load_panel


@pytest.fixture(scope="session")
def settings(tmp_path_factory):
    root = tmp_path_factory.mktemp("project")
    (root / "config").mkdir()
    (root / "config" / "settings.yaml").write_text(yaml.safe_dump({
        "backtest": {"holdout_years": 1, "first_test_year_after": 2, "bootstrap_samples": 200, "n_jobs": 1},
    }))
    s = load_settings(root=root)
    synthetic.generate(s, n_tickers=60, start="2016-01-01", end="2021-12-31", seed=3)
    return s


@pytest.fixture(scope="session")
def panel(settings):
    return load_panel(settings, rebuild=True, verbose=False)
