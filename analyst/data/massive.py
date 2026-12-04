"""Daily prices for every US stock from Massive (formerly Polygon.io).

Uses the daily market summary endpoint, which returns one day's open, high, low,
close and volume for all US stocks in a single call. Each trading day is saved as
its own file, so reruns only fetch new days. Because each file is a snapshot of
what traded that day, stocks that later delisted are included automatically.

Not verified against a live key: check that your plan includes this endpoint.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import pandas as pd
import requests

from analyst import store
from analyst.data import http

ENDPOINT = "/v2/aggs/grouped/locale/us/market/stocks/{date}"


def _get(session, url: str, params: dict, tries: int = 6):
    from analyst.data import http

    return http.get(session, url, params, tries=tries)


def fetch(settings: dict, start: str | None = None, end: str | None = None) -> None:
    cfg = settings["massive"]
    key = os.environ.get(cfg["api_key_env"])
    if not key:
        raise SystemExit(f"Set {cfg['api_key_env']} to your Massive API key first.")

    raw = Path(settings["data_dir"]) / "raw" / "prices"
    raw.mkdir(parents=True, exist_ok=True)
    empty_log = raw / "_empty_days.json"
    empty = set(json.loads(empty_log.read_text())) if empty_log.exists() else set()
    have = {p.stem for p in store.data_files(raw)}

    start = start or cfg["start_date"]
    end = end or (pd.Timestamp.today().normalize() - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    todo = [d.strftime("%Y-%m-%d") for d in pd.bdate_range(start, end)]
    todo = [d for d in todo if d not in have and d not in empty]
    if not todo:
        print("Prices are up to date.")
        return

    pause = 60.0 / max(1, cfg["calls_per_minute"])
    print(f"Fetching {len(todo)} days from Massive (about {len(todo) * pause / 60:.0f} min at "
          f"{cfg['calls_per_minute']} calls/min).")
    session = requests.Session()
    for i, day in enumerate(todo, 1):
        url = cfg["base_url"].rstrip("/") + ENDPOINT.format(date=day)
        resp = _get(session, url, {"adjusted": "true", "apiKey": key})
        if resp.status_code in (401, 403):
            raise SystemExit(f"Massive refused the request ({resp.status_code}): {http.scrub(resp.text[:200])}")
        http.check(resp)
        results = resp.json().get("results") or []
        if not results:
            empty.add(day)  # market holiday
            empty_log.write_text(json.dumps(sorted(empty)))
        else:
            df = pd.DataFrame(results).rename(
                columns={"T": "ticker", "o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"}
            )
            df["date"] = pd.Timestamp(day)
            store.save(df[["date", "ticker", "open", "high", "low", "close", "volume"]], raw / day)
        if i % 20 == 0 or i == len(todo):
            print(f"  {i}/{len(todo)} days")
        if i < len(todo):
            time.sleep(pause)


# --- asset labels: stock vs ETF, leveraged, inverse ---------------------------------------
REFERENCE = "/v3/reference/tickers"
TYPE_MAP = {"CS": "stock", "ETF": "etf", "ETN": "etf", "ETV": "etf", "ETS": "etf", "ADRC": "adr"}
# Name-based guesses. They miss some funds and can mislabel others: fix any ticker in
# config/asset_overrides.yaml.
LEVERAGED = re.compile(r"\b[23](?:\.\d+)?x\b|\b1\.[25]+x\b|\bultra(?:pro)?\s+(?!short)|\bultrashort\b|\bleveraged\b",
                       re.IGNORECASE)
INVERSE = re.compile(r"\b(?:inverse|bear|ultrashort)\b|-[123](?:\.\d+)?x\b|\bproshares short\b", re.IGNORECASE)


def fetch_reference(settings: dict) -> None:
    """Ticker types for every US listing, active and delisted (about 40 calls)."""
    cfg = settings["massive"]
    key = os.environ.get(cfg["api_key_env"])
    if not key:
        raise SystemExit(f"Set {cfg['api_key_env']} to your Massive API key first.")
    pause = 60.0 / max(1, cfg["calls_per_minute"])
    session = requests.Session()
    rows = []
    for active in ("true", "false"):
        url = cfg["base_url"].rstrip("/") + REFERENCE
        params = {"market": "stocks", "active": active, "limit": 1000, "apiKey": key}
        while url:
            resp = _get(session, url, params)
            http.check(resp)
            body = resp.json()
            for r in body.get("results") or []:
                rows.append({"ticker": r.get("ticker"), "name": r.get("name") or "",
                             "raw_type": r.get("type") or "", "active": active == "true"})
            url = body.get("next_url")
            params = {"apiKey": key}  # next_url already carries the other parameters
            print(f"  {len(rows)} tickers so far")
            time.sleep(pause)
    df = pd.DataFrame(rows).sort_values("active").drop_duplicates("ticker", keep="last")
    df["type"] = df["raw_type"].map(TYPE_MAP).fillna("other")
    is_fund = df["type"] == "etf"
    df["leveraged"] = is_fund & df["name"].str.contains(LEVERAGED)
    df["inverse"] = is_fund & df["name"].str.contains(INVERSE)
    df["sector"] = None  # not in this endpoint; see README for the plan
    out = Path(settings["data_dir"]) / "raw" / "reference"
    out.mkdir(parents=True, exist_ok=True)
    store.save(df[["ticker", "name", "type", "sector", "leveraged", "inverse"]].reset_index(drop=True),
               out / "assets")
    print(f"Saved {len(df)} tickers: " + ", ".join(f"{k} {v}" for k, v in df["type"].value_counts().items())
          + f"; {int(df['leveraged'].sum())} leveraged, {int(df['inverse'].sum())} inverse.")
