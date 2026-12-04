"""Prices from EODHD (EOD Historical Data, All World plan): US stocks and ETFs, including
delisted ones, from 2005 (configurable) to yesterday.

Three steps, each resumable:

1. Reference: lists of active and delisted US stocks and ETFs (4 calls).
2. Backfill: full history for each ticker, one call per ticker, run on several threads
   under a per-minute rate limit and a daily call budget. If the budget runs out, rerun
   tomorrow and it continues where it stopped.
3. Updates: one bulk call per day for every US ticker (100 calls), plus bulk splits and
   dividends. Any ticker with a split or dividend that day gets its full history
   re-downloaded, so its adjusted prices stay consistent.

Files: data/raw/eodhd/history/<TICKER>, data/raw/eodhd/daily/<DATE>, and the asset
labels in data/raw/reference/assets.

EODHD returns raw open/high/low/close, a close adjusted for splits and dividends, and
volume it documents as adjusted for splits. The panel builds fully adjusted prices from that
and keeps the raw close for the $5 price filter. Dollar volume is worked out when the panel
is built (analyst/data/dollarvolume.py): adjusted close x volume with later dividends' drift
taken out, or raw close x volume for the few tickers where that number is impossible.
"""
from __future__ import annotations

import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from analyst import store
from analyst.data import http

OTC_EXCHANGES = {"OTC", "OTCQB", "OTCQX", "OTCMKTS", "OTCBB", "OTCGREY", "OTCCE", "PINK", "NMFQS", "EXPM"}
TYPE_MAP = {"Common Stock": "stock", "ETF": "etf", "ETN": "etf", "ETC": "etf"}
# Name-based guesses; fix any ticker in config/asset_overrides.yaml.
LEVERAGED = re.compile(r"\b[23](?:\.\d+)?x\b|\b1\.[25]+x\b|\bultra(?:pro)?\s+(?!short)|\bultrashort\b|\bleveraged\b",
                       re.IGNORECASE)
INVERSE = re.compile(r"\b(?:inverse|bear|ultrashort)\b|-[123](?:\.\d+)?x\b|\bproshares short\b", re.IGNORECASE)
COLUMNS = ["date", "open", "high", "low", "close", "adjusted_close", "volume"]


def _cfg(settings: dict) -> tuple[dict, str]:
    cfg = settings["eodhd"]
    key = os.environ.get(cfg["api_key_env"])
    if not key:
        raise SystemExit(f"Set {cfg['api_key_env']} to your EODHD API key first.")
    return cfg, key


def _root(settings: dict) -> Path:
    return Path(settings["data_dir"]) / "raw" / "eodhd"


class Budget:
    """Counts API calls (EODHD charges 1 per history request, 100 per bulk request)."""

    def __init__(self, limit: int):
        self.limit = int(limit)
        self.used = 0
        self._lock = threading.Lock()

    def take(self, cost: int) -> bool:
        with self._lock:
            if self.used + cost > self.limit:
                return False
            self.used += cost
            return True


def _call(session, cfg, key, path: str, params: dict | None = None, limiter=None):
    url = cfg["base_url"].rstrip("/") + path
    resp = http.get(session, url, {**(params or {}), "api_token": key, "fmt": "json"},
                    limiter=limiter, quiet=True)
    if resp.status_code in (401, 403):
        raise SystemExit(f"EODHD refused the request ({resp.status_code}). Check {cfg['api_key_env']} "
                         f"and that your plan covers this data. {http.scrub(resp.text[:200])}")
    if resp.status_code == 404:
        return None
    http.check(resp)
    try:
        return resp.json()
    except ValueError:
        return None


# --- 1. reference --------------------------------------------------------------------------
def fetch_reference(settings: dict) -> pd.DataFrame:
    cfg, key = _cfg(settings)
    session = requests.Session()
    rows = []
    for delisted in (0, 1):
        for kind in ("common_stock", "etf"):
            data = _call(session, cfg, key, f"/exchange-symbol-list/{cfg['exchange']}",
                         {"delisted": delisted, "type": kind}) or []
            for r in data:
                rows.append({"ticker": str(r.get("Code") or "").strip(), "name": r.get("Name") or "",
                             "raw_type": r.get("Type") or "", "exchange": (r.get("Exchange") or "").upper(),
                             "isin": r.get("Isin"), "active": delisted == 0})
            print(f"  {'delisted' if delisted else 'active'} {kind}: {len(data)}")
    df = pd.DataFrame(rows)
    df = df[df["ticker"] != ""]
    reused = df.groupby("ticker")["active"].nunique()
    n_reused = int((reused > 1).sum())
    # a symbol can be reused: keep the active listing when both appear
    df = df.sort_values("active").drop_duplicates("ticker", keep="last")
    df["type"] = df["raw_type"].map(TYPE_MAP).fillna("other")
    df.loc[df["exchange"].isin(OTC_EXCHANGES), "type"] = "otc"
    fund = df["type"] == "etf"
    df["leveraged"] = fund & df["name"].str.contains(LEVERAGED)
    df["inverse"] = fund & df["name"].str.contains(INVERSE)
    df["sector"] = None
    out = Path(settings["data_dir"]) / "raw" / "reference"
    out.mkdir(parents=True, exist_ok=True)
    keep = ["ticker", "name", "type", "sector", "leveraged", "inverse", "exchange", "active"]
    store.save(df[keep].reset_index(drop=True), out / "assets")
    counts = df["type"].value_counts().to_dict()
    print(f"Saved {len(df)} tickers: " + ", ".join(f"{k} {v}" for k, v in counts.items())
          + f"; {int(df['leveraged'].sum())} leveraged, {int(df['inverse'].sum())} inverse.")
    if n_reused:
        print(f"{n_reused:,} symbols were reused by a newer listing; only the current company's history "
              "is downloaded for those (a known gap).")
    return df


# --- 2. backfill ---------------------------------------------------------------------------
def _history(session, cfg, key, ticker: str, start: str, limiter, to: str | None = None) -> pd.DataFrame | None:
    params = {"from": start, "period": "d"}
    if to:
        params["to"] = to  # never pick up today's half-finished prices
    data = _call(session, cfg, key, f"/eod/{ticker}.{cfg['exchange']}", params, limiter)
    if not data or not isinstance(data, list):
        return None
    df = pd.DataFrame(data)
    if df.empty or not set(COLUMNS) <= set(df.columns):
        return None
    df = df[COLUMNS].copy()
    df["date"] = pd.to_datetime(df["date"])
    return df


def _wanted(settings: dict, assets: pd.DataFrame) -> list[str]:
    types = set(settings["universe"].get("include_types", ["stock", "etf"])) - {"otc", "other", "unknown"}
    return sorted(assets.loc[assets["type"].isin(types), "ticker"].astype(str))


def _load_json(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def backfill(settings: dict, budget: Budget, start: str | None = None) -> bool:
    """Download full history for every wanted ticker that doesn't have it yet.
    Returns True when every ticker is done."""
    cfg, key = _cfg(settings)
    assets = store.load(Path(settings["data_dir"]) / "raw" / "reference" / "assets")
    if assets is None:
        print("No ticker list yet; fetching it first.")
        assets = fetch_reference(settings)
    root = _root(settings)
    hist = root / "history"
    hist.mkdir(parents=True, exist_ok=True)
    empty_path = root / "_no_data.json"
    empty = set(_load_json(empty_path, []))
    have = {p.stem for p in store.data_files(hist)}
    todo = [t for t in _wanted(settings, assets) if t not in have and t not in empty]
    manifest_path = root / "manifest.json"
    manifest = _load_json(manifest_path, {})
    if not todo:
        return True
    start = start or cfg["start_date"]
    print(f"Downloading full history for {len(todo):,} tickers ({budget.limit - budget.used:,} calls left "
          f"in today's budget). Safe to stop with Ctrl+C and rerun.")
    if "through" not in manifest:  # histories fetched now run through yesterday
        manifest["through"] = str((pd.Timestamp.today().normalize() - pd.Timedelta(days=1)).date())
        manifest_path.write_text(json.dumps(manifest, indent=2))
    limiter = http.RateLimiter(cfg["requests_per_minute"])
    local = threading.local()
    lock = threading.Lock()
    done = {"ok": 0, "empty": 0}

    def work(ticker: str):
        if not budget.take(1):
            return "budget"
        if not hasattr(local, "session"):
            local.session = requests.Session()
        df = _history(local.session, cfg, key, ticker, start, limiter, to=manifest["through"])
        if df is None:
            with lock:
                empty.add(ticker)
                done["empty"] += 1
            return "empty"
        store.save(df, hist / ticker)
        with lock:
            done["ok"] += 1
        return "ok"

    stopped = False
    try:
        with ThreadPoolExecutor(max_workers=int(cfg["threads"])) as pool:
            futures = [pool.submit(work, t) for t in todo]
            for i, f in enumerate(as_completed(futures), 1):
                if f.result() == "budget":
                    stopped = True
                if i % 500 == 0 or i == len(futures):
                    print(f"  {i:,}/{len(todo):,} tickers ({done['ok']:,} with data, {done['empty']:,} without)")
                    with lock:
                        empty_path.write_text(json.dumps(sorted(empty)))
    except http.DailyLimitReached:
        stopped = True
    finally:
        empty_path.write_text(json.dumps(sorted(empty)))
    if stopped:
        print("Stopped at today's call budget. Rerun tomorrow and it will continue.")
        return False
    return True


# --- 3. daily updates ----------------------------------------------------------------------
def update(settings: dict, budget: Budget, end: str | None = None) -> None:
    """Bring prices up to `end` (default yesterday) with bulk calls, re-downloading the full
    history of any ticker that split or paid a dividend."""
    cfg, key = _cfg(settings)
    root = _root(settings)
    daily_dir = root / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = root / "manifest.json"
    manifest = _load_json(manifest_path, {})
    if "through" not in manifest:
        return
    end = pd.Timestamp(end) if end else pd.Timestamp.today().normalize() - pd.Timedelta(days=1)
    days = pd.bdate_range(pd.Timestamp(manifest["through"]) + pd.Timedelta(days=1), end)
    if len(days) == 0:
        print("Prices are up to date.")
        return
    assets = store.load(Path(settings["data_dir"]) / "raw" / "reference" / "assets")
    wanted = set(_wanted(settings, assets)) if assets is not None else None
    session = requests.Session()
    hist = root / "history"
    print(f"Updating {len(days)} day(s) with bulk downloads.")
    for day in days:
        d = str(day.date())
        if not budget.take(300):
            print("Stopped at today's call budget. Rerun tomorrow and it will continue.")
            return
        prices = _call(session, cfg, key, f"/eod-bulk-last-day/{cfg['exchange']}", {"date": d}) or []
        rows = [r for r in prices if str(r.get("date")) == d]  # a holiday returns the previous day
        if rows:
            df = pd.DataFrame(rows).rename(columns={"code": "ticker"})
            df = df[["ticker"] + COLUMNS].copy()
            df["date"] = pd.to_datetime(df["date"])
            if wanted is not None:
                df = df[df["ticker"].isin(wanted)]
            store.save(df.reset_index(drop=True), daily_dir / d)
            events = set()
            for kind in ("splits", "dividends"):
                for r in _call(session, cfg, key, f"/eod-bulk-last-day/{cfg['exchange']}",
                               {"date": d, "type": kind}) or []:
                    if str(r.get("date")) == d:
                        events.add(str(r.get("code")))
            refresh = sorted(t for t in events if (wanted is None or t in wanted) and store.exists(hist / t))
            for t in refresh:
                if not budget.take(1):
                    break
                fresh = _history(session, cfg, key, t, cfg["start_date"], None, to=d)
                if fresh is not None:
                    store.save(fresh, hist / t)
            print(f"  {d}: {len(df):,} tickers, {len(refresh)} re-adjusted for splits/dividends")
        else:
            print(f"  {d}: market closed")
        manifest["through"] = d
        manifest_path.write_text(json.dumps(manifest, indent=2))


def fetch(settings: dict, start: str | None = None, end: str | None = None) -> None:
    budget = Budget(settings["eodhd"]["daily_call_budget"])
    finished = backfill(settings, budget, start)
    if finished:
        update(settings, budget, end)
    print(f"Used about {budget.used:,} API calls this run.")


# --- reading for the panel -----------------------------------------------------------------------
def price_files(settings: dict) -> list[Path]:
    root = _root(settings)
    return store.data_files(root / "history") + store.data_files(root / "daily")


def load_long(settings: dict, tickers_ok: set | None = None, since=None) -> pd.DataFrame:
    """Every ticker's rows: its downloaded history, then any later days from the bulk files,
    with open/high/low/close fully adjusted and the raw close kept. Tickers that never meet
    the universe rules (price, dollar volume, history) are dropped to save memory. With `since`,
    only rows from that date on are kept (and the rules are applied to those rows only)."""
    root = _root(settings)
    u = settings["universe"]
    daily_files = store.data_files(root / "daily")
    frames = []
    for p in daily_files:
        f = store.load(p.with_suffix(""))
        f["_mtime"] = p.stat().st_mtime_ns  # when this day's final prices were saved
        frames.append(f)
    daily = (pd.concat(frames, ignore_index=True) if frames
             else pd.DataFrame(columns=["ticker"] + COLUMNS + ["_mtime"]))
    daily["date"] = pd.to_datetime(daily["date"])
    by_ticker = {t: g for t, g in daily.groupby("ticker")}
    parts = []
    seen = set()
    hist_files = store.data_files(root / "history")
    for i, path in enumerate(hist_files, 1):
        t = path.stem
        if tickers_ok is not None and t not in tickers_ok:
            continue
        df = store.load(path.with_suffix(""))
        extra = by_ticker.get(t)
        if extra is not None:
            # bulk days after the history ends are added; bulk days saved after the history was
            # downloaded replace its rows (the bulk file is the final record for that day, while a
            # history fetched mid-session can hold a half-finished bar). A history re-downloaded
            # after a split is newer than the bulk files, so its re-adjusted rows win.
            newer = extra[(extra["date"] > df["date"].max()) | (extra["_mtime"] > path.stat().st_mtime_ns)]
            if len(newer):
                df = pd.concat([df[~df["date"].isin(newer["date"])], newer[COLUMNS]], ignore_index=True)
        seen.add(t)
        if since is not None:
            df = df[pd.to_datetime(df["date"]) >= pd.Timestamp(since)]
        part = _adjust(df, t, u)
        if part is not None:
            parts.append(part)
        if i % 5000 == 0:
            print(f"  read {i:,}/{len(hist_files):,} histories")
    for t, g in by_ticker.items():  # new listings that only exist in the bulk files
        if t in seen or (tickers_ok is not None and t not in tickers_ok):
            continue
        g = g if since is None else g[g["date"] >= pd.Timestamp(since)]
        part = _adjust(g[COLUMNS].copy(), t, u)
        if part is not None:
            parts.append(part)
    if not parts:
        raise SystemExit("No EODHD price history has been downloaded yet.")
    return pd.concat(parts, ignore_index=True)


def _adjust(df: pd.DataFrame, ticker: str, u: dict) -> pd.DataFrame | None:
    df = df.dropna(subset=["close", "adjusted_close"])
    df = df[(df["close"] > 0) & (df["adjusted_close"] > 0)].drop_duplicates("date", keep="last").sort_values("date")
    if len(df) < u["min_history_days"]:
        return None
    from analyst.data import dollarvolume

    w = u["dollar_volume_window"]
    column = lambda name: df[name].to_numpy(dtype="float64")[:, None]  # noqa: E731
    # either reading of dollar volume may keep a ticker; the panel decides which one it uses
    doc, traded = dollarvolume.readings(column("adjusted_close"), column("close"), column("volume"))
    dv = pd.Series(np.fmax(doc[:, 0], traded[:, 0])).rolling(w, min_periods=w).mean().to_numpy()
    if not ((df["close"] > u["min_price"]) & (dv > u["min_dollar_volume"])).any():
        return None  # never tradable under the universe rules
    f = df["adjusted_close"] / df["close"]
    f32 = lambda s: s.to_numpy(dtype="float32")  # noqa: E731  (halves memory while building the panel)
    return pd.DataFrame({"date": df["date"].to_numpy(), "ticker": ticker,
                         "open": f32(df["open"] * f), "high": f32(df["high"] * f), "low": f32(df["low"] * f),
                         "close": f32(df["adjusted_close"]), "volume": f32(df["volume"]),
                         "close_raw": f32(df["close"])})
