"""The desk's nightly note for Derek (runs/desk/note.md): what the account did today, what was
filled at the open and why, and what the agent has written for tomorrow's open."""
from __future__ import annotations

from analyst.desk import account


def _pct(x: float, digits: int = 2) -> str:
    return f"{100 * x:+.{digits}f}%"


def _fills(rows: list[dict]) -> list[str]:
    out = []
    for f in rows:
        why = f" Why: {f['reason']}" if f.get("reason") else ""
        note = f" ({f['note']})" if f.get("note") else ""
        if f["status"] == "refused":
            who = "The whole orders file" if f["ticker"] == "*" else f["ticker"]
            out.append(f"- Refused, {who}: {f['note']}")
        elif f["side"] == "none":
            out.append(f"- {f['ticker']}: no trade{note}")
        else:
            verb = "Bought" if f["side"] == "buy" else "Sold"
            out.append(f"- {verb} ${float(f['dollars']):,.0f} of {f['ticker']} ({float(f['pct_of_account']):.1f}% of the "
                       f"account, cost ${float(f['cost']):,.0f}){note}.{why}")
    return out


def write(settings: dict, packet: dict, settled: dict) -> str:
    c = settings["desk"]
    a, perf = packet["account"], packet["performance"]
    lines = [f"# Paper desk, {packet['date']}", ""]
    if settled.get("new"):
        lines.append(f"The paper account opened today with ${a['value']:,.0f} in cash. Nothing is held yet.")
    else:
        eq = account.read_table(settings, "equity").iloc[-1]
        lines.append(f"Account ${a['value']:,.0f}: today {_pct(eq['day_return'])} ({c['benchmark']} "
                     f"{_pct(eq['benchmark_return'])}); since {a['started']} {_pct(perf['since_start'])} "
                     f"({c['benchmark']} {_pct(perf['benchmark_since_start'])}). Cash {a['cash_pct']:.1f}%, "
                     f"{a['holdings']} holdings.")
        if settled.get("days", 0) > 1:
            lines.append(f"({settled['days']} trading days were settled in this run.)")
    from analyst.desk import book

    bk = account.read_table(book.book_settings(settings), "equity")
    if len(bk) > 1:
        lines.append(f"For comparison, the same candidates held with no judgment (the candidates book): "
                     f"{_pct(bk['equity'].iloc[-1] / bk['equity'].iloc[0] - 1)} since the start.")
    if a["halted"]:
        lines += ["", f"**HALTED.** {a['halted'].splitlines()[0]}. Only sells are accepted until you run "
                      "`python -m analyst desk resume`."]
    lines += ["", "## Filled at today's open", ""]
    lines += _fills(packet["todays_fills"]) or ["Nothing was traded today."]
    lines += ["", "## Written tonight for the next open", ""]
    orders = account.load_orders(settings, packet["date"])
    if orders is None:
        lines.append("No orders are written yet. With none, the account holds what it has.")
    else:
        lines.append(f"By {orders.get('by', 'unknown')}. {orders.get('view', '')}")
        lines.append("")
        for o in orders.get("orders") or []:
            lines.append(f"- {o.get('ticker')} to {o.get('target_pct')}% of the account: {o.get('reason', '')} "
                         f"Sell if: {o.get('exit_plan', '')}")
        if not orders.get("orders"):
            lines.append("No trades.")
        if orders.get("usage"):
            lines.append(f"\nThis decision cost ${orders['usage'].get('usd', 0):.2f}.")
    lines += ["", "## Holdings", ""]
    if packet["holdings"]:
        lines += ["| Ticker | % of account | Since | Return since entry | Why |", "|---|---|---|---|---|"]
        for h in packet["holdings"]:
            lines.append(f"| {h['ticker']} | {h['pct_of_account']:.1f}% | {h['since']} | "
                         f"{_pct(h['return_since_entry'], 1)} | {str(h.get('reason', '')).replace('|', '/')} |")
    else:
        lines.append("None.")
    text = "\n".join(lines) + "\n"
    (account.folder(settings) / "note.md").write_text(text)
    return text


def status(settings: dict, acct: dict) -> str:
    c = settings["desk"]
    lines = [f"Paper desk, settled through {acct['settled_through']}: ${acct['equity']:,.0f} "
             f"({_pct(acct['equity'] / acct['start_equity'] - 1)} since {acct['started']}; {c['benchmark']} "
             f"{_pct(acct['benchmark'] / acct['start_equity'] - 1)}), cash ${acct['cash']:,.0f}."]
    for t, p in sorted(acct["positions"].items(), key=lambda kv: -kv[1]["value"]):
        lines.append(f"  {t:8s} ${p['value']:>10,.0f}  {100 * p['value'] / acct['equity']:5.1f}%  since {p['since']}  "
                     f"{_pct(p['index'] - 1, 1)}")
    lines.append("Halt: " + (account.halt_path(settings).read_text().splitlines()[0]
                             if account.halt_path(settings).exists() else "off"))
    orders = account.load_orders(settings, acct["settled_through"])
    lines.append(f"Orders for the next open: {len(orders.get('orders') or [])} written by {orders.get('by')}"
                 if orders else "Orders for the next open: none written")
    return "\n".join(lines)
