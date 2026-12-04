"""The daily brief: one self-contained HTML page.

    python -m analyst brief [--experiment FILE] [--open]

Sections: a short market check (is the portfolio's stress brake on, and why), today's
picks, the $385k paper portfolio (orders for the next open, holdings, risk) and the
scorecard that grades every logged pick once its 10 days are up. The wider macro picture
is left to your research pack.

Today's scores are written to a log the first time the brief runs for a date and are
never changed afterwards; the paper portfolio and scorecard only ever use that log.
"""
from __future__ import annotations

import gc
import html
import shutil
import webbrowser
from pathlib import Path

import numpy as np
import pandas as pd

from analyst import live, macro, runlog
from analyst.data.panel import load_panel
from analyst.experiments import load_experiment
from analyst.features import clear_memo
from analyst.indicators import parse_spec
from analyst.labels import compute_labels
from analyst.portfolio import _cfg, _stress, plan_overrides, simulate



# --- building ------------------------------------------------------------------------------
def build(settings: dict, experiment: str | None = None, top_n: int | None = None,
          force_log: bool = False, open_browser: bool = False, as_of: str | None = None) -> Path:
    cfg = settings.get("brief", {})
    exp_path = Path(experiment or cfg.get("experiment", "config/experiments/baseline.yaml"))
    if not exp_path.is_absolute():
        exp_path = Path(settings["root"]) / exp_path
    exp = load_experiment(exp_path)
    if exp["type"] != "model":
        raise SystemExit(f"{exp_path}: the brief needs a model experiment (one with a `features` list).")
    top_n = int(top_n or cfg.get("top_n", 25))

    print("Loading data...")
    panel = load_panel(settings, verbose=False)
    if as_of:  # the brief as it would have looked on an earlier evening, using only data up to then
        if pd.Timestamp(as_of) < panel.dates[0] or pd.Timestamp(as_of) >= panel.dates[-1]:
            raise SystemExit(f"--as-of must be between {panel.dates[0].date()} and the day before {panel.dates[-1].date()}.")
        panel = panel.truncate(as_of)
    labels = compute_labels(panel)
    today = panel.dates[-1]
    ver = live.version(exp, labels.horizon)
    feats = [parse_spec(f).id for f in exp["features"]]

    logged = live.logged_day(settings, exp["name"], ver, today)
    if logged is not None and not force_log:
        print(f"Using the picks already logged for {today.date()}.")
        scores = logged.assign(date=pd.Timestamp(today), di=len(panel.dates) - 1,
                               tj=panel.tickers.get_indexer(logged["ticker"].astype(str)))
        scores = live.enrich(scores[scores["tj"] >= 0].reset_index(drop=True), panel, feats)
        new_log = False
    else:
        print(f"Scoring {today.date()} with {exp['name']} (trains on all history; this takes a few minutes)...")
        scores = live.score_latest(panel, labels, exp)
        _, new_log = live.log_predictions(settings, scores, force=force_log, replay=bool(as_of))
    clear_memo()
    gc.collect()

    print("Paper portfolio and scorecard...")
    log = live.load_log(settings, panel, exp["name"], ver)
    sim = simulate(panel, labels, log, settings, plan_overrides(exp)) if len(log) else None
    card = live.scorecard(log, panel, labels)
    clear_memo()
    gc.collect()

    news_now = None  # R7-4 shadow column: shown only, never used to pick or trade
    try:
        from analyst.features import feature
        tone = feature(panel, "news_tone").iloc[-1]
        news_now = tone if tone.notna().any() else None
    except SystemExit:
        news_now = None
    brake = _cfg(settings)["brake"]
    stress = bool(brake.get("enabled", True) and _stress(panel, brake)[-1])
    notes = macro.market_check(panel, stress, brake)
    rate_beta = macro.latest_beta(panel, "DGS10") if "DGS10" in panel.macro.columns else None

    ctx = {
        "settings": settings, "exp": exp, "exp_path": exp_path, "version": ver, "today": today,
        "panel": panel, "labels": labels, "scores": scores, "top_n": top_n, "new_log": new_log,
        "log": log, "sim": sim, "card": card, "notes": notes, "stress": stress, "rate_beta": rate_beta,
        "validation": validation(settings, exp), "news": news_now,
    }
    page = render(ctx)
    out = Path(settings["runs_dir"]) / "briefs"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"brief-{today.date()}.html"
    path.write_text(page, encoding="utf-8")
    shutil.copyfile(path, out / "latest.html")
    print(f"\nBrief written to {path}\n(also {out / 'latest.html'}, which always holds the newest one)")
    if open_browser:
        webbrowser.open(path.resolve().as_uri())
    return path


def validation(settings: dict, exp: dict) -> dict:
    """The latest model, portfolio and holdout results for this experiment from runs/log.csv."""
    log = runlog.read(settings)
    feats = sorted(parse_spec(f).id for f in exp["features"])
    rows = log[log["name"] == exp["name"]] if len(log) else log
    out = {}
    for kind in ("model", "portfolio", "holdout"):
        r = rows[rows["kind"] == kind] if len(rows) else rows
        if r.empty:
            out[kind] = None
            continue
        last = r.iloc[-1]
        passed = pd.to_numeric(last["gates_passed"], errors="coerce")
        total = pd.to_numeric(last["gates_total"], errors="coerce")
        out[kind] = {"passed": int(passed) if np.isfinite(passed) else 0,
                     "total": int(total) if np.isfinite(total) else 0, "time": str(last["time"]),
                     "same": sorted(str(last["features"]).split(";")) == feats}
    good = lambda v: bool(v and v["same"] and v["total"] and v["passed"] == v["total"])  # noqa: E731
    out["validated"] = all(good(out[k]) for k in ("model", "portfolio", "holdout"))
    return out


# --- small formatting helpers ------------------------------------------------------------
def _e(x) -> str:
    return html.escape("" if x is None else str(x))


def _num(x) -> bool:
    return x is not None and isinstance(x, (int, float, np.integer, np.floating)) and np.isfinite(x)


def _pct(x, digits: int = 1, sign: bool = True) -> str:
    if not _num(x):
        return "–"
    return f"{x:+.{digits}%}" if sign else f"{x:.{digits}%}"


def _money(x) -> str:
    if not _num(x):
        return "–"
    return f"-${-x:,.0f}" if x < 0 else f"${x:,.0f}"


def _delta(x, digits: int = 1) -> str:
    """A signed percentage in the up/down text colors."""
    if not _num(x):
        return "–"
    cls = "up" if x > 0 else "down" if x < 0 else ""
    return f'<span class="{cls}">{_pct(x, digits)}</span>'


def _cell(content, sort=None, cls: str = "") -> dict:
    return {"html": content, "sort": sort, "cls": cls}


def _table(headers: list, rows: list[list], cls: str = "", sortable: bool = True, numeric: set | None = None) -> str:
    numeric = numeric or set()
    th = "".join(f'<th class="{"num" if i in numeric else ""}">{_e(h)}</th>' for i, h in enumerate(headers))
    body = []
    for row in rows:
        tds = []
        for i, c in enumerate(row):
            c = c if isinstance(c, dict) else _cell(c)
            klass = " ".join(x for x in ("num" if i in numeric else "", c["cls"]) if x)
            sort = f' data-v="{_e(c["sort"])}"' if c["sort"] is not None else ""
            tds.append(f'<td class="{klass}"{sort}>{c["html"]}</td>')
        body.append("<tr>" + "".join(tds) + "</tr>")
    return (f'<div class="tablewrap"><table class="{cls}{" sortable" if sortable else ""}">'
            f"<thead><tr>{th}</tr></thead><tbody>{''.join(body)}</tbody></table></div>")


# --- chart (inline SVG, so the page needs nothing installed and works offline) -------------------
def _equity_svg(daily: pd.DataFrame) -> str:
    if len(daily) < 2:
        return ""
    W, H, L, R, T, B = 760, 260, 64, 92, 14, 30
    pw, ph = W - L - R, H - T - B
    eq, bm = daily["equity"].to_numpy(float), daily["benchmark"].to_numpy(float)
    lo, hi = float(np.nanmin(np.r_[eq, bm])), float(np.nanmax(np.r_[eq, bm]))
    pad = max((hi - lo) * 0.08, hi * 0.002)
    lo, hi = lo - pad, hi + pad
    n = len(eq)
    X = lambda i: L + i / (n - 1) * pw  # noqa: E731
    Y = lambda v: T + (hi - v) / (hi - lo) * ph  # noqa: E731
    parts = [f'<svg class="equity" viewBox="0 0 {W} {H}" role="img" aria-label="Paper account value vs the market">']
    for v in np.linspace(lo + pad, hi - pad, 4):
        parts.append(f'<line x1="{L}" x2="{L + pw}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" class="grid"/>'
                     f'<text x="{L - 6}" y="{Y(v) + 4:.1f}" text-anchor="end" class="tick">${v / 1000:,.1f}k</text>')
    parts.append(f'<line x1="{L}" x2="{L + pw}" y1="{T + ph}" y2="{T + ph}" class="axis"/>')
    dates = daily.index
    for i in sorted({0, n // 2, n - 1}):
        anchor = "start" if i == 0 else "end" if i == n - 1 else "middle"
        parts.append(f'<text x="{X(i):.1f}" y="{H - 8}" text-anchor="{anchor}" class="tick">'
                     f'{dates[i]:%b %-d}</text>')
    for arr, var, label in ((bm, "--s2", "Market"), (eq, "--s1", "Paper portfolio")):
        pts = " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in enumerate(arr))
        parts.append(f'<polyline points="{pts}" fill="none" stroke="var({var})" stroke-width="2" '
                     f'stroke-linejoin="round"/>')
    ye, yb = Y(eq[-1]), Y(bm[-1])
    if abs(ye - yb) < 14:
        ye, yb = (ye - 7, yb + 7) if eq[-1] >= bm[-1] else (ye + 7, yb - 7)
    parts.append(f'<text x="{L + pw + 6}" y="{ye + 4:.1f}" class="dlabel">Portfolio</text>'
                 f'<text x="{L + pw + 6}" y="{yb + 4:.1f}" class="dlabel muted">Market</text>')
    w = pw / max(1, n - 1)
    for i in range(n):
        tip = f"{dates[i]:%a %b %-d}: portfolio {_money(eq[i])}, market {_money(bm[i])}"
        parts.append(f'<rect x="{X(i) - w / 2:.1f}" y="{T}" width="{w:.1f}" height="{ph}" class="hit" '
                     f'data-tip="{_e(tip)}" data-x="{X(i):.1f}"/>')
    parts.append(f'<line class="crosshair" x1="0" x2="0" y1="{T}" y2="{T + ph}"/></svg>')
    return "".join(parts)


# --- sections --------------------------------------------------------------------------------
def _banner(ctx) -> str:
    v, exp = ctx["validation"], ctx["exp"]

    def state(kind, label):
        r = v.get(kind)
        if r is None:
            return f"{label}: not run"
        older = "" if r["same"] else " (an earlier version)"
        return f"{label}: {r['passed']} of {r['total']} checks passed{older}"

    detail = " · ".join([state("model", "Model test"), state("portfolio", "Portfolio test"),
                         state("holdout", "Holdout")])
    if v["validated"]:
        return (f'<div class="banner ok" role="status"><b>✓ Validated.</b> {_e(exp["name"])} passed its model '
                f'test, portfolio test and holdout. Paper results below show whether it holds up live.'
                f'<div class="small">{_e(detail)}</div></div>')
    return (f'<div class="banner warn" role="status"><b>! Unproven.</b> The picks come from '
            f'<code>{_e(exp["name"])}</code>, which hasn\'t passed its tests. Treat them as a paper trial, '
            f'not trade recommendations.<div class="small">{_e(detail)}</div></div>')


def _market_section(ctx) -> str:
    icon = {"good": ("✓", "good", "Supportive"), "warn": ("!", "warn", "Caution"), "neutral": ("•", "neutral", "Info")}
    items = []
    for tone, text in ctx["notes"]:
        sym, cls, word = icon[tone]
        items.append(f'<li><span class="tone {cls}" aria-hidden="true">{sym}</span>'
                     f'<span class="tonelabel">{word}</span><span>{_e(text)}</span></li>')
    return (f'<section id="market"><h2>Market check</h2><p class="sub">What the portfolio rules react to. '
            f'For the full macro picture, see your research pack.</p><ul class="notes">{"".join(items)}</ul></section>')


def _picks_section(ctx) -> str:
    sc, s, top_n = ctx["scores"], ctx["settings"], ctx["top_n"]
    h = ctx["labels"].horizon
    n_high, n_med = int((sc["tier"] == "High").sum()), int((sc["tier"] == "Medium").sum())
    show = sc[sc["tier"].isin(["High", "Medium"])].head(top_n)
    lead = (f"{n_high} High and {n_med} Medium conviction out of {len(sc):,} scored."
            if len(show) else f"Nothing reached Medium conviction today; the {min(10, len(sc))} closest are shown.")
    if show.empty:
        show = sc.head(10)
    feats = [c for c in sc.columns if c.startswith("f:")]
    rb = ctx.get("rate_beta")
    rows = []
    for i, (_, r) in enumerate(show.iterrows(), 1):
        badges = ""
        if r.get("leveraged"):
            badges += ' <span class="badge lev" data-tip="Leveraged or inverse fund: daily resets make holding it longer than a day behave differently from the index.">LEV/INV</span>'
        elif r.get("type") == "etf":
            badges += ' <span class="badge">ETF</span>'
        conv = float(r["conviction"])
        why = "; ".join(f"{c[2:]} = {r[c]:.2f}" for c in feats if _num(r[c]))
        rows.append([_cell(str(i), i), f'<b data-tip="{_e(why)}">{_e(r["ticker"])}</b>{badges}',
                     _e(str(r["name"] or ""))[:22], _e(r["sector"] or ""),
                     _cell(f'${r["price"]:,.2f}', r["price"]),
                     _cell(f'<span class="convbar"><span style="width:{conv:.0f}%"></span></span>'
                           f'{conv:.0f}{" <b>High</b>" if r["tier"] == "High" else ""}', conv),
                     _cell(_pct(r["prob"], 0, sign=False), r["prob"]),
                     _cell(_delta(r["ev"], 2), r["ev"]), _cell(_delta(r.get("x:ret:window=20"), 1), r.get("x:ret:window=20")),
                     _cell(_pct(r.get("x:atr_pct"), 1, sign=False), r.get("x:atr_pct"))]
                    + ([_cell(_delta(rb[int(r["tj"])] * 0.25, 1), rb[int(r["tj"])] * 0.25)] if rb is not None else [])
                    + ([_news_cell(ctx["news"].get(r["ticker"]))] if ctx.get("news") is not None else []))
    headers = ["#", "Ticker", "Name", "Sector", "Price", "Conviction", "P(beat)", "Exp. vs mkt",
               "Last 20d", "ATR"] + (["10y +0.25"] if rb is not None else []) \
        + (["News (shadow)"] if ctx.get("news") is not None else [])
    table = _table(headers, rows, numeric=set(range(len(headers))) - {1, 2, 3, 5})
    note = ("Logged for the record just now." if ctx["new_log"] else "Already logged earlier for this date; unchanged.")
    return (f'<section id="picks"><h2>Today\'s picks</h2>'
            f'<p class="sub">{_e(lead)} Conviction (0–100) blends expected value after costs (50%), how many of the '
            f'model\'s refits agree (25%) and how certain they are (25%); High ≥ {s["conviction"]["high"]}, Medium ≥ '
            f'{s["conviction"]["medium"]}. P(beat) is the model\'s odds of beating the market over the next {h} trading '
            f'days; "Exp. vs mkt" is its estimate of the gap after trading costs. ATR is the average daily range as a '
            f'share of price. "10y +0.25" is how the stock has typically moved when the 10-year yield rose a '
            f'quarter point, from the past year of daily data. Hover a ticker for the indicator values behind it. '
            f'{_e(note)}</p>{table}</section>')


def _news_cell(v) -> dict:
    if v is None or not _num(v):
        return _cell("–", -9)
    return _cell(f'<span data-tip="Average direction x surprise of the last 21 days of news, read by Claude. '
                 f'Shadow only: not used for picks until its trial is read.">{v:+.2f}</span>', float(v))


def _portfolio_section(ctx) -> str:
    sim, s = ctx["sim"], ctx["settings"]
    if sim is None:
        return '<section id="portfolio"><h2>Paper portfolio</h2><p class="muted">No logged picks yet.</p></section>'
    m, risk, daily = sim.metrics, sim.risk_now, sim.daily
    start = pd.Timestamp(m["start"])
    tiles = [("Account value", _money(m["final_equity"]), f"started {_money(s['portfolio']['starting_equity'])} on {start:%b %-d}"),
             ("Return", _pct(m["total_return"], 2), f"market {_pct(m['bench_return'], 2)}"),
             ("Invested", _pct(risk["invested"], 0, sign=False), f"{risk['positions']} positions"),
             ("Beta", f"{risk['beta']:.2f}", f"limit {s['portfolio']['limits']['max_beta']:.2f}"),
             ("Volatility", _pct(risk["volatility"], 0, sign=False) if risk["volatility"] else "–", "annualised, 60 days"),
             ("Drawdown", _pct(risk["drawdown"], 1), "from the peak")]
    tile_html = "".join(f'<div class="tile"><div class="tl">{_e(a)}</div><div class="tv">{_e(b)}</div>'
                        f'<div class="ts">{_e(c)}</div></div>' for a, b, c in tiles)
    alerts = "".join(f'<li><span class="tone warn" aria-hidden="true">!</span><span class="tonelabel">Risk</span>'
                     f'<span>{_e(a)}</span></li>' for a in sim.alerts)
    if ctx["stress"]:
        alerts += ('<li><span class="tone warn" aria-hidden="true">!</span><span class="tonelabel">Brake</span>'
                   '<span>Stress signal is on: new positions are sized at '
                   f'{_pct(s["portfolio"]["brake"]["size"], 0, sign=False)} of normal.</span></li>')

    o = sim.orders
    if len(o):
        orows = [[f'<b class="{"up" if r["action"] == "BUY" else "down"}">{r["action"]}</b>', f"<b>{_e(r['ticker'])}</b>",
                  _cell(f"{int(r['shares']):,}", r["shares"]), _cell(f"${r['est. price']:,.2f}", r["est. price"]),
                  _cell(_money(r["est. value"]), r["est. value"]), _e(r["reason"]),
                  _cell(f"{r['conviction']:.0f}" if _num(r["conviction"]) else "–",
                        r["conviction"] if _num(r["conviction"]) else None),
                  _cell(f"${r['stop']:,.2f}" if _num(r["stop"]) else "–", r["stop"] if _num(r["stop"]) else None),
                  _e(r["sector"])] for _, r in o.iterrows()]
        buys = o.loc[o["action"] == "BUY", "est. value"].sum()
        sells = o.loc[o["action"] == "SELL", "est. value"].sum()
        orders = (f'<p class="small">{int((o["action"] == "BUY").sum())} buys ({_money(buys)}) and '
                  f'{int((o["action"] == "SELL").sum())} sells ({_money(sells)}), to fill at the next open. Share counts '
                  f'use tonight\'s close; the paper account fills at the actual open.</p>'
                  + _table(["Action", "Ticker", "Shares", "Est. price", "Est. value", "Reason", "Conviction",
                            "Stop", "Sector"], orows, numeric={2, 3, 4, 6, 7}))
    else:
        orders = '<p class="muted">No orders for the next open.</p>'

    hd = sim.holdings
    if len(hd):
        hrows = [[f"<b>{_e(r['ticker'])}</b>", _cell(f"{int(r['shares']):,}", r["shares"]), _e(r["entry date"]),
                  _cell(f"${r['entry']:,.2f}", r["entry"]), _cell(f"${r['last']:,.2f}", r["last"]),
                  _cell(_money(r["value"]), r["value"]), _cell(_pct(r["weight"], 1, sign=False), r["weight"]),
                  _cell(_delta(r["gain"], 1), r["gain"]), _cell(f"${r['stop']:,.2f}", r["stop"]),
                  _e(r["sector"]), _e(r["leveraged/inverse"])] for _, r in hd.iterrows()]
        holdings = _table(["Ticker", "Shares", "Entered", "Entry", "Last", "Value", "Weight", "Gain", "Stop",
                           "Sector", "Lev/inv"], hrows, numeric={1, 3, 4, 5, 6, 7, 8})
    else:
        holdings = '<p class="muted">No holdings yet. The first buys fill at the next open.</p>'

    sens = risk.get("macro_dollars") or {}
    sens_html = ("".join(f"<li>{_e(k)}: <b>{'+' if v > 0 else ''}{_money(v)}</b></li>" for k, v in sens.items())
                 if sens else "<li class=\"muted\">Appears once there are holdings.</li>")
    chart = _equity_svg(daily)
    chart_html = (f'<div class="chartwrap">{chart}</div><div class="legend"><span><i style="background:var(--s1)"></i>'
                  f'Paper portfolio</span><span><i style="background:var(--s2)"></i>Market (equal-weight universe)'
                  f'</span></div>' if chart else
                  '<p class="small muted">The account chart starts after the second logged day.</p>')
    return (f'<section id="portfolio"><h2>Paper portfolio</h2>'
            f'<p class="sub">The portfolio rules trading only the picks logged each evening, starting with '
            f'{_money(s["portfolio"]["starting_equity"])}. Up to {s["portfolio"]["max_positions"]} positions, sized '
            f'by volatility and conviction, with {s["portfolio"]["stop_atr"]:.0f}-ATR stops and sector and leveraged '
            f'caps. Days without a brief have no new decisions.</p>'
            f'<div class="tiles">{tile_html}</div>'
            + (f'<ul class="notes">{alerts}</ul>' if alerts else "")
            + f'<h3>Orders for the next open</h3>{orders}<h3>Holdings</h3>{holdings}'
            f'<h3>What a macro shock would do to the holdings</h3><p class="small muted">Estimated dollar change '
            f'from each stock\'s historical sensitivity.</p><ul class="plain">{sens_html}</ul>'
            f'<h3>Account value</h3>{chart_html}</section>')


def _scorecard_section(ctx) -> str:
    card, log, h = ctx["card"], ctx["log"], ctx["labels"].horizon
    logged = int(log["date"].nunique()) if len(log) else 0
    if card.get("graded_days", 0) == 0:
        first = pd.Timestamp(log["date"].min()) if len(log) else ctx["today"]
        due = np.busday_offset(first.date(), h, roll="forward")
        return (f'<section id="scorecard"><h2>Scorecard</h2><p class="sub">{logged} day(s) of picks logged. Each '
                f'pick is graded once its {h} trading days are up, so the first grades arrive around '
                f'{pd.Timestamp(due):%b %-d}.</p></section>')
    bt = card["by_tier"]
    trows = [[f"<b>{_e(t)}</b>", _cell(f"{int(r['count']):,}", r["count"]), _cell(_delta(r["mean"], 2), r["mean"])]
             for t, r in bt.iterrows()]
    cal = card["calibration"]
    crows = [[f"{b.left:.0%}–{b.right:.0%}", _cell(_pct(r["predicted"], 0, sign=False), r["predicted"]),
              _cell(_pct(r["actual"], 0, sign=False), r["actual"]), _cell(f"{int(r['n']):,}", r["n"])]
             for b, r in cal.iterrows()]
    few = card["graded_days"] < 60
    replayed = card.get("replayed_days", 0)
    return (f'<section id="scorecard"><h2>Scorecard</h2>'
            f'<p class="sub">{card["graded_days"]} of {card["logged_days"]} logged days graded ({card["rows"]:,} picks). '
            f'Realised return vs the market over {h} days, after costs, from the logged scores only.'
            + (f" {replayed} of the logged days were scored after the fact with --as-of." if replayed else "")
            + (" Too few days to read much into yet; give it a few months." if few else "") + "</p>"
            f'<div class="two"><div><h3>By conviction tier</h3>'
            f'{_table(["Tier", "Picks", "Average vs market"], trows, numeric={1, 2}, sortable=False)}</div>'
            f'<div><h3>Calibration</h3><p class="small muted">When the model said a stock had X% odds of beating the '
            f'market, how often it did.</p>'
            f'{_table(["Predicted range", "Predicted", "Actual", "Picks"], crows, numeric={1, 2, 3}, sortable=False)}'
            f"</div></div></section>")


# --- page ------------------------------------------------------------------------------------
CSS = """
:root{color-scheme:light;--page:#f9f9f9;--surface:#fff;--ink:#191919;--ink2:#666;--grid:#e7e7e7;--axis:#c2c2c2;
--border:rgba(11,11,11,.10);--s1:#257de0;--s2:#f47230;--good:#0aac23;--warn:#fbb315;--crit:#dc3c3d;
--up:#006c10;--down:#b8292a}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--page:#0b0b0b;--surface:#191919;--ink:#efefef;--ink2:#9c9c9c;
--grid:#303030;--axis:#474747;--border:rgba(255,255,255,.10);--s1:#338ced;--s2:#e76624;--up:#53c556;--down:#eb6263}}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1120px;margin:0 auto;padding:20px 16px 60px}
header h1{font-size:22px;margin:0 0 2px}header .meta{color:var(--ink2);font-size:13px}
nav{display:flex;flex-wrap:wrap;gap:6px 14px;margin:12px 0 16px;font-size:13px}
nav a{color:var(--ink2);text-decoration:none}nav a:hover{color:var(--ink)}
section{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:18px 20px;margin:0 0 16px}
h2{font-size:18px;margin:0 0 4px}h3{font-size:14px;margin:18px 0 6px}
.sub{color:var(--ink2);margin:0 0 12px;max-width:80ch}.small{font-size:12px}.muted{color:var(--ink2)}
code{font:12px ui-monospace,monospace;background:var(--grid);padding:1px 4px;border-radius:4px}
.banner{border-radius:10px;padding:12px 16px;margin:0 0 16px;border:1px solid var(--border);background:var(--surface)}
.banner.warn{border-left:4px solid var(--warn)}.banner.ok{border-left:4px solid var(--good)}.banner .small{color:var(--ink2);margin-top:4px}
.notes{list-style:none;padding:0;margin:0 0 14px}.notes li{display:flex;gap:8px;align-items:baseline;padding:3px 0}
.tone{display:inline-flex;width:18px;height:18px;border-radius:50%;align-items:center;justify-content:center;font-size:11px;
font-weight:700;flex:none;color:#0b0b0b;transform:translateY(3px)}
.tone.good{background:var(--good);color:#fff}.tone.warn{background:var(--warn)}.tone.neutral{background:var(--grid);color:var(--ink2)}
.tonelabel{color:var(--ink2);font-size:12px;width:72px;flex:none}
.tablewrap{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px}
th{text-align:left;font-weight:600;color:var(--ink2);border-bottom:1px solid var(--axis);padding:6px 8px;white-space:nowrap}
td{padding:5px 8px;border-bottom:1px solid var(--grid);white-space:nowrap}
.num{text-align:right;font-variant-numeric:tabular-nums}
table.sortable th{cursor:pointer}table.sortable th:hover{color:var(--ink)}
th.asc::after{content:" ▲";font-size:9px}th.desc::after{content:" ▼";font-size:9px}
.up{color:var(--up)}.down{color:var(--down)}
.two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:20px}@media (max-width:860px){.two{grid-template-columns:1fr}}
.chartwrap{max-width:760px}.chartwrap svg{width:100%;height:auto;display:block}
.equity .grid{stroke:var(--grid);stroke-width:1}.equity .axis{stroke:var(--axis);stroke-width:1}
.tick{fill:var(--ink2);font-size:11px;font-variant-numeric:tabular-nums}
.hit{fill:transparent;cursor:default}
.dlabel{fill:var(--ink);font-size:12px;font-weight:600}.dlabel.muted{fill:var(--ink2)}
.crosshair{stroke:var(--axis);stroke-width:1;visibility:hidden}
.legend{display:flex;gap:16px;font-size:12px;color:var(--ink2);margin-top:6px}
.legend i{display:inline-block;width:14px;height:3px;border-radius:2px;margin-right:6px;vertical-align:middle}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:0 0 14px}
.tile{border:1px solid var(--border);border-radius:8px;padding:10px 12px}
.tl{color:var(--ink2);font-size:12px}.tv{font-size:20px;font-weight:600;margin:2px 0}.ts{color:var(--ink2);font-size:12px}
.badge{font-size:10px;font-weight:600;border:1px solid var(--axis);color:var(--ink2);border-radius:4px;padding:0 4px;margin-left:4px}
.badge.lev{border-color:var(--warn)}
.convbar{display:inline-block;width:48px;height:6px;background:var(--grid);border-radius:3px;margin-right:6px;vertical-align:middle;overflow:hidden}
.convbar span{display:block;height:100%;background:var(--s1);border-radius:3px}
ul.plain{margin:0;padding-left:18px}
#tip{position:fixed;pointer-events:none;background:var(--ink);color:var(--surface);font-size:12px;padding:6px 8px;
border-radius:6px;max-width:320px;z-index:10;display:none;box-shadow:0 2px 8px rgba(0,0,0,.2)}
footer{color:var(--ink2);font-size:12px;max-width:85ch}
"""

JS = """
(function(){
var tip=document.getElementById('tip');
function show(e,t){tip.textContent=t;tip.style.display='block';move(e)}
function move(e){var x=e.clientX+14,y=e.clientY+14;var r=tip.getBoundingClientRect();
if(x+r.width>innerWidth-8)x=e.clientX-r.width-14;if(y+r.height>innerHeight-8)y=e.clientY-r.height-14;
tip.style.left=x+'px';tip.style.top=y+'px'}
document.addEventListener('mouseover',function(e){var el=e.target.closest('[data-tip]');if(!el)return;
show(e,el.getAttribute('data-tip'));var svg=el.closest('svg.equity');if(svg&&el.dataset.x){var c=svg.querySelector('.crosshair');
c.setAttribute('x1',el.dataset.x);c.setAttribute('x2',el.dataset.x);c.style.visibility='visible'}});
document.addEventListener('mousemove',function(e){if(tip.style.display==='block')move(e)});
document.addEventListener('mouseout',function(e){var el=e.target.closest('[data-tip]');if(!el)return;tip.style.display='none';
var svg=el.closest('svg.equity');if(svg)svg.querySelector('.crosshair').style.visibility='hidden'});
document.querySelectorAll('table.sortable').forEach(function(t){
t.querySelectorAll('th').forEach(function(th,i){th.addEventListener('click',function(){
var asc=!th.classList.contains('asc');t.querySelectorAll('th').forEach(function(h){h.classList.remove('asc','desc')});
th.classList.add(asc?'asc':'desc');var b=t.tBodies[0];var rows=Array.from(b.rows);
function key(r){var c=r.cells[i];var v=c.getAttribute('data-v');if(v===null)v=c.textContent.trim();
var n=parseFloat(v);return isNaN(n)||v===''?v.toLowerCase():n}
rows.sort(function(a,b2){var x=key(a),y=key(b2);if(typeof x!==typeof y)return typeof x==='number'?-1:1;
return (x<y?-1:x>y?1:0)*(asc?1:-1)});rows.forEach(function(r){b.appendChild(r)})})})});
})();
"""


def render(ctx) -> str:
    panel, today, exp = ctx["panel"], ctx["today"], ctx["exp"]
    n_univ = int(panel.universe.iloc[-1].sum())
    regime = panel.regime.iloc[-1] or "n/a"
    title = f"Daily brief · {today:%a %b %-d, %Y}"
    sections = [_market_section(ctx), _picks_section(ctx), _portfolio_section(ctx), _scorecard_section(ctx)]
    nav = "".join(f'<a href="#{i}">{n}</a>' for i, n in [("market", "Market check"), ("picks", "Picks"),
                                                       ("portfolio", "Paper portfolio"), ("scorecard", "Scorecard")])
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_e(title)}</title><style>{CSS}</style></head>
<body><main>
<header><h1>{_e(title)}</h1>
<div class="meta">Prices through the close of {today:%b %-d}. Universe {n_univ:,} tickers. Market regime: {_e(regime)}.
Experiment <code>{_e(exp["name"])}</code> (version {_e(ctx["version"])}). Generated {pd.Timestamp.now():%b %-d %H:%M}.</div>
</header>
<nav>{nav}</nav>
{_banner(ctx)}
{"".join(sections)}
<footer><p>Research tool, not investment advice. Picks and the paper portfolio come from a statistical model and
have not been proven to beat the market. Prices are end-of-day; orders assume a fill at the next open.</p></footer>
</main><div id="tip" role="tooltip"></div><script>{JS}</script></body></html>"""
