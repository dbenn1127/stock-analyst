"""The candidates book: what the system found, held with no judgment.

This is the testing lead's second yardstick for the desk's record (testing/LEDGER.md, "paper
desk, record D1"). It answers one question the SPY line can't: did the agent's choosing add
anything to the list it was handed? The book is a second paper account run by the same engine
with the same prices and costs:

    * every 21st trading day from the start it is set to equal weights in every stock candidate
      in that night's packet that passes the engine's buy filter (names that are there only
      because the agent asked to look them up don't count);
    * between resets, a name that drops out of the packet or fails the filter is sold at the
      next open and the money goes into SPY; new names wait for the next reset;
    * no candidates means SPY;
    * no position caps, no minimum trade, no loss halt.

If the machine was off on a reset day, the reset happens on the next night it runs, and the
following one stays on the original 21-day grid. Its files are in runs/desk/candidates_book/,
laid out like the desk's own (equity.csv is its daily value).
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone

from analyst.desk import account, agent

NAME = "candidates_book"
RESET_EVERY = 21


def book_settings(settings: dict) -> dict:
    b = copy.deepcopy(settings)
    b["desk"].update(book=NAME, max_position_pct=1.0, max_fund_pct=1.0, max_positions=10 ** 9, min_trade_pct=0.0,
                     max_daily_loss=10.0, max_drawdown=10.0)
    return b


def eligible(packet: dict) -> list[str]:
    return sorted(c["ticker"] for c in packet["candidates"] if c.get("eligible_stock"))


def nightly(settings: dict, panel, packet: dict, now: datetime | None = None) -> dict:
    """Settle the book through tonight and write its orders for the next open from tonight's packet."""
    b = book_settings(settings)
    acct = account.settle(b, panel)["account"]
    day = packet["date"]
    now = now or datetime.now(timezone.utc)
    if account.orders_path(b, day).exists() or account.too_late(day, now):
        return acct                                           # a late run places nothing, and a reset waits a night
    names = eligible(packet)
    core = b["desk"]["core"]
    held, equity = acct["positions"], acct["equity"]
    days = len(account.read_table(b, "equity")) - 1
    gone = [t for t in held if t != core and t not in names]
    orders = [{"ticker": t, "target_pct": 0, "reason": "no longer an eligible candidate"} for t in gone]
    if days >= acct.get("next_reset", 0):
        view = f"Reset: equal weights in {len(names)} eligible stock candidate(s)" if names else \
            f"Reset: no eligible stock candidates, all in {core}"
        orders += [{"ticker": t, "target_pct": 100 / len(names), "reason": "equal weight at the reset"} for t in names]
        orders.append({"ticker": core, "target_pct": 0 if names else 100, "reason": "reset"})
        acct["next_reset"] = (days // RESET_EVERY + 1) * RESET_EVERY
        account._save(b, acct)
    else:
        idle = acct["cash"] + sum(held[t]["value"] for t in gone)
        if not gone and acct["cash"] <= 0.001 * equity:
            return acct                                       # nothing left the list and no cash to sweep
        view = f"{len(gone)} name(s) left the candidate list; the money goes into {core}"
        orders.append({"ticker": core, "target_pct": 100 * (held.get(core, {}).get("value", 0.0) + idle) / equity,
                       "reason": "money from names that left the list"})
    agent.write_orders(b, day, {"view": view, "orders": orders}, by="engine: candidates book",
                       extra={"packet": packet["sha"], "eligible": names}, now=now)
    return acct
