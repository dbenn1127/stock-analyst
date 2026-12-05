"""Command line: python -m analyst <command> ...

    fetch                 get prices (EODHD, Massive or synthetic, per settings or --source)
    fetch-macro           get FRED macro series
    fetch-reference       label tickers as stock / ETF / leveraged / inverse
    fetch-sectors         sector labels for stocks (free, from SEC EDGAR)
    fetch-filings         8-K filing dates and items for stocks (free, from SEC EDGAR)
    fetch-insiders        officer and director open-market purchases (free, SEC insider data sets, 2006+)
    morning               the cleared free diagnostics in one go, one report to paste (see morning.sh)
    fetch-xbrl            company financials as first filed (free, SEC XBRL): profitability, accruals, shares
    news ACTION           live news read by Claude, shadow only: fetch, score, collect, compare, compare-report
    edgar-daily           tonight's Form 4 purchases and 8-Ks (with earnings press releases) from EDGAR
    refresh-inputs        bring the R9-1 model's SEC inputs up to date: insider filings, 8-Ks, financial statements (free, no key)
    insider-check         do the quarterly insider tables and the nightly Form 4 files agree? (no returns)
    events ACTION         live fast-event log (news, 8-Ks, insider buys): update, report [--month YYYY-MM]
    news-probe            how far back EODHD news goes, for current and delisted stocks (diagnostic)
    build                 rebuild the panel from raw files
    indicators            list every indicator and its parameters
    screen SPEC...        test indicators one at a time (decile spread, IC)
    run FILE              backtest a setup or model experiment
    sweep FILE --add SPEC...   baseline vs baseline + each candidate, in parallel
    portfolio FILE        trade the picks with the portfolio rules (--vary to compare settings)
    holdout FILE          one look at the locked holdout years
    stopcheck FILE        did the stop-loss help? stopped-out trades vs holding to the planned exit
    swapcheck FILE        did swaps help? the stock sold vs the stocks bought and the holdings kept
    neutral SPEC          style-neutral spread of a signal (top quintile vs stocks of similar volatility and sector)
    costcheck FILE        estimated spreads of the picks (Abdi-Ranaldo, Corwin-Schultz) vs the cost model
    decay FILE            a model's top picks (or a setup's matches): excess return 1 to N days after entry
    brief                 tonight's brief: market check, picks, paper portfolio, scorecard (HTML)
    desk ACTION           paper desk: settle the paper account, write the agent's packet, decide, status
    log                   the experiment log
    clear-cache           delete cached features and labels
    cache-prune           delete cache files not used in the last 5 days (stale data versions)
"""
from __future__ import annotations

import argparse
import shutil
import time
from pathlib import Path

import pandas as pd

from analyst.config import load_settings


def _cmd_fetch(s, a):
    source = a.source or s["source"]
    if source == "synthetic":
        from analyst.data import synthetic
        synthetic.generate(s, n_tickers=a.tickers)
    elif source == "massive":
        from analyst.data import massive
        massive.fetch(s, a.start, a.end)
    elif source == "eodhd":
        from analyst.data import eodhd
        eodhd.fetch(s, a.start, a.end)
    else:
        raise SystemExit(f"Unknown source {source}")
    s = {**s, "source": source}
    from analyst.data.panel import load_panel
    load_panel(s, rebuild=True)


def _rebuild_if_prices(s):
    from analyst.data.panel import _price_source, load_panel
    files, _ = _price_source(s)
    if files:
        load_panel(s)  # rebuilds only if prices or macro changed
    else:
        print("Saved. It will be combined with prices once `python -m analyst fetch` has run.")


def _cmd_fetch_macro(s, a):
    from analyst.data import fred
    fred.fetch(s, start=a.start or "2000-01-01")
    _rebuild_if_prices(s)


def _cmd_fetch_reference(s, a):
    source = a.source or s["source"]
    if source == "eodhd":
        from analyst.data import eodhd
        eodhd.fetch_reference(s)
    elif source == "massive":
        from analyst.data import massive
        massive.fetch_reference(s)
    else:
        raise SystemExit("Synthetic data comes with its own labels; nothing to fetch.")
    _rebuild_if_prices(s)


def _cmd_fetch_sectors(s, a):
    from analyst.data import sectors
    sectors.fetch(s)
    _rebuild_if_prices(s)


def _cmd_fetch_insiders(s, a):
    from analyst.data import insiders
    insiders.fetch(s)
    _rebuild_if_prices(s)


def _cmd_morning(s, a):
    from analyst import morning
    morning.run(s)


def _cmd_fetch_xbrl(s, a):
    from analyst.data import xbrl
    xbrl.fetch(s)
    _rebuild_if_prices(s)
    xbrl.coverage(s)


def _cmd_news(s, a):
    from analyst import news
    if a.action == "fetch":
        news.fetch(s, a.day, a.tickers)
    elif a.action == "score":
        news.score(s, a.max_usd if a.submit else None)
    elif a.action == "collect":
        news.collect(s)
    elif a.action == "compare":
        news.compare(s, a.n, a.max_usd if a.submit else None)
    else:
        news.compare_report(s)


def _cmd_edgar_daily(s, a):
    from analyst.data import edgar_daily
    edgar_daily.fetch_day(s, a.day) if a.day else edgar_daily.fetch_recent(s)


def _cmd_events(s, a):
    from analyst import events
    events.update(s) if a.action == "update" else events.report(s, a.month)


def _cmd_news_probe(s, a):
    from analyst.data import newsprobe
    newsprobe.run(s, a.tickers, a.max_pages)


def _cmd_fetch_filings(s, a):
    from analyst.data import filings
    filings.fetch(s)
    _rebuild_if_prices(s)


def _cmd_build(s, a):
    from analyst.data.panel import load_panel
    load_panel(s, rebuild=True)


def _cmd_indicators(s, a):
    from analyst.indicators import all_indicators
    by_family: dict[str, list] = {}
    for ind in all_indicators().values():
        by_family.setdefault(ind.family, []).append(ind)
    for fam in sorted(by_family):
        print(f"\n{fam}")
        for ind in sorted(by_family[fam], key=lambda i: i.name):
            params = ", ".join(f"{k}={v}" for k, v in ind.defaults.items())
            print(f"  {ind.name}({params})  {ind.doc}")
    print("\nTransforms: @rank (percentile vs other stocks that day), @z (z-score vs other stocks), "
          "@z252 (z-score vs its own past 252 days)")


def _cmd_screen(s, a):
    from analyst import experiments
    experiments.screen(s, a.specs, a.note)


def _cmd_run(s, a):
    from analyst import experiments
    experiments.run(s, a.file, a.note)


def _cmd_sweep(s, a):
    from analyst import experiments
    experiments.sweep(s, a.file, a.add, a.note)


def _cmd_portfolio(s, a):
    from analyst import experiments
    experiments.run_portfolio(s, a.file, a.vary, a.note, holdout=a.holdout, force=a.force, book_for=a.book_for,
                                offsets=a.offsets)


def _cmd_holdout(s, a):
    from analyst import experiments
    experiments.holdout(s, a.file, a.force, a.note)


def _cmd_stopcheck(s, a):
    from analyst import stopcheck
    stopcheck.run(s, a.file, a.set)


def _cmd_swapcheck(s, a):
    from analyst import diagnostics
    diagnostics.run_swapcheck(s, a.file, a.set)


def _cmd_decay(s, a):
    from analyst import diagnostics
    diagnostics.run_decay(s, a.file, a.top, a.days)


def _cmd_costcheck(s, a):
    from analyst import diagnostics
    diagnostics.run_costcheck(s, a.file, a.top, a.window)


def _cmd_sleeve_vol(s, a):
    from analyst import sleeve_vol
    sleeve_vol.run(s, log=a.log, note=a.note)


def _cmd_sleeve_b(s, a):
    from analyst import sleeve_b
    sleeve_b.run(s, log=a.log, note=a.note)


def _cmd_spread_check(s, a):
    from analyst import spread
    spread.check(s)


def _cmd_listing_check(s, a):
    from analyst.data import listingcheck
    listingcheck.run(s)


def _cmd_sleeve_a2(s, a):
    from analyst import sleeve_a2
    if a.rows:
        if a.log:
            raise SystemExit("--rows prints row counts only; run it without --log.")
        sleeve_a2.rows(s)
        return
    sleeve_a2.run(s, log=a.log, note=a.note)


def _cmd_cboe_check(s, a):
    from analyst.data import cboe
    cboe.check(s, [t.strip().upper() for t in a.symbols.split(",") if t.strip()] or None)


def _cmd_refresh_inputs(s, a):
    from analyst.data import liveinputs
    liveinputs.run(s, fill=a.fill, insiders_only=a.insiders)


def _cmd_insider_check(s, a):
    from analyst.data import insiders_live
    insiders_live.check(s)


def _cmd_volume_check(s, a):
    if a.less_traded:
        from analyst.data import lesstraded
        lesstraded.run(s)
        return
    from analyst.data import volumecheck
    volumecheck.run(s, tickers=[t.strip() for t in a.tickers.split(",") if t.strip()])


def _cmd_wide(s, a):
    from analyst import wide
    if a.match_check:
        wide.match_check(s)
        return
    if a.pool_se:
        if a.se_only or a.delay or a.book or a.book_counts or a.log:
            raise SystemExit("--pool-se runs on its own: it prints noise and counts only and is never logged.")
        from analyst import widepool
        widepool.run(s)
        return
    if a.book or a.book_counts:
        if a.se_only or a.delay or (a.book and a.book_counts) or (a.book_counts and a.log):
            raise SystemExit("--book runs on its own with --log, and --book-counts on its own: no --se-only, "
                             "no --delay, not both.")
        from analyst import widebook
        if a.book_counts:
            widebook.counts(s)
        else:
            widebook.run(s, log=a.log, note=a.note)
        return
    wide.run(s, se_only=a.se_only, log=a.log, note=a.note, delay=a.delay)


def _cmd_wide_small(s, a):
    if not a.se_only:
        raise SystemExit("Use --se-only: R19-1 has a noise run only (the average hidden, nothing logged). A counted "
                         "test is built only if the gate in research/plans/r19-1-less-traded-half.md is met.")
    from analyst import widesmall
    widesmall.run(s)


def _cmd_neutral(s, a):
    from analyst import neutral
    neutral.run(s, a.spec, a.sign, a.horizon, a.start, a.select, a.log, a.note, a.se_only, a.matched)


def _cmd_brief(s, a):
    from analyst import brief
    brief.build(s, a.experiment, a.top, force_log=a.force_log, open_browser=a.open, as_of=a.as_of)


def _cmd_factory(s, a):
    from analyst.data.panel import load_panel
    from analyst.factory import gates, paper, registry, report, run
    from analyst.factory.rules import RULES

    if a.action == "nightly":
        run.nightly(s, max_new=a.max, only=a.ids or None)
    elif a.action == "rules":
        for name, fn in RULES.items():
            print(f"{name}\n    {' '.join((fn.__doc__ or '').split())}\n")
    elif a.action == "status":
        todo, notes = run.queue(s)
        fam = gates.family_count(s)
        print(f"{fam} factory trial(s) so far; the next needs p < {gates.sidak(fam + 1):.4f}")
        for r in gates.all_results(s):
            print(f"  {r['id']:28s} {r['verdict']}: {r['reason'][:110]}")
            if r["verdict"] == "not testable here":
                print(f"  {'':28s} rule {r['spec']['rule']} on {', '.join(r['spec']['tickers'])}: expected Sharpe "
                      f"{r['power']['expected']:.2f}, needed {r['power']['needed']:.2f} ({r['power']['shuffles']} shuffles)")
        print(f"Queued: {', '.join(x['id'] for x in todo) or 'nothing'}")
        for n in notes:
            print("Note:", n)
        print("Kill switch:", "ON" if paper.kill_path(s).exists() else "off")
    elif a.action == "registry":
        panel = load_panel(s, verbose=False)
        reg = registry.refresh(s, panel, extra=[t for x in gates.load_specs(s) for t in (x.get("tickers") or [])])
        print(reg[["ticker", "ok", "first", "last", "problem"]].to_string(index=False))
    elif a.action == "sizecheck":
        panel = load_panel(s, verbose=False)
        for t in a.ids or ["SPY"]:
            gates.size_check(s, panel, ticker=t, runs=a.runs, perms=a.perms)
    elif a.action == "stage":
        if len(a.ids) != 2:
            raise SystemExit("usage: python -m analyst factory stage <id> <paper|match|live_small|full_size|stopped>")
        paper.set_stage(s, a.ids[0], a.ids[1])
        print(f"{a.ids[0]} is now at stage {a.ids[1]}")


def _cmd_desk(s, a):
    from analyst.data.panel import load_panel
    from analyst.desk import account, agent, note, run

    if a.action == "nightly":
        panel = load_panel(s, verbose=False)
        out, pk = run.nightly(s, panel)
        print(note.write(s, pk, out))
        if a.submit:
            agent.decide(s, max_usd=a.max_usd)
            note.write(s, pk, out)
    elif a.action == "decide":
        agent.decide(s, max_usd=a.max_usd if a.submit else None)
    elif a.action == "status":
        acct = account.load(s)
        if acct is None:
            print("The desk has no account yet. Run: python -m analyst desk nightly")
            return
        print(note.status(s, acct))
    elif a.action == "check":
        panel = load_panel(s, verbose=False)
        acct = account.load(s)
        if acct is None:
            raise SystemExit("The desk has no account yet. Run: python -m analyst desk nightly")
        orders = account.load_orders(s, acct["settled_through"])
        if orders is None:
            print(f"No orders written for {acct['settled_through']}.")
            return
        for r in account.check_orders(s, panel, acct, orders, len(panel.dates) - 1):
            print(f"  {r['ticker']:8s} {r['status']:8s} target ${r['target']:,.0f}  {r['note']}")
    elif a.action == "resume":
        print(account.resume(s))
    elif a.action == "judge":
        from analyst.desk import judge

        print("\n".join(judge.judge(s, load_panel(s, verbose=False), read=a.read)["lines"]))


def _cmd_log(s, a):
    from analyst import runlog
    df = runlog.read(s)
    if df.empty:
        print("No runs yet.")
        return
    if a.kind:
        df = df[df["kind"] == a.kind]
    df = df.tail(a.last).fillna({"note": ""})
    pd.set_option("display.width", 200)
    pd.set_option("display.max_colwidth", 60)
    cols = ["time", "kind", "test_no", "name", "p_value", "bar", "gates_passed", "gates_total", "note"]
    print(df[cols].to_string(index=False))
    print(f"\nTests run so far: {runlog.tests_so_far(s)}. Full rows in {runlog.log_path(s)}")


def _cmd_cache_prune(s, a):
    from analyst import store
    n, freed = store.prune_unused(s["cache_dir"], a.days)
    print(f"Cache cleanup: removed {n:,} files not used in the last {a.days:g} days, freed {freed / 1e9:.1f} GB.")


def _cmd_clear_cache(s, a):
    path = Path(s["cache_dir"])
    if path.exists():
        shutil.rmtree(path)
    print(f"Cleared {path}")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m analyst", description="Daily stock analyst toolkit")
    ap.add_argument("--settings", help="path to settings.yaml (default: config/settings.yaml)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("fetch", help="get prices")
    p.add_argument("--source", choices=["synthetic", "massive", "eodhd"])
    p.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--tickers", type=int, default=400, help="synthetic only")
    p.set_defaults(fn=_cmd_fetch)

    p = sub.add_parser("fetch-macro", help="get FRED series")
    p.add_argument("--start")
    p.set_defaults(fn=_cmd_fetch_macro)

    p = sub.add_parser("fetch-reference", help="label tickers: stock, ETF, leveraged, inverse")
    p.add_argument("--source", choices=["massive", "eodhd"])
    p.set_defaults(fn=_cmd_fetch_reference)
    sub.add_parser("fetch-sectors", help="sector labels for stocks, free from SEC EDGAR"
                   ).set_defaults(fn=_cmd_fetch_sectors)
    sub.add_parser("fetch-filings", help="8-K filing dates and items, free from SEC EDGAR"
                   ).set_defaults(fn=_cmd_fetch_filings)
    sub.add_parser("fetch-insiders", help="insider purchases from the SEC's quarterly Form 4 data sets (about 1-2 GB)"
                   ).set_defaults(fn=_cmd_fetch_insiders)
    sub.add_parser("morning", help="cleared free diagnostics in one go (news probe, SEC data, R8-1 SE only)"
                   ).set_defaults(fn=_cmd_morning)
    sub.add_parser("fetch-xbrl", help="company financials from SEC XBRL, point in time (about 1-1.5 GB)"
                   ).set_defaults(fn=_cmd_fetch_xbrl)
    p = sub.add_parser("news", help="live news read by Claude (R7-4, shadow only)")
    p.add_argument("action", choices=["fetch", "score", "collect", "compare", "compare-report"])
    p.add_argument("--day", help="fetch: the date to fetch up to (default today)")
    p.add_argument("--tickers", nargs="*", help="fetch: these tickers instead of the liquid half")
    p.add_argument("--submit", action="store_true", help="score/compare: actually send the batch (spends money)")
    p.add_argument("--max-usd", type=float, default=1.0, help="score/compare: refuse to send above this estimate")
    p.add_argument("--n", type=int, default=500, help="compare: articles to score with both models")
    p.set_defaults(fn=_cmd_news)
    p = sub.add_parser("edgar-daily", help="tonight's Form 4s and 8-Ks from EDGAR, with acceptance times (R10-1)")
    p.add_argument("--day", help="YYYY-MM-DD (default: today and any missed weekday in the last week)")
    p.set_defaults(fn=_cmd_edgar_daily)
    p = sub.add_parser("events", help="live fast-event log (R10-1): update nightly, report monthly")
    p.add_argument("action", choices=["update", "report"])
    p.add_argument("--month", help="report: events up to this month, YYYY-MM")
    p.set_defaults(fn=_cmd_events)
    p = sub.add_parser("news-probe", help="how far back EODHD news goes (R7-1 diagnostic, about 1,800 API calls)")
    p.add_argument("--tickers", nargs="*", help="tickers to probe (default: 10 current and 10 delisted, most traded)")
    p.add_argument("--max-pages", type=int, default=3, help="pages of 1,000 articles per ticker-year")
    p.set_defaults(fn=_cmd_news_probe)
    sub.add_parser("build", help="rebuild the panel").set_defaults(fn=_cmd_build)
    sub.add_parser("indicators", help="list indicators").set_defaults(fn=_cmd_indicators)

    p = sub.add_parser("screen", help="test indicators one at a time")
    p.add_argument("specs", nargs="+", help='e.g. rsi@rank "ret:window=20@rank"')
    p.add_argument("--note", default="")
    p.set_defaults(fn=_cmd_screen)

    p = sub.add_parser("run", help="backtest an experiment file")
    p.add_argument("file")
    p.add_argument("--note", default="")
    p.set_defaults(fn=_cmd_run)

    p = sub.add_parser("sweep", help="baseline vs baseline + each candidate")
    p.add_argument("file")
    p.add_argument("--add", nargs="+", required=True, help="candidate feature specs")
    p.add_argument("--note", default="")
    p.set_defaults(fn=_cmd_sweep)

    p = sub.add_parser("portfolio", help="trade the model's picks with the portfolio rules")
    p.add_argument("file")
    p.add_argument("--vary", nargs="+", help="e.g. max_positions=10,20,30 brake.enabled=true,false")
    p.add_argument("--holdout", action="store_true", help="run on the locked holdout years (one look)")
    p.add_argument("--force", action="store_true")
    p.add_argument("--book-for", type=int, metavar="TEST",
                   help="log as the economics (G4) of test TEST, kind book, not counted as a new test")
    p.add_argument("--offsets", type=int, default=4,
                   help="with --book-for and rebalance_days > 1: average this many start days across the cycle (R12-3)")
    p.add_argument("--note", default="")
    p.set_defaults(fn=_cmd_portfolio)

    p = sub.add_parser("holdout", help="one look at the locked holdout")
    p.add_argument("file")
    p.add_argument("--force", action="store_true")
    p.add_argument("--note", default="")
    p.set_defaults(fn=_cmd_holdout)

    p = sub.add_parser("stopcheck", help="stopped-out trades vs holding to the planned exit")
    p.add_argument("file")
    p.add_argument("--set", nargs="+", help="portfolio settings to use, e.g. stop_atr=3 (one value each)")
    p.set_defaults(fn=_cmd_stopcheck)

    p = sub.add_parser("swapcheck", help="swapped-out stocks vs the stocks bought and the holdings kept")
    p.add_argument("file")
    p.add_argument("--set", nargs="+", help="portfolio settings to use, e.g. hold_rank=60 (one value each)")
    p.set_defaults(fn=_cmd_swapcheck)

    p = sub.add_parser("decay", help="a model's top picks, or a setup's matches: excess return day 1 to N")
    p.add_argument("file")
    p.add_argument("--top", type=int, default=20, help="model picks per day (default 20; setups use every match)")
    p.add_argument("--days", type=int, default=30, help="longest hold to measure (default 30)")
    p.set_defaults(fn=_cmd_decay)

    p = sub.add_parser("costcheck", help="the picks' estimated spreads vs the cost model's charge")
    p.add_argument("file")
    p.add_argument("--top", type=int, default=20, help="model picks per day (default 20; setups use every match)")
    p.add_argument("--window", type=int, default=21, help="trading days averaged per estimate (default 21)")
    p.set_defaults(fn=_cmd_costcheck)

    p = sub.add_parser("neutral", help="style-neutral spread of a signal (R6-0); not a test unless --log")
    p.add_argument("spec", help='feature spec, e.g. "ret:window=5" or avoid_list')
    p.add_argument("--sign", type=float, default=1.0, help="-1 when low values are the buys")
    p.add_argument("--horizon", type=int, default=21)
    p.add_argument("--start", default="2008-01-01")
    p.add_argument("--select", action="store_true", help="measure names with signal > 0.5 vs the liquid half, raw")
    p.add_argument("--log", action="store_true", help="count it as a test in the run log")
    p.add_argument("--matched", action="store_true",
                   help="flagged names (signal > 0.5) vs their volatility x sector look-alikes (R8-1)")
    p.add_argument("--se-only", action="store_true", help="print only the noise level (periods, SD, SE); hide the result")
    p.add_argument("--note", default="")
    p.set_defaults(fn=_cmd_neutral)

    p = sub.add_parser("listing-check", help="universe members that don't look like US listings (free diagnostic)")
    p.set_defaults(fn=_cmd_listing_check)

    p = sub.add_parser("sleeve-a2", help="sleeve A2: covered calls (Cboe BXM less costs) judged as a risk tool against SPY")
    p.add_argument("--log", action="store_true", help="run the one trial and record it; refuses a second run")
    p.add_argument("--rows", action="store_true", help="row counts per year in the Cboe files; no returns")
    p.add_argument("--note", default="")
    p.set_defaults(fn=_cmd_sleeve_a2)

    p = sub.add_parser("sleeve-vol", help="sleeve A and R23-2: SPY sized by its own volatility (ceilings 100% and 150%), "
                                          "both run and logged together")
    p.add_argument("--log", action="store_true", help="run both trials and record each once; refuses a second run")
    p.add_argument("--note", default="")
    p.set_defaults(fn=_cmd_sleeve_vol)

    p = sub.add_parser("sleeve-b", help="sleeve B: trend-following across SPY, EFA, IEF, GLD and VNQ, judged as a risk tool")
    p.add_argument("--log", action="store_true", help="run the one trial and record it; refuses a second run")
    p.add_argument("--note", default="")
    p.set_defaults(fn=_cmd_sleeve_b)

    sub.add_parser("spread-check", help="R19-1: estimated buy-sell gap from daily bars (EDGE, needs `pip install "
                                        "bidask`), by tenth of dollar volume; costs only, never logged"
                   ).set_defaults(fn=_cmd_spread_check)

    p = sub.add_parser("cboe-check", help="do Cboe's free history files cover the PUT and BXM indexes? (three requests, no key)")
    p.add_argument("--symbols", default="", help="index symbols, comma-separated (default VIX,PUT,BXM)")
    p.set_defaults(fn=_cmd_cboe_check)

    p = sub.add_parser("volume-check", help="dollar volume: level tests, old against new, timelines of the raw numbers (free diagnostic)")
    p.add_argument("--tickers", default="", help="extra tickers to print a year-by-year timeline for, comma-separated")
    p.add_argument("--less-traded", action="store_true",
                   help="the data rules A to F restated for the less-traded half of the universe (R19-1); no returns, nothing logged")
    p.set_defaults(fn=_cmd_volume_check)

    sec_note = ("Free: no key is needed. The SEC asks only for a name and email in the request header, read from "
                "sec.user_agent in your local config/settings.yaml (never put in project files or sent anywhere else).")
    p = sub.add_parser("refresh-inputs", description="Bring the R9-1 model's SEC inputs up to date before a live "
                       "forecast: insider filings since the last quarterly table, 8-Ks and financial statements, "
                       "then print each input family's latest date. " + sec_note,
                       help="R9-1 forward record: refresh insider filings, 8-Ks and financial statements (free, no key)")
    p.add_argument("--fill", action="store_true",
                   help="one time, about 5 hours: read every day's Form 4s since the start of the last quarter the "
                        "quarterly tables cover (can be stopped and started again)")
    p.add_argument("--insiders", action="store_true", help="only top up the Form 4 days not read yet (a few minutes a day)")
    p.set_defaults(fn=_cmd_refresh_inputs)
    sub.add_parser("insider-check", description="Compare the quarterly insider tables with the nightly Form 4 files over "
                   "the days both cover, and count the stock-days where the model's insider inputs would differ. "
                   "Reads no returns and logs nothing. " + sec_note,
                   help="R9-1 forward record: do the two insider sources agree? (no returns, nothing logged)"
                   ).set_defaults(fn=_cmd_insider_check)

    p = sub.add_parser("wide", help="R9-1: one tree model on insider, filing, financial and price information")
    p.add_argument("--se-only", action="store_true", help="print only the noise level (periods, SD, SE); hide the result")
    p.add_argument("--log", action="store_true", help="run the test and count it in the run log (as two)")
    p.add_argument("--match-check", action="store_true",
                   help="data-quality check: matched vs unmatched stocks' style-neutral spread (free, not the model)")
    p.add_argument("--delay", type=int, default=0, metavar="DAYS",
                   help="delay check, not a test: the counted run again with every feature read DAYS trading days "
                        "late; never logged")
    p.add_argument("--book", action="store_true",
                   help="R9-1's book after costs (G4): up to 50 holdings, the rest in SPY, four start days as one "
                        "test; needs --log, runs once")
    p.add_argument("--book-counts", action="store_true",
                   help="count check for the book: holdings, buys and sells, days held; no returns, never logged")
    p.add_argument("--pool-se", action="store_true",
                   help="R23-1 noise run: the model's top 100 among the 500 most-traded matched stocks; SD, SE and "
                        "counts only, the average hidden, never logged")
    p.add_argument("--note", default="")
    p.set_defaults(fn=_cmd_wide)

    p = sub.add_parser("wide-small", help="R19-1: the R9-1-type model in the less-traded half; noise run only")
    p.add_argument("--se-only", action="store_true",
                   help="noise (periods, SD, SE), trading costs, counts and the pool's own level; the average is "
                        "hidden and nothing is logged")
    p.set_defaults(fn=_cmd_wide_small)

    p = sub.add_parser("brief", help="tonight's brief as an HTML page")
    p.add_argument("--experiment", help="model experiment whose picks to use (default: brief.experiment in settings)")
    p.add_argument("--top", type=int, help="how many picks to list")
    p.add_argument("--open", action="store_true", help="open it in the browser")
    p.add_argument("--force-log", action="store_true",
                   help="re-score and overwrite today's logged picks (normally they are written once)")
    p.add_argument("--as-of", help="build the brief for an earlier date using only data up to then (YYYY-MM-DD)")
    p.set_defaults(fn=_cmd_brief)

    p = sub.add_parser("factory", help="strategy factory: timing ideas through 4 gates (see analyst/factory)")
    p.add_argument("action", choices=["nightly", "status", "registry", "rules", "sizecheck", "stage"])
    p.add_argument("ids", nargs="*", help="nightly: only these spec ids; sizecheck: tickers; stage: <id> <stage>")
    p.add_argument("--max", type=int, help="nightly: most new specs to run (default factory.max_new_per_night)")
    p.add_argument("--runs", type=int, default=100, help="sizecheck: no-edge strategies to test")
    p.add_argument("--perms", type=int, default=99, help="sizecheck: shuffles per strategy")
    p.set_defaults(fn=_cmd_factory)

    p = sub.add_parser("desk", help="paper desk: a paper account an agent trades by written orders (see analyst/desk)")
    p.add_argument("action", choices=["nightly", "decide", "status", "check", "resume", "judge"])
    p.add_argument("--read", action="store_true", help="judge: one of the record's two reads (months 12 and 24, once each; logged)")
    p.add_argument("--submit", action="store_true", help="nightly/decide: send the decision request to Claude")
    p.add_argument("--max-usd", type=float, default=0.75, help="most the decision request may cost (default 0.75)")
    p.set_defaults(fn=_cmd_desk)

    p = sub.add_parser("log", help="show the experiment log")
    p.add_argument("--last", type=int, default=25)
    p.add_argument("--kind", choices=["screen", "setup", "model", "portfolio", "neutral", "book", "holdout", "factory"])
    p.set_defaults(fn=_cmd_log)

    sub.add_parser("clear-cache", help="delete cached features and labels").set_defaults(fn=_cmd_clear_cache)
    p = sub.add_parser("cache-prune", help="delete cache files not used in the last few days")
    p.add_argument("--days", type=float, default=5.0)
    p.set_defaults(fn=_cmd_cache_prune)

    a = ap.parse_args(argv)
    s = load_settings(a.settings)
    t0 = time.time()
    a.fn(s, a)
    if a.cmd not in ("indicators", "log", "clear-cache"):
        print(f"\nDone in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
