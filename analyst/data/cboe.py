"""Cboe's free index history files: do they cover the option-strategy indexes? (research R14-3, sleeve A2)

Cboe publishes daily history for VIX as a plain CSV. The put-write (PUT) and covered-call (BXM)
indexes may be published the same way; Cboe's site can't be reached from the cloud machines, so
this tries from here and reports, per index, whether a file came back and its first and last date.
A file that comes back is kept in data/raw/reference/cboe/. No key, three small requests, nothing
logged. It only reports whether the files exist and their dates: sleeve A2 is judged on the Cboe
index history itself (Derek's decision, 2026-12-04), not on a fund standing in for it.
"""
from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import requests

URLS = ["https://cdn.cboe.com/api/global/us_indices/daily_prices/{symbol}_History.csv",
        "https://cdn.cboe.com/api/global/us_indices/daily_prices/{symbol}_HISTORY.csv"]
SYMBOLS = ["VIX", "PUT", "BXM"]  # VIX is the control: its file is known to exist


def read_history(text: str) -> pd.DataFrame | None:
    """A history file as (date, columns...), or None if the text isn't one (an error page, say)."""
    try:
        df = pd.read_csv(io.StringIO(text))
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError):
        return None
    if df.shape[1] < 2 or len(df) < 2:
        return None
    dates = pd.to_datetime(df.iloc[:, 0], errors="coerce", format="mixed")
    if dates.notna().mean() < 0.9:
        return None
    df = df[dates.notna().to_numpy()].copy()
    df.insert(0, "date", dates[dates.notna()].to_numpy())
    return df.drop(columns=df.columns[1]).sort_values("date").reset_index(drop=True)


def check(settings: dict, symbols: list[str] | None = None) -> pd.DataFrame:
    out = Path(settings["data_dir"]) / "raw" / "reference" / "cboe"
    session = requests.Session()
    rows = []
    for symbol in symbols or SYMBOLS:
        row = {"index": symbol, "found": False, "rows": 0, "first": "", "last": "", "columns": "", "note": ""}
        for url in URLS:
            try:
                r = session.get(url.format(symbol=symbol), timeout=30, headers={"User-Agent": "Mozilla/5.0"})
            except requests.RequestException as e:
                row["note"] = f"could not connect ({type(e).__name__})"
                continue
            if r.status_code != 200:
                row["note"] = f"HTTP {r.status_code}"
                continue
            df = read_history(r.text)
            if df is None:
                row["note"] = "the reply wasn't a history file"
                continue
            out.mkdir(parents=True, exist_ok=True)
            (out / f"{symbol}.csv").write_text(r.text)
            row |= {"found": True, "rows": len(df), "first": str(df["date"].iloc[0].date()),
                    "last": str(df["date"].iloc[-1].date()), "columns": ", ".join(map(str, df.columns[1:])), "note": ""}
            break
        rows.append(row)
    table = pd.DataFrame(rows).set_index("index")
    print("Cboe free history files (VIX is the control):\n")
    print(table.to_string())
    missing = [s for s in table.index if not table.loc[s, "found"]]
    print("\n" + ("Every file came back; they are kept in " + str(out) + "." if not missing else
                  "No free file for: " + ", ".join(missing) + ". If VIX also failed, Cboe wasn't reachable from here."))
    return table
