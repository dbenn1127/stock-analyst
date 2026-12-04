"""File storage: Parquet when pyarrow is installed, pickle otherwise.

Pickle is only ever used for files this project writes itself.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd

try:  # pragma: no cover - depends on the environment
    import pyarrow  # noqa: F401

    HAS_PARQUET = True
except ImportError:  # pragma: no cover
    HAS_PARQUET = False

_SERIES_COL = "__series__"


def _paths(stem: Path) -> tuple[Path, Path]:
    stem = Path(stem)
    return stem.with_suffix(".parquet"), stem.with_suffix(".pkl")


def save(obj: pd.DataFrame | pd.Series, stem: str | Path) -> Path:
    """Save a DataFrame or Series next to `stem` and return the written path."""
    stem = Path(stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    parquet, pkl = _paths(stem)
    if HAS_PARQUET:
        frame = obj.to_frame(_SERIES_COL) if isinstance(obj, pd.Series) else obj
        frame.columns = [str(c) for c in frame.columns]
        frame.to_parquet(parquet)
        return parquet
    obj.to_pickle(pkl)
    return pkl


def load(stem: str | Path) -> pd.DataFrame | pd.Series | None:
    parquet, pkl = _paths(Path(stem))
    if parquet.exists() and HAS_PARQUET:
        frame = pd.read_parquet(parquet)
        if list(frame.columns) == [_SERIES_COL]:
            return frame[_SERIES_COL].rename(None)
        return frame
    if pkl.exists():
        return pd.read_pickle(pkl)
    return None


def exists(stem: str | Path) -> bool:
    parquet, pkl = _paths(Path(stem))
    return (parquet.exists() and HAS_PARQUET) or pkl.exists()


def data_files(folder: str | Path) -> list[Path]:
    folder = Path(folder)
    if not folder.exists():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix in (".parquet", ".pkl"))


def fingerprint(paths: list[Path]) -> str:
    """Cheap version id for a set of files: names, sizes and modification times."""
    h = hashlib.sha1()
    for p in sorted(paths):
        st = p.stat()
        h.update(f"{p.name}|{st.st_size}|{int(st.st_mtime)}".encode())
    return h.hexdigest()[:12]


def prune(folder: str | Path, match, keep: int = 2) -> int:
    """Delete all but the `keep` newest entries in `folder` for which match(stem) is true.
    Caches are keyed on the data version, which changes every night, so old entries pile up."""
    import shutil

    folder = Path(folder)
    if not folder.exists():
        return 0
    entries = [p for p in folder.iterdir() if match(p.stem if p.is_file() else p.name)]
    groups: dict[str, list[Path]] = {}
    for p in entries:  # a parquet and a pickle of the same stem count as one entry
        groups.setdefault(p.stem if p.is_file() else p.name, []).append(p)
    ranked = sorted(groups.values(), key=lambda ps: max(q.stat().st_mtime for q in ps), reverse=True)
    removed = 0
    for ps in ranked[keep:]:
        for q in ps:
            shutil.rmtree(q, ignore_errors=True) if q.is_dir() else q.unlink(missing_ok=True)
        removed += 1
    return removed


def stable_hash(*parts) -> str:
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()
