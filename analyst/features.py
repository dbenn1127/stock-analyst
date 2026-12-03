"""Feature computation with a cache keyed on the indicator's code.

Each feature is saved under cache/features/ with a key built from the indicator's
source (plus any helpers it calls), its parameters and the data version. Edit one
indicator and only that one recomputes; change nothing and every run loads from disk.
"""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pandas as pd

from analyst import store
from analyst.indicators import FeatureSpec, get, parse_spec, source_fingerprint

_MEMO: dict[tuple, pd.DataFrame | pd.Series] = {}


def _cache_path(settings: dict, spec: FeatureSpec, key: str) -> Path:
    params = "-".join(f"{k}={v}" for k, v in spec.params) or "default"
    return Path(settings["cache_dir"]) / "features" / spec.name / f"{params}-{key}"


def base_feature(panel, spec: FeatureSpec, verbose: bool = False) -> pd.DataFrame | pd.Series:
    ind = get(spec.name)
    key = store.stable_hash(spec.name, spec.params, source_fingerprint(ind.fn), panel.version)[:12]
    memo_key = (key,)
    if memo_key in _MEMO:
        return _MEMO[memo_key]
    path = _cache_path(panel.settings, spec, key)
    cached = store.load(path)
    if cached is not None:
        cached.index = pd.DatetimeIndex(cached.index)
        _MEMO[memo_key] = cached
        if verbose:
            print(f"  {spec.name}{dict(spec.params) or ''}: cached")
        return cached
    t0 = time.time()
    out = ind.fn(panel, **{**ind.defaults, **spec.kwargs})
    if isinstance(out, pd.DataFrame):
        out = out.reindex(index=panel.dates, columns=panel.tickers).astype("float32")
        out = out.replace([np.inf, -np.inf], np.nan)
    elif isinstance(out, pd.Series):
        out = out.reindex(panel.dates).astype("float64").replace([np.inf, -np.inf], np.nan)  # small; keep precision
    else:
        raise TypeError(f"Indicator {spec.name} must return a DataFrame or Series, got {type(out)}")
    store.save(out, path)
    _MEMO[memo_key] = out
    if verbose:
        print(f"  {spec.name}{dict(spec.params) or ''}: computed in {time.time() - t0:.1f}s")
    return out


def apply_transform(x: pd.DataFrame | pd.Series, transform: str | None, universe: pd.DataFrame):
    if not transform:
        return x
    if transform in ("rank", "z"):
        if isinstance(x, pd.Series):
            raise ValueError("rank and z compare stocks on the same day; use zN (e.g. z252) for market-wide series.")
        inside = x.where(universe)
        if transform == "rank":
            return inside.rank(axis=1, pct=True)
        mu, sd = inside.mean(axis=1), inside.std(axis=1)
        return inside.sub(mu, axis=0).div(sd.replace(0, np.nan), axis=0)
    n = int(transform[1:])  # zN: rolling time-series z-score
    mean = x.rolling(n, min_periods=n // 2).mean()
    std = x.rolling(n, min_periods=n // 2).std()
    return (x - mean) / std.replace(0, np.nan)


def feature(panel, spec, verbose: bool = False) -> pd.DataFrame | pd.Series:
    spec = parse_spec(spec)
    base = base_feature(panel, spec, verbose)
    if not spec.transform:
        return base
    ind = get(spec.name)
    key = store.stable_hash(spec.name, spec.params, source_fingerprint(ind.fn), panel.version,
                            spec.transform, panel.settings["universe"])[:12]
    if (key,) in _MEMO:
        return _MEMO[(key,)]
    path = _cache_path(panel.settings, spec, key).with_name(_cache_path(panel.settings, spec, key).name + "@" + spec.transform)
    out = store.load(path)
    if out is None:
        out = apply_transform(base, spec.transform, panel.universe)
        if isinstance(out, pd.DataFrame):
            out = out.astype("float32")
        store.save(out, path)
    else:
        out.index = pd.DatetimeIndex(out.index)
    _MEMO[(key,)] = out
    return out


def clear_memo() -> None:
    _MEMO.clear()
