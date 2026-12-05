"""File storage: Parquet when pyarrow is installed, pickle otherwise.

Pickle is only ever used for files this project writes itself.
"""
from __future__ import annotations

import hashlib
import json
import os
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
    # written beside the target, then moved over it in one step: a run that stops half-way
    # (power, a full disk, Ctrl-C) leaves the old file whole instead of a cut-off one
    path = parquet if HAS_PARQUET else pkl
    tmp = path.with_name(path.name + ".tmp")
    try:
        if HAS_PARQUET:
            frame = obj.to_frame(_SERIES_COL) if isinstance(obj, pd.Series) else obj
            frame.columns = [str(c) for c in frame.columns]
            frame.to_parquet(tmp)
        else:
            obj.to_pickle(tmp)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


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


def touch(stem: str | Path) -> None:
    """Mark a cache entry as just used (sets its modification time to now), so `prune_unused` and
    `prune` keep what is still being read. Only for cache files: data files are versioned by
    their modification time and must never be touched."""
    import os

    for p in _paths(Path(stem)):
        if p.exists():
            try:
                os.utime(p)
            except OSError:
                pass


def prune_unused(folder: str | Path, days: float = 5.0) -> tuple[int, int]:
    """Delete cache files under `folder` not written or read (see `touch`) in the last `days` days,
    and any folders left empty. Returns (files removed, bytes freed). A cache entry is keyed on
    the data version, so after the data changes the old entries are never read again."""
    import time

    folder = Path(folder)
    if not folder.exists():
        return 0, 0
    cutoff = time.time() - days * 86400
    removed = freed = 0
    for p in sorted(folder.rglob("*"), key=lambda q: len(q.parts), reverse=True):  # deepest first
        try:
            if p.is_file() and p.suffix in (".parquet", ".pkl") and p.stat().st_mtime < cutoff:
                freed += p.stat().st_size
                p.unlink()
                removed += 1
            elif p.is_dir() and not any(p.iterdir()):
                p.rmdir()
        except OSError:
            continue
    return removed, freed


def stable_hash(*parts) -> str:
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()
