"""Portfolio manager: turns daily conviction scores into trades, day by day, with a
fixed account, limited slots, volatility-based sizing, caps, stops and a market brake.

Timing matches real life: decisions use data up to today's close, orders fill at the
next day's open, and costs are charged on every buy and sell. Stocks that delist while
held are sold at their last traded price.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from analyst.features import feature
from analyst.macro import latest_beta
from analyst.metrics import block_bootstrap, by_group, fmt_p, pct

MACRO_SHOCKS = {  # series -> (shock size, how to describe it); level shocks in the series' own units
    "DGS10": (0.25, "10-year yield +0.25 pt"),
    "DTWEXBGS": ("1%", "dollar 1% stronger"),
    "DCOILWTICO": ("10%", "oil +10%"),
    "BAMLH0A0HYM2": (0.5, "credit spreads +0.5 pt"),
}


@dataclass
class Holding:
    j: int
    ticker: str
    shares: int
    entry_di: int
    entry_price: float
    cost_basis: float
    stop: float
    conviction: float
    sector: str | None
    leveraged: bool


@dataclass
class SimResult:
    daily: pd.DataFrame
    trades: pd.DataFrame
    holdings: pd.DataFrame
    risk_now: dict
    alerts: list
    metrics: dict
    params: dict
    breaches: dict = field(default_factory=dict)
    orders: pd.DataFrame = field(default_factory=pd.DataFrame)  # decided at the last close, for the next open


def _cfg(settings: dict, overrides: dict | None = None) -> dict:
    cfg = {**settings["portfolio"]}
    cfg["brake"] = {**settings["portfolio"].get("brake", {})}
    cfg["limits"] = {**settings["portfolio"].get("limits", {})}
    for key, value in (overrides or {}).items():
        if "." in key:
            a, b = key.split(".", 1)
            cfg[a] = {**cfg.get(a, {}), b: value}
        else:
            cfg[key] = value
    return cfg


PLAN_KEYS = {"hold_days", "hold_rank", "band_exit", "buy_rank", "veto", "rebalance_days", "rebalance_offset", "swap_margin", "max_swaps_per_day", "min_days_before_swap",
             "extend_if_high", "exit_conviction", "min_conviction"}


def plan_overrides(exp: dict) -> dict:
    """Portfolio settings from an experiment's `plan:` block, so each strategy carries its own exit rules.

        plan:
          stop: {kind: atr, atr: 4}   # or {kind: none}: hold to the planned exit
                                      # add only_when: stress to act only in a falling, stressed market
          hold_rank: 60               # protect a holding from swaps while it ranks in the top 60
          band_exit: true             # and sell it once it ranks below 60 (a signal-based exit)
          buy_rank: 20                # only buy names ranked in the day's top 20
          veto: [avoid_list]          # never buy a name whose indicator reads 1 that day
          hold_days: 20               # time limit, a backstop when band_exit is on
          rebalance_days: 21          # trade only every 21 trading days (stops still act daily)
          rebalance_offset: 5         # first trade 5 days into the cycle (book results average several offsets)

    Order of precedence: settings.yaml, then the plan, then --vary / --set on the command line.
    """
    plan = exp.get("plan") or {}
    unknown = set(plan) - PLAN_KEYS - {"stop"}
    if unknown:
        raise SystemExit(f"{exp.get('name')}: unknown plan setting(s) {sorted(unknown)}; "
                         f"use stop, {', '.join(sorted(PLAN_KEYS))}")
    out = {k: plan[k] for k in PLAN_KEYS if k in plan}
    stop = plan.get("stop")
    if stop is not None:
        kind = stop.get("kind", "atr") if isinstance(stop, dict) else "atr"
        if kind == "none":
            out["stop_atr"] = None
        elif kind == "atr":
            out["stop_atr"] = float(stop.get("atr", 2.0) if isinstance(stop, dict) else stop)
            when = stop.get("only_when") if isinstance(stop, dict) else None
            if when not in (None, "stress"):
                raise SystemExit(f"{exp.get('name')}: stop only_when must be stress (got {when})")
            if when:
                out["stop_only_when"] = when
        else:
            raise SystemExit(f"{exp.get('name')}: stop kind must be atr or none (got {kind})")
    return out


def _stress(panel, brake: dict) -> np.ndarray:
    """True on days the macro data shows stress: VIX curve inverted or credit spreads jumping."""
    out = np.zeros(len(panel.dates), dtype=bool)
    m = panel.macro
    if "VIXCLS" in m and "VXVCLS" in m:
        out |= ((m["VIXCLS"] - m["VXVCLS"]) > brake.get("vix_term_above", 0.0)).to_numpy()
    if "BAMLH0A0HYM2" in m:
        chg = (m["BAMLH0A0HYM2"] - m["BAMLH0A0HYM2"].shift(20)).to_numpy()
        out |= np.nan_to_num(chg) > brake.get("credit_change_20d_above", 0.5)
    return out


def simulate(panel, labels, pred: pd.DataFrame, settings: dict, overrides: dict | None = None) -> SimResult:
    cfg = _cfg(settings, overrides)
    conv_cfg = settings["conviction"]
    hold_days = int(cfg.get("hold_days") or labels.horizon)
    max_pos = int(cfg["max_positions"])
    lo_mult, hi_mult = cfg["vol_scale"]
    exit_conv = cfg.get("exit_conviction")
    brake = cfg["brake"]
    stop_atr = cfg.get("stop_atr")
    stop_mult = float(stop_atr) if stop_atr is not None else np.inf  # None: no stop, hold to the planned exit
    hold_rank = cfg.get("hold_rank")
    band_exit = bool(cfg.get("band_exit")) and bool(hold_rank)  # sell when a holding leaves the top hold_rank
    if cfg.get("band_exit") and not hold_rank:
        raise SystemExit("band_exit needs hold_rank (e.g. 60 for 20 slots).")
    buy_rank = cfg.get("buy_rank")
    every = int(cfg.get("rebalance_days") or 1)
    offset = int(cfg.get("rebalance_offset") or 0) % every
    first_day = None
    vetoes = cfg.get("veto") or []
    if isinstance(vetoes, str):
        vetoes = [vetoes]
    veto = None
    for spec in vetoes:  # a name is unbuyable on days any veto indicator reads above 0.5
        v = feature(panel, spec)
        if isinstance(v, pd.Series):
            raise SystemExit(f"veto {spec} is market-wide; a veto must be a per-stock 0/1 indicator.")
        hit = np.nan_to_num(v.to_numpy(dtype="float32")) > 0.5
        veto = hit if veto is None else (veto | hit)
    if cfg.get("stop_only_when") == "stress":  # stops act only when the market is falling and stressed
        mi = panel.market_index
        stop_live = ((mi < mi.rolling(50).mean()).to_numpy() & _stress(panel, brake))
    else:
        stop_live = np.ones(len(panel.dates), dtype=bool)

    dates = panel.dates
    tickers = panel.tickers.to_numpy()
    O = panel.open.to_numpy()
    C = panel.close.to_numpy()
    Cf = panel.close.ffill().to_numpy()
    last_di = panel.delisting["last"].to_numpy()
    distress = panel.delisting["distress"].to_numpy()
    keep_after_distress = 1 - float(settings["delisting"]["penalty"])
    B = panel.breaks.to_numpy() if panel.breaks is not None else None
    atr_pct = feature(panel, "atr_pct").to_numpy()
    atr_abs = atr_pct * C
    with np.errstate(all="ignore"), __import__("warnings").catch_warnings():
        __import__("warnings").simplefilter("ignore", RuntimeWarning)
        med_atr = np.nanmedian(np.where(panel.universe.to_numpy(), atr_pct, np.float32(np.nan)), axis=1)
    one_way = labels.cost.ffill().to_numpy() / 2
    R = panel.ret.to_numpy()
    beta = feature(panel, "beta").to_numpy()  # cached on disk after the first run
    stress = _stress(panel, brake) if brake.get("enabled", True) else np.zeros(len(dates), dtype=bool)
    sectors = panel.assets["sector"].to_numpy()
    leveraged = (panel.assets["leveraged"] | panel.assets["inverse"]).to_numpy()

    # predictions by day: column index, conviction, expected value
    if "tj" not in pred.columns:  # hand-made predictions may carry ticker names only
        pred = pred.assign(tj=panel.tickers.get_indexer(pred["ticker"].astype(str)))
    p = pred[["di", "tj", "conviction", "ev"]].rename(columns={"tj": "j"})
    by_day = {int(di): (g["j"].to_numpy(), g["conviction"].to_numpy(), g["ev"].to_numpy())
              for di, g in p.groupby("di")}
    pred_days = sorted(by_day)
    start, end = pred_days[0], pred_days[-1]

    equity0 = float(cfg["starting_equity"])
    cash = equity0
    book: dict[int, Holding] = {}
    pending_sells: list[tuple[int, str]] = []
    pending_buys: list[tuple[int, int, float, float]] = []  # (j, shares, stop distance, conviction)
    trades, rows = [], []
    peak = equity0

    for d in range(start, end + 1):
        # ---- fills at today's open ----------------------------------------------------
        for j, reason in pending_sells:
            h = book.pop(j, None)
            if h is None:
                continue
            price = O[d, j] if np.isfinite(O[d, j]) else Cf[d, j]
            fee = h.shares * price * one_way[d - 1, j] if np.isfinite(one_way[d - 1, j]) else 0.0
            proceeds = h.shares * price - fee
            cash += proceeds
            trades.append(_trade(dates[d], h, "sell", price, fee, reason, proceeds - h.cost_basis, d - h.entry_di))
        for j, shares, stop_dist, conv in pending_buys:
            price = O[d, j]
            if not np.isfinite(price) or price <= 0 or j in book:
                continue
            rate = one_way[d - 1, j] if np.isfinite(one_way[d - 1, j]) else 0.0
            shares = int(min(shares, cash // (price * (1 + rate))))
            if shares <= 0:
                continue
            fee = shares * price * rate
            cash -= shares * price + fee
            h = Holding(j, tickers[j], shares, d, price, shares * price + fee, price - stop_dist, conv,
                        sectors[j], bool(leveraged[j]))
            book[j] = h
            trades.append(_trade(dates[d], h, "buy", price, fee, "entry", np.nan, 0))
        pending_sells, pending_buys = [], []

        # ---- stocks that stopped trading for good are sold at their last price -----------------
        for j in [j for j, h in book.items() if last_di[j] < d]:
            h = book.pop(j)
            price = Cf[d, j] * (keep_after_distress if distress[j] else 1.0)
            fee = h.shares * price * (one_way[last_di[j], j] if np.isfinite(one_way[last_di[j], j]) else 0.0)
            cash += h.shares * price - fee
            trades.append(_trade(dates[d], h, "sell", price, fee, "delisted (distress)" if distress[j] else "delisted",
                                 h.shares * price - fee - h.cost_basis, d - h.entry_di))

        # ---- a flagged data break: close the position at the last good price ------------------------
        if B is not None:
            for j in [j for j in book if B[d, j]]:
                h = book.pop(j)
                price = Cf[d - 1, j]
                fee = h.shares * price * (one_way[d - 1, j] if np.isfinite(one_way[d - 1, j]) else 0.0)
                cash += h.shares * price - fee
                trades.append(_trade(dates[d], h, "sell", price, fee, "data break",
                                     h.shares * price - fee - h.cost_basis, d - h.entry_di))

        # ---- value the book at the close -------------------------------------------------------
        js = np.fromiter(book.keys(), dtype=int, count=len(book))
        values = np.array([book[j].shares for j in js]) * Cf[d, js] if len(js) else np.zeros(0)
        invested = float(values.sum())
        equity = cash + invested
        peak = max(peak, equity)
        w = values / equity if equity > 0 else values
        snap = {"date": dates[d], "equity": equity, "cash": cash, "invested": invested / equity,
                "positions": len(js), "largest": float(w.max()) if len(w) else 0.0,
                "leveraged": float(w[leveraged[js]].sum()) if len(w) else 0.0,
                "top_sector": _top_sector(w, sectors[js]) if len(w) else 0.0,
                "beta": float(np.nansum(w * beta[d, js])) if len(w) else 0.0,
                "drawdown": equity / peak - 1, "stress": bool(stress[d])}
        if len(js) and d >= 60:
            port = np.nan_to_num(R[d - 59:d + 1][:, js]) @ w
            snap["volatility"] = float(port.std() * np.sqrt(252))
        else:
            snap["volatility"] = 0.0
        rows.append(snap)

        # ---- decide tomorrow's orders ---------------------------------------------------------
        if d not in by_day:
            continue
        cj, cconv, cev = by_day[d]
        today = dict(zip(cj, cconv))
        order = np.lexsort((-cev, -cconv))
        rank_today = {j: r for r, j in enumerate(cj[order], start=1)} if hold_rank else {}
        first_day = d if first_day is None else first_day
        rebalance = (d - first_day) % every == offset  # between rebalances only stops act
        exits = {}
        for j, h in book.items():
            conv_now = today.get(j, 0.0)
            held = d - h.entry_di
            if stop_live[d] and np.isfinite(C[d, j]) and C[d, j] <= h.stop:
                exits[j] = "stop"
            elif not rebalance:
                continue
            elif band_exit and rank_today.get(j, np.inf) > hold_rank:
                exits[j] = "left the hold band"  # the reason to own it is gone
            elif held >= hold_days and not (cfg.get("extend_if_high", True) and conv_now >= conv_cfg["high"]):
                exits[j] = "hold period over"
            elif exit_conv is not None and conv_now < exit_conv:
                exits[j] = "conviction faded"

        cands = [(cj[i], cconv[i]) for r, i in enumerate(order, start=1)
                 if cconv[i] >= cfg["min_conviction"] and cj[i] not in book and np.isfinite(C[d, cj[i]])
                 and (buy_rank is None or r <= buy_rank) and (veto is None or not veto[d, cj[i]])] if rebalance else []
        free = max_pos - (len(book) - len(exits))
        chosen = cands[:max(0, free)]
        rest = cands[max(0, free):]
        min_age = int(cfg.get("min_days_before_swap", 0))
        if hold_rank:  # buy/hold gap: a holding still ranked in the top `hold_rank` can't be swapped out
            protected = {j for j in book if rank_today.get(j, np.inf) <= hold_rank}
        else:
            protected = set()
        keep = sorted((today.get(j, 0.0), j) for j, h in book.items()
                      if j not in exits and j not in protected and d - h.entry_di >= min_age)
        swaps = 0
        for j_new, c_new in rest:
            if swaps >= cfg["max_swaps_per_day"] or not keep:
                break
            weakest_conv, weakest_j = keep[0]
            if c_new >= weakest_conv + cfg["swap_margin"]:
                exits[weakest_j] = "swapped out"
                keep.pop(0)
                chosen.append((j_new, c_new))
                swaps += 1
            else:
                break

        # sizing, with caps and cash
        sector_val: dict = {}
        lev_val = 0.0
        avail = cash
        for j, h in book.items():
            v = h.shares * Cf[d, j]
            if j in exits:
                avail += v
                continue
            sector_val[h.sector] = sector_val.get(h.sector, 0.0) + v
            lev_val += v * h.leveraged
        avail *= 0.995  # leave room for gaps at the open
        slot = equity / max_pos
        mult = brake.get("size", 0.5) if stress[d] else 1.0
        for j, conv in chosen:
            vol = np.clip(med_atr[d] / atr_pct[d, j], lo_mult, hi_mult) if atr_pct[d, j] > 0 else 1.0
            tier = 1.0 if conv >= conv_cfg["high"] else cfg["medium_size"]
            target = min(slot * vol * tier * mult, cfg["max_position_pct"] * equity)
            sec = sectors[j]
            if sec is not None:
                target = min(target, cfg["max_sector_pct"] * equity - sector_val.get(sec, 0.0))
            if leveraged[j]:
                target = min(target, cfg["max_leveraged_pct"] * equity - lev_val)
            target = min(target, avail)
            if target < 0.2 * slot * mult:
                continue
            shares = int(target // C[d, j])
            if shares <= 0:
                continue
            pending_buys.append((j, shares, stop_mult * atr_abs[d, j], conv))
            avail -= shares * C[d, j]
            if sec is not None:
                sector_val[sec] = sector_val.get(sec, 0.0) + shares * C[d, j]
            lev_val += shares * C[d, j] * leveraged[j]
        pending_sells = list(exits.items())

    conv_today = dict(zip(by_day[end][0], by_day[end][1]))
    orders = _orders_table(pending_sells, pending_buys, book, tickers, Cf, C, end, sectors, conv_today)
    daily = pd.DataFrame(rows).set_index("date")
    trades = pd.DataFrame(trades)
    holdings = _holdings_table(book, Cf, d, daily["equity"].iloc[-1], dates)
    bench = _benchmark(panel, cfg, daily.index)
    daily["benchmark"] = bench / bench.iloc[0] * equity0
    daily["spy"] = _buy_and_hold(panel, labels, cfg, daily.index, equity0)
    risk_now, alerts, breaches = _risk(panel, cfg, daily, book, Cf, d, beta, R)
    metrics = _metrics(daily, trades, panel, labels)
    metrics["spy_name"] = cfg.get("second_benchmark", "SPY")
    return SimResult(daily, trades, holdings, risk_now, alerts, metrics, cfg, breaches, orders)


def offsets_for(every: int, n: int) -> list[int]:
    """`n` starting days spread evenly across a rebalance cycle of `every` days (fewer if the cycle is short)."""
    return sorted({round(k * every / n) for k in range(n)}) if every > 1 else [0]


def staggered(panel, labels, pred, settings: dict, overrides: dict | None = None, n: int = 4):
    """Research R12-3: one book split into equal tranches that rebalance on days spread evenly across
    the cycle, so a result doesn't hang on which day the calendar happened to start. Returns the
    combined result (each tranche a 1/k share of the money) and a table of each offset on its own."""
    overrides = dict(overrides or {})
    every = int(_cfg(settings, overrides).get("rebalance_days") or 1)
    offs = offsets_for(every, n)
    sims = [simulate(panel, labels, pred, settings, {**overrides, "rebalance_offset": o}) for o in offs]
    if len(sims) == 1:
        return sims[0], None
    k = len(sims)
    idx = sims[0].daily.index
    num = [c for c in sims[0].daily.columns if c not in ("benchmark", "spy") and pd.api.types.is_numeric_dtype(sims[0].daily[c])]
    daily = sum(s.daily[num].reindex(idx) for s in sims) / k
    for c in ("equity", "cash"):
        daily[c] = sum(s.daily[c].reindex(idx) for s in sims) / k  # k tranches of 1/k of the money each
    daily["drawdown"] = daily["equity"] / daily["equity"].cummax() - 1
    daily["stress"] = sims[0].daily["stress"].reindex(idx)
    daily["benchmark"] = sims[0].daily["benchmark"]
    daily["spy"] = sims[0].daily["spy"]
    tr = []
    for o, s in zip(offs, sims):
        if len(s.trades):
            t = s.trades.copy()
            for c in ("value", "cost", "pnl", "shares"):
                if c in t:
                    t[c] = t[c] / k
            t["offset"] = o
            tr.append(t)
    trades = pd.concat(tr, ignore_index=True).sort_values("date", kind="stable") if tr else sims[0].trades
    metrics = _metrics(daily, trades, panel, labels)
    by_offset = pd.DataFrame([{"offset (days)": o, "per yr": s.metrics["cagr"], "Sharpe": s.metrics["sharpe"],
                               "max DD": s.metrics["max_drawdown"], "p": s.metrics["p"]}
                              for o, s in zip(offs, sims)]).set_index("offset (days)")
    metrics["offsets"] = offs
    metrics["spy_name"] = sims[0].metrics.get("spy_name", "SPY")
    metrics["offset_cagr_best"] = float(by_offset["per yr"].max())
    metrics["offset_cagr_worst"] = float(by_offset["per yr"].min())
    first = sims[0]
    params = {**first.params, "rebalance_offset": offs}
    return SimResult(daily, trades, first.holdings, first.risk_now, first.alerts, metrics, params,
                     first.breaches, first.orders), by_offset


def _orders_table(sells, buys, book, tickers, Cf, C, d, sectors, conv_today: dict) -> pd.DataFrame:
    rows = []
    for j, reason in sells:
        h = book.get(j)
        if h is None:
            continue
        rows.append({"action": "SELL", "ticker": h.ticker, "shares": h.shares, "est. price": round(float(Cf[d, j]), 2),
                     "est. value": round(float(h.shares * Cf[d, j])), "reason": reason,
                     "conviction": float(conv_today.get(j, np.nan)),  # today's score (blank if not scored)
                     "stop": np.nan, "sector": h.sector or ""})
    for j, shares, stop_dist, conv in buys:
        price = float(C[d, j])
        rows.append({"action": "BUY", "ticker": tickers[j], "shares": int(shares), "est. price": round(price, 2),
                     "est. value": round(shares * price), "reason": "new idea", "conviction": conv,
                     "stop": round(price - stop_dist, 2) if np.isfinite(stop_dist) else np.nan, "sector": sectors[j] or ""})
    return pd.DataFrame(rows)


def _trade(date, h: Holding, side: str, price: float, fee: float, reason: str, pnl: float, days: int) -> dict:
    return {"date": date, "ticker": h.ticker, "side": side, "shares": h.shares, "price": round(price, 4),
            "value": round(h.shares * price, 2), "cost": round(fee, 2), "reason": reason,
            "conviction": h.conviction, "pnl": round(pnl, 2) if np.isfinite(pnl) else np.nan, "days_held": days}


def _top_sector(w: np.ndarray, sec: np.ndarray) -> float:
    s = pd.Series(w).groupby(pd.Series(sec).fillna("Unknown").to_numpy()).sum()
    s = s.drop("Unknown", errors="ignore")
    return float(s.max()) if len(s) else 0.0


def _benchmark(panel, cfg: dict, idx: pd.DatetimeIndex) -> pd.Series:
    name = cfg.get("benchmark", "universe")
    if name != "universe" and name in panel.close.columns:
        return panel.close[name].reindex(idx).ffill()
    return panel.market_index.reindex(idx)


def _buy_and_hold(panel, labels, cfg: dict, idx: pd.DatetimeIndex, equity0: float) -> pd.Series:
    """The always-on second benchmark: buy `second_benchmark` (default SPY) on the first day and hold,
    dividends reinvested (adjusted close), after one round trip of trading cost. Blank if not in the data."""
    name = cfg.get("second_benchmark", "SPY")
    if not name or name not in panel.close.columns:
        return pd.Series(np.nan, index=idx)
    px = panel.close[name].reindex(idx).ffill()
    first = px.first_valid_index()
    if first is None:
        return pd.Series(np.nan, index=idx)
    cost = 0.0
    if name in labels.cost.columns:
        c = labels.cost[name].reindex(idx).ffill().bfill().get(first, np.nan)
        cost = float(c) if np.isfinite(c) else 0.0
    return px / px[first] * equity0 * (1 - cost)


def benchmark_table(m: dict, equity0: float) -> pd.DataFrame:
    """Strategy, equal-weight universe and buy-and-hold SPY side by side."""
    rows = [("Strategy", m.get("cagr"), m.get("sharpe"), m.get("max_drawdown"), m.get("final_equity")),
            ("Equal-weight universe", m.get("bench_cagr"), m.get("bench_sharpe"), m.get("bench_max_drawdown"),
             m.get("bench_final")),
            (f"{m.get('spy_name', 'SPY')} buy and hold", m.get("spy_cagr"), m.get("spy_sharpe"),
             m.get("spy_max_drawdown"), m.get("spy_final"))]
    t = pd.DataFrame(rows, columns=["", "per yr", "Sharpe", "max DD", f"${equity0:,.0f} became"]).set_index("")
    return t.round({"per yr": 4, "Sharpe": 2, "max DD": 4, f"${equity0:,.0f} became": 0})


def _holdings_table(book, Cf, d, equity, dates) -> pd.DataFrame:
    rows = []
    for j, h in book.items():
        value = h.shares * Cf[d, j]
        rows.append({"ticker": h.ticker, "shares": h.shares, "entry date": dates[h.entry_di].date(),
                     "entry": round(h.entry_price, 2), "last": round(Cf[d, j], 2), "value": round(value),
                     "weight": round(value / equity, 4), "gain": round(value / h.cost_basis - 1, 4),
                     "stop": round(h.stop, 2) if np.isfinite(h.stop) else np.nan, "conviction": h.conviction, "sector": h.sector or "",
                     "leveraged/inverse": "yes" if h.leveraged else ""})
    return pd.DataFrame(rows).sort_values("value", ascending=False) if rows else pd.DataFrame()


def _risk(panel, cfg, daily, book, Cf, d, beta, R):
    lim = cfg["limits"]
    last = daily.iloc[-1]
    equity = float(last["equity"])
    risk = {k: float(last[k]) for k in ("invested", "largest", "top_sector", "leveraged", "beta",
                                         "volatility", "drawdown")}
    risk["positions"] = int(last["positions"])
    js = np.array(list(book.keys()), dtype=int)
    values = np.array([book[j].shares * Cf[d, j] for j in js]) if len(js) else np.zeros(0)
    w = values / equity if equity else values
    risk["effective_positions"] = float(1 / np.sum((w / w.sum()) ** 2)) if len(w) and w.sum() > 0 else 0.0
    sens = {}
    for sid, (shock, label) in MACRO_SHOCKS.items():
        if sid not in panel.macro.columns or not len(js):
            continue
        b = latest_beta(panel, sid, d)[js]
        level = panel.macro[sid].iloc[d]
        size = float(shock[:-1]) / 100 * level if isinstance(shock, str) else shock
        sens[label] = float(np.nansum(values * b * size))
    risk["macro_dollars"] = sens

    alerts = []
    checks = [("largest", "max_position_pct", "Largest position", cfg),
              ("top_sector", "max_sector_pct", "Biggest sector", cfg),
              ("leveraged", "max_leveraged_pct", "Leveraged/inverse funds", cfg),
              ("beta", "max_beta", "Beta to the market", lim),
              ("volatility", "max_volatility", "Expected volatility", lim)]
    breaches = {}
    for key, limit_key, label, src in checks:
        limit = src.get(limit_key)
        if limit is None:
            continue
        slack = 1.2 if src is cfg else 1.0  # positions drift; flag caps only when well past them
        breaches[label] = int((daily[key] > limit * slack).sum())
        if risk[key] > limit * slack:
            alerts.append(f"{label} is {risk[key]:.0%} vs a {limit:.0%} limit. Trim toward the limit."
                          if key != "beta" else f"Beta is {risk[key]:.2f} vs a {limit:.2f} limit. "
                          "Trim the most market-sensitive positions.")
    dd_alert = lim.get("drawdown_alert")
    if dd_alert is not None:
        breaches["Drawdown"] = int((daily["drawdown"] < -dd_alert).sum())
        if risk["drawdown"] < -dd_alert:
            alerts.append(f"Down {-risk['drawdown']:.0%} from the peak (alert at {dd_alert:.0%}). "
                          "Consider smaller new positions until it recovers.")
    return risk, alerts, breaches


def _metrics(daily: pd.DataFrame, trades: pd.DataFrame, panel, labels) -> dict:
    eq, bm = daily["equity"], daily["benchmark"]
    r, rb = eq.pct_change().dropna(), bm.pct_change().dropna()
    if len(r) < 5:  # a brand-new paper account: too early for statistics
        return {"start": str(eq.index[0].date()), "end": str(eq.index[-1].date()),
                "final_equity": float(eq.iloc[-1]), "days": int(len(eq)), "trades": int(len(trades)),
                "total_return": float(eq.iloc[-1] / eq.iloc[0] - 1), "bench_return": float(bm.iloc[-1] / bm.iloc[0] - 1),
                "cagr": np.nan, "bench_cagr": np.nan, "sharpe": np.nan, "bench_sharpe": np.nan,
                "max_drawdown": float((eq / eq.cummax() - 1).min()), "bench_max_drawdown": np.nan,
                "p": np.nan, "regimes": {}}
    years = len(r) / 252
    extra = {"bench_final": float(bm.iloc[-1])}
    sp = daily["spy"].dropna() if "spy" in daily else pd.Series(dtype=float)
    cagr = lambda s: (s.iloc[-1] / s.iloc[0]) ** (1 / years) - 1 if years > 0 else np.nan  # noqa: E731
    sharpe = lambda x: x.mean() / x.std() * np.sqrt(252) if x.std() > 0 else np.nan  # noqa: E731
    dd = lambda s: float((s / s.cummax() - 1).min())  # noqa: E731
    excess = (r - rb).dropna()
    boot = block_bootstrap(excess, block=labels.horizon)
    cov = np.cov(r, rb)
    beta = cov[0, 1] / cov[1, 1] if cov[1, 1] > 0 else np.nan
    sells = trades[trades["side"] == "sell"] if len(trades) else trades
    avg_eq = float(eq.mean())
    reg = by_group(excess, panel.regime).rename_axis("regime")
    reg = reg[reg["days"] >= 60]
    return {
        "start": str(eq.index[0].date()), "end": str(eq.index[-1].date()), "days": int(len(eq)),
        "total_return": float(eq.iloc[-1] / eq.iloc[0] - 1), "bench_return": float(bm.iloc[-1] / bm.iloc[0] - 1),
        "final_equity": float(eq.iloc[-1]), "cagr": cagr(eq), "bench_cagr": cagr(bm),
        "volatility": float(r.std() * np.sqrt(252)), "sharpe": sharpe(r), "bench_sharpe": sharpe(rb),
        "max_drawdown": dd(eq), "bench_max_drawdown": dd(bm), "beta": float(beta),
        "alpha_annual": float((r.mean() - beta * rb.mean()) * 252),
        "excess_daily_mean": boot["mean"], "p": boot["p"],
        "turnover": float(trades["value"].sum() / 2 / avg_eq / years) if len(trades) else 0.0,
        "cost_drag": float(trades["cost"].sum() / avg_eq / years) if len(trades) else 0.0,
        "trades": int(len(trades)), "avg_positions": float(daily["positions"].mean()),
        "avg_invested": float(daily["invested"].mean()),
        "trade_win_rate": float((sells["pnl"] > 0).mean()) if len(sells) else np.nan,
        "avg_days_held": float(sells["days_held"].mean()) if len(sells) else np.nan,
        "stress_days": float(daily["stress"].mean()),
        "regimes": {k: float(v * 252) for k, v in reg["mean"].items()},
        **extra,
        **({"spy_cagr": cagr(sp), "spy_sharpe": sharpe(sp.pct_change().dropna()), "spy_max_drawdown": dd(sp),
            "spy_final": float(sp.iloc[-1])} if len(sp) > 5 else {}),
    }


def gates(m: dict, settings: dict, bar: float, hypothesis: bool) -> list:
    reg = m["regimes"]
    need = settings["gates"]["min_regimes_positive"]
    return [
        ("Beats the market after costs (annual return)", m["cagr"] > m["bench_cagr"],
         f"{m['cagr']:.1%} vs {m['bench_cagr']:.1%}"),
        (f"Significant (p < {bar:.4f})", bool(np.isfinite(m["p"]) and m["p"] < bar), f"p = {fmt_p(m['p'])}"),
        (f"Ahead in at least {need} of 3 market regimes", sum(v > 0 for v in reg.values()) >= need,
         ", ".join(f"{k} {v:+.1%}/yr" for k, v in reg.items())),
        ("Better risk-adjusted return than the market (Sharpe)", bool(m["sharpe"] > m["bench_sharpe"]),
         f"{m['sharpe']:.2f} vs {m['bench_sharpe']:.2f}"),
        ("Worst drawdown no deeper than the market's", m["max_drawdown"] >= m["bench_max_drawdown"],
         f"{m['max_drawdown']:.1%} vs {m['bench_max_drawdown']:.1%}"),
        ("Reason written down (`hypothesis:`)", hypothesis, "yes" if hypothesis else "add one"),
    ]


def charts(sim: SimResult, path) -> None:
    try:
        import matplotlib
    except ImportError:
        print("Chart skipped: run `pip install matplotlib` to get portfolio.png.")
        return

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    d = sim.daily
    fig, ax = plt.subplots(3, 1, figsize=(10, 9), sharex=True, gridspec_kw={"height_ratios": [3, 1.3, 1.3]})
    ax[0].plot(d.index, d["equity"], label="Portfolio", color="#2f6fd6", lw=1.6)
    ax[0].plot(d.index, d["benchmark"], label="Equal-weight universe", color="#8a8f98", lw=1.2)
    if "spy" in d and d["spy"].notna().any():
        ax[0].plot(d.index, d["spy"], label=f"{sim.params.get('second_benchmark', 'SPY')} buy and hold",
                   color="#c98a2b", lw=1.0)
    ax[0].set_ylabel("Account value ($)")
    ax[0].legend(frameon=False, loc="upper left")
    ax[0].yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"${v / 1000:,.0f}k"))
    ax[1].fill_between(d.index, d["drawdown"] * 100, 0, color="#d64545", alpha=0.35, lw=0)
    ax[1].set_ylabel("Drawdown (%)")
    ax[2].plot(d.index, d["invested"] * 100, color="#2f6fd6", lw=1.0, label="Invested")
    ax[2].plot(d.index, d["positions"] / max(1, d["positions"].max()) * 100, color="#8a8f98", lw=0.8,
               label="Positions (% of max)")
    ax[2].set_ylabel("%")
    ax[2].legend(frameon=False, loc="lower left", fontsize=8)
    for a in ax:
        a.spines[["top", "right"]].set_visible(False)
        a.grid(axis="y", color="#e6e6e6", lw=0.6)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def money(x: float) -> str:
    return f"-${-x:,.0f}" if x < 0 else f"${x:,.0f}"


__all__ = ["simulate", "gates", "charts", "money", "pct"]
