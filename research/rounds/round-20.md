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
3. **Professionals mostly fail this test too.** S&P's own scorecard shows 79% of US large-company funds trailed the S&P 500 in 2025 and 65% in 2024 (checked 2026-12-04). Over 15 years the share is higher, roughly nine in ten, but that figure is from memory and was not verified.
4. **What a real edge looks like for a long-only, once-a-day account in liquid stocks:** 2 to 4 points a year over a fair yardstick, before a rougher ride is counted. Backtests that show much more usually rest on leverage, tiny stocks that can't be traded in size, hindsight, or luck.

## What is realistic for a multi-strategy portfolio

Around SPY's return over a full cycle, perhaps a point or so more, with smaller worst falls if a diversifier works. In a market led by the giants it will trail SPY by 1 to 3 points a year. A goal of "more than SPY in every stretch" is only reachable with more risk (leverage or concentration).

## Priorities for this round

1. **The two risk sleeves already designed and not yet run: A (hold SPY, cut back when it gets rough) and B (trend-following across stock, bond and gold funds).** This is the "make a SPY portfolio better" half of the target, and trend-following has the longest evidence of anything on this list (about a century across markets, from memory: Hurst, Ooi and Pedersen 2017). Research writes the expectation for each before any run. Honest prior: B cuts the worst falls and gives up 1 to 3 points a year in bull markets; whether it meets the risk rule is uncertain. Two trials are left in that family.
2. **The same model among the largest ~500 companies, judged against SPY (R23-1).** This removes most of the 6-point handicap. Honest prior: the edge is about half as large there and too noisy to prove, so it probably does not justify a counted test and would run as a second paper book. It is also partly a reaction to test 43's numbers, which have now been seen.
3. **Start the paper record of the book as tested.** Costs nothing. If the giants stop leading, this book is the one that benefits.
4. **Edges in small, less-traded stocks that big funds can't use (R19-1).** The edge per trade should be larger, but so are costs, and the pool is small companies again, so it has to clear the same handicap with a bigger edge. Sized after the spread estimator is written.
5. **Options: no systematic income strategy.** Covered calls failed and put-selling looked only somewhat better. Options fit better as a defined-risk way to hold Derek's own researched companies (long-dated calls: the loss is capped at what was paid), which is judgement, not a tested system.

**Added the same evening, because Derek said yes to considering it:** holding more than 100% of SPY in calm markets (R23-2). It is the only route aimed squarely at more return than SPY, and it is more risk, not more skill. The write-up is at the end of this note. It does not move the priorities above.

## Guard against fitting to today's results

Every item above was chosen after seeing test 43. The guards: each is written up with an expectation and drop rules before any look; a counted test must clear the stricter bar (test 44 needs p < 0.00117); nothing is re-run in variants; and the forward paper record and the one holdout look are the only evidence untouched by today.

## Leverage in calm markets (R23-2): write-up, written before anything is run

Derek said yes to considering this on 2026-12-04 (about 5:02 PM Central). Paper only. Nothing here has been run on our data.

### The idea in plain words

Markets are calm or stormy for weeks at a time. The rule holds more SPY when it is calm and less when it is stormy, aiming for the same amount of swing all the time. Sleeve A in the multi-strategy plan is this rule with a ceiling of 100% (it only ever cuts back). This version raises the ceiling to 150%.

**The rule, fixed now:** each day after the close, measure SPY's recent volatility (daily returns, weighted so that a day 20 trading days ago counts half as much as today). Target exposure = 15% divided by that volatility, no lower than 0 and no higher than 150%. Trade at the next open, and only when the target is more than 10 percentage points away from what is held. The 15% is SPY's long-run average volatility (Cboe's factsheet gives 15.4% for the S&P 500 since 2007), so the rule is fully invested in an average market. Sleeve A uses the same rule with the ceiling at 100%.

### What the evidence says

- **For:** Moreira and Muir (2017) found that taking less risk when volatility is high produced large gains for the market and several other strategies. Harvey and co-authors at Man AHL (2018, already on file) found that for stocks it raised the S&P's Sharpe from about 0.40 to about 0.49 with data back to 1926, made the worst losses less severe, and did nothing for bonds, commodities or currencies. The reason it works for stocks: volatility jumps when prices fall, so cutting back when volatility rises gets you partly out during slides.
- **Against:** Cederburg and co-authors (2020) tested 103 strategies. In hindsight 77 looked better when volatility-managed, but versions that could have been run in real time "do not systematically outperform" and generally earned lower Sharpe ratios than simply holding the original. The published gains also assume leverage in calm markets, which is exactly the part that adds risk.
- **On leverage specifically:** Gayed and Bilello (2016), on a simpler "above the 200-day average" rule from 1928 to 2015: adding 2x leverage raised the return but lowered the Sharpe (0.60 without leverage, 0.51 with) and deepened the worst fall from 50% to 78%. Holding 2x all the time was worse than no leverage at all (Sharpe 0.27, worst fall 99%). The reviewer notes these are before realistic costs and that a start date just before the Great Depression flatters any such rule.

So the fair summary: the evidence supports "cut back when it is stormy" as a way to soften falls. It does not show that leverage adds return per unit of risk. Leverage adds return by adding risk.

### How Derek would run it, end of day

| Way | How | Cost of the borrowed part | Notes |
| --- | --- | --- | --- |
| **SPY plus a 2x fund (SSO)**, the simple way | For 125%: three quarters SPY, one quarter SSO. For 150%: half and half. Below 100%: SPY plus a T-bill fund | Built into the fund: roughly the short-term interest rate plus the fund's fee (a little under 1% a year; to be checked before any real use) | No margin account and no margin calls. The 2x fund resets daily, so it loses ground in choppy markets (see risks) |
| A margin loan | Borrow from the broker and buy more SPY | The broker's rate, which runs from about 1 point over the short-term rate at the cheapest brokers to far more at others | Margin calls are possible. Not recommended |
| Index futures | Small S&P futures contracts on top of SPY | Close to the short-term rate, the cheapest | Needs futures permission, rolling every quarter, and close attention. More than this project needs now |

Borrowing is no longer cheap. Over 2006 to 2024 cash paid 1.6% a year on average; today it pays far more. Leverage only pays when SPY earns more than cash plus the fee.

### The risks

1. **A sudden drop from a calm market.** The rule is at its most leveraged exactly when the market has been quiet. February 2018 (a 4% fall in a day from record calm), February to March 2020 (34% in 23 trading days, starting from calm) and October 1987 (20% in one day) all began that way. At 150% a 20% day is a 30% day. The rule only cuts back after the damage starts.
2. **Selling low and buying back higher.** After a crash the rule holds little, so it misses much of a fast rebound, as in spring 2020.
3. **Slow slides.** In a year like 2022, which ground lower without panic, the rule stays near or above 100% and loses more than SPY.
4. **Decay in the 2x fund.** A daily-reset 2x fund loses roughly the square of the market's volatility each year compared with twice the index: about 2.5 points in a normal year, 9 points in a 30%-volatility year. The rule holds little of the fund in stormy times, which limits this, but does not remove it.
5. **It levers the core.** Under the three-bucket plan all unearned money sits in SPY. This rule would apply to that core, so it is the largest decision in the whole plan if it ever reached real money.

### Expectation, written before any run

Against SPY (10.7% a year, Sharpe above cash 0.54, worst fall 55%, worst month -16.5% over 2006-01-03 to 2024-11-29), after financing costs (cash rate plus 1% a year on anything above 100%):

| | Sleeve A, ceiling 100% | This version, ceiling 150% |
| --- | --- | --- |
| Average share held in SPY | about 80% to 85% | about 105% to 115% |
| Yearly return | 8.5% to 10% (1 to 2 points given up) | 10.7% to 12.2% (0 to 1.5 points more) |
| Sharpe above cash | 0.55 to 0.65 | 0.52 to 0.62, about the same as SPY's |
| Worst fall | 30% to 40% | 35% to 50% |
| Worst month | -8% to -11% | -10% to -16% |

Over the calmer 2012 to 2024 years the 150% version would have held about 130% on average, so I expect about 1.5 to 3 points a year more than SPY there, at about the same Sharpe. Looking forward with cash paying what it does today, a fair guess is **about 1 point a year more than SPY for about a quarter more risk**.

In one line: I expect it to beat SPY's return in most long stretches and to match, not beat, SPY's return per unit of risk. If that is what Derek wants, it is an honest way to get it. It is not an edge.

### How it would be judged (proposal; the testing lead rules before development prints anything)

- Sleeve A (ceiling 100%) is judged as already frozen, under the risk-tool rule.
- This version is a separate new trial with a rule that fits its claim, one run: over 2006-01-03 to 2024-11-29, after financing and trading costs, (1) yearly return above SPY's; (2) Sharpe above cash no more than 0.10 below SPY's overall and no more than 0.25 below in each half; (3) worst fall no deeper than SPY's; (4) worst month no worse than SPY's. The worst single day and the 2012 to 2024 figures are reported as description.
- If it fails, there is no second ceiling, target or lookback. If it passes, it goes to a paper record. Real money would be Derek's decision, with the drawdown rule (R11-4) written first.

### As ruled by the testing lead (2026-12-04, about 5:07 PM Central, before anything is run)

- **Sleeve A's setting is confirmed** as written above (15% target, 20-trading-day half-life, trade at the next open when the target is more than 10 points from the share held, ceiling 100%). No volatility-target result existed on real data, so it is blind.
- **R23-2 is admitted as a fourth trial in the risk-tool family**, as a recorded exception to the freeze at three: it makes a different claim, Derek asked for it, and its rule was written first. The family is now A, A2 (used, missed), B and R23-2. There is no fifth. The four-part rule above stands.
- **How a pass would read:** part (1), return above SPY's, means little alone, because leverage on a rising market raises return with no skill involved. A pass reads "more return for more risk without a deeper fall in this history", never "edge". A one-day crash from a calm market at 150% is not in the window and cannot be tested here.
- **Fixed details:** the volatility estimate needs at least 252 days of history before the first day; the floor is 0; money not in SPY earns the cash rate (the Fed funds rate divided by 252 each day); borrowing above 100% pays the cash rate plus 1% a year; SPY trades pay the cost model; the window, halves, Sharpe above cash, drawdown and worst month are measured as they were for the covered-call sleeve.
- **Order (this replaces "A first"):** one command runs both, each logged once, both whatever the other shows, so nobody decides on the second after seeing the first. No other ceiling, target, half-life or band afterwards for either.
