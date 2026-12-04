"""Macro series from FRED (free API key: fred.stlouisfed.org/docs/api/api_key.html).

Each series is saved as observed. The panel shifts every series by its release
lag (config/settings.yaml) so a backtest never sees a number before it was public.
Revised series (weekly and monthly data) are still the latest vintage; ALFRED
vintages are the next step if a revised series ends up mattering.
"""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import requests

from analyst import store
from analyst.data import http

URL = "https://api.stlouisfed.org/fred/series/observations"


def fetch(settings: dict, start: str = "2000-01-01") -> None:
    cfg = settings["fred"]
    key = os.environ.get(cfg["api_key_env"])
    if not key:
        raise SystemExit(f"Set {cfg['api_key_env']} to your FRED API key first.")
    out = Path(settings["data_dir"]) / "raw" / "macro"
    out.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    for sid in cfg["series"]:
        resp = http.get(session, URL, {"series_id": sid, "api_key": key, "file_type": "json",
                                       "observation_start": start})
        if resp.status_code != 200:
            print(f"  {sid}: skipped ({resp.status_code})")
            continue
        obs = pd.DataFrame(resp.json().get("observations", []))
        if obs.empty:
            print(f"  {sid}: no data")
            continue
        df = pd.DataFrame({
            "date": pd.to_datetime(obs["date"]),
            "value": pd.to_numeric(obs["value"], errors="coerce"),  # FRED marks gaps with "."
        }).dropna()
        store.save(df, out / sid)
        print(f"  {sid}: {len(df)} observations through {df['date'].max().date()}")
