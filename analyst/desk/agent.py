"""The agent's nightly decision, made by Claude through the API.

    python -m analyst desk decide                          # cost estimate only; nothing is sent
    python -m analyst desk decide --submit --max-usd 0.75  # send it (Derek approves the spend)

One request a night: the standing instructions (config/desk/instructions.md) and tonight's
packet go in, the orders come back as JSON in a fixed shape, and they are written once to
runs/desk/orders/<date>.json with the model, the packet id and what the call cost. An orders
file is never overwritten. If the call fails or is refused, nothing is written and the account
simply holds.

Keys: the Anthropic key comes from ~/.bashrc (ANTHROPIC_API_KEY) or `ant auth login`. It is
never written to a project file.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from analyst.desk import account

# $ per million tokens, input and output (https://platform.claude.com/docs/en/about-claude/pricing)
PRICE = {"claude-opus-5-5": (4.00, 20.00), "claude-sonnet-5-5": (2.00, 10.00), "claude-haiku-5-5": (0.10, 0.50),
         "claude-fable-5-2": (8.00, 40.00)}
EXPECTED_OUTPUT_TOKENS = 8000        # thinking plus the answer, for the estimate only

SCHEMA = {
    "type": "object",
    "properties": {
        "view": {"type": "string", "description": "What you see and what you are doing about it, in plain words "
                                                  "for Derek, under 150 words."},
        "orders": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "target_pct": {"type": "number", "description": "Percent of the account this holding should be "
                                                                "after the next open. 0 sells it all."},
                "reason": {"type": "string", "description": "Why, in one or two plain sentences."},
                "source": {"type": "string", "description": "Where the name came from in the packet."},
                "exit_plan": {"type": "string", "description": "What would make you sell."},
            },
            "required": ["ticker", "target_pct", "reason", "source", "exit_plan"],
            "additionalProperties": False}},
        "lookups": {"type": "array", "items": {"type": "string"},
                    "description": "Up to 20 tickers you want figures for in tomorrow's packet."},
        "watch": {"type": "string", "description": "What you are waiting to see before acting, for your own "
                                                   "note tomorrow night."},
    },
    "required": ["view", "orders", "lookups", "watch"],
    "additionalProperties": False,
}


def instructions(settings: dict) -> str:
    return (Path(settings["root"]) / "config" / "desk" / "instructions.md").read_text()


def estimate(model: str, text: str) -> tuple[int, float]:
    tokens = int(len(text) / 3.2)
    price_in, price_out = PRICE.get(model, PRICE["claude-opus-5-5"])
    return tokens, (tokens * price_in + EXPECTED_OUTPUT_TOKENS * price_out) / 1e6


def write_orders(settings: dict, decision_date: str, answer: dict, by: str, extra: dict | None = None,
                 now: datetime | None = None) -> Path:
    """Write the night's orders once. Used by the API agent and by anyone else placing orders by hand."""
    path = account.orders_path(settings, decision_date)
    if path.exists():
        raise SystemExit(f"Orders for {decision_date} are already written ({path}); orders are never edited.")
    now = now or datetime.now(timezone.utc)
    doc = {"decision_date": str(pd.Timestamp(decision_date).date()), "decided_at": now.isoformat(), "by": by,
           "view": answer.get("view", ""), "orders": answer.get("orders") or [],
           "lookups": answer.get("lookups") or [], "watch": answer.get("watch", ""), **(extra or {})}
    path.write_text(json.dumps(doc, indent=1))
    return path


def decide(settings: dict, max_usd: float | None = None, client=None, now: datetime | None = None) -> dict | None:
    c = settings["desk"]
    folder = account.folder(settings)
    if not (folder / "packet.json").exists():
        raise SystemExit("No packet yet. Run: python -m analyst desk nightly")
    packet = json.loads((folder / "packet.json").read_text())
    day = packet["date"]
    if account.orders_path(settings, day).exists():
        print(f"Orders for {day} are already written; nothing to do.")
        return None
    now = now or datetime.now(timezone.utc)
    if account.too_late(day, now):
        print(f"The open after {day} has already passed; orders written now could not fill. Nothing was sent.")
        return None
    system = instructions(settings)
    user = (folder / "packet.md").read_text()
    model = c["model"]
    tokens, usd = estimate(model, system + user)
    print(f"Desk decision for {day} with {model}: about {tokens:,} input tokens, about ${usd:.2f}.")
    if max_usd is None:
        print("Estimate only; nothing was sent. To send it: add --submit --max-usd <dollars>.")
        return None
    if usd > max_usd:
        raise SystemExit(f"Estimated ${usd:.2f} is above --max-usd {max_usd:.2f}; nothing was sent.")
    try:
        import anthropic
    except ModuleNotFoundError:
        print('The anthropic package is not installed. Run: pip install -U "anthropic>=2.0". No orders tonight.')
        return None
    client = client or anthropic.Anthropic()   # ANTHROPIC_API_KEY from ~/.bashrc, or an `ant auth login` profile
    request = dict(model=model, max_tokens=int(c["max_tokens"]), system=system,
                   thinking={"type": "adaptive"},
                   output_config={"effort": c["effort"], "format": {"type": "json_schema", "schema": SCHEMA}},
                   messages=[{"role": "user", "content": user}])
    try:
        response = None
        if c.get("fallbacks"):
            # if a safety check declines the request, the API re-runs it on the fallback model in the same call
            try:
                response = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"],
                                                       fallbacks=c["fallbacks"], **request)
            except (TypeError, anthropic.BadRequestError) as e:
                print(f"The request with a fallback model was not accepted ({e}); sending it without one.")
        if response is None:
            response = client.messages.create(**request)
    except TypeError as e:
        print(f'The installed anthropic package is too old for this request ({e}). Run: pip install -U "anthropic>=2.0". '
              "No orders tonight, the account holds.")
        return None
    except anthropic.AuthenticationError:
        print("The Anthropic key was not accepted. It lives in ~/.bashrc (ANTHROPIC_API_KEY); no orders tonight.")
        return None
    except anthropic.RateLimitError:
        print("Rate limited after retries; no orders tonight, the account holds.")
        return None
    except anthropic.APIStatusError as e:
        print(f"The API returned an error ({e.status_code}: {e.message}); no orders tonight, the account holds.")
        return None
    except anthropic.APIConnectionError:
        print("Could not reach the API; no orders tonight, the account holds.")
        return None
    if response.stop_reason != "end_turn":
        print(f"The answer did not finish ({response.stop_reason}); no orders tonight, the account holds.")
        return None
    try:
        answer = json.loads(next(b.text for b in response.content if b.type == "text"))
    except (StopIteration, json.JSONDecodeError):
        print("The answer was not readable JSON; no orders tonight, the account holds.")
        return None
    price_in, price_out = PRICE.get(response.model, PRICE.get(model, PRICE["claude-opus-5-5"]))
    spent = (response.usage.input_tokens * price_in + response.usage.output_tokens * price_out) / 1e6
    extra = {"packet": packet["sha"], "instructions": hashlib.sha256(system.encode()).hexdigest()[:16],
             "usage": {"input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens,
                       "usd": round(spent, 4)}}
    path = write_orders(settings, day, answer, by=response.model, extra=extra, now=now)
    acct = account.load(settings)
    print(f"Orders written to {path} (${spent:.2f}).")
    print("View:", answer["view"])
    for o in answer["orders"]:
        print(f"  {o['ticker']:8s} to {o['target_pct']:g}%: {o['reason']}")
    if acct is not None and answer["orders"]:
        from analyst.data.panel import load_panel

        panel = load_panel(settings, verbose=False)
        for r in account.check_orders(settings, panel, acct, answer, len(panel.dates) - 1):
            if r["status"] != "ok":
                print(f"  note: {r['ticker']} will be {r['status']}: {r['note']}")
    return answer
