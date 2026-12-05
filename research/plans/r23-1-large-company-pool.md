# R23-1: the R9-1 model among the 500 most-traded companies (plan, nothing run)

Written 2026-12-04, 8:06 PM Central, by the research lead. Not frozen until the testing lead confirms it.

## Why

Test 43 showed the model's picks beat the stocks they were chosen from by about 2 points a year after costs, and still trailed SPY, because the average stock earned 8% a year over 2012 to 2024 and SPY earned 14.5%. A pool of large companies sits much closer to SPY, so an edge there would not start 6 points behind.

## What research has already seen

Test 41's results by year, the delay check, and all of test 43 (the size gap, 2022, the by-year table). This idea is a reaction to those numbers. The 500-company pool itself has not been looked at, but it is a subset of the rows test 41 used, so its result is not independent of a result already seen. That is why the gate below is strict and why the likely outcome is a paper record, not a counted test.

## Design

- **Model:** test 41's yearly models and forecasts, unchanged. No retraining and no new inputs.
- **Pool:** on each decision day, the 500 stocks with the highest typical daily dollar volume (63-day median) among test 41's rows, stocks matched to an SEC company only, no funds. Dollar volume is used and not market value because market value is missing for about three rows in ten. It is not the S&P 500 list, but it is mostly the same companies.
- **Measure:** the 100 highest-forecast names in the pool, equal weight, less the equal-weight average of all 500, over the next 21 trading days, on test 41's 154 period dates, before costs. The yardstick is the pool the names are picked from (the testing lead's rule after test 43). SPY is shown beside it as description.

## Expectation, written before any run

- **Average: +0.20% per 21 days** (range +0.10% to +0.30%), about half of test 41's +0.39%. Reasons: big companies are followed by more analysts and priced more tightly; in a large replication study 64% of 447 published effects disappeared once tiny stocks were down-weighted (Hou, Xue and Zhang 2020); and the model's insider-buying and filing inputs matter most for smaller companies.
- **Noise:** I expect the measure to swing about 1.6% to 2.0% a period, so an SE of 0.13% to 0.16% over 154 periods. That gives an expected t of about 1.2 to 1.5.
- **Against SPY:** +0.20% a period is about 2.4% a year over the pool before costs. An equal-weight basket of the largest 500 trailed SPY by about 2 points a year over these years (from memory, the equal-weight S&P 500 fund against SPY; not checked on our data). So even here, in this particular history, the picks would have been about level with SPY, not ahead.

## Gate

1. **SE-only run first:** development prints the noise (SD and SE) of the measure with the average hidden. No test is spent.
2. **A counted test (test 44, which needs p < 0.00117) is run only if 0.20% divided by that SE is 2.5 or more**, which needs an SE of 0.08% or less. I do not expect that.
3. **Otherwise: paper record only.** Each 21 trading days the measure is recorded live beside the main R9-1 record (top 100 of the pool, the pool, SPY). No book is designed now; one is designed only if the paper measure is not flagged at its 12-period look. It is flagged if the live average is below -0.40% a period at 12 periods (two SEs below +0.20% on live noise of about 1.8%).

## What would make me drop it

The SE-only run shows an SE above 0.25% (the measure is too noisy to learn anything in three years of paper), or the paper record is flagged.

## As ruled by the testing lead (2026-12-04, 8:13 PM Central, before any run)

- The noise-only run is allowed. A counted test is run only if 0.20% divided by the SE is 2.5 or more, on the same measure. Even a pass would not be independent of test 41, and it would lead to a paper book only.
- **"Not flagged at 12 periods" is not a pass.** With live swings of about 1.8% a period, a strategy with no edge at all stays unflagged about four times in five, and showing +0.20% at two standard errors would take about 27 years. So the paper record can only catch a clear failure. No book is built from it without a new written plan. The line in the Gate section above about designing a book after an unflagged 12-period look is withdrawn.
- The pool is ranked on the corrected dollar-volume basis (dollars as traded).
