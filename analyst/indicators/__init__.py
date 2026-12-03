"""Indicator registry.

An indicator is a plain function that takes the Panel plus keyword parameters and
returns either a date x ticker DataFrame (per stock) or a date-indexed Series
(market-wide, such as a macro reading). Register it with @indicator and it can be
used by name in any experiment file, screen or sweep.

Feature specs refer to an indicator, its parameters and an optional transform:

    "rsi"                       defaults
    "rsi:window=7"              one parameter changed
    "rsi:window=7@rank"         cross-sectional percentile rank within the universe
    "macro_level:series=VIXCLS@z252"   rolling 252-day z-score
"""
from __future__ import annotations

import importlib
import inspect
import sys
from dataclasses import dataclass, field
from typing import Callable

import yaml

TRANSFORMS = ("rank", "z")  # plus zN, e.g. z252 (rolling time-series z-score)


@dataclass
class Indicator:
    name: str
    fn: Callable
    family: str
    doc: str
    defaults: dict = field(default_factory=dict)


REGISTRY: dict[str, Indicator] = {}


def indicator(family: str = "other", name: str | None = None):
    """Decorator that registers an indicator function."""

    def wrap(fn: Callable) -> Callable:
        key = name or fn.__name__
        sig = inspect.signature(fn)
        defaults = {k: v.default for k, v in list(sig.parameters.items())[1:]
                    if v.default is not inspect.Parameter.empty}
        doc = (inspect.getdoc(fn) or "").split("\n")[0]
        REGISTRY[key] = Indicator(key, fn, family, doc, defaults)
        return fn

    return wrap


def get(name: str) -> Indicator:
    _load()
    if name not in REGISTRY:
        raise KeyError(f"Unknown indicator '{name}'. Known: {', '.join(sorted(REGISTRY))}")
    return REGISTRY[name]


def all_indicators() -> dict[str, Indicator]:
    _load()
    return REGISTRY


_LOADED = False


def _load() -> None:
    global _LOADED
    if not _LOADED:
        importlib.import_module("analyst.indicators.library")
        importlib.import_module("analyst.indicators.mine")
        _LOADED = True


# --- feature specs ------------------------------------------------------------------
@dataclass(frozen=True)
class FeatureSpec:
    name: str
    params: tuple = ()
    transform: str | None = None

    @property
    def kwargs(self) -> dict:
        return dict(self.params)

    @property
    def id(self) -> str:
        out = self.name
        if self.params:
            out += ":" + ",".join(f"{k}={v}" for k, v in self.params)
        if self.transform:
            out += "@" + self.transform
        return out

    def __str__(self) -> str:  # pragma: no cover
        return self.id


def parse_spec(spec) -> FeatureSpec:
    """Parse "name:k=v,k2=v2@transform" or {name:..., params:{...}, transform:...}."""
    if isinstance(spec, FeatureSpec):
        return spec
    transform = None
    if isinstance(spec, dict):
        name = spec["name"]
        params = dict(spec.get("params") or {})
        transform = spec.get("transform")
    else:
        text = str(spec).strip()
        if "@" in text:
            text, transform = text.split("@", 1)
        name, _, rest = text.partition(":")
        params = {}
        for part in filter(None, rest.split(",")):
            k, _, v = part.partition("=")
            params[k.strip()] = yaml.safe_load(v.strip())
    ind = get(name.strip())
    unknown = set(params) - set(ind.defaults)
    if unknown:
        raise ValueError(f"{name}: unknown parameter(s) {sorted(unknown)}; has {sorted(ind.defaults)}")
    if transform and transform not in TRANSFORMS and not (transform.startswith("z") and transform[1:].isdigit()):
        raise ValueError(f"Unknown transform '{transform}'. Use rank, z, or zN such as z252.")
    full = {**ind.defaults, **params}
    # only non-default params go in the id, so "rsi" and "rsi:window=14" are the same feature
    explicit = tuple(sorted((k, v) for k, v in full.items() if ind.defaults.get(k) != v))
    return FeatureSpec(name.strip(), explicit, transform)


def source_fingerprint(fn: Callable) -> str:
    """Source of an indicator plus every same-module helper it calls, so editing a helper
    invalidates the cache of every indicator that uses it."""
    seen: set[str] = set()

    def walk(f: Callable) -> str:
        seen.add(f.__name__)
        module = sys.modules[f.__module__]
        src = inspect.getsource(f)
        for name in f.__code__.co_names:
            obj = getattr(module, name, None)
            if inspect.isfunction(obj) and obj.__module__ == f.__module__ and name not in seen:
                src += walk(obj)
        return src

    return walk(getattr(fn, "__wrapped__", fn))
