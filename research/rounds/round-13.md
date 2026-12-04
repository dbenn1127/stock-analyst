# Round 13: The classic factor table (Derek, 2026-12-04)

Derek shared a standard table of seven factors. Here's where each one stands, and whether "value + quality + PEAD + 12-1 momentum" should be the next test.

## Status of each factor

| Factor | Status here | Why |
|---|---|---|
| Momentum (12-1) | Dropped as a standalone signal (R13-4); kept as R9-1 context | Weak in non-microcap US stocks since 2005, with a big crash in 2009. Our momentum-family composite was killed in test 40 |
| Value (P/B, P/E) | Context in R9-1 (R13-1) | Value earned little in large US stocks from 2007 to 2020. Expected t alone ≈ 0.6 |
| Quality (ROE, low debt) | Context in R9-1 (R8-2 gross profitability and accruals, plus R13-2 ROE and leverage) | The best of the fundamental factors, but still t ≈ 1 alone |
| Size | Dropped (R13-5) | What's left of it lives in microcaps, which we exclude |
| Low volatility | Dropped as alpha (R1-X4) | Our neutral spread already compares stocks with others of similar volatility, so it's controlled for |
| PEAD (earnings drift) | Fast part is live trial T2; slow part is R9-1 context (R13-3) | In large stocks the drift has largely disappeared (Martineau 2022). Most of the move is now on the day |
| 52-week high | Killed (part of R6-2, test 40) | Tested and failed here |

## Should the combination be the next test?

**Not as a separate test.** Each piece earns about 0.05–0.10% per 21 days in liquid stocks today. Combining them helps, because value and momentum tend to offset each other, but the best realistic estimate is about +0.15% per 21 days with an SE of 0.08%: t ≈ 1.9. That's below the 2.5 we require before spending a test, and every spent test raises the bar for the rest.

**What we do instead:** all of these become inputs to the R9-1 model, which is tested once. A simple equal-weight version of the same combination (R13-6) is reported next to it as a benchmark, so we'll still see how the plain composite did, without spending a trial. If the trees can't beat the simple composite, we use the simple one.

**The next test stays R8-1 (insider clusters).** It's the only idea with expected t above 3 that uses information the table doesn't have.

## Alt-data table (Derek, 2026-12-04)

The test for each: is there a free or cheap source with history back to about 2008 that includes dead companies, and does it work for a daily, long-only book?

| Data | Source and history | Evidence | Verdict |
|---|---|---|---|
| Insider buying (Form 4) | SEC, free, 2003+, includes dead companies | Strong | **Already the next test (R8-1)** |
| Estimate revisions | EODHD Fundamentals plan ($59.99/mo) gives **today's** estimates only; history is paid (IBES, Estimize) | Strong historically, widely used now | **Only if you upgrade:** we'd start saving nightly snapshots, usable in about 3 years (R13-7). The same plan has past consensus at each earnings report, which would sharpen the earnings-drift input |
| Supply chain | Customers named in 10-Ks: free from 2004, with an LLM reading them (~$20) | Strong in the 1980s–2000s, weaker since publication | **Backlog (R13-9)**, after R8-1, as a model input |
| Short interest | FINRA, free, twice a month, but only 5 years of free history for listed stocks | Heavily shorted stocks lag; that's mostly useful for avoiding | **Model input, collected from now** (R13-8). "Squeeze setups" have no solid evidence |
| Options flow | Paid services, short history | Mostly short-side and fast | **Drop**; the EODHD options probe (R9-2) covers the useful end-of-day part |
| Dark pool prints | FINRA, free, weekly, 2–4 weeks late | Weak | **Drop** |
| AAII, put/call | Free, deep history | Times the whole market, which hasn't proved reliable | **Drop** for the picker |
| Satellite | Hedge-fund prices | Real, but not affordable | **Drop** |
| Social sentiment | Paid or scraped | Fast, small stocks | **Drop**; live news (R7-4) covers this ground |
