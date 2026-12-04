# Round 20: After the first book test. Target: beat SPY after costs, or make a SPY-based portfolio better (plan)

Date: 2026-12-04, about 5:05 PM Central. Started by Derek after test 43: "we are going to have multistrategy. Why are we not finding better ideas in research that can beat the market".

This is a plan. Nothing in it has been run. Figures marked "from memory" are not yet sourced in `papers.csv` and get checked in the next batch.

## What today showed

- **The model's edge is real-sized and survived costs.** Test 41: the top fifth beat similar stocks by 0.39% every 21 days (t 4.26). Test 43: Derek's book beat a like-for-like blend by 2.5% a year after costs on all four start days.
- **It still trailed SPY**, 14.1% a year against 14.5%, with a rougher ride (Sharpe 0.71 against 0.90; 2022 was -31% against -18%).
- **Selling covered calls failed** the risk rule: half of SPY's return for three quarters of its worst fall.

## Why beating SPY was so hard in these years

1. **SPY had one of its best stretches on record**: 14.5% a year from 2012 to 2024 with a Sharpe of 0.9. The average stock in our universe earned 8.0%. The gap is a handful of very large companies. Anything that picks among ordinary stocks started about 6 points a year behind.
2. **So the yardstick mostly measures "did you own the giants".** The simple things that beat SPY in this window were more of the same giants (a Nasdaq 100 fund, for example). That is a concentrated bet that happened to pay, not an edge. Nobody knows whether it continues.
3. **Professionals mostly fail this test too.** S&P's own scorecards show roughly nine in ten US large-company funds trailing the S&P 500 over 15 years (from memory; to be sourced).
4. **What a real edge looks like for a long-only, once-a-day account in liquid stocks:** 2 to 4 points a year over a fair yardstick, before a rougher ride is counted. Backtests that show much more usually rest on leverage, tiny stocks that can't be traded in size, hindsight, or luck.

## What is realistic for a multi-strategy portfolio

Around SPY's return over a full cycle, perhaps a point or so more, with smaller worst falls if a diversifier works. In a market led by the giants it will trail SPY by 1 to 3 points a year. A goal of "more than SPY in every stretch" is only reachable with more risk (leverage or concentration).

## Priorities for this round

1. **The two risk sleeves already designed and not yet run: A (hold SPY, cut back when it gets rough) and B (trend-following across stock, bond and gold funds).** This is the "make a SPY portfolio better" half of the target, and trend-following has the longest evidence of anything on this list (about a century across markets, from memory: Hurst, Ooi and Pedersen 2017). Research writes the expectation for each before any run. Honest prior: B cuts the worst falls and gives up 1 to 3 points a year in bull markets; whether it meets the risk rule is uncertain. Two trials are left in that family.
2. **The same model among the largest ~500 companies, judged against SPY (R23-1).** This removes most of the 6-point handicap. Honest prior: the edge is about half as large there and too noisy to prove, so it probably does not justify a counted test and would run as a second paper book. It is also partly a reaction to test 43's numbers, which have now been seen.
3. **Start the paper record of the book as tested.** Costs nothing. If the giants stop leading, this book is the one that benefits.
4. **Edges in small, less-traded stocks that big funds can't use (R19-1).** The edge per trade should be larger, but so are costs, and the pool is small companies again, so it has to clear the same handicap with a bigger edge. Sized after the spread estimator is written.
5. **Options: no systematic income strategy.** Covered calls failed and put-selling looked only somewhat better. Options fit better as a defined-risk way to hold Derek's own researched companies (long-dated calls: the loss is capped at what was paid), which is judgement, not a tested system.

**Not on the list unless Derek asks:** holding more than 100% of SPY in calm markets (R23-2). It is the only route aimed squarely at more return than SPY, and it is more risk, not more skill.

## Guard against fitting to today's results

Every item above was chosen after seeing test 43. The guards: each is written up with an expectation and drop rules before any look; a counted test must clear the stricter bar (test 44 needs p < 0.00117); nothing is re-run in variants; and the forward paper record and the one holdout look are the only evidence untouched by today.
