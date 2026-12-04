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
