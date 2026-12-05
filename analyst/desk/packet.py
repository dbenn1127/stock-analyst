"""Tonight's packet: everything the agent is given to decide tomorrow's orders.

Every number in it is computed here from the price data and the account's own files. The agent
is told to use only these numbers. A ticker it wants figures for but doesn't see can be asked
for (`lookups` in its orders file) and shows up in the next packet.

Candidates come from what the rest of the system already produces:
    ideas       open company-research picks (research/companies/picks.csv), with their written
                bear/base/bull values and kill criteria
    feeds       any CSV in runs/desk/candidates/ with columns ticker, source, note (and an
                optional date: only rows for tonight are used). This is how another part of the
                system (the stock model's nightly ranking, the news scores) hands names over.
    factory     strategies that passed all four gates, with tonight's target weights
    funds       the broad and sector funds from the factory's registry list
    lookups     tickers the agent asked about last night
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from analyst.desk import account
from analyst.factory import registry

HORIZONS = (("1d", 1), ("5d", 5), ("21d", 21), ("63d", 63), ("252d", 252))


def stats(settings: dict, panel, ticker: str, i: int) -> dict:
    """One ticker's figures on the data through day i."""
    src = registry.resolve(settings, panel, ticker)
    row = {"ticker": ticker}
    if src not in panel.close.columns:
        row["can_buy"] = "no: not in the price data"
        return row
    a = panel.assets.loc[src]
    c = panel.close[src].iloc[max(0, i - 260):i + 1]
    last = float(c.iloc[-1])
    raw = float(panel.close_raw[src].iloc[i]) if panel.close_raw is not None else last
    row.update(name=str(a["name"])[:40], type=str(a["type"]), sector=str(a.get("sector") or ""), price=round(raw, 2))
    for label, n in HORIZONS:
        if len(c) > n and np.isfinite(c.iloc[-1 - n]) and np.isfinite(last):
            row[f"ret_{label}"] = round(float(last / c.iloc[-1 - n] - 1), 4)
    r = np.log(c).diff().iloc[-20:]
    if r.notna().sum() >= 15:
        row["vol_yearly"] = round(float(r.std() * np.sqrt(252)), 3)
    year = c.iloc[-252:]
    if year.notna().sum() >= 200 and np.isfinite(last):
        row["below_52w_high"] = round(float(last / year.max() - 1), 4)
        row["above_200d_avg"] = bool(last > c.iloc[-200:].mean())
    row["dollar_volume_m"] = round(account.avg_dollar_volume(panel, src, i) / 1e6, 1)
    why = account.tradable(settings, panel, ticker, i)
    row["can_buy"] = "yes" if not why else f"no: {why}"
    return row


def _ideas(settings: dict) -> list[dict]:
    root = Path(settings["root"]) / "research" / "companies"
    if not (root / "picks.csv").exists():
        return []
    picks = pd.read_csv(root / "picks.csv", dtype=str).fillna("")
    closed = set(pd.read_csv(root / "closes.csv", dtype=str)["pick_id"]) if (root / "closes.csv").exists() else set()
    replaced = set(picks["supersedes"]) if "supersedes" in picks else set()
    out = []
    for _, p in picks.iterrows():
        if p["pick_id"] in closed or p["pick_id"] in replaced:
            continue
        out.append({"ticker": p["ticker"].upper(), "source": f"idea {p['pick_id']}",
                    "note": f"{p.get('situation', '')}. Written {p.get('written_date', '')} at ${p.get('decision_close', '')}; "
                            f"value in {p.get('horizon_months', '')} months: bear ${p.get('bear_value', '')}, base "
                            f"${p.get('base_value', '')}, bull ${p.get('bull_value', '')}. Drop if: "
                            f"{p.get('kill_criteria', '')}. Thesis: research/companies/{p.get('note_file', '')}"})
    return out


def _feeds(settings: dict, day: pd.Timestamp) -> list[dict]:
    out = []
    for path in sorted((account.folder(settings) / "candidates").glob("*.csv")):
        try:
            df = pd.read_csv(path, dtype=str).fillna("")
        except Exception as e:                                # a broken feed must not stop the night
            out.append({"ticker": "", "source": path.stem, "note": f"feed could not be read: {e}"})
            continue
        if "ticker" not in df:
            continue
        if "date" in df:
            df = df[df["date"] == str(day.date())]
        for _, r in df.head(50).iterrows():
            out.append({"ticker": r["ticker"].upper(), "source": r.get("source", "") or path.stem,
                        "note": str(r.get("note", ""))[:300]})
    return out


def _factory(settings: dict, day: pd.Timestamp) -> list[dict]:
    folder = Path(settings["runs_dir"]) / "factory" / "paper"
    out = []
    for path in sorted(folder.glob("*.csv")) if folder.exists() else []:
        log = pd.read_csv(path)
        tonight = log[log["date"] == str(day.date())]
        for _, r in tonight.iterrows():
            out.append({"ticker": str(r["ticker"]), "source": f"factory {path.stem}",
                        "note": f"passed all four gates; stage {r['stage']}; tonight's target weight "
                                f"{float(r['target_weight']):.0%} of its sleeve"})
    return out


def performance(equity: pd.DataFrame) -> dict:
    if equity.empty:
        return {}
    e, b = equity["equity"].to_numpy(float), equity["benchmark"].to_numpy(float)
    out = {"days": len(e) - 1, "since_start": float(e[-1] / e[0] - 1), "benchmark_since_start": float(b[-1] / b[0] - 1),
           "below_high": float(e[-1] / e.max() - 1)}
    for label, n in (("5d", 5), ("21d", 21)):
        if len(e) > n:
            out[label] = float(e[-1] / e[-1 - n] - 1)
            out[f"benchmark_{label}"] = float(b[-1] / b[-1 - n] - 1)
    return out


def recent_notes(settings: dict, keep: int) -> list[dict]:
    files = sorted((account.folder(settings) / "orders").glob("*.json"))[-keep:] if keep else []
    out = []
    for f in files:
        try:
            o = json.loads(f.read_text())
        except json.JSONDecodeError:
            continue
        out.append({"date": f.stem, "by": o.get("by", ""), "view": str(o.get("view", ""))[:1500],
                    "watch": str(o.get("watch", ""))[:800]})
    return out


def build(settings: dict, panel) -> dict:
    """Write runs/desk/packet.json and packet.md for the panel's last day. The account must be settled first."""
    c = settings["desk"]
    acct = account.load(settings)
    i = len(panel.dates) - 1
    day = panel.dates[i]
    if acct is None or acct["settled_through"] != str(day.date()):
        raise SystemExit("Settle the desk first: python -m analyst desk nightly")
    equity = account.read_table(settings, "equity")
    fills = account.read_table(settings, "fills")
    last_fills = fills[fills["date"] == str(day.date())].fillna("").to_dict("records")

    holdings = []
    for t, p in sorted(acct["positions"].items(), key=lambda kv: -kv[1]["value"]):
        holdings.append({**stats(settings, panel, t, i), "pct_of_account": round(100 * p["value"] / acct["equity"], 2),
                         "value": round(p["value"]), "since": p["since"], "return_since_entry": round(p["index"] - 1, 4),
                         "gain_after_costs": round(p["value"] - p["paid"]), "source": p.get("source", ""),
                         "reason": p.get("reason", ""), "exit_plan": p.get("exit_plan", ""),
                         "last_note": p.get("last_note", "")})
    last = account.load_orders(settings, panel.dates[i - 1]) if i > 0 else None
    asked = [str(t).strip().upper() for t in ((last or {}).get("lookups") or [])][:20]
    cands = _ideas(settings) + _feeds(settings, day) + _factory(settings, day) \
        + [{"ticker": t, "source": "lookup", "note": "you asked for this last night"} for t in asked]
    merged: dict[str, dict] = {}
    for x in cands:
        if not x["ticker"]:
            continue
        m = merged.setdefault(x["ticker"], {"ticker": x["ticker"], "sources": [], "notes": []})
        m["sources"].append(x["source"])
        m["notes"].append(x["note"])
    candidates = []
    for t, m in merged.items():
        row = {**stats(settings, panel, t, i), "sources": m["sources"], "notes": m["notes"]}
        row["lookup_only"] = set(m["sources"]) == {"lookup"}        # there only because the agent asked
        # what the system found without the agent, and could be bought tonight (the candidates book
        # and the testing lead's pick measure use exactly this set)
        row["eligible_stock"] = row.get("type") == "stock" and row["can_buy"] == "yes" and not row["lookup_only"]
        candidates.append(row)
    funds = [stats(settings, panel, t, i) for t in settings["factory"]["registry_tickers"]]
    macro = {}
    if panel.macro is not None and len(panel.macro.columns):
        m = panel.macro.ffill()
        for col in m.columns:
            now = m[col].iloc[i]
            if np.isfinite(now):
                then = m[col].iloc[max(0, i - 21)]
                macro[col] = {"now": round(float(now), 4), "change_21d": round(float(now - then), 4)}
    packet = {
        "date": str(day.date()),
        "account": {"value": round(acct["equity"], 2), "cash": round(acct["cash"], 2),
                    "cash_pct": round(100 * acct["cash"] / acct["equity"], 2), "started": acct["started"],
                    "start_value": acct["start_equity"], "holdings": len(acct["positions"]),
                    "halted": account.halt_path(settings).read_text().strip() if account.halt_path(settings).exists() else ""},
        "performance": performance(equity),
        "holdings": holdings,
        "todays_fills": last_fills,
        "candidates": candidates,
        "funds": funds,
        "macro": macro,
        "limits": {k: c[k] for k in ("core", "benchmark", "max_position_pct", "max_fund_pct", "max_positions",
                                     "min_trade_pct", "min_dollar_volume", "max_daily_loss", "max_drawdown")},
        "your_recent_notes": recent_notes(settings, int(c["notes_kept"])),
    }
    text = json.dumps(packet, indent=1, sort_keys=True, default=str)
    packet["sha"] = hashlib.sha256(text.encode()).hexdigest()[:16]
    folder = account.folder(settings)
    (folder / "packet.json").write_text(json.dumps(packet, indent=1, sort_keys=True, default=str))
    (folder / "packet.md").write_text(markdown(packet))
    # a dated copy that is never overwritten: what was known, and what could be bought, on each night
    (folder / "packets").mkdir(exist_ok=True)
    dated = folder / "packets" / f"{packet['date']}.json"
    if dated.exists() and json.loads(dated.read_text()).get("sha") != packet["sha"]:
        dated = folder / "packets" / f"{packet['date']}-{packet['sha']}.json"   # a rerun that saw something else
    if not dated.exists():
        dated.write_text(json.dumps(packet, indent=1, sort_keys=True, default=str))
    return packet


# --- the same packet as a page to read ---------------------------------------------------------

def _pct(x, digits=1) -> str:
    return "" if x is None or x == "" else f"{100 * float(x):+.{digits}f}%"


def _table(rows: list[dict], columns: list[tuple[str, str]]) -> str:
    if not rows:
        return "_none_\n"
    head = "| " + " | ".join(h for h, _ in columns) + " |\n|" + "---|" * len(columns) + "\n"
    body = ""
    for r in rows:
        cells = []
        for _, key in columns:
            v = r.get(key, "")
            if key.startswith("ret_") or key in ("below_52w_high", "return_since_entry"):
                v = _pct(v)
            elif key == "vol_yearly":
                v = "" if v == "" else f"{100 * float(v):.0f}%"
            elif isinstance(v, bool):
                v = "yes" if v else "no"
            elif isinstance(v, list):
                v = "; ".join(str(x) for x in v)
            cells.append(str(v).replace("|", "/").replace("\n", " "))
        body += "| " + " | ".join(cells) + " |\n"
    return head + body


PRICE_COLUMNS = [("1d", "ret_1d"), ("5d", "ret_5d"), ("21d", "ret_21d"), ("63d", "ret_63d"), ("252d", "ret_252d"),
                 ("vs 52w high", "below_52w_high"), ("above 200d avg", "above_200d_avg"), ("yearly vol", "vol_yearly")]


def markdown(p: dict) -> str:
    a, perf, lim = p["account"], p["performance"], p["limits"]
    out = [f"# Desk packet for the close of {p['date']} (id {p['sha']})\n"]
    if a["halted"]:
        out.append(f"**HALTED: {a['halted'].splitlines()[0]}** Only sells are accepted.\n")
    out.append(f"Account ${a['value']:,.0f}, cash ${a['cash']:,.0f} ({a['cash_pct']:.1f}%), {a['holdings']} holdings. "
               f"Started {a['started']} with ${a['start_value']:,.0f}.")
    if perf:
        line = f"Since the start ({perf['days']} trading days): account {_pct(perf['since_start'], 2)}, " \
               f"{lim['benchmark']} {_pct(perf['benchmark_since_start'], 2)}"
        for label in ("5d", "21d"):
            if label in perf:
                line += f"; last {label}: {_pct(perf[label], 2)} vs {_pct(perf['benchmark_' + label], 2)}"
        out.append(line + f". Below the account's high: {_pct(perf['below_high'], 2)}.\n")
    out.append("## Holdings\n")
    out.append(_table(p["holdings"], [("ticker", "ticker"), ("name", "name"), ("% of account", "pct_of_account"),
                                      ("since", "since"), ("return since entry", "return_since_entry"),
                                      ("gain after costs $", "gain_after_costs")] + PRICE_COLUMNS
                      + [("source", "source"), ("why bought", "reason"), ("exit plan", "exit_plan")]))
    out.append("## What happened to last night's orders\n")
    out.append(_table(p["todays_fills"], [("ticker", "ticker"), ("side", "side"), ("dollars", "dollars"),
                                          ("% of account", "pct_of_account"), ("cost $", "cost"), ("status", "status"),
                                          ("note", "note")]))
    out.append("## Candidates\n")
    out.append(_table(p["candidates"], [("ticker", "ticker"), ("name", "name"), ("sector", "sector"), ("price", "price"),
                                        ("can buy", "can_buy"), ("$M a day", "dollar_volume_m")] + PRICE_COLUMNS
                      + [("from", "sources")]))
    for cnd in p["candidates"]:
        for src, note in zip(cnd["sources"], cnd["notes"]):
            if note:
                out.append(f"- **{cnd['ticker']}** ({src}): {note}")
    out.append("\n## Funds\n")
    out.append(_table(p["funds"], [("ticker", "ticker"), ("name", "name"), ("price", "price"), ("can buy", "can_buy")]
                      + PRICE_COLUMNS))
    if p["macro"]:
        out.append("## Macro series (latest, and change over 21 trading days)\n")
        out.append(", ".join(f"{k} {v['now']:g} ({v['change_21d']:+g})" for k, v in p["macro"].items()) + "\n")
    out.append("## Limits the engine enforces\n")
    out.append(f"One stock at most {lim['max_position_pct']:.0%} of the account, one fund at most {lim['max_fund_pct']:.0%} "
               f"({lim['core']} has no cap), at most {lim['max_positions']} holdings, no borrowing, no leveraged or "
               f"inverse funds. Buys need ${lim['min_dollar_volume'] / 1e6:.0f}M traded a day, a price over $5 and a year "
               f"of history. Changes under {lim['min_trade_pct']:.1%} of the account are skipped. A day worse than "
               f"-{lim['max_daily_loss']:.0%} or a fall of {lim['max_drawdown']:.0%} from the high halts new buys.\n")
    if p["your_recent_notes"]:
        out.append("## Your notes from earlier nights\n")
        for n in p["your_recent_notes"]:
            out.append(f"- **{n['date']}** ({n['by']}): {n['view']}" + (f" Watching: {n['watch']}" if n["watch"] else ""))
    return "\n".join(out) + "\n"
