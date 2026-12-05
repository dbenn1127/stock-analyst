# Round 21: Evening batch. Sleeve B, the large-company pool, options, and the spread estimator

Date: 2026-12-04, 7:41 PM Central batch (written by 8:06 PM). Angle: sizing and writing plans for the round-20 priorities. Nothing in this note has been run on our data.

## What was written

1. **Sleeve B (trend-following across five asset classes): rule and expectation**, in `research/plans/r14-multi-strategy.md`. Faber's published 10-month rule on US stocks, foreign stocks, Treasury bonds, gold and real estate. I expect it to **fail the risk rule, about two chances in three**, on one part only: its Sharpe over 2016 to 2024 against SPY's 0.76. It should meet the drawdown, worst-month and whole-window parts easily. The plan asks for a 70% SPY and 30% trend mix to be printed as description, because that is the question Derek's new target actually asks.
2. **R23-1 (the model among the 500 most-traded companies): design and expectation**, in `research/plans/r23-1-large-company-pool.md`. Expected average +0.20% per 21 days, expected t about 1.2 to 1.5, so a noise-only run first and then, most likely, a paper record and no counted test.
3. **Options (R23-3): no systematic strategy; a tool for Derek's own company picks.** See below.
4. **R19-1's first pre-condition: the end-of-day spread estimator**, fixed in writing. See below.

## Evidence checked today

- **Trend-following:** Concretum's 2026 update of Faber's five-asset rule: 6.05% a year, Sharpe 0.68, worst fall 11.7% from 2006 to March 2025, all after the 2007 paper was published (Faber's original 1972 to 2005 backtest: 11.7% a year, Sharpe 0.81, worst fall 9.5%). So the return roughly halved after publication, and the protection held. AQR's "A Century of Evidence on Trend-Following" simulates the idea back to 1880; the page read today gives no figures, so the "positive in every decade" claim in round 20 stays marked as from memory.
- **Professionals against the index:** S&P's scorecard for year-end 2025: 79% of US large-company funds trailed the S&P 500 in 2025, and 65% in 2024. Round 20 said "roughly nine in ten over 15 years" from memory; the 15-year figure was not on the part of the page read today, so that stays unverified and the note is corrected to the two figures above.
- **Protective puts:** Israelov (AQR, 2017): portfolios protected by buying puts had worse falls per unit of return than portfolios that simply held less stock, 97% to 100% of the time depending on horizon. Buying index puts is not a good way to buy safety.
- **Effects in big stocks:** Hou, Xue and Zhang (2020, already on file): 286 of 447 published effects (64%) are not significant once tiny stocks are down-weighted. This is the basis for halving the expected edge in R23-1.
- **arXiv 2507.07107 (Derek's link), full read: not for us; the provisional verdict stands.** It is a single-author paper on Chinese A-shares, tested on three years (2022 to 2024), reporting a Sharpe of 1.63 after trying about 50 configurations. Its main finding is specific to China: prices that hit the daily limit can't actually be traded, and code that ignores this overstates results. The useful lesson is one we already apply: remove bars that could not have been traded before computing anything (our frozen-bar rule).

## Options (R23-3): what I recommend for bucket 2

The covered-call test failed, the put-selling index looked only somewhat better, and the evidence above says buying puts is a poor way to get protection. The risk-tool family is closed (no fifth trial). So research's recommendation is: **no systematic index-option strategy.** The protection job is better done by the two rules already queued (cut back when rough; trend-following), which cost nothing to hold.

Where options do fit is bucket 3, as a way to hold a researched company with the loss capped:

- **A long-dated call** (one to two years out, struck near or below today's price) in place of the shares. The most that can be lost is what was paid.
- **Sizing by what can be lost:** the amount paid for one idea's calls no more than 0.5% to 1% of the account.
- **The cost:** the time value paid decays, so the company has to move, and move in time. A stock that goes sideways for two years loses the whole premium. Small-company options are also expensive to trade (wide gaps between buying and selling prices).

This is judgement, not a tested system, and nothing here is a trial. It is recorded as R23-3 (parked) and goes to Derek as a suggestion.

## R19-1 pre-condition 1: the end-of-day spread estimator (fixed 2026-12-04, before any R19-1 run)

R19-1 asks whether an R9-1-type model works in the less-traded half of the universe after real trading costs. Those costs have to be measured from daily data, and the measuring rule has to be fixed before any result.

- **Estimator:** EDGE (Ardia, Guidotti and Kroencke, Journal of Financial Economics 2024), which estimates the gap between buying and selling prices from each day's open, high, low and close. It is published, and the authors' own open-source Python package (`bidask`) implements it, so nothing is re-derived here. The older close-high-low estimator (Abdi and Ranaldo 2017) is the fallback if the package cannot be installed.
- **How it is applied:** for each stock on each decision day, EDGE over the previous 63 trading days of split-adjusted open, high, low and close, needing at least 21 days with a trade. The package's default (absolute value) is used, which leans towards overstating the cost.
- **Cost of a round trip:** the estimated spread plus 0.10%, and never less than the project's standard 0.25%. The spread is counted in full for a round trip (half on the way in, half on the way out).
- **A stock with no estimate** (too few days) is not bought.
- **Check before use:** on the liquid half, the median estimate should come out near the level the standard 0.25% assumes (roughly 0.05% to 0.20%). If it comes out above 0.5% there, the estimator is misbehaving on our data and research is told before anything else is run.
- **Installing the package** needs no API key (`pip install bidask` in the project's environment).

Next for R19-1: development reruns the data rules on the non-liquid half and prints the spread measurement and the noise of the spread measure, with the average hidden. Then research writes the expected net gain.

## Next batch

Read the three risk runs when Derek has run them (A and the leveraged version together, then B). Source the remaining "from memory" claims in rounds 19 and 20. Size R19-1 once the spread measurement exists.

## Rulings received the same evening (8:13 PM Central)

- **Sleeve B:** confirmed; Derek chooses the verdict rule (stand-alone, or a 70% SPY and 30% trend slice) before any number. Research's expectation against the slice rule is in the r14 plan: a little under an even chance, missing on the worst-fall part if it misses.
- **R23-1:** noise-only run allowed; an unflagged paper record is not a pass and builds no book.
- **R19-1 estimator:** confirmed, with three additions from the testing lead: a made-up-data test that plants a known spread and recovers it; the first real check prints the median estimate by tenth of dollar volume and must rise as volume falls; names with no estimate leave the comparison pool as well as the buy list.
- Sleeve A and the leveraged version (R23-2) are cleared to run.

## One change to the R19-1 spread estimator, made before the real check is run (8:35 PM Central)

The testing lead found, on made-up trades, that the estimator has a noise floor: when the true gap between buying and selling prices is zero, it still reads about 0.08 times the stock's daily swing over a 63-day window (0.16% for a stock that moves 2% a day). Gaps of 0.5% or more read correctly. Our stocks all trade over $5M a day, so their true gaps are probably 0.05% to 0.30%, which is the range where a 63-day reading is mostly noise.

The testing lead asked whether research wants a different estimator or window, in writing, before the check is read. **One change: the window is 252 trading days in place of 63, needing at least 126 days with a trade.** Reason, which has nothing to do with any result: a longer window lowers the noise floor. **Corrected the same evening by the testing lead:** I first wrote that four times the days halves the floor. It does not. The estimate is the square root of a squared quantity, so the floor falls with the fourth root of the days: on made-up trades with no gap it reads about 0.08 times the daily swing at 63 days and about 0.06 times at 252 days (0.12% for a stock that moves 2% a day). It still helps where it matters: a true gap of 0.20% reads 0.206% with 252 days against 0.231% with 63, for a stock that moves 2% a day. A stock's trading gap changes slowly, and every stock in the universe already has a year of history, so the longer window loses nothing. Everything else stays: the same estimator and package, the default setting, round trip = estimate + 0.10% with a floor of 0.25%, no estimate means not bought and not in the comparison pool.

The testing lead's other rulings stand: the 0.05% to 0.20% band on the liquid half is description only; the "rises as volume falls" check is read within thirds of daily swing; if it fails in any third the estimate is an upper limit on cost, still used as the cost, never used to rank stocks by cost. After the check is read, no other window, setting or estimator is tried.

What this means for R19-1's sizing: the cost figure will lean high, which is safe for a test and makes it harder to justify spending one. The expected net gain will be written with that in mind.
