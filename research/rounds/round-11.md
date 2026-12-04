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

## Second item: "The Selection of Winning Stocks Using Principal Component Analysis" (Hargreaves & Mani 2015)

**Verdict: drop (R11-X1).** It's a classroom-style demonstration, not evidence:
- 101 Australian health-care stocks, three months in 2015, five stocks picked, no trading costs, no comparison with a simple benchmark like "buy profitable stocks".
- The PCA was run only on stocks already trending up, so the picks were chosen with hindsight.
- Three months of five stocks beating the index (11–15% vs 3–6%) is well within luck. Health care was a hot sector then.
- It's published in a marketing journal, not a finance one, and isn't peer-reviewed for finance methods.

**What's worth keeping:** its "management effectiveness" factor (return on assets and equity) is a profitability measure. We already have the stronger version, gross profitability (Novy-Marx 2013), in R8-2. The serious form of "PCA on company characteristics" is Kelly, Pruitt & Su's IPCA (2019), and R9-1's tree model covers the same ground with interactions. No test is spent.

## Third item: Barardehi & Bernhardt (2021), intraday trading patterns ("What you didn't know you didn't know")

A working paper on how trading costs and order flow behave **within the day**, using every NYSE trade from 2009–2012. It isn't a stock-picking paper.

**Findings, in plain words:**
- If you measure costs per fixed dollar traded instead of per clock minute, **trading is most expensive at the open and gets 25–40% cheaper by the close**. Prices move more for each dollar traded early in the day.
- In busy markets, buying and selling pressure comes in streaks that you can predict a few minutes ahead, and the streaks move prices. In quiet markets, moves tend to reverse.

**What we take from it:**
- **R11-5, execution timing (backlog):** our system buys at the next open, which this paper says is the costliest time to trade. Buying later in the day (around 10 am, the day's average price, or the close) may be cheaper. Daily bars can't measure spreads, so this is judged on real or paper fills once the book trades, logged against that day's open, average price and close. With daily data we can backtest one side only: what a next-close entry gives up in drift. Our orders are small (about $19k), so the bid-ask spread matters more than price impact.
- **R11-X2, intraday order-flow signals (parked):** a minutes-scale idea that needs tick data. Under the speed rule it belongs to the intraday phase, if Derek starts one.

Source: an author-posted SSRN working paper (public). Only our summary is stored.

## Fourth item: "The Impact of Volatility Targeting" (Harvey et al. 2018)

This is the journal-article version of the book's chapter 3, by the same Man Group team. It adds the practical details needed to freeze R11-1:
- **Estimate:** volatility from daily returns with exponentially fading weights. Any half-life from 10 to 90 days gave about the same Sharpe ratio (0.48–0.51, against 0.40 unscaled, US stocks 1927–2017).
- **Cost:** about 1–5 round trips a year of the overall exposure, so costs barely register.
- **Catch for us:** their version **borrows to hold more than 100%** when markets are calm. Ours holds cash only, so it can only cut exposure. Expect most of the benefit to come as smaller crashes rather than higher return. Later studies found the return gain unreliable outside the stock market itself (Cederburg et al. 2020).

**R11-1 frozen rule** (used only once a buy signal passes): stock exposure = the smaller of 100% and target ÷ estimated volatility of the universe index (20-day half-life). The target is the index's median volatility over its full history. Exposure changes only when it moves by more than 10 points. Judged on drawdown and Sharpe in G4.
