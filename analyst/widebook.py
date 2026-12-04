"""R9-1's book (G4), as redesigned by Derek on 2026-12-04 before any book result existed. One
design, frozen here; research/plans/r9-1-wide-model.md and testing/LEDGER.md hold the same rule.

- A buy bar per test year, known before the year starts: the 98th percentile of that year's
  model's forecasts on its own training rows.
- Every 21 trading days: buy every ranked name at or above the bar, highest forecast first, while
  there is a free slot. At most 50 holdings, no minimum. Each buy is 2% of the book (1/50), in
  fractional shares, with no volatility scaling. The avoid list (R6-1) blocks buys. The account's
  sector cap (30% of the book) and leveraged-fund cap (10%) apply. No stop, no market brake.
- A holding is kept while it is in the top fifth of its volatility x sector bucket by forecast (the
  group G1 measured) or still at or above that year's buy bar. It is sold when both fail, when it
  is no longer ranked, or at the 13th check after the decision to buy it (273 trading days). A
  name sold that day is not bought back that day. Nothing in the band is ever swapped.
- Money not in stocks is held in SPY from the first open. Buys are paid for by selling SPY and
  sale proceeds buy SPY; every SPY trade pays SPY's cost. There is no borrowing.
- Four books start 0, 5, 10 and 16 days into the cycle; the result is their average, one test.

Two commands. `wide --book-counts` prints counts only (how many names clear the bar, holdings,
buys and sells, days held), no returns, nothing logged. `wide --book --log` is the test, counted
once. Both stop if the setup differs from the counted G1 run's (test 41) or if their own forecasts
don't reproduce that run's spread period by period. There are no switches for a second version; a
different book is a new design and a new test.

Fills, costs, delistings and data breaks follow analyst/portfolio.py: decided at the close of day
t, filled at the open of t+1, half the round-trip cost on each side, a holding that stops trading
is sold at its last price (less the penalty when it left in distress). Shares are fractional here
because whole shares at split-adjusted prices would refuse exactly the stocks that later reverse
split (their adjusted price is inflated by the later factor), which is hindsight.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from analyst import neutral, wide

NAME = "r9_1_book"
G1_NAME = "r9_1_wide"
CAP = 50                 # at most this many holdings; each buy is 1/CAP of the book
BAR = 98.0               # the buy bar: this percentile of the year's model's forecasts on its training rows
BARS_SHOWN = (95.0, 96.0, 97.0, 98.0, 99.0, 99.5)   # the count check also shows these (the testing lead's one reset)
MAX_DAYS = 13 * wide.HORIZON   # sold at the 13th check after the buy decision: 273 trading days, past one year
EVERY = wide.HORIZON
OFFSETS = 4
SECTOR_CAP = 0.30
LEVERAGED_CAP = 0.10
SAME_MEAN = 0.0002       # the recomputed G1 average must be within 0.02% a period of test 41's
SAME_CORR = 0.99         # and the two series of periods must move together
RESET_BELOW, RESET_BINDS, RESET_TARGET = 10, 0.5, 25   # the reset rule, written before the count check ran


# --- the counted G1 run this book builds on ----------------------------------------------------------
def counted_g1(settings: dict) -> tuple[pd.Series, pd.DataFrame, Path]:
    """Test 41 as it was logged: its row in the run log and the per-period spreads it saved."""
    from analyst import runlog

    log = runlog.read(settings)
    rows = log[(log["name"] == G1_NAME) & (log["kind"] == "neutral")] if len(log) else log
    if not len(rows):
        raise SystemExit("Not run: the run log has no counted R9-1 result (`wide --log`) to build on. "
                         "Nothing was fitted and nothing was logged.")
    folders = sorted((Path(settings["runs_dir"]) / "neutral").glob(f"*-{G1_NAME}"))
    saved = [f / "periods.csv" for f in folders if (f / "periods.csv").exists()]
    if not saved:
        raise SystemExit("Not run: the counted R9-1 run's saved periods (runs/neutral/...-r9_1_wide/periods.csv) "
                         "are missing, so the forecasts can't be shown to be the same ones. Nothing was fitted "
                         "and nothing was logged.")
    return rows.iloc[-1], pd.read_csv(saved[-1], parse_dates=["date"]), saved[-1]


def same_forecasts(now: pd.DataFrame, then: pd.DataFrame) -> dict:
    """The identity check the testing lead set: this run's G1 spread, period by period, against
    test 41's saved one. Same dates, averages within 0.02% a period, correlation at least 0.99."""
    a = now.set_index("date")["neutral"]
    b = then.set_index("date")["neutral"]
    same_dates = len(a) == len(b) and a.index.equals(b.index)
    both = pd.concat([a.rename("now"), b.rename("then")], axis=1, join="inner").dropna()
    gap = (both["now"] - both["then"]).abs()
    out = {"periods_now": int(len(a)), "periods_then": int(len(b)), "same_dates": bool(same_dates),
           "mean_now": float(a.mean()), "mean_then": float(b.mean()),
           "corr": float(both["now"].corr(both["then"])) if len(both) > 2 else np.nan,
           "largest_gap": float(gap.max()) if len(gap) else np.nan,
           "largest_gap_date": str(gap.idxmax().date()) if len(gap) else ""}
    out["ok"] = bool(same_dates and abs(out["mean_now"] - out["mean_then"]) <= SAME_MEAN
                     and np.isfinite(out["corr"]) and out["corr"] >= SAME_CORR)
    return out


def _prepare(settings: dict, features, model, what: str) -> tuple[dict, dict, pd.Series, Path]:
    """Everything both commands share: the counted run must exist, the setup must be its setup, and
    the forecasts must be its forecasts. Returns the build, the identity check, test 41's log row."""
    expect = wide.last_noise_setup(settings)
    if expect is None:
        raise SystemExit(f"{what} is not run: there's no `wide --se-only` setup to compare with, so it can't be "
                         f"shown to match the counted run. Nothing was fitted and nothing was logged.")
    g1_row, g1_periods, g1_file = counted_g1(settings)
    b = wide.build(settings, features, model, require_all=True, expect=expect, book=True, bars=BARS_SHOWN)
    same = same_forecasts(b["model_spread"], g1_periods)
    if not same["ok"]:
        raise SystemExit(
            f"{what} is not run: its forecasts are not test {int(float(g1_row['test_no']))}'s. Same dates: "
            f"{'yes' if same['same_dates'] else 'no'} ({same['periods_now']} periods now, {same['periods_then']} "
            f"then); correlation of the two series of periods {same['corr']:.4f}; the rule is the same dates, "
            f"averages within {SAME_MEAN:.2%} a period and a correlation of at least {SAME_CORR}. Data version now "
            f"{b['panel'].version}, then {g1_row['data_version']}. Tell the testing lead. Nothing was traded and "
            f"nothing was logged.")
    return b, same, g1_row, g1_file


# --- the book's inputs ---------------------------------------------------------------------------------
def top_fifth(forecast: np.ndarray, bucket: np.ndarray) -> np.ndarray:
    """G1's group on one day: in each style bucket, the fifth of the names with the highest
    forecasts (as `neutral.neutral_row` picks them, without needing the return that isn't known yet)."""
    top = np.zeros(len(forecast), dtype=bool)
    ok = (bucket >= 0) & np.isfinite(forecast)
    if not ok.any():
        return top
    df = pd.DataFrame({"b": bucket[ok], "v": forecast[ok], "i": np.flatnonzero(ok)})
    for _, g in df.groupby("b"):
        k = len(g) // 5
        if len(g) < neutral.MIN_BUCKET // 2 or k < 1:
            continue
        top[g.nlargest(k, "v")["i"].to_numpy()] = True
    return top


def inputs(panel, b: dict) -> tuple[dict, int, pd.DataFrame]:
    """From the build: for each decision day the ranked names, their forecasts and whether each is in
    its bucket's top fifth; day 0 of the cycle (the first G1 period day with a forecast); and the
    table of buy bars by test year."""
    bp = b["book_pred"]
    if bp is None or not len(bp):
        raise SystemExit("No forecasts on the book's decision days; nothing to trade.")
    by_day = {}
    for di, g in bp.groupby("di", sort=True):
        f = g["forecast"].to_numpy(dtype="float64")
        by_day[int(di)] = (g["tj"].to_numpy(), f, top_fifth(f, g["bucket"].fillna(-1).to_numpy(dtype="int64")))
    bars = b["folds"][[c for c in b["folds"].columns if c.startswith("bar ")]]
    return by_day, int(b["pred"]["di"].min()), bars


def market(panel, labels, settings: dict) -> dict:
    """The price tables every start day's book reads, built once (they are large on real data)."""
    from analyst.features import feature

    fund = settings["portfolio"].get("second_benchmark", "SPY")
    if fund not in panel.close.columns:
        raise SystemExit(f"The book keeps its spare money in {fund}, which isn't in the data.")
    d = panel.delisting
    veto = feature(panel, "avoid_list")
    return {"dates": panel.dates, "tickers": panel.tickers.to_numpy(), "O": panel.open.to_numpy(),
            "C": panel.close.to_numpy(), "Cf": panel.close.ffill().to_numpy(),
            "cost": labels.cost.ffill().to_numpy() / 2, "last": d["last"].to_numpy(),
            "distress": d["distress"].to_numpy(), "keep": 1 - float(settings["delisting"]["penalty"]),
            "breaks": panel.breaks.to_numpy() if panel.breaks is not None else None,
            "veto": np.nan_to_num(veto.to_numpy(dtype="float32")) > 0.5,
            "sector": np.array([x if isinstance(x, str) and x else None for x in panel.assets["sector"]], dtype=object),
            "leveraged": (panel.assets["leveraged"] | panel.assets["inverse"]).to_numpy(),
            "fund": int(panel.tickers.get_loc(fund)), "fund_name": fund,
            "year": panel.dates.year.to_numpy(), "equity0": float(settings["portfolio"]["starting_equity"])}


# --- one start day's book ------------------------------------------------------------------------------
def trade(mk: dict, by_day: dict, bar: pd.Series, anchor: int, offset: int, cap: int = CAP) -> dict:
    """One book from day `anchor` to the last decision day, checking every EVERY days from
    anchor + offset. `bar` is the buy bar by test year. Returns the daily account, the trades and
    one line of counts per check."""
    O, C, Cf, cost, fund = mk["O"], mk["C"], mk["Cf"], mk["cost"], mk["fund"]
    dates, tickers, sector, lev = mk["dates"], mk["tickers"], mk["sector"], mk["leveraged"]
    rate = lambda d, j: float(cost[d, j]) if np.isfinite(cost[d, j]) else 0.0  # noqa: E731
    end = max(by_day)
    cash, fund_sh = mk["equity0"], 0.0
    book: dict[int, dict] = {}          # j -> shares, decided (day), entry (day), paid
    sells: list[tuple[int, str]] = []
    buys: list[tuple[int, float]] = []
    daily, trades, checks = [], [], []
    prev_stock = 0.0

    def sold_row(d, j, h, price, fee, reason, no_open=False):
        value = h["shares"] * price
        trades.append({"date": dates[d], "ticker": tickers[j], "side": "sell", "shares": h["shares"],
                       "price": price, "value": value, "cost": fee, "reason": reason,
                       "pnl": value - fee - h["paid"], "days_held": d - h["entry"],
                       "days_from_decision": d - 1 - h["decided"], "no_open": bool(no_open)})

    for d in range(anchor, end + 1):
        bought = sold = fee_stock = fee_fund = fund_traded = 0.0
        if d > anchor:  # ---- fills at today's open: sells, then buys, then the rest goes to (or comes from) the fund
            for j, reason in sells:
                h = book.pop(j, None)
                if h is None:
                    continue
                no_open = not np.isfinite(O[d, j])  # no bar today (halted, or a removed frozen-price bar): last price
                price = float(Cf[d, j] if no_open else O[d, j])
                fee = h["shares"] * price * rate(d - 1, j)
                cash += h["shares"] * price - fee
                sold += h["shares"] * price - fee
                fee_stock += fee
                sold_row(d, j, h, price, fee, reason, no_open)
            fo = float(O[d, fund] if np.isfinite(O[d, fund]) else Cf[d, fund])
            fr = rate(d - 1, fund)
            for j, dollars in buys:
                price = float(O[d, j])
                if not np.isfinite(price) or price <= 0 or j in book:
                    continue
                r = rate(d - 1, j)
                funds = cash if cash >= 0 else cash / (1 - fr)          # what is there once the fund covers any shortfall
                funds += fund_sh * fo * (1 - fr)
                spend = min(dollars, funds / (1 + r))                    # no borrowing
                if spend <= 0.01:
                    continue
                fee = spend * r
                cash -= spend + fee
                bought += spend + fee
                fee_stock += fee
                book[j] = {"shares": spend / price, "decided": d - 1, "entry": d, "paid": spend + fee}
                trades.append({"date": dates[d], "ticker": tickers[j], "side": "buy", "shares": spend / price,
                               "price": price, "value": spend, "cost": fee, "reason": "entry", "pnl": np.nan,
                               "days_held": 0, "days_from_decision": 0, "no_open": False})
            if cash > 1e-9:      # spare money buys the fund
                fee = cash * fr
                fund_sh += (cash - fee) / fo
                fee_fund, fund_traded, cash = fee, cash, 0.0
            elif cash < -1e-9:   # the fund is sold to pay for the buys
                gross = -cash / (1 - fr)
                fund_sh -= gross / fo
                fee_fund, fund_traded, cash = gross + cash, gross, 0.0
        sells, buys = [], []

        # ---- a holding that stopped trading for good is sold at its last price; a flagged data break at the last good one
        for j in [j for j in book if mk["last"][j] < d]:
            h = book.pop(j)
            price = float(Cf[d, j]) * (mk["keep"] if mk["distress"][j] else 1.0)
            fee = h["shares"] * price * rate(int(mk["last"][j]), j)
            cash += h["shares"] * price - fee
            sold += h["shares"] * price - fee
            fee_stock += fee
            sold_row(d, j, h, price, fee, "delisted (distress)" if mk["distress"][j] else "delisted")
        if mk["breaks"] is not None:
            for j in [j for j in book if mk["breaks"][d, j]]:
                h = book.pop(j)
                price = float(Cf[d - 1, j])
                fee = h["shares"] * price * rate(d - 1, j)
                cash += h["shares"] * price - fee
                sold += h["shares"] * price - fee
                fee_stock += fee
                sold_row(d, j, h, price, fee, "data break")

        # ---- value the book at the close
        stock = float(sum(h["shares"] * Cf[d, j] for j, h in book.items()))
        fund_value = fund_sh * float(Cf[d, fund])
        equity = cash + stock + fund_value
        daily.append({"date": dates[d], "equity": equity, "stock": stock, "fund": fund_value, "cash": cash,
                      "positions": len(book), "bought": bought, "sold": sold, "fee_stock": fee_stock,
                      "fee_fund": fee_fund, "fund_traded": fund_traded, "stock_before": prev_stock})
        prev_stock = stock

        # ---- at the close of a check day, decide tomorrow's orders
        if d not in by_day or (d - anchor) % EVERY != offset:
            continue
        tj, f, top = by_day[d]
        level = float(bar.get(int(mk["year"][d]), np.inf))
        where = {int(j): i for i, j in enumerate(tj)}
        exits = {}
        for j, h in book.items():
            i = where.get(j)
            if i is None or not np.isfinite(f[i]):
                exits[j] = "no longer ranked"
            elif not (top[i] or f[i] >= level):
                exits[j] = "left the top fifth"
            elif d - h["decided"] >= MAX_DAYS:
                exits[j] = "time limit"
        free = cap - (len(book) - len(exits))
        slot = equity / CAP
        in_sector: dict = {}
        in_lev = 0.0
        for j, h in book.items():
            if j not in exits:
                v = h["shares"] * Cf[d, j]
                if sector[j] is not None:   # a name without a sector (a fund) isn't counted against any sector
                    in_sector[sector[j]] = in_sector.get(sector[j], 0.0) + v
                in_lev += v * bool(lev[j])
        over = np.isfinite(f) & (f >= level)
        seen = {"over": int(over.sum()), "held": 0, "avoid": 0, "no price": 0, "no slot": 0, "sector cap": 0,
                "leveraged cap": 0}
        for i in np.argsort(-np.where(over, f, -np.inf), kind="stable")[:seen["over"]]:  # highest forecast first
            j = int(tj[i])
            if j in book or j == fund:
                seen["held"] += 1
            elif mk["veto"][d, j]:
                seen["avoid"] += 1
            elif not np.isfinite(C[d, j]):
                seen["no price"] += 1
            elif free <= 0:
                seen["no slot"] += 1
            elif sector[j] is not None and in_sector.get(sector[j], 0.0) + slot > SECTOR_CAP * equity:
                seen["sector cap"] += 1
            elif lev[j] and in_lev + slot > LEVERAGED_CAP * equity:
                seen["leveraged cap"] += 1
            else:
                buys.append((j, slot))
                free -= 1
                if sector[j] is not None:
                    in_sector[sector[j]] = in_sector.get(sector[j], 0.0) + slot
                in_lev += slot * bool(lev[j])
        sells = list(exits.items())
        checks.append({"date": dates[d], "ranked": int(np.isfinite(f).sum()), "over the bar": seen["over"],
                       "already held": seen["held"], "on the avoid list": seen["avoid"],
                       "no free slot": seen["no slot"], "sector cap": seen["sector cap"],
                       "leveraged cap": seen["leveraged cap"], "buys": len(buys), "sells": len(exits),
                       "holdings before": len(book), "holdings after": len(book) - len(exits) + len(buys)})

    cols = ["date", "ticker", "side", "shares", "price", "value", "cost", "reason", "pnl", "days_held",
            "days_from_decision", "no_open"]
    check_cols = ["date", "ranked", "over the bar", "already held", "on the avoid list", "no free slot",
                  "sector cap", "leveraged cap", "buys", "sells", "holdings before", "holdings after"]
    return {"daily": pd.DataFrame(daily).set_index("date"), "trades": pd.DataFrame(trades, columns=cols),
            "checks": pd.DataFrame(checks, columns=check_cols), "offset": offset}


def start_days() -> list[int]:
    from analyst.portfolio import offsets_for

    return offsets_for(EVERY, OFFSETS)


def trade_all(mk: dict, by_day: dict, bar: pd.Series, anchor: int, cap: int = CAP) -> list[dict]:
    return [trade(mk, by_day, bar, anchor, o, cap) for o in start_days()]


def _held(sims: list[dict]) -> pd.DataFrame:
    """Holdings on every day from each book's first check on, one column per start day."""
    return pd.concat([s["daily"]["positions"][s["daily"].index >= s["checks"]["date"].min()].rename(s["offset"])
                      for s in sims if len(s["checks"])], axis=1)


def _held_by_year(held: pd.DataFrame) -> pd.DataFrame:
    long = held.stack()
    out = long.groupby(long.index.get_level_values(0).year).agg(["min", "median", "max"])
    out.index.name = "year"
    return out


# --- the count check: counts only, no returns --------------------------------------------------------------
def _summary(sims: list[dict]) -> dict:
    """Counts across the four start days: holdings on every day from each book's first check on,
    and how often names over the bar went unbought for want of a slot."""
    held = _held(sims).stack()
    checks = pd.concat([s["checks"] for s in sims], ignore_index=True)
    return {"median holdings": float(held.median()) if len(held) else 0.0,
            "min": int(held.min()) if len(held) else 0, "max": int(held.max()) if len(held) else 0,
            "cap binds": float((checks["no free slot"] > 0).mean()) if len(checks) else 0.0,
            "median over the bar": float(checks["over the bar"].median()) if len(checks) else 0.0,
            "median buys": float(checks["buys"].median()) if len(checks) else 0.0,
            "median sells": float(checks["sells"].median()) if len(checks) else 0.0}


def reset_rule(table: pd.DataFrame) -> tuple[float, str]:
    """The testing lead's rule, written before the check ran: at the 98th percentile, median holdings
    under 10 or the cap binding at more than half the checks moves the bar to whichever listed
    percentile has median holdings closest to 25 (ties go to the higher percentile). Otherwise 98 stays."""
    now = table.loc[BAR]
    if now["median holdings"] >= RESET_BELOW and now["cap binds"] <= RESET_BINDS:
        return BAR, (f"median holdings {now['median holdings']:.0f} (not under {RESET_BELOW}) and the cap binds at "
                     f"{now['cap binds']:.0%} of checks (not over {RESET_BINDS:.0%}): the bar stays at the "
                     f"{BAR:g}th percentile")
    gap = (table["median holdings"] - RESET_TARGET).abs()
    pick = float(max(q for q in table.index if np.isclose(gap[q], gap.min())))
    return pick, (f"median holdings {now['median holdings']:.0f} and the cap binds at {now['cap binds']:.0%} of "
                  f"checks, so by the rule the bar moves to the {pick:g}th percentile, whose median holdings "
                  f"({table.loc[pick, 'median holdings']:.0f}) are closest to {RESET_TARGET}")


def persistence(by_day: dict, anchor: int) -> pd.DataFrame:
    """Of the names in their bucket's top fifth on a G1 period day, the share still there 1, 3, 6
    and 13 checks later (counts from the forecasts alone)."""
    days = sorted(d for d in by_day if (d - anchor) % EVERY == 0)
    tops = {d: set(by_day[d][0][by_day[d][2]].tolist()) for d in days}
    rows = []
    for k in (1, 3, 6, 13):
        shares = [len(tops[a] & tops[b]) / len(tops[a]) for a, b in zip(days, days[k:]) if tops[a]]
        rows.append({"checks later": k, "trading days": k * EVERY,
                     "still in the top fifth": float(np.mean(shares)) if shares else np.nan})
    return pd.DataFrame(rows).set_index("checks later")


def counts(settings: dict, features=None, model: dict | None = None) -> dict:
    """`wide --book-counts`: how the book would be populated, in counts only. No return, price or
    dollar figure is printed or saved, and nothing is logged."""
    from analyst.data.panel import data_stamp
    from analyst.diagnostics import md_table, save_report

    b, same, g1_row, _ = _prepare(settings, features, model, "The count check")
    panel = b["panel"]
    by_day, anchor, bars = inputs(panel, b)
    mk = market(panel, b["labels"], b["settings"])
    print(f"Counting the book on {len(by_day):,} decision days, four start days, at {len(BARS_SHOWN)} bars...")
    sims = {q: trade_all(mk, by_day, bars[f"bar {q:g}"], anchor) for q in BARS_SHOWN}
    table = pd.DataFrame({q: _summary(s) for q, s in sims.items()}).T.rename_axis("bar (percentile)")
    pick, why = reset_rule(table)

    main = sims[BAR]
    checks = pd.concat([s["checks"].assign(start=s["offset"]) for s in main], ignore_index=True)
    checks["year"] = pd.DatetimeIndex(checks["date"]).year
    cols = ["ranked", "over the bar", "on the avoid list", "no free slot", "buys", "sells", "holdings after"]
    by_year = checks.groupby("year")[cols].median()
    by_year.insert(0, "checks", checks.groupby("year").size())
    by_year["cap binds"] = checks.assign(b=checks["no free slot"] > 0).groupby("year")["b"].mean()
    held = _held(main)
    held_year = _held_by_year(held)
    by_start = pd.DataFrame({"min": held.min(), "median": held.median(), "max": held.max(),
                             "checks": [len(s["checks"]) for s in main],
                             "buys per check": [s["checks"]["buys"].mean() for s in main],
                             "sells per check": [s["checks"]["sells"].mean() for s in main]}).rename_axis("start day")
    tr = pd.concat([s["trades"] for s in main], ignore_index=True)
    out = tr[tr["side"] == "sell"]
    exits = out.groupby("reason").agg(count=("reason", "size"), median=("days_from_decision", "median"),
                                      q1=("days_from_decision", lambda x: x.quantile(0.25)),
                                      q3=("days_from_decision", lambda x: x.quantile(0.75))).rename(columns={
                                          "median": "median days held", "q1": "a quarter under", "q3": "a quarter over"})
    stay = persistence(by_day, anchor)
    barsy = bars.rename(columns=lambda c: c.replace("bar ", "") + "th").rename_axis("test year")
    n0, f0 = "{:,.0f}".format, "{:.0%}".format
    text = "\n".join([
        "# Count check: R9-1's book, counts only", "",
        f"**No returns here, and nothing is logged.** This shows how full the book would be and how much it would "
        f"trade under the frozen rule: buy bar at the {BAR:g}th percentile of each year's model's forecasts on its "
        f"training rows, at most {CAP} holdings of {1 / CAP:.0%} each, kept while in the bucket's top fifth or "
        f"still over the bar, sold at {MAX_DAYS} trading days at the latest, checked every {EVERY} trading days on "
        f"four start days ({', '.join(map(str, start_days()))} days into the cycle).", "",
        f"Same forecasts as the counted run (test {int(float(g1_row['test_no']))}): yes. Same "
        f"{same['periods_now']} period dates; correlation of the two series of periods {same['corr']:.4f}. "
        f"Data version now {panel.version}, then {g1_row['data_version']}.", "",
        "## The reset rule (written before this ran)", "",
        f"If at the {BAR:g}th percentile the median holdings are under {RESET_BELOW}, or the cap binds at more than "
        f"{RESET_BINDS:.0%} of checks, the bar becomes whichever percentile below has median holdings closest to "
        f"{RESET_TARGET} (ties go to the higher percentile); otherwise {BAR:g} stays. Applied once, from this run.", "",
        f"**Reading: {why}.**", "",
        md_table(table, {"median holdings": n0, "min": n0, "max": n0, "cap binds": f0, "median over the bar": n0,
                         "median buys": n0, "median sells": n0}), "",
        "\"Cap binds\" is the share of checks at which a name over the bar went unbought because all "
        f"{CAP} slots were full. Medians are per check for one start day's book.", "",
        f"## At the {BAR:g}th percentile: each check, by year (medians over the four start days)", "",
        md_table(by_year, {c: n0 for c in by_year.columns if c != "cap binds"} | {"cap binds": f0}), "",
        "A check is one trading morning every 21 trading days, so buys and sells per check are about buys and "
        "sells per month for one book.", "",
        "## Holdings by year (every day, all four start days)", "", md_table(held_year, {c: n0 for c in held_year}), "",
        "## Each start day", "",
        md_table(by_start, {"min": n0, "median": n0, "max": n0, "checks": n0, "buys per check": "{:.1f}".format,
                            "sells per check": "{:.1f}".format}), "",
        "## Why holdings ended, and after how many trading days from the buy decision", "",
        md_table(exits, {c: n0 for c in exits.columns}) if len(exits) else "No holding ended.", "",
        "## How long names stay in their bucket's top fifth", "",
        md_table(stay, {"trading days": n0, "still in the top fifth": f0}), "",
        "## The buy bars by test year (forecast of the rank, 0 to 1)", "",
        md_table(barsy, {c: "{:.4f}".format for c in barsy.columns}), "",
        wide.describe_match(b["match"]), "", wide.describe_funds(b["funds"]), "", data_stamp(panel), ""])
    save_report(settings, "diagnostic", "r9_1_book_counts", text,
                {"checks.csv": checks, "bars.csv": table.reset_index()})
    return {"table": table, "bar": pick, "why": why, "by_year": by_year, "by_start": by_start, "exits": exits,
            "persistence": stay, "checks": checks, "text": text}


# --- the test -----------------------------------------------------------------------------------------------
def _yearly(s: pd.Series) -> float:
    s = s.dropna()
    years = (len(s) - 1) / 252
    return float((s.iloc[-1] / s.iloc[0]) ** (1 / years) - 1) if years > 0 and s.iloc[0] > 0 else np.nan


def _line(s: pd.Series) -> dict:
    r = s.dropna().pct_change().dropna()
    return {"per yr": _yearly(s), "Sharpe": float(r.mean() / r.std() * np.sqrt(252)) if r.std() > 0 else np.nan,
            "max DD": float((s / s.cummax() - 1).min())}


def money_in_stocks(daily: pd.DataFrame) -> pd.Series:
    """The money at work in stocks on each day: yesterday's holdings plus any new money put in at
    the open (buys beyond what the day's sales paid for). Money from a sale that goes straight
    into a buy at the same open was already in stocks, so it is counted once."""
    return daily["stock_before"] + (daily["bought"] - daily["sold"]).clip(lower=0)


def stock_returns(daily: pd.DataFrame, gross: bool = False) -> pd.Series:
    """The stock part's daily return per dollar invested: each day's gain on the stocks held, over
    the money at work in them that day. Net of the stocks' own trading costs unless `gross`. Zero
    on days with nothing in stocks."""
    base = money_in_stocks(daily)
    gain = daily["stock"] - daily["stock_before"] - daily["bought"] + daily["sold"]
    if gross:
        gain = gain + daily["fee_stock"]
    return (gain / base.where(base > 0)).fillna(0.0)


def stock_part(daily: pd.DataFrame, gross: bool = False) -> pd.Series:
    """The stock part per dollar invested, chained. Days with nothing in stocks are flat, so any
    comparison must leave those days out of the other side too (see `invested`)."""
    return (1 + stock_returns(daily, gross)).cumprod()


def in_stocks(daily: pd.DataFrame) -> pd.Series:
    """The days the book had money in stocks."""
    return money_in_stocks(daily) > 0


def same_days(daily: pd.DataFrame, universe: pd.Series) -> pd.Series:
    """The universe chained over the days the book had money in stocks and flat on the others:
    the stock part's fair yardstick."""
    return (1 + universe.pct_change().fillna(0.0).where(in_stocks(daily), 0.0)).cumprod()


def _on_days(r: pd.Series) -> dict:
    """A line for daily returns over a chosen set of days: the yearly rate is per year of those days."""
    n = len(r)
    if n == 0:
        return {"per yr": np.nan, "Sharpe": np.nan, "max DD": np.nan}
    level = (1 + r).cumprod()
    return {"per yr": float(level.iloc[-1] ** (252 / n) - 1),
            "Sharpe": float(r.mean() / r.std() * np.sqrt(252)) if n > 1 and r.std() > 0 else np.nan,
            "max DD": float(min((level / level.cummax() - 1).min(), level.min() - 1))}


def invested(daily: pd.DataFrame, universe: pd.Series, since: str | None = None) -> dict:
    """The stock part against the universe on the days the book had money in stocks, both stated
    per year invested (252 such days). A day with nothing in stocks counts for neither side."""
    on = in_stocks(daily)
    if since is not None:
        on = on & (daily.index >= since)
    net, gross = _on_days(stock_returns(daily)[on]), _on_days(stock_returns(daily, gross=True)[on])
    uni = _on_days(universe.pct_change().fillna(0.0)[on])
    return {"days": int(on.sum()), "net": net["per yr"], "gross": gross["per yr"], "universe": uni["per yr"],
            "lines": {"net": net, "gross": gross, "universe": uni}}


def before_costs(daily: pd.DataFrame) -> pd.Series:
    """The whole book before all trading costs: each day's return with that day's stock and fund
    fees added back, chained from the first day's value."""
    e = daily["equity"]
    r = ((e.diff() + daily["fee_stock"] + daily["fee_fund"]) / e.shift(1)).fillna(0.0)
    return e.iloc[0] * (1 + r).cumprod()


def blend(daily: pd.DataFrame, universe: pd.Series, fund: pd.Series) -> pd.Series:
    """Research's matched benchmark: each day, yesterday's share in stocks x the equal-weight
    universe's return + the rest x the fund's return. No costs."""
    w = (daily["stock"] / daily["equity"]).shift(1).fillna(0.0)
    r = w * universe.pct_change().fillna(0.0) + (1 - w) * fund.pct_change().fillna(0.0)
    return (1 + r).cumprod()


def ranking_set(panel, b: dict, idx: pd.DatetimeIndex) -> pd.Series:
    """Description only: every name the model ranked, held in equal weights and reset on each G1
    period day, before costs. A name that stops trading drops out of the average from that day."""
    R = panel.ret.to_numpy()
    days = panel.dates.get_indexer(idx)
    names = {int(di): g["tj"].to_numpy() for di, g in b["pred"].groupby("di")}
    starts = np.array(sorted(names))
    out = np.zeros(len(days))
    for i, d in enumerate(days):
        k = np.searchsorted(starts, d, side="left") - 1  # the last period day before d
        if k < 0:
            continue
        r = R[d, names[int(starts[k])]]
        out[i] = np.nanmean(r) if np.isfinite(r).any() else 0.0
    return pd.Series(np.cumprod(1 + out), index=idx)


def combine(sims: list[dict]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The four books as one: each a quarter of the money."""
    k = len(sims)
    daily = sum(s["daily"] for s in sims) / k
    tr = []
    for s in sims:
        t = s["trades"].copy()
        for c in ("shares", "value", "cost", "pnl"):
            t[c] = t[c] / k
        tr.append(t.assign(start=s["offset"]))
    trades = pd.concat(tr, ignore_index=True).sort_values("date", kind="stable")
    return daily, trades


def bar_description(panel, labels, b: dict, bars: pd.Series) -> tuple[pd.DataFrame, dict]:
    """Description only, never a test or a gate: on the G1 period days, before costs, the
    style-neutral return of (a) the names at or above the buy bar and (b) G1's whole top fifth,
    period by period, in test 41's rows and buckets."""
    uni = panel.universe.to_numpy()
    adv = panel.avg_dollar_volume.to_numpy()
    R = panel.ret.to_numpy()
    X = labels.excess.to_numpy()
    sectors = neutral.sector_codes(panel)
    year = panel.dates.year.to_numpy()
    keep = b["keep"]
    rows = []
    for di, g in b["pred"].groupby("di", sort=True):
        liquid = neutral.liquid_half(adv[di], uni[di])
        if keep is not None:
            liquid = liquid & keep
        if liquid.sum() < 5 * neutral.MIN_BUCKET:
            continue
        vals = np.full(len(panel.tickers), np.nan)
        vals[g["tj"].to_numpy()] = g["forecast"].to_numpy(dtype=float)
        bucket = neutral.buckets_row(liquid, neutral.realized_vol(R, di), sectors)
        fifth, _ = neutral.neutral_row(vals, X[di], bucket)
        ok = (bucket >= 0) & np.isfinite(X[di])
        with np.errstate(invalid="ignore"):
            chosen = ok & (vals >= float(bars.get(int(year[di]), np.inf)))
        if chosen.any():
            means = pd.Series(X[di][ok]).groupby(bucket[ok]).mean()
            a = float((X[di][chosen] - means.reindex(bucket[chosen]).to_numpy()).mean())
        else:
            a = np.nan
        rows.append({"date": panel.dates[di], "over the bar": a, "top fifth": fifth,
                     "names over the bar": int(chosen.sum())})
    t = pd.DataFrame(rows)
    t["difference"] = t["over the bar"] - t["top fifth"]
    stats = {k: neutral.stats(t[k]) for k in ("over the bar", "top fifth", "difference")}
    return t, stats


def run(settings: dict, log: bool = False, note: str = "", features=None, model: dict | None = None) -> dict:
    from analyst import portfolio, runlog
    from analyst.data.panel import data_stamp
    from analyst.diagnostics import md_table
    from analyst.experiments import Result, finish
    from analyst.metrics import pct, sidak_alpha
    from analyst.portfolio import money

    if not log:
        raise SystemExit("The book runs one way: `wide --book --log`, counted in the run log as one test. "
                         "There's no unlogged look at its result (`wide --book-counts` shows counts only). "
                         "Nothing was fitted.")
    prior = runlog.read(settings)
    if len(prior) and (prior["name"] == NAME).any():
        raise SystemExit(f"The book is not run: {NAME} is already in the run log. It is one design, run once; "
                         f"a different book is a new design and a new test. Nothing was fitted.")
    b, same, g1_row, g1_file = _prepare(settings, features, model, "The book")
    g1_no = int(float(g1_row["test_no"]))
    panel, labels, s = b["panel"], b["labels"], b["settings"]
    identity = (f"this run's G1 spread {pct(same['mean_now'], 3)} a period over {same['periods_now']} periods "
                f"against test {g1_no}'s saved {pct(same['mean_then'], 3)} over {same['periods_then']}; same dates: "
                f"yes; correlation of the two series {same['corr']:.4f}; largest single-period gap "
                f"{pct(same['largest_gap'], 3)} ({same['largest_gap_date']}). Data version now {panel.version}, "
                f"then {g1_row['data_version']}.")
    print(f"Forecasts are the counted run's: {identity}")

    by_day, anchor, bars = inputs(panel, b)
    bar = bars[f"bar {BAR:g}"]
    mk = market(panel, labels, s)
    fund = mk["fund_name"]
    print(f"Trading the book on {len(by_day):,} decision days, four start days...")
    sims = trade_all(mk, by_day, bar, anchor)
    d, tr = combine(sims)
    equity0 = mk["equity0"]
    cfg = {"benchmark": s["portfolio"].get("benchmark", "universe"), "second_benchmark": fund}
    bench = portfolio._benchmark(panel, cfg, d.index)
    d["benchmark"] = bench / bench.iloc[0] * equity0
    d["spy"] = portfolio._buy_and_hold(panel, labels, cfg, d.index, equity0)
    d["invested"] = d["stock"] / d["equity"]
    d["stress"] = False
    m = portfolio._metrics(d, tr, panel, labels)
    m["spy_name"] = fund
    years = len(d) / 252
    m["fund_cost_drag"] = float(d["fee_fund"].sum() / d["equity"].mean() / years)
    test_no = runlog.tests_so_far(settings) + 1
    p_bar = sidak_alpha(settings["gates"]["alpha"], test_no)
    spy = m.get("spy_cagr", np.nan)
    fund_px = panel.close[fund].reindex(d.index).ffill()
    late = lambda x: x[x.index >= "2016-01-01"]  # noqa: E731

    # ---- the three comparisons: whole book vs SPY, whole book vs the matched blend, stock part vs the universe.
    # The stock part and the universe are both counted only on days the book had money in stocks, per year invested.
    def read(daily: pd.DataFrame) -> dict:
        mix, inv = blend(daily, bench, fund_px), invested(daily, bench)
        since = daily.index[daily["stock"] > 0]
        held = daily.loc[since[0]:] if len(since) else daily
        return {"book per yr": _yearly(daily["equity"]), "vs SPY": _yearly(daily["equity"]) - spy,
                "vs blend": _yearly(daily["equity"]) - _yearly(mix), "blend per yr": _yearly(mix),
                "book before costs": _yearly(before_costs(daily)),
                "days in stocks": inv["days"] / len(daily),
                "stock part per yr": inv["net"], "universe those days": inv["universe"],
                "stock part vs universe": inv["net"] - inv["universe"],
                "stock part before costs": inv["gross"], "Sharpe": _line(daily["equity"])["Sharpe"],
                "max DD": _line(daily["equity"])["max DD"],
                "in stocks": float((held["stock"] / held["equity"]).mean()),
                "in SPY": float((held["fund"] / held["equity"]).mean()),
                "median holdings": float(held["positions"].median())}

    offs = pd.DataFrame({sm["offset"]: read(sm["daily"]) for sm in sims}).T.rename_axis("start day")
    all4 = read(d)
    n_off = len(offs)
    ahead = {k: int((offs[k] > 0).sum()) for k in ("vs SPY", "vs blend", "stock part vs universe")}
    net, mix = stock_part(d), blend(d, bench, fund_px)
    inv, inv_late = invested(d, bench), invested(d, bench, since="2016-01-01")
    net_u, gross_u = all4["stock part vs universe"], all4["stock part before costs"] - all4["universe those days"]
    net_u_late = inv_late["net"] - inv_late["universe"] if inv_late["days"] > 252 else np.nan
    blend_late = _yearly(late(d["equity"])) - _yearly(late(mix)) if len(late(d)) > 252 else np.nan
    # the cost rule, on the whole book: 1 - (after costs - blend) / (before all trading costs - blend)
    book_gross = all4["book before costs"] - all4["blend per yr"]
    share_book = 1 - all4["vs blend"] / book_gross if book_gross > 0 else np.nan
    share = 1 - net_u / gross_u if gross_u > 0 else np.nan          # the same on the stock part: description only
    said = lambda x: f"{x:.0%}" if np.isfinite(x) else "no gain before costs"  # noqa: E731
    drops = pd.DataFrame([
        ("Whole book against the matched blend, after costs, whole period", pct(all4["vs blend"]) + " a year"),
        ("Whole book against the matched blend, after 2015", pct(blend_late) + " a year"),
        ("Whole book before all trading costs against the matched blend", pct(book_gross) + " a year"),
        ("Costs as a share of that gain before costs (the cost rule)", said(share_book)),
        (f"Whole book against {fund} buy and hold, after costs (ledger rule 6)", pct(all4["vs SPY"]) + " a year"),
        ("Description: stock part against the equal-weight universe on the days the book held stocks, after "
         "costs, per year invested", pct(net_u) + " a year"),
        ("Description: the same after 2015", pct(net_u_late) + " a year"),
        ("Description: the same before costs", pct(gross_u) + " a year"),
        ("Description: costs as a share of the stock part's gain before costs", said(share)),
        ("Days with money in stocks", f"{inv['days']:,} of {len(d):,} ({inv['days'] / len(d):.0%})"),
    ], columns=["comparison", "result"]).set_index("comparison")

    lines = pd.DataFrame({"Book (four start days)": _line(d["equity"]), f"{fund} buy and hold": _line(d["spy"]),
                          f"Matched blend (stock share x universe + the rest x {fund}, no costs)": _line(mix),
                          "Whole book before all trading costs": _line(before_costs(d)),
                          "Equal-weight universe": _line(d["benchmark"]),
                          "Stock part per dollar invested, after costs (days in stocks)": inv["lines"]["net"],
                          "Stock part per dollar invested, before costs (days in stocks)": inv["lines"]["gross"],
                          "Equal-weight universe on those same days": inv["lines"]["universe"],
                          "Every ranked name, equal weight, before costs (description only)":
                              _line(ranking_set(panel, b, d.index))}).T.rename_axis("")

    # ---- holdings, trading, months and years
    held = _held(sims)
    held_year = _held_by_year(held) if len(held) else pd.DataFrame()
    checks = pd.concat([sm["checks"].assign(start=sm["offset"]) for sm in sims], ignore_index=True)
    series = pd.DataFrame({"book": d["equity"], fund: d["spy"], "blend": mix, "universe": d["benchmark"],
                           "stock part": net, "universe, same days": same_days(d, bench)})
    month = series.resample("ME").last().pct_change().dropna(how="all")
    up = month["universe"] > 0
    updown = pd.DataFrame({"months": [int(up.sum()), int((~up).sum())],
                           **{c: [month.loc[up, c].mean(), month.loc[~up, c].mean()] for c in series.columns}},
                          index=pd.Index(["universe up", "universe down"], name="month"))
    year_end = series.resample("YE").last()
    by_year = pd.concat([series.iloc[[0]], year_end]).pct_change().iloc[1:]
    by_year.index = pd.Index(year_end.index.year, name="year")
    by_year["book minus " + fund] = by_year["book"] - by_year[fund]
    by_year["book minus blend"] = by_year["book"] - by_year["blend"]
    by_year["stock part minus universe, same days"] = by_year["stock part"] - by_year["universe, same days"]

    sells = tr[tr["side"] == "sell"]
    exits = (sells.groupby("reason").agg(count=("pnl", "size"), total=("pnl", "sum"), average=("pnl", "mean"),
                                         days=("days_from_decision", "median"))
             .rename(columns={"total": "total $", "average": "average $", "days": "median days from the buy decision"})
             if len(sells) else pd.DataFrame())
    names = lambda t: ", ".join(sorted(set(t["ticker"].astype(str)))[:40]) or "none"  # noqa: E731
    no_open = sells[sells["no_open"].astype(bool)]
    gone = sells[sells["reason"].astype(str).str.startswith("delisted")]
    broke = sells[sells["reason"] == "data break"]

    desc, dstats = bar_description(panel, labels, b, bar)
    shown = ("not shown" if not np.isfinite(dstats["difference"]["t"]) or abs(dstats["difference"]["t"]) < 2
             else "shown higher" if dstats["difference"]["t"] > 0 else "shown lower")
    dtable = pd.DataFrame(dstats).T[["periods", "mean", "se", "t"]].rename_axis("style-neutral, per 21 days, before costs")

    headline = (f"R9-1 book (up to {CAP} holdings, the rest in {fund}), average of {n_off} start days, after costs: "
                f"{money(equity0)} became {money(m['final_equity'])} ({m['start']} to {m['end']}), {m['cagr']:.1%} a "
                f"year against {fund} buy and hold {spy:.1%} (ahead on {ahead['vs SPY']} of {n_off} start days), "
                f"the matched blend {all4['blend per yr']:.1%} (ahead on {ahead['vs blend']} of {n_off}) and the "
                f"equal-weight universe {m['bench_cagr']:.1%}; the stock part earned {pct(net_u)} a year over the "
                f"universe on the days it held stocks (ahead on {ahead['stock part vs universe']} of {n_off}); Sharpe "
                f"{m['sharpe']:.2f} vs {fund} {m.get('spy_sharpe', np.nan):.2f}; worst drawdown "
                f"{m['max_drawdown']:.1%} vs {m.get('spy_max_drawdown', np.nan):.1%}; median holdings "
                f"{all4['median holdings']:.0f}, {all4['in stocks']:.0%} in stocks")
    hypothesis = ("The G1 edge survives in a book of up to 50 stocks after costs, with spare money in SPY "
                  "(research plan r9-1-wide-model.md, 'G4 as redesigned by Derek', written before the run).")
    gates = [
        (f"Ahead of {fund} buy and hold after costs (ledger rule 6)", bool(m["cagr"] > spy), f"{m['cagr']:.1%} vs {spy:.1%}"),
        (f"Ahead of {fund} on at least 3 of {n_off} start days", ahead["vs SPY"] >= 3, f"{ahead['vs SPY']} of {n_off}"),
        ("Ahead of the matched blend after costs", bool(all4["vs blend"] > 0), pct(all4["vs blend"]) + " a year"),
        (f"Ahead of the blend on at least 3 of {n_off} start days", ahead["vs blend"] >= 3, f"{ahead['vs blend']} of {n_off}"),
        ("Stock part ahead of the equal-weight universe after costs, on the days it held stocks", bool(net_u > 0),
         pct(net_u) + " a year"),
        (f"Stock part ahead on at least 3 of {n_off} start days", ahead["stock part vs universe"] >= 3,
         f"{ahead['stock part vs universe']} of {n_off}"),
        (f"Better risk-adjusted return than {fund} (Sharpe)", bool(m["sharpe"] > m.get("spy_sharpe", np.nan)),
         f"{m['sharpe']:.2f} vs {m.get('spy_sharpe', np.nan):.2f}"),
        ("Reason written down", True, "yes"),
    ]

    p2, p4, n0, f0 = "{:.2%}".format, "{:.2f}".format, "{:,.0f}".format, "{:.0%}".format
    extra = [
        "", "## How to read this", "",
        f"Test #{test_no}. A book of a few dozen stocks is too noisy to prove an edge, so this is read as economics: "
        f"is the four-book average ahead after costs, and on at least three of the four start days. Every number "
        f"is after the cost model unless it says otherwise, including the cost of moving money in and out of "
        f"{fund}. \"Stock part per dollar invested\" is the return on the money that was in stocks, so the {fund} "
        f"holding doesn't blur it. It is set against the universe only on the days the book had money in stocks, "
        f"and both are stated per year invested (252 such days), so a stretch with no holdings counts for neither "
        f"side. In the monthly and yearly tables \"universe, same days\" is the universe over those days only. "
        f"The cost rule is read on the whole book: the gain over the matched blend before any trading cost "
        f"(stock and {fund} fees added back), and how much of it costs took. A holding that stops trading is sold at its last price (less the penalty when "
        f"it left in distress). The significance figure in Numbers (p against the universe) is {m['p']:.4f} "
        f"against a bar of {p_bar:.5f}; it is not how this test is judged.", "",
        "## The comparisons", "", md_table(drops), "",
        md_table(lines, {"per yr": p2, "Sharpe": p4, "max DD": p2}), "",
        "## Each start day on its own", "",
        md_table(offs, {"book per yr": p2, "vs SPY": pct, "vs blend": pct, "blend per yr": p2,
                        "book before costs": p2, "days in stocks": f0, "universe those days": p2,
                        "stock part per yr": p2, "stock part vs universe": pct, "stock part before costs": p2,
                        "Sharpe": p4, "max DD": p2, "in stocks": f0, "in SPY": f0, "median holdings": n0}), "",
        f"The four together: {all4['in stocks']:.0%} in stocks and {all4['in SPY']:.0%} in {fund} on average, "
        f"stock turnover {m['turnover']:.1f}x the book a year, stock trading costs {m['cost_drag']:.2%} of the book "
        f"a year, {fund} trading costs {m['fund_cost_drag']:.2%}, beta to the universe {m['beta']:.2f}.", "",
        "## Holdings", "",
        (f"Across the four books, every day from each book's first check: fewest {int(held.min().min())}, median "
         f"{held.stack().median():.0f}, most {int(held.max().max())}. " if len(held) else "")
        + f"Per check (one trading morning every {EVERY} trading days, about a month): "
        f"{checks['buys'].mean():.1f} buys and {checks['sells'].mean():.1f} sells on average for one book; names "
        f"over the bar went unbought for want of a slot at {(checks['no free slot'] > 0).mean():.0%} of checks.", "",
        md_table(held_year, {c: n0 for c in held_year}) if len(held_year) else "", "",
        "## Up and down months (average monthly return)", "",
        md_table(updown, {c: pct for c in series.columns}), "",
        "## By year", "", md_table(by_year, {c: pct for c in by_year.columns}), "",
        "## Exits (all four books together, dollars for a quarter of the book each)", "",
        md_table(exits, {"count": n0, "total $": n0, "average $": n0, "median days from the buy decision": n0})
        if len(exits) else "No exits.", "",
        f"- Sold at the last price because there was no opening price that day (halted, or a frozen-price bar "
        f"that the cleaning removed): {len(no_open):,}. Names: {names(no_open)}.",
        f"- Stopped trading while held: {len(gone):,}. Names: {names(gone)}.",
        f"- Closed on a flagged data break: {len(broke):,}. Names: {names(broke)}.", "",
        f"## The buy bar by test year ({BAR:g}th percentile of the year's model's forecasts on its training rows)", "",
        md_table(bar.to_frame("buy bar (forecast of the rank, 0 to 1)").rename_axis("test year"),
                 {"buy bar (forecast of the rank, 0 to 1)": "{:.4f}".format}), "",
        "## Names over the buy bar against the whole top fifth (description only)", "",
        f"Not a test and not a gate; nothing in the book follows from it. On the G1 period days, before costs, in "
        f"test {g1_no}'s rows and buckets: the names at or above the buy bar averaged "
        f"{desc['names over the bar'].mean():.0f} a period (fewest {int(desc['names over the bar'].min())}, most "
        f"{int(desc['names over the bar'].max())}). Read by the rule written beforehand (two standard errors of "
        f"the difference): **{shown}**.", "",
        md_table(dtable, {"periods": n0, "mean": pct, "se": pct, "t": p4}), "",
        "## Same forecasts as the counted G1 run", "",
        f"Identity check only (never a replacement for test {g1_no}'s logged result, and not logged): {identity} "
        f"Compared with `{g1_file.parent.name}/periods.csv`.", "",
        wide.describe_match(b["match"]), "", wide.describe_funds(b["funds"]), "", data_stamp(panel),
    ]
    rule = {"cap": CAP, "bar_percentile": BAR, "max_days": MAX_DAYS, "check_every": EVERY,
            "start_days": start_days(), "sector_cap": SECTOR_CAP, "leveraged_cap": LEVERAGED_CAP,
            "spare_money_in": fund, "starting_equity": equity0}
    record = {"type": "book", "idea_id": "R9-1", "name": NAME, "hypothesis": hypothesis, "rule": rule,
              "buy_bar_by_year": {int(y): round(float(v), 6) for y, v in bar.items()},
              "model": {**wide.MODEL, **(model or {})}, "setup": b["setup"], "identity_check": same, "g1_test": g1_no}
    metrics = ({k: v for k, v in m.items() if k != "regimes"}
               | {f"all4_{k.replace(' ', '_')}": v for k, v in all4.items()}
               | {"stock_part_vs_universe_after_2015": net_u_late, "vs_blend_after_2015": blend_late,
                  "stock_part_gross_vs_universe": gross_u, "cost_share_of_gross": share,
                  "book_gross_vs_blend": book_gross, "cost_share_whole_book": share_book,
                  "days_in_stocks": inv["days"],
                  "ahead_of_spy_start_days": ahead["vs SPY"], "ahead_of_blend_start_days": ahead["vs blend"],
                  "stock_part_ahead_start_days": ahead["stock part vs universe"],
                  "bar_minus_fifth": dstats["difference"]["mean"], "bar_minus_fifth_se": dstats["difference"]["se"]})
    used = [f for f, fam, _ in (features or wide.FEATURES) if fam not in b["dropped"]]
    res = Result("portfolio", NAME, headline, m["p"], p_bar, test_no, gates, metrics, {}, used, record)

    def write_extra(out):
        series.assign(stock_share=d["invested"], holdings=d["positions"]).to_csv(out / "daily.csv")
        tr.to_csv(out / "trades.csv", index=False)
        offs.to_csv(out / "start_days.csv")
        by_year.to_csv(out / "by_year.csv")
        checks.to_csv(out / "checks.csv", index=False)
        desc.to_csv(out / "bar_vs_fifth.csv", index=False)

    run_id = finish(settings, res, panel.version, note, quiet=True, extra_md=extra, write_extra=write_extra)
    report = Path(settings["runs_dir"]) / run_id / "report.md"
    print(report.read_text())
    print(f"\nReport: {report}")
    return {"headline": headline, "metrics": metrics, "by_offset": offs, "all4": all4, "drops": drops,
            "exits": exits, "daily": d, "trades": tr, "sims": sims, "test_no": test_no, "identity": same,
            "bars": bar, "description": dstats, "run_id": run_id, "lines": lines}
