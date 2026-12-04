"""Feature computation with a cache keyed on the indicator's code.

Each feature is saved under cache/features/ with a key built from the indicator's
source (plus any helpers it calls), its parameters and the data version. Edit one
indicator and only that one recomputes; change nothing and every run loads from disk.
"""
from __future__ import annotations

import time
from collections import OrderedDict
from pathlib import Path

import numpy as np
import pandas as pd

from analyst import store
from analyst.indicators import FeatureSpec, get, parse_spec, source_fingerprint

class _LRU(OrderedDict):
    """Keeps the few most recently used features in memory; the rest reload from disk.
    A full-size feature for every stock and day can be hundreds of MB, so this stays small."""

    def __init__(self, size: int = 6):
        super().__init__()
        self.size = size

    def __getitem__(self, key):
        value = super().__getitem__(key)
        self.move_to_end(key)
        return value

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        self.move_to_end(key)
        while len(self) > self.size:
            self.popitem(last=False)


_MEMO = _LRU(6)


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
        store.touch(path)  # still in use: keep it when unused cache files are cleaned out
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
    params = path.name.rsplit("-", 1)[0]
    store.prune(path.parent, lambda stem: stem.rsplit("-", 1)[0] == params, keep=2)
    _MEMO[memo_key] = out
    if verbose:
        print(f"  {spec.name}{dict(spec.params) or ''}: computed in {time.time() - t0:.1f}s")
    return out


def apply_transform(x: pd.DataFrame | pd.Series, transform: str | None, universe: pd.DataFrame, chunk: int = 256):
    if not transform:
        return x
    if transform in ("rank", "z"):
        if isinstance(x, pd.Series):
            raise ValueError("rank and z compare stocks on the same day; use zN (e.g. z252) for market-wide series.")
        # a block of days at a time keeps the temporary copies small
        out = np.full(x.shape, np.nan, dtype="float32")
        vals = x.to_numpy()
        inside = universe.to_numpy()
        for start in range(0, len(x), chunk):
            block = pd.DataFrame(np.where(inside[start:start + chunk], vals[start:start + chunk], np.nan))
            if transform == "rank":
                res = block.rank(axis=1, pct=True)
            else:
                mu, sd = block.mean(axis=1), block.std(axis=1)
                res = block.sub(mu, axis=0).div(sd.replace(0, np.nan), axis=0)
            out[start:start + chunk] = res.to_numpy(dtype="float32")
        return pd.DataFrame(out, index=x.index, columns=x.columns)
    n = int(transform[1:])  # zN: rolling time-series z-score
    mean = x.rolling(n, min_periods=n // 2).mean()
    std = x.rolling(n, min_periods=n // 2).std()
    out = (x - mean) / std.replace(0, np.nan)
    return out.astype("float32") if isinstance(out, pd.DataFrame) else out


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
        store.touch(path)
        out.index = pd.DatetimeIndex(out.index)
    _MEMO[(key,)] = out
    return out


def clear_memo() -> None:
    _MEMO.clear()
