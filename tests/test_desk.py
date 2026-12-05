"""The paper desk: an account that only moves by written orders, filled at the next open."""
from __future__ import annotations

import copy
import json
import shutil
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from analyst.data.panel import FIELDS, Panel
from analyst.desk import account, agent, note, packet

REPO = Path(__file__).resolve().parents[1]
STOCK, STOCK2 = "SYN0000", "SYN0001"


@pytest.fixture
def desk(settings, tmp_path):
    s = copy.deepcopy(settings)
    s["runs_dir"] = str(tmp_path / "runs")
    s["root"] = str(tmp_path)
    s["desk"]["cash_rate"] = None            # no interest on cash, so the sums below are exact
    (tmp_path / "config" / "desk").mkdir(parents=True)
    shutil.copy(REPO / "config" / "desk" / "instructions.md", tmp_path / "config" / "desk" / "instructions.md")
    return s


def as_of(panel, k: int) -> Panel:
    return panel.truncate(panel.dates[k])


def order(s, panel, k: int, orders: list[dict], when: datetime | None = None, **more) -> None:
    """Orders decided after the close of day k, written the evening before the next open unless `when` says otherwise."""
    d = panel.dates[k]
    when = when or datetime(d.year, d.month, d.day, 23, 0, tzinfo=timezone.utc)
    agent.write_orders(s, str(d.date()), {"view": "test", "orders": orders, **more}, by="test", now=when)


def buy(ticker, pct, **more):
    return {"ticker": ticker, "target_pct": pct, "reason": "because", "source": "test", "exit_plan": "when wrong", **more}


def test_opens_in_cash_and_settling_twice_changes_nothing(desk, panel):
    k = len(panel.dates) - 30
    out = account.settle(desk, as_of(panel, k))
    assert out["new"] and out["account"]["cash"] == desk["desk"]["account"]
    account.settle(desk, as_of(panel, k + 3))
    before = (account.load(desk), account.read_table(desk, "equity").to_csv())
    again = account.settle(desk, as_of(panel, k + 3))
    assert again["days"] == 0
    assert (account.load(desk), account.read_table(desk, "equity").to_csv()) == before
    eq = account.read_table(desk, "equity")
    assert len(eq) == 4 and np.allclose(eq["equity"], desk["desk"]["account"])
    # the benchmark is the market fund bought on day one
    spy = panel.close["XSMKT"]
    assert eq["benchmark"].iloc[-1] == pytest.approx(desk["desk"]["account"] * spy.iloc[k + 3] / spy.iloc[k], rel=1e-6)


def test_an_order_fills_at_the_next_open_and_pays_the_cost(desk, panel):
    k = len(panel.dates) - 30
    account.settle(desk, as_of(panel, k))
    order(desk, panel, k, [buy(STOCK, 5)])
    out = account.settle(desk, as_of(panel, k + 1))
    acct = out["account"]
    start = desk["desk"]["account"]
    o, c = panel.open[STOCK].iloc[k + 1], panel.close[STOCK].iloc[k + 1]
    fee = account.side_cost(desk, account.avg_dollar_volume(panel, STOCK, k))
    assert fee > 0
    assert acct["positions"][STOCK]["value"] == pytest.approx(0.05 * start * c / o)
    assert acct["cash"] == pytest.approx(start - 0.05 * start * (1 + fee))
    f = account.read_table(desk, "fills").iloc[-1]
    assert (f["ticker"], f["side"], f["status"]) == (STOCK, "buy", "ok") and f["dollars"] == pytest.approx(0.05 * start)
    # the next day it moves close to close, and with no new orders nothing trades
    acct = account.settle(desk, as_of(panel, k + 2))["account"]
    assert acct["positions"][STOCK]["value"] == pytest.approx(0.05 * start * panel.close[STOCK].iloc[k + 2] / o)
    assert len(account.read_table(desk, "fills")) == 1
    # selling it all returns the money less the cost, and the holding is gone
    order(desk, panel, k + 2, [buy(STOCK, 0)])
    acct = account.settle(desk, as_of(panel, k + 3))["account"]
    assert STOCK not in acct["positions"] and acct["cash"] == pytest.approx(acct["equity"])
    worth = 0.05 * start * panel.open[STOCK].iloc[k + 3] / o
    assert acct["cash"] == pytest.approx(start - 0.05 * start * (1 + fee) + worth * (1 - fee), rel=1e-4)


def test_orders_written_after_the_open_are_refused(desk, panel):
    k = len(panel.dates) - 30
    account.settle(desk, as_of(panel, k))
    nxt = panel.dates[k + 1]
    late = datetime(nxt.year, nxt.month, nxt.day, 15, 0, tzinfo=timezone.utc)      # 10 or 11 am in New York
    order(desk, panel, k, [buy(STOCK, 5)], when=late)
    acct = account.settle(desk, as_of(panel, k + 1))["account"]
    assert acct["positions"] == {}
    f = account.read_table(desk, "fills").iloc[-1]
    assert f["status"] == "refused" and "not before the open" in f["note"]


def test_orders_only_fill_at_the_open_right_after_they_were_decided(desk, panel):
    k = len(panel.dates) - 30
    account.settle(desk, as_of(panel, k))
    order(desk, panel, k, [buy(STOCK, 5)])
    # the machine was off for three days: the order still fills at the open of k+1, at that day's prices
    acct = account.settle(desk, as_of(panel, k + 3))["account"]
    assert acct["positions"][STOCK]["since"] == str(panel.dates[k + 1].date())
    # an orders file can't be written again or edited afterwards
    with pytest.raises(SystemExit):
        order(desk, panel, k, [buy(STOCK2, 5)])


def test_limits(desk, panel):
    k = len(panel.dates) - 30
    account.settle(desk, as_of(panel, k))
    order(desk, panel, k, [buy(STOCK, 25),                 # over the 10% stock cap: clipped
                           buy("XSMKT3X", 5),              # leveraged: refused
                           buy("NOSUCH", 5),               # unknown: refused
                           buy("XLK", 50),                 # a fund other than the core: clipped to 30%
                           buy("SPY", 90),                 # the core has no cap, but there is no borrowing
                           buy(STOCK, 3),                  # named twice
                           {"ticker": STOCK2, "target_pct": -5}])
    acct = account.settle(desk, as_of(panel, k + 1))["account"]
    fills = account.read_table(desk, "fills").set_index("ticker")
    start = desk["desk"]["account"]
    assert fills.loc["XSMKT3X", "status"] == "refused" and "leveraged" in fills.loc["XSMKT3X", "note"]
    assert fills.loc["NOSUCH", "status"] == "refused"
    assert fills.loc[STOCK2, "status"] == "refused"
    assert sorted(fills.loc[STOCK, "status"]) == ["clipped", "refused"]     # the buy, and the second mention
    assert set(acct["positions"]) == {STOCK, "XLK", "SPY"}
    # asked for 10% + 30% + 90% of the account: every buy is scaled so the cash runs out exactly
    assert acct["cash"] == pytest.approx(0, abs=1)
    bought = fills[fills["side"] == "buy"]
    assert (bought["status"] == "clipped").all()
    assert bought["dollars"].sum() + bought["cost"].sum() == pytest.approx(start)
    assert bought.loc["SPY", "dollars"] / bought.loc["XLK", "dollars"] == pytest.approx(3.0)


def test_at_most_twenty_holdings_and_small_changes_are_skipped(desk, panel):
    k = len(panel.dates) - 30
    desk["desk"]["max_positions"] = 2
    account.settle(desk, as_of(panel, k))
    names = [t for t in panel.tickers if t.startswith("SYN") and not account.tradable(desk, panel, t, k)][:3]
    order(desk, panel, k, [buy(t, 4) for t in names])
    acct = account.settle(desk, as_of(panel, k + 1))["account"]
    assert list(acct["positions"]) == names[:2]
    order(desk, panel, k + 1, [buy(names[0], 4.2)])        # a 0.2% change is under the 0.5% minimum
    account.settle(desk, as_of(panel, k + 2))
    f = account.read_table(desk, "fills").iloc[-1]
    assert f["side"] == "none" and "already at the target" in f["note"]


def test_a_bad_day_halts_buys_until_derek_resumes(desk, panel):
    k = len(panel.dates) - 30
    desk["desk"]["max_daily_loss"] = 0.0001
    account.settle(desk, as_of(panel, k))
    order(desk, panel, k, [buy("SPY", 100)])
    j = k + 1
    while not account.halt_path(desk).exists():            # hold the market until its first down day
        j += 1
        account.settle(desk, as_of(panel, j))
    assert "lost" in account.halt_path(desk).read_text()
    order(desk, panel, j, [buy(STOCK, 5), buy("SPY", 50)])
    acct = account.settle(desk, as_of(panel, j + 1))["account"]
    fills = account.read_table(desk, "fills").tail(2).set_index("ticker")
    assert fills.loc[STOCK, "status"] == "refused" and "halted" in fills.loc[STOCK, "note"]
    assert fills.loc["SPY", "side"] == "sell" and STOCK not in acct["positions"]
    assert "Halt cleared" in account.resume(desk) and not account.halt_path(desk).exists()
    assert account.load(desk)["peak"] == account.load(desk)["equity"]


def test_a_later_price_adjustment_does_not_change_past_results(desk, panel, tmp_path):
    """Holdings move by one-day price ratios, so rescaling a ticker's whole history (what a later
    split or dividend adjustment does) leaves the account exactly where it was."""
    k = len(panel.dates) - 30

    def run(p, s):
        account.settle(s, as_of(p, k))
        order(s, p, k, [buy(STOCK, 8)])
        return account.settle(s, as_of(p, k + 5))["account"]["equity"]

    plain = run(panel, desk)
    fields = {f: getattr(panel, f).copy() for f in FIELDS}
    for f in ("open", "high", "low", "close"):
        fields[f][STOCK] = fields[f][STOCK] * 4
    fields["volume"][STOCK] = fields["volume"][STOCK] / 4
    other = copy.deepcopy(desk)
    other["runs_dir"] = str(tmp_path / "runs2")
    assert run(Panel(panel.settings, fields, panel.macro, "rescaled", panel.assets), other) == pytest.approx(plain)


def test_packet_note_and_lookups(desk, panel):
    k = len(panel.dates) - 30
    root = Path(desk["root"]) / "research" / "companies"
    root.mkdir(parents=True)
    pd.DataFrame([{"pick_id": "R20-001", "written_date": "2021-11-01", "ticker": STOCK2, "situation": "cheap",
                   "decision_close": "10", "horizon_months": "12", "bear_value": "8", "base_value": "14",
                   "bull_value": "20", "kill_criteria": "sales fall", "note_file": "notes/x.md", "supersedes": ""},
                  {"pick_id": "R20-002", "written_date": "2021-11-01", "ticker": "SYN0002", "situation": "closed one",
                   "supersedes": ""}]).to_csv(root / "picks.csv", index=False)
    pd.DataFrame([{"pick_id": "R20-002", "close_date": "2021-11-10"}]).to_csv(root / "closes.csv", index=False)
    feeds = account.folder(desk) / "candidates"
    feeds.mkdir()
    day = str(panel.dates[k + 1].date())
    pd.DataFrame([{"date": day, "ticker": "SYN0003", "source": "model top 25", "note": "rank 1"},
                  {"date": "2000-01-01", "ticker": "SYN0004", "source": "model top 25", "note": "stale"}]
                 ).to_csv(feeds / "model.csv", index=False)
    account.settle(desk, as_of(panel, k))
    with pytest.raises(SystemExit):                          # the packet is for a settled account only
        packet.build(desk, as_of(panel, k + 1))
    order(desk, panel, k, [buy(STOCK, 5)], lookups=["SYN0005", "XSMKT3X"], watch="waiting for a pullback")
    p1 = as_of(panel, k + 1)
    out = account.settle(desk, p1)
    pk = packet.build(desk, p1)
    cands = {c["ticker"]: c for c in pk["candidates"]}
    assert set(cands) == {STOCK2, "SYN0003", "SYN0005", "XSMKT3X"}
    assert cands["SYN0005"]["sources"] == ["lookup"] and cands["XSMKT3X"]["can_buy"].startswith("no: leveraged")
    assert "sales fall" in cands[STOCK2]["notes"][0]
    assert pk["holdings"][0]["ticker"] == STOCK and pk["holdings"][0]["pct_of_account"] == pytest.approx(5, abs=0.3)
    assert pk["your_recent_notes"][0]["watch"] == "waiting for a pullback"
    assert pk["todays_fills"][0]["side"] == "buy" and len(pk["sha"]) == 16
    # every figure matches the price data on that day, nothing from later
    c = panel.close[STOCK]
    assert pk["holdings"][0]["ret_5d"] == pytest.approx(c.iloc[k + 1] / c.iloc[k - 4] - 1, abs=1e-4)
    text = (account.folder(desk) / "packet.md").read_text()
    assert STOCK in text and "Limits the engine enforces" in text and "waiting for a pullback" in text
    n = note.write(desk, pk, out)
    assert f"Bought $19,250 of {STOCK}" in n and "No orders are written yet" in n
    assert STOCK in note.status(desk, account.load(desk))


class _Errors:
    BadRequestError = type("BadRequestError", (Exception,), {})
    AuthenticationError = type("AuthenticationError", (Exception,), {})
    RateLimitError = type("RateLimitError", (Exception,), {})
    APIStatusError = type("APIStatusError", (Exception,), {})
    APIConnectionError = type("APIConnectionError", (Exception,), {})


def _fake_claude(monkeypatch, answer: dict, stop: str = "end_turn"):
    sent = []

    def create(**kw):
        sent.append(kw)
        return types.SimpleNamespace(stop_reason=stop, model="claude-opus-5-5",
                                     content=[types.SimpleNamespace(type="thinking", thinking=""),
                                              types.SimpleNamespace(type="text", text=json.dumps(answer))],
                                     usage=types.SimpleNamespace(input_tokens=9000, output_tokens=3000))

    messages = types.SimpleNamespace(create=create)
    client = types.SimpleNamespace(messages=messages, beta=types.SimpleNamespace(messages=messages))
    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=lambda: client, **vars(_Errors)))
    return sent


def test_the_agent_step_writes_orders_once_and_only_when_sent(desk, panel, monkeypatch, capsys):
    k = len(panel.dates) - 30
    p0 = as_of(panel, k)
    monkeypatch.setattr("analyst.data.panel.load_panel", lambda *a, **kw: p0)
    account.settle(desk, p0)
    packet.build(desk, p0)
    answer = {"view": "Nothing looks urgent, so most of the money goes to the market fund.",
              "orders": [buy("SPY", 60), buy("XSMKT3X", 5)], "lookups": ["SYN0007"], "watch": "the next packet"}
    sent = _fake_claude(monkeypatch, answer)
    day = str(panel.dates[k].date())
    night = datetime(panel.dates[k].year, panel.dates[k].month, panel.dates[k].day, 23, 30, tzinfo=timezone.utc)
    assert agent.decide(desk, now=night) is None and not sent           # estimate only
    assert "Estimate only" in capsys.readouterr().out
    assert agent.decide(desk, max_usd=1.0) is None and not sent         # run years late: the open has passed
    assert "already passed" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        agent.decide(desk, max_usd=0.0001, now=night)                   # over the cap: nothing sent
    assert not sent and not account.orders_path(desk, day).exists()
    assert agent.decide(desk, max_usd=1.0, now=night) == answer
    req = sent[0]
    assert req["model"] == "claude-opus-5-5" and req["thinking"] == {"type": "adaptive"}
    assert req["output_config"]["format"]["schema"]["required"] == ["view", "orders", "lookups", "watch"]
    assert "Use only the packet's numbers" in req["system"] and "Desk packet" in req["messages"][0]["content"]
    assert req["fallbacks"] == "default" and "temperature" not in req
    doc = json.loads(account.orders_path(desk, day).read_text())
    assert doc["by"] == "claude-opus-5-5" and doc["packet"] and doc["usage"]["usd"] == pytest.approx(0.096)
    assert "XSMKT3X will be refused" in capsys.readouterr().out          # told at once, and again in tomorrow's packet
    assert agent.decide(desk, max_usd=1.0, now=night) is None and len(sent) == 1    # never decided twice
    acct = account.settle(desk, as_of(panel, k + 1))["account"]
    assert list(acct["positions"]) == ["SPY"]
    # an answer that did not finish writes nothing: the account holds
    p1 = as_of(panel, k + 1)
    packet.build(desk, p1)
    _fake_claude(monkeypatch, answer, stop="refusal")
    assert agent.decide(desk, max_usd=1.0, now=night) is None
    assert not account.orders_path(desk, panel.dates[k + 1]).exists()


def test_cash_earns_the_overnight_rate(desk, panel):
    k = len(panel.dates) - 30
    desk["desk"]["cash_rate"] = "DFF"
    account.settle(desk, as_of(panel, k))
    acct = account.settle(desk, as_of(panel, k + 2))["account"]
    rate = panel.macro["DFF"].iloc[[k, k + 1]] / 100 / 252
    assert rate.min() > 0
    assert acct["equity"] == pytest.approx(desk["desk"]["account"] * (1 + rate.iloc[0]) * (1 + rate.iloc[1]))


def test_a_trim_never_turns_into_a_buy(desk, panel):
    """An order to reduce a holding is checked as a sale. If the price gaps down so far that the
    holding opens under the new target, nothing is bought (a buy would have skipped the buy checks)."""
    k = len(panel.dates) - 30
    desk["desk"]["min_trade_pct"] = 0.0
    account.settle(desk, as_of(panel, k))
    order(desk, panel, k, [buy(STOCK, 8)])
    account.settle(desk, as_of(panel, k + 1))
    acct = account.load(desk)
    acct["positions"][STOCK]["value"] *= 1.0005           # as if it sat just above 8% at the close
    account._save(desk, acct)
    pct = 100 * acct["positions"][STOCK]["value"] / acct["equity"]
    fields = {f: getattr(panel, f).copy() for f in FIELDS}
    fields["open"].loc[panel.dates[k + 2], STOCK] *= 0.5  # a gap down at the next open
    gap = Panel(panel.settings, fields, panel.macro, "gap", panel.assets)
    order(desk, gap, k + 1, [buy(STOCK, pct - 0.01)])
    account.settle(desk, as_of(gap, k + 2))
    f = account.read_table(desk, "fills").iloc[-1]
    assert f["side"] == "none" and "already under the target" in f["note"]


# --- what the testing lead asked for before the first order (ledger, record D1) ----------------

def _feed(desk, names):
    feeds = account.folder(desk) / "candidates"
    feeds.mkdir(exist_ok=True)
    pd.DataFrame([{"ticker": t, "source": "model top", "note": ""} for t in names]).to_csv(feeds / "model.csv", index=False)


def _night(desk, panel, j, orders=None, **more):
    from analyst.desk import run

    d = panel.dates[j]
    when = datetime(d.year, d.month, d.day, 23, 0, tzinfo=timezone.utc)
    out, pk = run.nightly(desk, as_of(panel, j), now=when)
    if orders is not None:
        order(desk, panel, j, orders, **more)
    return out, pk


def test_the_candidates_book_holds_the_list_with_no_judgment(desk, panel):
    from analyst.desk import book

    k = len(panel.dates) - 40
    b = book.book_settings(desk)
    good = [t for t in panel.tickers if t.startswith("SYN") and not account.tradable(desk, panel, t, k)
            and panel.close[t].iloc[k:].notna().all()][:5]
    a, c, d, e, late = good
    _feed(desk, [a, c, d, "XLK", "XSMKT3X"])                 # three stocks; a fund and a leveraged fund don't count
    _night(desk, panel, k, [buy(a, 5)], lookups=[e])         # the agent buys one and asks about another
    doc = account.load_orders(b, panel.dates[k])
    assert doc["by"] == "engine: candidates book" and doc["eligible"] == sorted([a, c, d])
    _, pk = _night(desk, panel, k + 1)
    flags = {x["ticker"]: (x["eligible_stock"], x["lookup_only"]) for x in pk["candidates"]}
    assert flags[e] == (False, True) and flags["XLK"] == (False, False) and flags[a] == (True, False)
    acct = account.load(b)
    assert sorted(acct["positions"]) == sorted([a, c, d])    # the agent's lookup never enters the book
    worth = [p["value"] / acct["equity"] for p in acct["positions"].values()]
    assert max(worth) - min(worth) < 0.03 and acct["cash"] < 0.002 * acct["equity"]      # equal thirds, no caps
    assert account.load(desk)["positions"].keys() == {a}     # the desk's own account is separate
    # a name leaves the list: sold at the next open into SPY; a new name waits for the reset
    _feed(desk, [a, c, late])
    _night(desk, panel, k + 1 + 1)
    _night(desk, panel, k + 3)
    acct = account.load(b)
    assert sorted(acct["positions"]) == sorted([a, c, "SPY"])
    assert acct["positions"]["SPY"]["value"] / acct["equity"] == pytest.approx(1 / 3, abs=0.05)
    for j in range(k + 4, k + 21):
        _night(desk, panel, j)
    assert sorted(account.load(b)["positions"]) == sorted([a, c, "SPY"])
    _night(desk, panel, k + 21)                              # the 21st trading day: reset on tonight's list
    _night(desk, panel, k + 22)
    acct = account.load(b)
    assert sorted(acct["positions"]) == sorted([a, c, late]) and acct["next_reset"] == 42
    worth = [p["value"] / acct["equity"] for p in acct["positions"].values()]
    assert max(worth) - min(worth) < 0.03
    assert not account.halt_path(b).exists()
    eq = account.read_table(b, "equity")
    assert len(eq) == 23 and eq["equity"].notna().all()
    assert "candidates book" in note.write(desk, pk, {"days": 1})


def test_with_no_candidates_the_book_is_spy(desk, panel):
    from analyst.desk import book

    k = len(panel.dates) - 30
    b = book.book_settings(desk)
    _night(desk, panel, k)
    _night(desk, panel, k + 1)
    _night(desk, panel, k + 2)
    acct = account.load(b)
    assert list(acct["positions"]) == ["SPY"] and acct["cash"] < 0.002 * acct["equity"]
    fee = account.side_cost(desk, account.avg_dollar_volume(panel, "XSMKT", k))
    spy = panel.close["XSMKT"].iloc[k + 2] / panel.open["XSMKT"].iloc[k + 1]
    assert acct["equity"] == pytest.approx(desk["desk"]["account"] * spy / (1 + fee), rel=2e-3)


def test_daily_holdings_split_and_dated_packets_are_kept(desk, panel):
    k = len(panel.dates) - 30
    _night(desk, panel, k, [buy(STOCK, 5), buy("XLK", 10), buy("SPY", 40)])
    _, pk = _night(desk, panel, k + 1)
    _night(desk, panel, k + 2)
    h = account.read_table(desk, "holdings")
    assert sorted(h[h["date"] == str(panel.dates[k + 1].date())]["kind"]) == ["core", "fund", "stock"]
    assert len(h) == 6                                       # three holdings on each of two days
    eq = account.read_table(desk, "equity").iloc[-1]
    assert eq["stocks"] + eq["funds"] + eq["core"] == pytest.approx(eq["invested"], abs=0.05)
    assert eq["stocks"] == pytest.approx(h[(h["kind"] == "stock")]["value"].iloc[-1])
    folder = account.folder(desk) / "packets"
    first = folder / f"{panel.dates[k + 1].date()}.json"
    assert json.loads(first.read_text())["sha"] == pk["sha"]
    # a rerun that saw something else is kept beside the first copy, never over it
    order(desk, panel, k + 1, [])
    again = packet.build(desk, as_of(panel, k + 2))
    kept = sorted(p.name for p in folder.glob(f"{panel.dates[k + 2].date()}*.json"))
    assert kept == sorted([f"{panel.dates[k + 2].date()}.json", f"{panel.dates[k + 2].date()}-{again['sha']}.json"])


def test_a_late_run_does_not_use_up_the_books_reset(desk, panel):
    from analyst.desk import book, run

    k = len(panel.dates) - 30
    b = book.book_settings(desk)
    late = datetime(panel.dates[k + 1].year, panel.dates[k + 1].month, panel.dates[k + 1].day, 16, 0, tzinfo=timezone.utc)
    run.nightly(desk, as_of(panel, k), now=late)            # run the next day, after the open
    assert not account.orders_path(b, panel.dates[k]).exists() and "next_reset" not in account.load(b)
    _night(desk, panel, k + 1)                              # on time the next night: the reset happens then
    assert account.load(b)["next_reset"] == 21 and account.orders_path(b, panel.dates[k + 1]).exists()


def test_the_agent_step_survives_an_api_that_rejects_the_fallback_setting(desk, panel, monkeypatch, capsys):
    k = len(panel.dates) - 30
    p0 = as_of(panel, k)
    monkeypatch.setattr("analyst.data.panel.load_panel", lambda *a, **kw: p0)
    account.settle(desk, p0)
    packet.build(desk, p0)
    answer = {"view": "Holding.", "orders": [], "lookups": [], "watch": ""}
    sent = _fake_claude(monkeypatch, answer)
    client = sys.modules["anthropic"].Anthropic()

    def beta_create(**kw):
        raise sys.modules["anthropic"].BadRequestError("fallbacks: unknown field")

    client.beta = types.SimpleNamespace(messages=types.SimpleNamespace(create=beta_create))
    night = datetime(panel.dates[k].year, panel.dates[k].month, panel.dates[k].day, 23, 30, tzinfo=timezone.utc)
    assert agent.decide(desk, max_usd=1.0, now=night) == answer
    assert len(sent) == 1 and "fallbacks" not in sent[0] and "sending it without one" in capsys.readouterr().out
    assert account.orders_path(desk, panel.dates[k]).exists()
    # a package too old for the request, or not installed: no crash, no orders
    p1 = as_of(panel, k + 1)
    account.settle(desk, p1)
    packet.build(desk, p1)

    def old(**kw):
        raise TypeError("create() got an unexpected keyword argument 'output_config'")

    client.messages.create = old
    night = night + pd.Timedelta(days=1)
    assert agent.decide(desk, max_usd=1.0, now=night.to_pydatetime() if hasattr(night, "to_pydatetime") else night) is None
    assert "too old" in capsys.readouterr().out
    monkeypatch.setitem(sys.modules, "anthropic", None)
    assert agent.decide(desk, max_usd=1.0, now=night) is None and "not installed" in capsys.readouterr().out


# --- scoring the record by the written rule (ledger, record D1) --------------------------------

def test_picks_are_scored_against_the_candidates_passed_over(desk, panel):
    from analyst.desk import judge

    k = len(panel.dates) - 60
    good = [t for t in panel.tickers if t.startswith("SYN") and not account.tradable(desk, panel, t, k)
            and panel.close[t].iloc[k:].notna().all()][:10]
    held, b1, b2, looked = good[0], good[1], good[2], good[9]
    _feed(desk, good[:9] + ["XLK"])
    _night(desk, panel, k, [buy(held, 5)])                  # too few days later for the last night to count
    _night(desk, panel, k + 1, [buy(b1, 5), buy(b2, 5), buy(held, 8), buy("XLK", 10), buy(looked, 5)], lookups=[looked])
    _night(desk, panel, k + 2)
    account.settle(desk, as_of(panel, k + 1 + 1 + judge.HORIZON))
    nights = judge.pick_nights(desk, as_of(panel, k + 1 + 1 + judge.HORIZON))
    # the first night's 21 days are also up by now; both nights count
    assert list(nights["night"]) == [str(panel.dates[k].date()), str(panel.dates[k + 1].date())]
    row = nights.iloc[1]

    def r(t, i):
        return panel.open[t].iloc[i + 1 + judge.HORIZON] / panel.open[t].iloc[i + 1] - 1

    # bought: every new stock, including one the agent found by itself (`looked`); not the add to
    # a holding, and not the fund
    bought = [b1, b2, looked]
    passed = [t for t in good[:9] if t not in (held, b1, b2)]
    assert (row["bought"], row["passed_over"]) == (3, 6)
    assert row["bought_return"] == pytest.approx(np.mean([r(t, k + 1) for t in bought]))
    assert row["passed_return"] == pytest.approx(np.mean([r(t, k + 1) for t in passed]))
    assert row["difference"] == pytest.approx(row["bought_return"] - row["passed_return"])
    first = nights.iloc[0]
    assert (first["bought"], first["passed_over"]) == (1, 8)
    m = judge.m2(nights)
    assert m["nights"] == 2 and m["months"] in (1, 2)
    # a night with fewer than 5 passed-over candidates is left out
    judge.MIN_PASSED_OVER, keep = 9, judge.MIN_PASSED_OVER
    try:
        assert judge.pick_nights(desk, as_of(panel, k + 2 + judge.HORIZON)).empty
    finally:
        judge.MIN_PASSED_OVER = keep


def test_the_judge_shows_nothing_early_and_logs_every_read(desk, panel):
    from analyst.desk import judge

    k = len(panel.dates) - 300                               # about 14 months before the data ends
    _feed(desk, [t for t in panel.tickers if t.startswith("SYN")][:12])
    _night(desk, panel, k, [buy("SPY", 60), buy(STOCK, 5)])
    account.settle(desk, as_of(panel, k + 100))              # under 6 months
    out = judge.judge(desk, as_of(panel, k + 100), read=True)
    assert out["months"] < 6 and "m1" not in out and "No figures are shown" in " ".join(out["lines"])
    assert not (account.folder(desk) / "reads.csv").exists()
    account.settle(desk, as_of(panel, k + 150))              # past 6 months: the month-end stop check, still no figures
    out = judge.judge(desk, as_of(panel, k + 150), read=True)
    text = " ".join(out["lines"])
    assert 6 <= out["months"] < 12 and "Month-end stop check" in text and "two reads" in text
    assert "m1" not in out and "%" not in text
    mark = panel.dates.get_indexer([panel.dates[k] + pd.DateOffset(months=12)], method="bfill")[0]
    p12 = as_of(panel, mark + 3)                             # a few days into the month after the 12-month mark
    account.settle(desk, p12)
    out = judge.judge(desk, p12)
    assert out["months"] == 12 and "m1" not in out           # no read unless asked for
    out = judge.judge(desk, p12, read=True)
    eq = account.read_table(desk, "equity")
    assert out["m1"]["account"] == pytest.approx(eq["equity"].iloc[-1] / eq["equity"].iloc[0] - 1)
    assert out["m1"]["spy"] == pytest.approx(panel.close["XSMKT"].iloc[mark + 3] / panel.close["XSMKT"].iloc[k] - 1, rel=1e-4)
    assert out["verdict"] in ("stop", "continues as paper, no conclusion")       # a pass needs 24 months
    assert out["m2"]["nights"] == 1 and np.isnan(out["m2"]["t"])
    # SPY at the account's own exposure: 65% invested from the second day, cash earning nothing here
    share = ((eq["stocks"] + eq["funds"] + eq["core"]) / eq["equity"]).shift(1).fillna(0)
    assert out["exposure_yardstick"] == pytest.approx(float(np.prod(1 + share * eq["benchmark_return"]) - 1))
    reads = pd.read_csv(account.folder(desk) / "reads.csv")
    assert len(reads) == 1 and reads["verdict"].iloc[0] == out["verdict"]
    again = judge.judge(desk, p12, read=True)                # the 12-month read is taken once
    assert "already taken" in " ".join(again["lines"]) and "m1" not in again
    account.settle(desk, panel)                              # 13 full months: between the two reads
    late = judge.judge(desk, panel, read=True)
    assert late["months"] == 13 and "m1" not in late and "two reads" in " ".join(late["lines"])
    assert len(pd.read_csv(account.folder(desk) / "reads.csv")) == 1


def test_the_stop_rules(desk, panel):
    from analyst.desk import judge

    assert judge.months_between("2026-01-31", "2026-07-30") == 5 and judge.months_between("2026-01-31", "2026-07-31") == 6
    days = pd.bdate_range("2026-01-05", "2026-10-15")
    spy = np.linspace(100, 120, len(days))
    acct = spy.copy()
    acct[days >= "2026-08-10"] -= 13                         # falls 13 points behind in August
    eq = pd.DataFrame({"date": days.astype(str), "equity": acct, "benchmark": spy})
    gaps = judge.month_end_gaps(eq)
    # month-ends before month 6 (July 5) are not checked, and the unfinished month isn't either
    assert [d.month for d in gaps.index] == [7, 8, 9]
    assert gaps.iloc[0] == pytest.approx(0) and (gaps.iloc[1:] < judge.STOP_GAP).all()
    assert judge.worst_fall(np.array([100, 120, 90, 130])) == pytest.approx(-0.25)
    # two halts inside 12 months end the record
    k = len(panel.dates) - 30
    account.settle(desk, as_of(panel, k))
    a = account.load(desk)
    a["events"] += ["HALT 2021-03-01: the account lost 5.0% in one day (limit 4%)",
                    "HALT 2021-09-01: the account lost 5.0% in one day (limit 4%)"]
    account._save(desk, a)
    out = judge.judge(desk, as_of(panel, k))
    assert out["halts"] == 2 and "tripped twice" in out["stop"][0] and "STOP RULE MET" in out["lines"][-1]
