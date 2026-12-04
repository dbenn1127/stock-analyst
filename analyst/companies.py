"""python -m analyst.companies <command>   (company research, R20: ideas for Derek)

  screen [--date YYYY-MM-DD]   list companies in the research size zone, with the numbers a
                               write-up starts from, to research/companies/screens/<date>.csv
  check                        look for mistakes in the append-only pick logs

The screen only narrows the list. Claude reads the companies; nothing here picks anything.
See research/companies/README.md for the process and the rules.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path("research") / "companies"

# The "big funds can't" zone (README, step 1). Changing them is fine; note it in the README changelog.
LIMITS = {"min_price": 1.0, "min_cap": 50e6, "max_cap": 2e9, "min_dv": 250e3, "max_dv": 15e6}
DV_DAYS = 63
INSIDER_DAYS = 90
MIN_DV_DAYS = 20  # new listings (spin-offs, conversions) count once they have a month of trading
STALE_SHARES_DAYS = 400  # a share count filed longer ago than this is not trusted (foreign filers stop tagging it)


def cost_tier(dv63: float) -> float:
    """Rough round-trip trading cost in percent, by 63-day average dollar volume (small stocks cost more)."""
    if not np.isfinite(dv63):
        return np.nan
    return 0.5 if dv63 >= 2e6 else 1.0 if dv63 >= 5e5 else 2.0


def latest_facts(facts: pd.DataFrame, day: pd.Timestamp) -> pd.DataFrame:
    """Per CIK and field, the newest period whose filing was public before `day`.
    `facts` is the long table from analyst/data/xbrl.py: cik, field, end, filed, value."""
    f = facts[pd.to_datetime(facts["filed"]) < day]
    f = f.assign(end=pd.to_datetime(f["end"]), filed=pd.to_datetime(f["filed"]))
    f = f.sort_values(["end", "filed"]).drop_duplicates(["cik", "field"], keep="last")
    return f.set_index(["cik", "field"])


def shares_years_ago(facts: pd.DataFrame, day: pd.Timestamp, years: int = 3) -> pd.Series:
    """Shares outstanding about `years` years before `day`, and when that count was filed, per CIK."""
    f = facts[(facts["field"] == "shares") & (pd.to_datetime(facts["filed"]) < day)]
    f = f.assign(end=pd.to_datetime(f["end"]))
    f = f[f["end"] <= day - pd.DateOffset(years=years)]
    return f.sort_values("end").drop_duplicates("cik", keep="last").set_index("cik")[["value", "filed"]]


def insider_buying(buys: pd.DataFrame | None, day: pd.Timestamp, days: int = INSIDER_DAYS) -> pd.DataFrame:
    """Open-market purchases public before `day` and made in the last `days` calendar days, per CIK."""
    cols = ["insider_buyers", "insider_buy_value"]
    if buys is None or buys.empty:
        return pd.DataFrame(columns=cols)
    b = buys[(pd.to_datetime(buys["filing_date"]) < day)
             & (pd.to_datetime(buys["trans_date"]) >= day - pd.Timedelta(days=days))]
    if b.empty:
        return pd.DataFrame(columns=cols)
    g = b.assign(cik=b["cik"].astype(str).str.lstrip("0")).groupby("cik")
    return pd.DataFrame({"insider_buyers": g["owner"].nunique(), "insider_buy_value": g["value"].sum()})


def snapshot(close_raw: pd.DataFrame, close_adj: pd.DataFrame, dollar_volume: pd.DataFrame, day,
             ciks: dict[str, str], facts: pd.DataFrame | None, buys: pd.DataFrame | None = None,
             types: pd.Series | None = None) -> pd.DataFrame:
    """One row per ticker that traded on `day`: price, size, trading volume and the starting numbers
    for a write-up. Pure function of its inputs so it can be tested on made-up data."""
    day = pd.Timestamp(day)
    i = close_raw.index.searchsorted(day, side="right") - 1
    if i < 0:
        raise ValueError(f"no prices on or before {day.date()}")
    day = close_raw.index[i]
    px = close_raw.iloc[i]
    traded = px.notna()
    dv = dollar_volume.iloc[max(0, i - DV_DAYS + 1): i + 1]
    out = pd.DataFrame({"price": px, "dv63": dv.mean().where(dv.notna().sum() >= min(len(dv), MIN_DV_DAYS)),
                        "days_listed": close_raw.iloc[: i + 1].notna().sum()})[traded]
    out.index.name = "ticker"
    out["cik"] = [str(ciks.get(str(t), "")).lstrip("0") for t in out.index]
    if types is not None:
        out["type"] = types.reindex(out.index).fillna("unknown")

    for c in ("shares", "equity", "net_income_ttm", "roe", "leverage", "filed"):
        out[c] = np.nan
    if facts is not None and len(facts):
        f = facts.assign(cik=facts["cik"].astype(str).str.lstrip("0"))
        last = latest_facts(f, day)
        for field in ("shares", "equity", "net_income_ttm", "roe", "leverage"):
            if field in last.index.get_level_values("field"):
                s = last.xs(field, level="field")
                out[field] = out["cik"].map(s["value"])
                if field == "shares":
                    out["filed"] = out["cik"].map(s["filed"])
        old = shares_years_ago(f, day)
        out["shares_3y_ago"] = out["cik"].map(old["value"])
        # share counts are as filed; later splits are read from the vendor's two closes (analyst/data/splits.py)
        from analyst.data import splits

        first = max(0, close_raw.index.searchsorted(day - pd.DateOffset(years=4)))
        cols = close_raw.columns.get_indexer(out.index)
        cum = splits.later(splits.steps(close_adj.iloc[first: i + 1, cols].to_numpy(),
                                        close_raw.iloc[first: i + 1, cols].to_numpy()))
        k = np.arange(len(cols))

        def to_today(filed: pd.Series) -> np.ndarray:
            """Factor that puts a share count filed on `filed` on today's basis (splits since then)."""
            fi = close_raw.index.searchsorted(pd.to_datetime(filed).fillna(day).to_numpy(), side="right") - 1 - first
            return np.exp(cum[np.clip(fi, 0, None), k])

        stale = (day - pd.to_datetime(out["filed"])).dt.days > STALE_SHARES_DAYS
        step = to_today(out["filed"])
        out["split_adjusted"] = np.abs(step - 1) > 1e-6
        out["shares"] = (out["shares"] * step).where(~stale)
        out["shares_stale"] = stale
        out["shares_3y_ago"] = out["shares_3y_ago"] * to_today(out["cik"].map(old["filed"]))
    else:
        out["shares_3y_ago"] = np.nan
        out["split_adjusted"] = False
        out["shares_stale"] = False

    out["market_cap"] = out["price"] * out["shares"]
    with np.errstate(divide="ignore", invalid="ignore"):
        out["price_to_book"] = np.where(out["equity"] > 0, out["market_cap"] / out["equity"], np.nan)
        out["share_change_3y"] = out["shares"] / out["shares_3y_ago"] - 1
    ins = insider_buying(buys, day)
    out["insider_buyers"] = out["cik"].map(ins["insider_buyers"]).fillna(0).astype(int)
    out["insider_buy_value"] = out["cik"].map(ins["insider_buy_value"]).fillna(0.0)
    out["cost_tier_pct"] = [cost_tier(v) for v in out["dv63"]]
    out.insert(0, "date", day.date().isoformat())
    return out


def in_zone(snap: pd.DataFrame, limits: dict = LIMITS) -> pd.Series:
    ok = (snap["price"] > limits["min_price"]) & snap["market_cap"].between(limits["min_cap"], limits["max_cap"]) \
        & snap["dv63"].between(limits["min_dv"], limits["max_dv"])
    if "type" in snap:
        ok &= snap["type"].isin(["stock", "unknown"])
    return ok


def tags(snap: pd.DataFrame) -> pd.Series:
    """Hints at a situation type (README step 1). Only hints: the triage read decides."""
    t = pd.DataFrame(index=snap.index)
    t["insider_cluster"] = (snap["insider_buyers"] >= 2) & (snap["insider_buy_value"] >= 100e3)
    t["below_book"] = snap["price_to_book"] < 0.8
    t["new_listing"] = snap["days_listed"] < 252  # spin-off, conversion or post-bankruptcy candidate
    t["shrinking_share_count"] = snap["share_change_3y"] < -0.05
    t["heavy_dilution"] = snap["share_change_3y"] > 0.30  # a warning, not a situation
    return t.apply(lambda r: " ".join(c for c in t.columns if r[c]), axis=1)


class _Prices:
    """Wide recent prices for the screen, with the attributes xbrl.ticker_ciks reads."""

    def __init__(self, close_raw, close, dollar_volume, settings):
        self.close_raw, self.close, self.dollar_volume, self.settings = close_raw, close, dollar_volume, settings
        self.tickers, self.dates = close.columns, close.index


def recent_prices(settings: dict, years: int = 4) -> _Prices | None:
    """The last `years` of EODHD prices under the research zone's looser rules. The project's panel
    keeps only tickers that at some point passed the main universe ($5 price, $5M a day, a year of
    history), which leaves out most small and newly listed companies: exactly the ones this screen
    is for. Returns None when the prices aren't EODHD's (synthetic data), so the panel is used."""
    import copy

    from analyst.data import eodhd
    from analyst.data.panel import _allowed_tickers

    if settings.get("source") != "eodhd" or not eodhd.price_files(settings):
        return None
    s = copy.deepcopy(settings)
    s["universe"].update({"min_price": LIMITS["min_price"], "min_dollar_volume": LIMITS["min_dv"],
                          "min_history_days": MIN_DV_DAYS})
    since = pd.Timestamp.today().normalize() - pd.DateOffset(years=years)
    long = eodhd.load_long(s, _allowed_tickers(s), since=since)
    wide = {f: long.pivot(index="date", columns="ticker", values=f).sort_index() for f in ("close", "close_raw", "volume")}
    for w in wide.values():
        w.index = pd.DatetimeIndex(w.index)
        w.columns = w.columns.astype(str)
    # adjusted close x volume: the vendor's volume is split-adjusted, so this is the documented reading
    return _Prices(wide["close_raw"], wide["close"], wide["close"] * wide["volume"], s)


def screen(day=None, settings: dict | None = None, out_dir: Path | None = None) -> Path:
    from analyst.config import load_settings
    from analyst.data import insiders, xbrl
    from analyst.data.panel import _load_assets, load_panel

    s = settings or load_settings()
    px = recent_prices(s)
    if px is None:
        panel = load_panel(s, verbose=False)
        px = _Prices(panel.close_raw if panel.close_raw is not None else panel.close, panel.close,
                     panel.dollar_volume, s)
    else:
        print(f"Recent prices: {len(px.tickers):,} tickers under the research-zone rules.")
    day = pd.Timestamp(day) if day else px.dates[-1]
    facts = xbrl.load(s)
    ciks = xbrl.ticker_ciks(px, xbrl.sec_current_map(s), insiders.load_symbols(s)) if facts is not None else {}
    if facts is None:
        print("No SEC company data yet, so no market caps. Run the XBRL fetch first (see analyst/data/xbrl.py).")
    buys = insiders.load(s)
    assets = _load_assets(s)
    types = assets.set_index("ticker")["type"] if assets is not None and "type" in assets else None
    snap = snapshot(px.close_raw, px.close, px.dollar_volume, day, ciks, facts, buys, types)
    zone = snap[in_zone(snap)].copy()
    zone["hints"] = tags(zone)
    zone = zone.sort_values(["hints", "market_cap"], ascending=[False, True])
    out = (out_dir or ROOT / "screens") / f"{zone['date'].iloc[0] if len(zone) else pd.Timestamp(day).date()}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    num = zone.select_dtypes("number").columns
    zone[num] = zone[num].round(4)
    zone.to_csv(out)
    hinted = (zone["hints"] != "").sum()
    print(f"{len(snap):,} tickers traded; {len(zone):,} in the research zone; {hinted:,} with a situation hint.")
    print(f"Written to {out}. Commit and push it so the research thread can read it.")
    return out


# --- log checks ------------------------------------------------------------------------------------
LOGS = {"picks.csv": "pick_id", "passes.csv": "pass_id", "closes.csv": "pick_id"}
REQUIRED = {"picks.csv": ["written_date", "ticker", "decision_close", "kill_criteria", "note_file"],
            "passes.csv": ["written_date", "ticker", "stage", "reason"],
            "closes.csv": ["close_date", "reason"]}


def check_logs(root: Path = ROOT, base: str | None = "origin/main") -> list[str]:
    """Problems in the logs: missing fields, repeated ids, two open picks of one ticker, and any
    row that was changed or deleted compared with `base` (the logs are append-only)."""
    problems = []
    frames = {}
    for name, key in LOGS.items():
        path = root / name
        df = pd.read_csv(path, dtype=str).fillna("")
        frames[name] = df
        for col in REQUIRED[name]:
            if col not in df:
                problems.append(f"{name}: column {col} is missing")
            else:
                for r in df.index[df[col] == ""]:
                    problems.append(f"{name} row {r + 2}: {col} is empty")
        if name != "closes.csv" and df[key].duplicated().any():
            problems.append(f"{name}: repeated {key}: {sorted(set(df[key][df[key].duplicated()]))}")
        if "stage" in df:
            bad = set(df["stage"]) - {"triage", "writeup"}
            if bad:
                problems.append(f"{name}: unknown stage {sorted(bad)} (triage or writeup)")
        if base:
            try:
                old = subprocess.run(["git", "show", f"{base}:{path.as_posix()}"], capture_output=True, text=True,
                                     check=True).stdout.splitlines()
            except (subprocess.CalledProcessError, FileNotFoundError):
                old = []
            new = path.read_text().splitlines()
            if new[: len(old)] != old:
                problems.append(f"{name}: an earlier row was changed or deleted (append-only; compare with {base})")
    picks, closes = frames["picks.csv"], frames["closes.csv"]
    if len(picks):
        open_ = picks[~picks["pick_id"].isin(closes["pick_id"]) & (picks["supersedes"] == "")]
        dup = open_["ticker"][open_["ticker"].duplicated()]
        if len(dup):
            problems.append(f"picks.csv: more than one open pick of {sorted(set(dup))}")
    return problems


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m analyst.companies")
    sub = p.add_subparsers(dest="cmd")
    sc = sub.add_parser("screen")
    sc.add_argument("--date")
    sub.add_parser("check")
    a = p.parse_args(argv)
    if a.cmd == "screen":
        screen(a.date)
    elif a.cmd == "check":
        problems = check_logs()
        print("\n".join(problems) if problems else "Pick logs look fine.")
        sys.exit(1 if problems else 0)
    else:
        p.print_help()


if __name__ == "__main__":
    main()
