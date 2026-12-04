# Round 11: Strategic Risk Management (Harvey, Rattray & van Hemert 2021)

Date: 2026-12-04. Triggered by Derek uploading the book. Read: all seven chapters' findings, with numbers checked in chapters 2 and 3.

## What it is

A book of Man Group research on **controlling losses**, not on picking stocks. Its message: risk management should be built into the portfolio, not bolted on. It doesn't offer a buy-side edge for our 20-stock book, so no test is spent on it. Several of its tools fit the system once a signal passes.

## Findings, in plain words

| Chapter | Finding | Fits us? |
|---|---|---|
| 1. Crisis alpha | Trend following on futures (buy what's rising, sell what's falling, across 50 markets) made money in most bad stock and bond markets, 1960–2015. | Not the stock picker; possibly Derek's real holdings |
| 2. Crisis-proofing | Always holding put options costs over 7% a year. Bonds were an unreliable hedge before 2000. Gold was unreliable. Trend following and a **profitability** long-short (beta-neutral) helped in drawdowns and recessions (profitability positive in every drawdown studied). | Profitability is already R8-2. The market state gets added to R9-1 so the model can learn "prefer profitable firms when the market is falling" (R11-2) |
| 3. Volatility targeting | Holding **less stock when volatility is high** lifted the S&P 500's Sharpe ratio from 0.40 to about 0.50 and made big losses rarer. It helped for stocks and credit, but not for bonds, currencies or commodities. In COVID it halved the drawdown. | **Yes, as a risk layer** on whatever passes (R11-1). Other studies found the return boost unreliable for long-short strategies, so it's judged on drawdown, not return |
| 4. Strategic rebalancing | Rebalancing back to 60/40 means buying stocks as they fall. Delaying when the trend is down cut drawdowns. | Derek's real holdings only (R11-3) |
| 5. Drawdown control | How deep a loss should make you stop a strategy. Set limits from its expected Sharpe and volatility in advance, let them widen with time, and use them alongside a total-return rule. | **Yes**: write the live book's stop rule before real money (R11-4) |
| 6. Man vs machine | Systematic and discretionary hedge funds earned about the same after risk adjustment. | Nothing to do |
| 7. COVID check | Trend, profitability, vol targeting and trend-filtered rebalancing all helped in Feb–Mar 2020. | Supports R11-1 |

## Speed rule

None of these ideas are immediate, and all are risk tools, so the live bucket doesn't apply.

## What changes

- **R11-1** (parked until a buy signal passes): one vol-target rule (20-day volatility, no tuning) on the passing book, judged on drawdown and Sharpe.
- **R11-2** (backlog, for development): add index 1-, 3- and 12-month trend and 21-day index volatility to R9-1's price-context features, **before** R9-1 is first run.
- **R11-3** (parked): trend-based rebalancing for Derek's real holdings, if he wants that work.
- **R11-4** (backlog): a pre-registered drawdown stop rule, written with the testing lead before any real money.
