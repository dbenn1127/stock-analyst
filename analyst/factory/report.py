"""The factory dashboard (one offline HTML page) and the morning brief (one Markdown file).

Both are built only from the saved results, so every number on them was produced by the engine.
"""
from __future__ import annotations

import base64
import html
import io
from pathlib import Path

import numpy as np

from analyst.factory import gates, registry

BLUE, ORANGE, GRAY, INK, MUTED = "#257de0", "#f47230", "#9a9a9a", "#191919", "#666666"
GOOD, BAD = "#0a7d2c", "#b3261e"


def _png(fig) -> str:
    import matplotlib.pyplot as plt

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _plt():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.edgecolor": "#cccccc", "axes.labelcolor": MUTED, "xtick.color": MUTED,
                         "ytick.color": MUTED, "text.color": INK, "axes.titlesize": 10, "axes.titleweight": "bold",
                         "axes.titlelocation": "left"})
    return plt


def sweep_chart(r: dict) -> str:
    from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm

    plt = _plt()
    g, sw = r["grid"], r["sweep"]
    shape = g["shape"] if len(g["shape"]) == 2 else [g["shape"][0], 1]
    z = np.array(sw["sharpe"]).reshape(shape)
    lim = max(0.5, float(np.abs(z).max()))
    cmap = LinearSegmentedColormap.from_list("div", [ORANGE, "#eeeeee", BLUE])
    fig, ax = plt.subplots(figsize=(4.6, 3.0))
    ax.imshow(z, cmap=cmap, norm=TwoSlopeNorm(0, -lim, lim), aspect="auto")
    for (i, j), v in np.ndenumerate(z):
        ax.text(j, i, f"{v:.1f}", ha="center", va="center", fontsize=8, color=INK)
    ci, cj = np.unravel_index(sw["chosen_index"], shape)
    ax.add_patch(plt.Rectangle((cj - 0.5, ci - 0.5), 1, 1, fill=False, lw=2.2, ec=INK))
    ax.set_yticks(range(shape[0]), g["values"][0])
    ax.set_ylabel(g["names"][0])
    if len(g["shape"]) == 2:
        ax.set_xticks(range(shape[1]), g["values"][1])
        ax.set_xlabel(g["names"][1])
    else:
        ax.set_xticks([])
    ax.set_title("Sweep: Sharpe at every setting (box = setting used)")
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(length=0)
    return _png(fig)


def hist_chart(g: dict, title: str) -> str:
    plt = _plt()
    fig, ax = plt.subplots(figsize=(4.6, 2.6))
    vals = np.array(g["values"])
    ax.hist(vals, bins=min(30, max(5, len(vals) // 4)), color=GRAY, edgecolor="white", linewidth=1)
    ax.axvline(g["real"], color=BLUE, lw=2)
    ax.annotate(f"real result {g['real']:.2f}", (g["real"], ax.get_ylim()[1]), xytext=(4, -10),
                textcoords="offset points", color=INK, fontsize=9, fontweight="bold")
    ax.set_title(title)
    ax.set_xlabel("Sharpe on shuffled histories (luck only)")
    ax.set_ylabel("shuffles")
    return _png(fig)


def equity_chart(r: dict) -> str:
    import pandas as pd

    plt = _plt()
    wf = r["walk_forward"]
    d = pd.to_datetime(wf["dates"])
    fig, ax = plt.subplots(figsize=(4.6, 2.6))
    ax.plot(d, 100 * np.expm1(wf["buy_hold_equity"]), color=GRAY, lw=1.5)
    ax.plot(d, 100 * np.expm1(wf["equity"]), color=BLUE, lw=2)
    ax.annotate("strategy", (d[-1], 100 * np.expm1(wf["equity"][-1])), xytext=(4, 0), textcoords="offset points",
                color=INK, fontsize=9, va="center")
    ax.annotate("buy and hold", (d[-1], 100 * np.expm1(wf["buy_hold_equity"][-1])), xytext=(4, 0),
                textcoords="offset points", color=MUTED, fontsize=9, va="center")
    ax.axhline(0, color="#cccccc", lw=0.8)
    ax.set_title("Walk-forward: growth on years it was never tuned on")
    ax.set_ylabel("% gain after costs")
    ax.margins(x=0.02)
    return _png(fig)


def bench_rows(r: dict) -> list[tuple[str, dict]]:
    wf = r["walk_forward"]
    same = "Buy and hold " + ", ".join(r["spec"]["tickers"])
    rows = [("Strategy (walk-forward)", wf["summary"]), (same, wf["buy_hold"])]
    if wf.get("spy") and r["spec"]["tickers"] != ["SPY"]:
        rows.append(("Buy and hold SPY", wf["spy"]))
    return rows


def bench_html(r: dict) -> str:
    out = ["<p><b>Against simply holding</b> (same walk-forward years, after costs)"]
    if r.get("vs_holding", "").startswith("beat luck"):
        out.append(" <span class='pill bad'>beat luck, did not beat holding</span>")
    out.append("</p><div class='tablewrap'><table><tr><th></th><th>Gain per year</th><th>Sharpe</th><th>Worst drop</th>"
               "<th>Profit factor</th><th>Years</th></tr>")
    for name, x in bench_rows(r):
        out.append(f"<tr><td>{_e(name)}</td><td>{x['cagr']:+.1%}</td><td>{x['sharpe']:.2f}</td><td>{x['max_drawdown']:.0%}</td>"
                   f"<td>{x['profit_factor']:.2f}</td><td>{x['years']}</td></tr>")
    out.append("</table></div>")
    return "".join(out)


def bench_words(r: dict) -> str:
    parts = [f"{name}: {x['cagr']:+.1%}/yr, Sharpe {x['sharpe']:.2f}, worst drop {x['max_drawdown']:.0%}" for name, x in bench_rows(r)]
    label = " **Beat luck, did not beat holding.**" if r.get("vs_holding", "").startswith("beat luck") else ""
    return "; ".join(parts) + "." + label


# --- words --------------------------------------------------------------------------------------------
def _e(x) -> str:
    return html.escape(str(x))


def gate_rows(r: dict) -> list[tuple[str, str, str]]:
    """(gate name, status, plain-language detail) for all four gates."""
    g = r["gates"]
    names = ["1. Works on the development years, on a broad plateau", "2. Beats luck on the development years",
             "3. Works on later years it was never tuned on", "4. Beats luck on those later years"]
    out = []
    for k, name in zip(("g1", "g2", "g3", "g4"), names):
        x = g.get(k)
        if x is None:
            out.append((name, "not reached", ""))
        elif "p" in x:
            lead = "at least " if x["stopped_early"] else ""
            out.append((name, "pass" if x["pass"] else "FAIL",
                        f"p = {lead}{x['p']:.4f} from {x['perms']} shuffles (needs below {x['threshold']:.4f}). "
                        f"{x['beats']} shuffled histories did as well as the real one."
                        + (" Stopped early: it could no longer pass." if x["stopped_early"] else "")))
        else:
            out.append((name, "pass" if x["pass"] else "FAIL", x["why"]))
    return out


def verdict_class(r: dict) -> str:
    return "muted" if r.get("held") or r["verdict"] == "not testable here" else "good" if r["verdict"].startswith("passed") else ("muted" if r["verdict"] == "not run" else "bad")


CSS = """
body{font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;color:#191919;background:#f6f6f4;margin:0}
main{max-width:1060px;margin:0 auto;padding:24px 18px 60px}
h1{font-size:24px;margin:0 0 4px} h2{font-size:18px;margin:34px 0 10px} h3{font-size:16px;margin:0 0 6px}
.sub{color:#666} .banner{background:#fff4e5;border:1px solid #f2c078;padding:10px 14px;border-radius:8px;margin:14px 0}
.alert{background:#fdecea;border:1px solid #e6a19a;padding:10px 14px;border-radius:8px;margin:10px 0}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:16px 0}
.tile{background:#fff;border:1px solid #e4e4e0;border-radius:10px;padding:12px 14px}
.tile b{display:block;font-size:26px;line-height:1.2} .tile span{color:#666;font-size:13px}
.card{background:#fff;border:1px solid #e4e4e0;border-radius:10px;padding:16px 18px;margin:14px 0}
table{border-collapse:collapse;width:100%;font-size:14px} th,td{text-align:left;padding:6px 8px;border-bottom:1px solid #ecece8;vertical-align:top}
th{color:#666;font-weight:600;font-size:12.5px}
.tablewrap{overflow-x:auto}
.good{color:#0a7d2c;font-weight:600} .bad{color:#b3261e;font-weight:600} .muted{color:#777}
.pill{display:inline-block;padding:1px 9px;border-radius:99px;font-size:12.5px;font-weight:600;border:1px solid currentColor}
.charts{display:flex;flex-wrap:wrap;gap:10px;margin-top:10px} .charts img{max-width:100%;height:auto;border:1px solid #eee;border-radius:6px}
dl{display:grid;grid-template-columns:110px 1fr;gap:4px 12px;margin:8px 0} dt{color:#666} dd{margin:0}
details{margin-top:8px} summary{cursor:pointer;color:#444}
"""

GLOSSARY = """
<h2>What the words mean</h2>
<div class="card"><dl>
<dt>Sharpe</dt><dd>Return per unit of bumpiness: average daily gain divided by how much daily results wobble, scaled to a year. Around 0.4 is the stock market's own; above 1 is very good; negative loses money.</dd>
<dt>Sweep</dt><dd>Running the same idea at many settings (for example a 20, 40, 60 day lookback) to see whether it works across a range or only at one lucky value.</dd>
<dt>Plateau</dt><dd>A broad region of the sweep where neighbouring settings all do well. The factory uses the middle of the plateau, never the single best cell.</dd>
<dt>Shuffle test</dt><dd>The price history is scrambled many times: same daily moves, same calm and stormy spells, but the order of ups and downs is random, so any real pattern is gone. The whole sweep is rerun on each scrambled copy. p is the share of scrambled copies that did as well as the real history: a small p means luck is an unlikely explanation.</dd>
<dt>Walk-forward</dt><dd>Stepping through later years: every 21 trading days the setting is re-picked using only the past, then traded for the next 21 days. It is the closest a backtest gets to how you'd really have run it.</dd>
<dt>Deflated Sharpe</dt><dd>A Sharpe marked down for how many settings were tried: the chance (0 to 1) that the chosen setting is really better than the luckiest no-edge setting would look. Near 1 is good; around 0.5 or lower means trying many settings could explain it. Shown for information only.</dd>
<dt>The bar</dt><dd>Every strategy tried makes a lucky pass more likely, so the p needed gets stricter with each trial (Sidak correction). The count is in runs/log.csv, kind "factory".</dd>
<dt>Holdout</dt><dd>The last two years of data are locked away. The factory never reads them.</dd>
</dl></div>
"""


def dashboard(settings: dict, night: dict) -> Path:
    results = sorted(gates.all_results(settings), key=lambda r: r["time"], reverse=True)
    fam = gates.family_count(settings)
    tested = [r for r in results if r["verdict"] not in ("not run", "not testable here")]
    passed = [r for r in tested if r["verdict"] == "passed all 4 gates"]
    held = [r for r in tested if r.get("held")]
    p = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
         f"<title>Strategy factory</title><style>{CSS}</style></head><body><main>",
         "<h1>Strategy factory</h1>",
         f"<div class='sub'>Last run {_e(night['date'])} · prices to {_e(night['data_date'])} · every number here was computed by the engine</div>"]
    if night.get("synthetic"):
        p.append("<div class='banner'><b>Synthetic data.</b> These results come from the built-in fake market, to show the "
                 "page works. They say nothing about real strategies.</div>")
    for a in night["paper"]["alerts"]:
        p.append(f"<div class='alert'><b>Alert:</b> {_e(a)}</div>")
    for r in held:
        p.append(f"<div class='banner'><b>Held for the testing lead:</b> {_e(r['spec']['title'])}. {_e(r['reason'])}</div>")
    for r in results:
        if r.get("gate_config_changed"):
            p.append(f"<div class='banner'><b>{_e(r['id'])}:</b> {_e(r['gate_config_changed'])}</div>")
    p.append("<div class='tiles'>"
             f"<div class='tile'><b>{len(night['ran'])}</b><span>tested in the last run</span></div>"
             f"<div class='tile'><b>{len(tested)}</b><span>strategies tested so far</span></div>"
             f"<div class='tile'><b>{len(passed)}</b><span>passed all 4 gates</span></div>"
             f"<div class='tile'><b>p &lt; {gates.sidak(fam + 1):.4f}</b><span>bar for the next strategy (trial {fam + 1})</span></div>"
             f"<div class='tile'><b>{len(night['waiting'])}</b><span>waiting in the queue</span></div></div>")

    p.append("<h2>Every strategy tested</h2><div class='card tablewrap'><table><tr><th>Strategy</th><th>When</th><th>Gate 1</th><th>Gate 2</th>"
             "<th>Gate 3</th><th>Gate 4</th><th>Verdict</th></tr>")
    for r in results:
        cells = "".join(f"<td class='{'good' if s == 'pass' else 'bad' if s == 'FAIL' else 'muted'}'>{s}</td>"
                        for _, s, _ in gate_rows(r))
        tonight = " (last run)" if r["id"] in night["ran"] else ""
        p.append(f"<tr><td><a href='#{_e(r['id'])}'>{_e(r['spec']['title'])}</a><br><span class='muted'>{_e(r['id'])}</span></td>"
                 f"<td>{_e(r['time'][:10])}{tonight}</td>{cells}<td class='{verdict_class(r)}'>{_e(r['verdict'])}</td></tr>")
    if not results:
        p.append("<tr><td colspan='7' class='muted'>Nothing tested yet.</td></tr>")
    p.append("</table></div>")

    ps = night["paper"]["strategies"]
    p.append("<h2>Paper stage and risk limits</h2><div class='card'>"
             "<p class='sub'>The paper stage is an implementation check: do the nightly signals and fills behave the way the "
             "backtest assumed? Two weeks is far too short to say anything about whether the edge is real; the four gates did that.</p>")
    if night["paper"]["killed"]:
        p.append("<p class='bad'>Kill switch is ON (runs/factory/KILL exists): every target is cash.</p>")
    if ps:
        p.append("<div class='tablewrap'><table><tr><th>Strategy</th><th>Stage</th><th>Days</th><th>Paper result</th><th>Walk-forward range, same length</th><th>Orders for the next open</th></tr>")
        for s in ps:
            band = f"{s['wf_low']:+.2%} to {s['wf_high']:+.2%}" if s["days"] and s["wf_low"] == s["wf_low"] else "too early"
            tg = ", ".join(f"{t} ${d:,.0f}" for t, d in s["targets"].items()) or "cash"
            p.append(f"<tr><td>{_e(s['title'])}</td><td>{_e(s['stage'])}</td><td>{s['days']}</td><td>{s['paper_return']:+.2%}</td>"
                     f"<td>{band}</td><td>{_e(tg)}</td></tr>")
        p.append("</table></div>")
    else:
        p.append("<p class='muted'>No strategy has passed all four gates, so nothing is being paper traded.</p>")
    rk = settings["factory"]["risk"]
    p.append(f"<p class='sub'>Limits: each strategy gets {rk['sleeve_pct']:.0%} of ${rk['account']:,.0f}; a bad day may cost at most "
             f"{rk['max_risk_per_trade']:.1%} of the account per position; at most {rk['max_open_positions']} positions; "
             f"a {rk['max_daily_loss']:.0%} daily loss trips the kill switch; a strategy that falls below the walk-forward's "
             f"{rk['drift_percentile']}th percentile is stopped. Path: paper ({rk['paper_days']} days, implementation check) → match → live small → full size, "
             "each step your decision.</p></div>")

    p.append("<h2>Details</h2>")
    for r in results:
        sp = r["spec"]
        p.append(f"<div class='card' id='{_e(r['id'])}'><h3>{_e(sp['title'])} "
                 f"<span class='pill {verdict_class(r)}'>{_e(r['verdict'])}</span></h3>"
                 f"<div class='{verdict_class(r)}' style='font-weight:400'>{_e(r['reason'])}</div>"
                 f"<dl><dt>The idea</dt><dd>{_e(sp['idea'])}</dd><dt>Why it might work</dt><dd>{_e(sp['edge'])}</dd>"
                 f"<dt>Who loses</dt><dd>{_e(sp['who_loses'])}</dd>"
                 f"<dt>Traded</dt><dd>{_e(', '.join(sp['tickers']))} · rule <code>{_e(sp['rule'])}</code> · source: {_e(sp.get('source') or 'none given')}</dd>")
        if "windows" in r:
            w = r["windows"]
            p.append(f"<dt>Data used</dt><dd>development years {w['dev'][0]} to {w['dev'][1]}; walk-forward {w['walk_forward'][0]} to "
                     f"{w['walk_forward'][1]}; nothing from {w['holdout_start']} on (locked holdout). Trial {r['family']['trial']} "
                     f"of the factory family, bar p &lt; {r['family']['sidak_bar']:.4f}.</dd>")
        p.append("</dl>")
        if "power" in r:
            pw = r["power"]
            p.append(f"<p><b>Power check</b> (done before looking at the real history): luck alone typically gives a Sharpe of "
                     f"{pw['luck_median']:.2f} on these years, and {pw['needed']:.2f} is needed to beat it at p &lt; {pw['threshold']:.4f} "
                     f"({pw['shuffles']} shuffles). Research expected {pw['expected']:.2f}.</p>")
        if r["gates"]:
            p.append("<div class='tablewrap'><table><tr><th>Gate</th><th>Result</th><th>In plain words</th></tr>")
            for name, status, detail in gate_rows(r):
                cls = "good" if status == "pass" else "bad" if status == "FAIL" else "muted"
                p.append(f"<tr><td>{name}</td><td class='{cls}'>{status}</td><td>{_e(detail)}</td></tr>")
            p.append("</table></div>")
        if "sweep" in r:
            sw = r["sweep"]
            setting = ", ".join(f"{k} = {v}" for k, v in sw["chosen"].items())
            p.append(f"<p><b>Sweep:</b> {'a broad plateau' if sw['plateau'] else 'a spike or no plateau'}. "
                     f"{sw['positive_share']:.0%} of the {len(sw['sharpe'])} settings made money on the development years. "
                     f"{'Setting used (middle of the plateau)' if sw['plateau'] else 'Least bad neighbourhood'}: {_e(setting)}. Buy and hold scored {sw['buy_hold_sharpe']:.2f} over the same years."
                     + (f" Deflated Sharpe {sw['deflated_sharpe']['dsr']:.2f}: the chance this setting is better than the luckiest "
                        f"of {sw['deflated_sharpe']['trials']} no-edge settings would look (which is a Sharpe of about "
                        f"{sw['deflated_sharpe']['luck_sharpe']:.2f}). For information; the shuffle tests decide." if "deflated_sharpe" in sw else "")
                     + "</p>")
            charts = [sweep_chart(r)]
            if "g2" in r["gates"]:
                charts.append(hist_chart(r["gates"]["g2"], "Gate 2: real result vs luck"))
            if "walk_forward" in r:
                charts.append(equity_chart(r))
            if "g4" in r["gates"]:
                charts.append(hist_chart(r["gates"]["g4"], "Gate 4: real walk-forward vs luck"))
            p.append("<div class='charts'>" + "".join(f"<img src='{c}' alt='chart'>" for c in charts) + "</div>")
            if "walk_forward" in r:
                p.append(bench_html(r))
        p.append("</div>")
    p.append(GLOSSARY + "</main></body></html>")
    path = registry.folder(settings) / "dashboard.html"
    path.write_text("\n".join(p))
    print(f"Dashboard: {path}")
    return path


# --- morning brief ---------------------------------------------------------------------------------------
def decision(settings: dict, night: dict, results: list[dict]) -> str:
    """Exactly one decision for Derek, picked by a fixed order of priority."""
    paper = night["paper"]
    if paper["killed"]:
        return ("The kill switch is on. Decide whether to resume: read the alert above, and delete `runs/factory/KILL` "
                "only if you are satisfied.")
    stopped = [s for s in paper["strategies"] if s["stage"] == "stopped"]
    if stopped:
        return f"**{stopped[0]['title']}** was stopped ({stopped[0]['note']}). Decide: retire it, or ask for a review."
    match = [s for s in paper["strategies"] if s["stage"] == "match"]
    if match:
        return (f"**{match[0]['title']}** finished paper trading and matches its walk-forward test ({match[0]['note']}). "
                f"Decide whether to trade it live at small size. If yes: `python -m analyst factory stage {match[0]['id']} live_small`.")
    new = [r for r in results if r["id"] in night["ran"] and r["verdict"] == "passed all 4 gates"]
    if new:
        return (f"**{new[0]['spec']['title']}** passed all four gates and starts the paper stage tonight. Decide whether you "
                "agree with its idea before it gets further; nothing is traded for real yet.")
    if any(r.get("held") and r["id"] in night["ran"] for r in results):
        return "Nothing needs a decision today: a pass is waiting for the testing lead's review before it counts."
    if night["notes"]:
        return "A spec needs a look before it can run (see the notes under Queue and budget). Nothing for you unless the testing thread asks."
    if not night["waiting"] and not night["ran"]:
        return "The queue is empty. Decide what the research thread should look for next (or reply 'your call')."
    if not night["waiting"]:
        return "The queue is now empty. Decide what the research thread should look for next (or reply 'your call')."
    return "Nothing needs a decision today."


def brief(settings: dict, night: dict) -> Path:
    results = gates.all_results(settings)
    ran = [r for r in results if r["id"] in night["ran"]]
    lines = [f"# Factory morning brief, {night['date'][:10]}", "",
             f"Prices to {night['data_date']}." + (" **Synthetic data: a dry run, not real results.**" if night.get("synthetic") else ""), ""]
    for a in night["paper"]["alerts"]:
        lines += [f"**ALERT:** {a}", ""]
    surv = [r for r in ran if r["verdict"] == "passed all 4 gates"]
    held = [r for r in ran if r.get("held")]
    rej = [r for r in ran if r["verdict"].startswith("rejected")]
    skipped = [r for r in ran if r["verdict"] == "not run"]
    lines += ["## Survivors", ""]
    lines += [f"- **{r['spec']['title']}** (`{r['id']}`): passed all 4 gates; luck test p = {r['gates']['g4']['p']:.4f} "
              f"from {r['gates']['g4']['perms']} shuffles. {bench_words(r)}" for r in surv] or ["None."]
    if held:
        lines += ["", "## Passed, but held for the testing lead (not counted yet)", ""]
        lines += [f"- **{r['spec']['title']}** (`{r['id']}`): {r['reason']} {bench_words(r)}" for r in held]
    lines += ["", "## Rejections", ""]
    lines += [f"- **{r['spec']['title']}** (`{r['id']}`): {r['verdict']}. {r['reason']}"
              + (f" Against holding: {bench_words(r)}" if "walk_forward" in r else "") for r in rej] or ["None."]
    weak = [r for r in ran if r["verdict"] == "not testable here"]
    if weak:
        lines += ["", "## Not testable here (no trial spent, real history not looked at)", ""]
        lines += [f"- **{r['spec']['title']}** (`{r['id']}`): {r['reason']}" for r in weak]
    if skipped:
        lines += ["", "## Could not run (no trial spent)", ""] + [f"- `{r['id']}`: {r['reason']}" for r in skipped]
    ps = night["paper"]["strategies"]
    lines += ["", "## Paper stage (an implementation check, not proof of an edge)", ""]
    for s in ps:
        tg = ", ".join(f"{t} ${d:,.0f}" for t, d in s["targets"].items()) or "cash"
        lines.append(f"- **{s['title']}**: stage {s['stage']}, {s['days']} days, paper {s['paper_return']:+.2%}. "
                     f"Next open: {tg}. {s['note']}")
    if not ps:
        lines.append("Nothing has passed all four gates yet, so nothing is being paper traded.")
    fam = gates.family_count(settings)
    lines += ["", "## Queue and budget", "",
              f"- {len(night['waiting'])} spec(s) waiting: {', '.join(night['waiting']) or 'none'}.",
              f"- {fam} factory trial(s) so far; the next one needs p < {gates.sidak(fam + 1):.4f}."]
    lines += [f"- Note: {n}" for n in night["notes"]]
    for t, sc in (night.get("size_check") or {}).items():
        lines.append(f"- Honesty check of the shuffle test on {t} ({sc['runs']} no-edge strategies): "
                     f"{sc['below_0.05']:.0%} got p at or below 0.05 (about 5% expected), {sc['below_0.50']:.0%} at or "
                     f"below 0.50 (about 50%)." + (f" **Flagged: a pass on {t} is held for the testing lead.**" if sc.get("watch") else ""))
    lines += [f"- **{r['id']}:** {r['gate_config_changed']}" for r in results if r.get("gate_config_changed") and r["id"] in night["ran"]]
    lines += ["", "## One decision for you", "", decision(settings, night, results), "",
              "Dashboard: `runs/factory/dashboard.html`", ""]
    folder = registry.folder(settings)
    (folder / "briefs").mkdir(exist_ok=True)
    text = "\n".join(lines)
    (folder / "briefs" / f"{night['date'][:10]}.md").write_text(text)
    path = folder / "brief.md"
    path.write_text(text)
    print(f"Morning brief: {path}")
    return path
