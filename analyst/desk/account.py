"""The desk's paper account: it only moves by written orders, filled at the next open.

Files in runs/desk/:
    account.json   cash, holdings, the last day settled, the halt state
    equity.csv     one row per trading day: account value, cash, the split between stocks, funds and
                   the core fund, and SPY bought on day one
    holdings.csv   every holding's value at every close (append-only)
    fills.csv      every order's outcome: filled, clipped (with why), or refused (with why)
    orders/<date>.json   the agent's orders, decided after that date's close
    HALT           exists while the loss limits are tripped; only Derek removes it (`desk resume`)

How a day is settled (day t, orders decided after the close of t-1):
    1. every holding moves from the close of t-1 to the open of t;
    2. orders fill at that open: sells first, then buys with the cash there is (no borrowing);
       each side pays half the cost model's round trip for that ticker's trading volume;
    3. every holding moves from the open to the close of t; cash earns the overnight rate
       (`cash_rate`, FRED's DFF) when that series is on disk.
Holdings are kept in dollars and moved by price ratios over one day, never by share counts,
so a later split or dividend adjustment of the price history cannot change a past result.

An order is `{"ticker": "XYZ", "target_pct": 5}`: make XYZ 5% of the account (as valued at the
close the order was decided on). 0 sells it all. Tickers not named are left alone.

Limits (settings `desk`), checked by the engine, never by the agent:
    * buys only in stocks and funds that trade enough (`min_dollar_volume`), cost over $5, have
      a year of history, and are not leveraged, inverse or on the exclusions list;
    * one stock at most `max_position_pct`, one fund at most `max_fund_pct`, the core fund
      (`core`, SPY) uncapped; at most `max_positions` holdings; no borrowing;
    * changes smaller than `min_trade_pct` of the account are skipped (a full exit never is);
    * a day worse than `max_daily_loss`, or a fall of `max_drawdown` from the high, writes HALT:
      from then on only sells are accepted.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from analyst.data.panel import universe_exclusions
from analyst.factory import registry

FILL_COLUMNS = ["date", "decision_date", "ticker", "side", "dollars", "pct_of_account", "cost", "status", "note",
                "reason", "source", "by"]
EQUITY_COLUMNS = ["date", "equity", "cash", "invested", "stocks", "funds", "core", "positions", "benchmark",
                  "day_return", "benchmark_return"]
HOLDING_COLUMNS = ["date", "ticker", "kind", "value"]
NEW_YORK = ZoneInfo("America/New_York")


def folder(settings: dict) -> Path:
    p = Path(settings["runs_dir"]) / "desk" / settings["desk"].get("book", "")   # a second book keeps its own folder
    (p / "orders").mkdir(parents=True, exist_ok=True)
    return p


def halt_path(settings: dict) -> Path:
    return folder(settings) / "HALT"


def load(settings: dict) -> dict | None:
    p = folder(settings) / "account.json"
    return json.loads(p.read_text()) if p.exists() else None


def _save(settings: dict, acct: dict) -> None:
    (folder(settings) / "account.json").write_text(json.dumps(acct, indent=1, sort_keys=True))


def _append(path: Path, rows: list[dict], columns: list[str]) -> None:
    if rows:
        pd.DataFrame(rows, columns=columns).to_csv(path, mode="a", header=not path.exists(), index=False)


def read_table(settings: dict, name: str) -> pd.DataFrame:
    p = folder(settings) / f"{name}.csv"
    cols = {"fills": FILL_COLUMNS, "holdings": HOLDING_COLUMNS}.get(name, EQUITY_COLUMNS)
    return pd.read_csv(p) if p.exists() else pd.DataFrame(columns=cols)


def orders_path(settings: dict, decision_date) -> Path:
    return folder(settings) / "orders" / f"{pd.Timestamp(decision_date).date()}.json"


def load_orders(settings: dict, decision_date) -> dict | None:
    p = orders_path(settings, decision_date)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text())
    except json.JSONDecodeError as e:
        return {"error": f"the orders file is not valid JSON ({e})", "orders": []}


# --- what may be bought, and what a trade costs ---------------------------------------------

def avg_dollar_volume(panel, src: str, i: int) -> float:
    w = int(panel.settings["universe"]["dollar_volume_window"])
    v = panel.dollar_volume_of(src).iloc[max(0, i - w + 1):i + 1].mean()
    return float(v) if np.isfinite(v) else 0.0


def side_cost(settings: dict, adv: float) -> float:
    """One side of a trade as a fraction: half the cost model's round trip for this trading volume."""
    for threshold, bps in sorted(settings["costs"]["buckets"], key=lambda b: -b[0]):
        if adv >= threshold:
            return bps / 2e4
    return settings["costs"]["buckets"][-1][1] / 2e4


def tradable(settings: dict, panel, ticker: str, i: int) -> str:
    """'' when the ticker may be bought on the data through day i, else the reason it may not."""
    src = registry.resolve(settings, panel, ticker)
    if src not in panel.close.columns:
        return "not in the price data"
    a = panel.assets.loc[src]
    if a["type"] not in ("stock", "etf"):
        return f"type is {a['type']}"
    if a["leveraged"] or a["inverse"]:
        return "leveraged or inverse fund"
    if src in universe_exclusions(settings):
        return "on the exclusions list"
    c = panel.close[src].iloc[:i + 1]
    if not np.isfinite(c.iloc[-1]):
        return f"no price on {panel.dates[i].date()}"
    raw = panel.close_raw[src].iloc[i] if panel.close_raw is not None else c.iloc[-1]
    if not raw > settings["universe"]["min_price"]:
        return f"price is ${raw:.2f}, under ${settings['universe']['min_price']}"
    if int(c.notna().sum()) < settings["universe"]["min_history_days"]:
        return "less than a year of price history"
    adv = avg_dollar_volume(panel, src, i)
    if adv < settings["desk"]["min_dollar_volume"]:
        return f"thin: ${adv / 1e6:.1f}M traded a day"
    return ""


def kind(settings: dict, panel, ticker: str) -> str:
    """core (the uncapped fund), fund, or stock."""
    if ticker == settings["desk"]["core"]:
        return "core"
    src = registry.resolve(settings, panel, ticker)
    return "fund" if src in panel.assets.index and panel.assets.loc[src, "type"] == "etf" else "stock"


def cap_for(settings: dict, panel, ticker: str) -> float:
    c = settings["desk"]
    return {"core": 1.0, "fund": c["max_fund_pct"], "stock": c["max_position_pct"]}[kind(settings, panel, ticker)]


# --- checking an orders file ------------------------------------------------------------------

def open_time(day) -> datetime:
    d = pd.Timestamp(day)
    return datetime(d.year, d.month, d.day, 9, 30, tzinfo=NEW_YORK)


def too_late(decision_date, now: datetime) -> bool:
    """True once the next weekday's open has passed: orders for that night could no longer fill.
    (A market holiday makes this a day early, which only costs that one night.)"""
    nxt = pd.Timestamp(decision_date) + pd.offsets.BDay(1)
    return now >= open_time(nxt)


def file_problem(orders: dict, decision_date, fill_date) -> str:
    """Why a whole orders file is refused ('' when it is fine)."""
    if orders.get("error"):
        return orders["error"]
    if str(orders.get("decision_date")) != str(pd.Timestamp(decision_date).date()):
        return f"decision_date in the file is {orders.get('decision_date')}, not {pd.Timestamp(decision_date).date()}"
    try:
        at = datetime.fromisoformat(str(orders.get("decided_at")).replace("Z", "+00:00"))
    except ValueError:
        return "decided_at is missing or not a time"
    if at.tzinfo is None:
        return "decided_at has no time zone"
    if at >= open_time(fill_date):
        return f"written at {at.isoformat()}, not before the open it would fill at"
    if not isinstance(orders.get("orders"), list):
        return "orders is not a list"
    return ""


def check_orders(settings: dict, panel, acct: dict, orders: dict, i: int) -> list[dict]:
    """Each order against the limits, on the data through day i (the decision day).
    Returns one row per order: target (dollars), status ok | clipped | refused, and a note."""
    c = settings["desk"]
    equity = acct["equity"]
    held = acct["positions"]
    halted = halt_path(settings).exists()
    count = len(held)
    out, seen = [], set()
    for o in orders.get("orders") or []:
        row = {"ticker": str((o or {}).get("ticker", "")).strip().upper(), "status": "ok", "note": "", "target": 0.0,
               "add": False,
               "reason": str((o or {}).get("reason", ""))[:500], "source": str((o or {}).get("source", ""))[:80],
               "exit_plan": str((o or {}).get("exit_plan", ""))[:300]}
        out.append(row)
        pct = (o or {}).get("target_pct")
        if not row["ticker"] or not isinstance(pct, (int, float)) or isinstance(pct, bool) or not np.isfinite(pct) \
                or pct < 0:
            row.update(status="refused", note="needs a ticker and a target_pct of 0 or more")
            continue
        if row["ticker"] in seen:
            row.update(status="refused", note="named twice; only the first counts")
            continue
        seen.add(row["ticker"])
        current = held.get(row["ticker"], {}).get("value", 0.0)
        target = pct / 100 * equity
        if target > current:                                  # a buy or an add
            row["add"] = True
            why = "the account is halted: only sells are accepted" if halted else tradable(settings, panel,
                                                                                         row["ticker"], i)
            if why:
                row.update(status="refused", note=why, target=current)
                continue
            if row["ticker"] not in held:
                if count >= c["max_positions"]:
                    row.update(status="refused", note=f"already {c['max_positions']} holdings", target=current)
                    continue
                count += 1
            cap = cap_for(settings, panel, row["ticker"])
            if pct / 100 > cap + 1e-9:
                row.update(status="clipped", note=f"asked {pct:g}%, the cap is {cap:.0%}")
                target = max(cap * equity, current)
        row["target"] = float(target)
    return out


# --- settling ---------------------------------------------------------------------------------

def _ratio(a: float, b: float) -> float:
    return float(a / b) if np.isfinite(a) and np.isfinite(b) and b > 0 else 1.0


def start(settings: dict, panel) -> dict:
    c = settings["desk"]
    day = str(panel.dates[-1].date())
    acct = {"started": day, "start_equity": float(c["account"]), "settled_through": day, "cash": float(c["account"]),
            "equity": float(c["account"]), "peak": float(c["account"]), "benchmark": float(c["account"]),
            "positions": {}, "events": [f"{day}: account opened with ${c['account']:,.0f} in cash"]}
    _append(folder(settings) / "equity.csv",
            [{"date": day, "equity": acct["equity"], "cash": acct["cash"], "invested": 0.0, "stocks": 0.0, "funds": 0.0,
              "core": 0.0, "positions": 0, "benchmark": acct["benchmark"], "day_return": 0.0, "benchmark_return": 0.0}],
            EQUITY_COLUMNS)
    _save(settings, acct)
    return acct


def _one_day(settings: dict, panel, acct: dict, i: int) -> list[dict]:
    c = settings["desk"]
    day, prev = panel.dates[i], panel.dates[i - 1]
    fills: list[dict] = []
    orders = load_orders(settings, prev)
    checked: list[dict] = []
    by = ""
    if orders is not None:
        by = str(orders.get("by", ""))[:60]
        problem = file_problem(orders, prev, day)
        if problem:
            acct["events"].append(f"{day.date()}: orders of {prev.date()} refused: {problem}")
            fills.append({"ticker": "*", "side": "none", "dollars": 0.0, "cost": 0.0, "status": "refused", "note": problem})
        else:
            checked = check_orders(settings, panel, acct, orders, i - 1)
    names = list(dict.fromkeys(list(acct["positions"]) + [r["ticker"] for r in checked] + [c["benchmark"]]))
    src = {t: registry.resolve(settings, panel, t) for t in names}
    cols = [s for s in dict.fromkeys(src.values()) if s in panel.close.columns]
    close = panel.close[cols].iloc[[i - 1, i]]
    opens = panel.open[cols].iloc[i]

    def px(t):
        s = src[t]
        if s not in cols:
            return np.nan, np.nan, np.nan
        return float(close[s].iloc[0]), float(opens[s]), float(close[s].iloc[1])

    equity_ref = acct["equity"]
    pos = acct["positions"]
    # 1. to the open
    for t, p in pos.items():
        c0, o1, _ = px(t)
        r = _ratio(o1, c0)
        p["value"] *= r
        p["index"] *= r
    # 2. orders at the open: sells, then buys with the cash there is
    buys = []
    for r in checked:
        t = r["ticker"]
        base = {"ticker": t, "reason": r["reason"], "source": r["source"]}
        if r["status"] == "refused":
            fills.append({**base, "side": "none", "dollars": 0.0, "cost": 0.0, "status": "refused", "note": r["note"]})
            continue
        c0, o1, _ = px(t)
        current = pos.get(t, {}).get("value", 0.0)
        change = r["target"] - current
        if r["target"] == 0 and current == 0:
            fills.append({**base, "side": "none", "dollars": 0.0, "cost": 0.0, "status": "ok", "note": "not held"})
            continue
        if not np.isfinite(o1):
            fills.append({**base, "side": "none", "dollars": 0.0, "cost": 0.0, "status": "refused",
                          "note": f"no price at the open of {day.date()}"})
            continue
        if abs(change) < c["min_trade_pct"] * equity_ref and not (r["target"] == 0 and current > 0):
            if t in pos and r["reason"]:
                pos[t]["last_note"] = r["reason"]
            fills.append({**base, "side": "none", "dollars": 0.0, "cost": 0.0, "status": "ok",
                          "note": "already at the target (change under the minimum trade)"})
            continue
        if change > 0 and not r["add"]:                      # asked to trim, and the open is already below the target
            fills.append({**base, "side": "none", "dollars": 0.0, "cost": 0.0, "status": "ok",
                          "note": "asked to reduce, and the open was already under the target"})
            continue
        fee = side_cost(settings, avg_dollar_volume(panel, src[t], i - 1))
        if change < 0:
            amount = -change
            acct["cash"] += amount * (1 - fee)
            pos[t]["value"] -= amount
            pos[t]["paid"] -= amount * (1 - fee)
            note = r["note"]
            if r["target"] == 0:
                gain = -pos[t]["paid"]
                note = (note + "; " if note else "") + f"closed: {pos[t]['index'] - 1:+.1%} since {pos[t]['since']}, " \
                                                          f"${gain:+,.0f} after costs"
                del pos[t]
            fills.append({**base, "side": "sell", "dollars": amount, "cost": amount * fee, "status": r["status"],
                          "note": note})
        else:
            buys.append((r, change, fee))
    need = sum(a * (1 + f) for _, a, f in buys)
    scale = min(1.0, max(acct["cash"], 0.0) / need) if need > 0 else 1.0
    for r, amount, fee in buys:
        t = r["ticker"]
        amount *= scale
        note, status = r["note"], r["status"]
        if scale < 1:
            status = "clipped"
            note = (note + "; " if note else "") + f"only {scale:.0%} filled: not enough cash for all buys"
        if amount < 1:
            fills.append({"ticker": t, "reason": r["reason"], "source": r["source"], "side": "none", "dollars": 0.0,
                          "cost": 0.0, "status": "refused", "note": "no cash to buy with"})
            continue
        acct["cash"] -= amount * (1 + fee)
        p = pos.setdefault(t, {"value": 0.0, "paid": 0.0, "index": 1.0, "since": str(day.date())})
        p["value"] += amount
        p["paid"] += amount * (1 + fee)
        p.update(reason=r["reason"], source=r["source"], exit_plan=r["exit_plan"])
        fills.append({"ticker": t, "reason": r["reason"], "source": r["source"], "side": "buy", "dollars": amount,
                      "cost": amount * fee, "status": status, "note": note})
    # 3. to the close
    gone_after = int(settings["delisting"]["gone_after"])
    for t in list(pos):
        p = pos[t]
        c0, o1, c1 = px(t)
        r = _ratio(c1, o1) if np.isfinite(o1) else _ratio(c1, c0)
        p["value"] *= r
        p["index"] *= r
        p["missing"] = 0 if np.isfinite(c1) else p.get("missing", 0) + 1
        if p["missing"] >= gone_after:                      # stopped trading: out at the carried value, cut if it left in distress
            s = src[t]
            distress = s in panel.delisting.index and bool(panel.delisting.loc[s, "distress"])
            worth = p["value"] * (1 - float(settings["delisting"]["penalty"]) if distress else 1.0)
            acct["cash"] += worth
            fills.append({"ticker": t, "side": "sell", "dollars": worth, "cost": 0.0, "status": "ok", "reason": "",
                          "source": "engine", "note": f"stopped trading {gone_after} days ago; closed"
                                                      + (" at half value (left in distress)" if distress else "")})
            del pos[t]
    if c.get("cash_rate") and panel.macro is not None and c["cash_rate"] in panel.macro.columns:
        rate = panel.macro[c["cash_rate"]].ffill().reindex([prev]).iloc[0]
        if np.isfinite(rate):
            acct["cash"] *= 1 + float(rate) / 100 / 252
    b0, _, b1 = px(c["benchmark"])
    bench_ret = _ratio(b1, b0) - 1
    acct["benchmark"] *= 1 + bench_ret
    held = [{"date": str(day.date()), "ticker": t, "kind": kind(settings, panel, t), "value": round(p["value"], 2)}
            for t, p in pos.items()]
    split = {k: sum(h["value"] for h in held if h["kind"] == k) for k in ("stock", "fund", "core")}
    invested = sum(p["value"] for p in pos.values())
    equity = acct["cash"] + invested
    day_ret = equity / equity_ref - 1
    acct.update(equity=float(equity), peak=float(max(acct["peak"], equity)), settled_through=str(day.date()))
    for f in fills:
        f.update(date=str(day.date()), decision_date=str(prev.date()), by=by,
                 pct_of_account=round(100 * f["dollars"] / equity_ref, 2))
    _append(folder(settings) / "fills.csv", fills, FILL_COLUMNS)
    _append(folder(settings) / "equity.csv",
            [{"date": str(day.date()), "equity": round(equity, 2), "cash": round(acct["cash"], 2),
              "invested": round(invested, 2), "stocks": round(split["stock"], 2), "funds": round(split["fund"], 2),
              "core": round(split["core"], 2), "positions": len(pos), "benchmark": round(acct["benchmark"], 2),
              "day_return": round(day_ret, 6), "benchmark_return": round(bench_ret, 6)}], EQUITY_COLUMNS)
    _append(folder(settings) / "holdings.csv", held, HOLDING_COLUMNS)
    why = ""
    if day_ret < -c["max_daily_loss"]:
        why = f"{day.date()}: the account lost {-day_ret:.1%} in one day (limit {c['max_daily_loss']:.0%})"
    elif equity / acct["peak"] - 1 < -c["max_drawdown"]:
        why = f"{day.date()}: the account is {1 - equity / acct['peak']:.1%} below its high (limit {c['max_drawdown']:.0%})"
    if why and not halt_path(settings).exists():
        halt_path(settings).write_text(why + "\nOnly sells are accepted until Derek runs: python -m analyst desk resume\n")
        acct["events"].append("HALT " + why)
    return fills


def settle(settings: dict, panel) -> dict:
    """Bring the account up to the panel's last day, one trading day at a time. Safe to run twice."""
    acct = load(settings)
    if acct is None:
        return {"account": start(settings, panel), "days": 0, "fills": [], "new": True}
    dates = panel.dates
    s = dates.get_indexer([pd.Timestamp(acct["settled_through"])])[0]
    if s < 0:
        raise SystemExit(f"The desk was settled through {acct['settled_through']}, which is not a day in the price data.")
    fills = []
    for i in range(s + 1, len(dates)):
        fills = _one_day(settings, panel, acct, i)
        _save(settings, acct)                                # after every day, so a crash loses nothing
    return {"account": acct, "days": len(dates) - 1 - s, "fills": fills, "new": False}


def resume(settings: dict) -> str:
    """Derek clears a halt. The high-water mark restarts from today's value."""
    acct = load(settings)
    if acct is None or not halt_path(settings).exists():
        return "The desk is not halted."
    why = halt_path(settings).read_text().splitlines()[0]
    halt_path(settings).unlink()
    acct["peak"] = acct["equity"]
    acct["events"].append(f"{acct['settled_through']}: halt cleared by hand ({why})")
    _save(settings, acct)
    return f"Halt cleared. It was: {why}"
