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

## Fifth item: Global Macro Trading (Gliner, Bloomberg Press 2014)

Reviewed from the table of contents, the publisher's description and the free sample (preface, chapter 1 and the start of chapter 2). Derek doesn't need to upload a copy for this verdict. The author worked at AQR (global asset allocation) and Tudor.

**What it is:** a practitioner's guide to trading whole markets (currencies, bonds, commodities, stock indexes) from economic views. It covers trading process, position sizing, technical analysis, central banks and economic data. **It has no chapter on choosing individual stocks**: its equity chapter covers indexes, derivatives and market-level valuation.

**Claims to treat carefully:** the macro hedge-fund index's "about 10% a year vs 2% for the S&P 500, 2002–2012" uses a window that starts near a peak and spans 2008. Hedge-fund indexes also tend to look better than reality, because funds that fail stop reporting.

**What we take:**
- **R11-6 (parked until a signal passes):** size positions by risk instead of dollars. A calm stock gets more money and a jumpy one less (weight by 1/63-day volatility, capped at 2× equal weight). Judged on drawdown.
- **R11-X3 (dropped):** futures positioning data (CFTC "Commitments of Traders") as a contrarian market-timing signal. It times whole markets rather than picking stocks, and round 9 found market timing unreliable after lags and costs.
- The book's advice to log every trade's reason, conviction and outcome is already how the paper book and the test ledger work.

The book fits Derek's macro context reading (Capital Flows) better than the stock picker.

## Sixth and seventh items: two books from Derek's screenshot

Reviewed from what's publicly known about both books and from the research they rest on. Neither has trading rules, so uploading copies wouldn't change the verdict.

**A History of Interest Rates (Homer & Sylla, 4th ed., 2005):** a reference record of interest rates over 4,000 years. Its lesson is that rate regimes last decades and turn rarely. That's background for Derek's macro view; there's nothing in it for a 21-day stock picker.

**Manias, Panics, and Crashes (Kindleberger & Aliber):** a history of bubbles, built on Minsky's sequence: something new appears, credit expands, euphoria sets in, insiders sell, then distress and panic. The research version with numbers is Greenwood, Shleifer & You (2019, "Bubbles for Fama"):
- Industries that **double in two years** (and beat the market by 100%) crashed by 40% or more within two years about **half the time**, against a 14% base rate. After a 150% run-up, it was about 80%.
- The odds of a crash were higher when volatility was rising, the climb was speeding up, firms were issuing lots of new stock, and the industry was full of young firms.
- But the **average** return after a run-up was about zero, because the half that didn't crash kept rising. So it's a warning light, not a reason to bet against.

**What we take: R11-7 (parked):** add these bubble signs to R9-1's context (the sector's two-year return over the market, how fast it's accelerating, the change in sector volatility, and share issuance from R8-2), before R9-1's first run. Since 2005 there have been only a handful of such episodes, so the flag can't be tested on its own. It could also become a hard filter on the avoid list later, without spending a test.

Credit-boom crisis warnings (rapid credit growth plus rising asset prices) are market-wide and happen about once a decade, so they belong with the R11-1 risk layer and Derek's macro reading, not the picker.

## Reading list triage (Derek's screenshots, about 25 titles)

Only titles were used. Verdicts come from public descriptions, not full texts.

**Worth Derek's time, ranked by what they feed:**
1. *Systematic Fixed Income* (Richardson, 2022): the most rigorous book on the list, written the way this project tests ideas. It's about bonds, so it matters only if a bond or ETF sleeve is added.
2. *Manias, Panics, and Crashes*: already reviewed; gave R11-7 (bubble signs as risk context).
3. *The Long Good Buy* (Oppenheimer, 2020): how stock-market cycles move through phases. Good context for Derek's macro reading and the R11-1 risk layer; no stock-picking rule.
4. *The Price of Time* (Chancellor, 2022): the case that very low rates cause bubbles and keep weak "zombie" companies alive. Worldview reading; a zombie-firm flag (interest coverage from XBRL) could be a later feature.
5. *Trading with Intermarket Analysis* (Murphy): popular charts linking bonds, stocks, commodities and the dollar. These links change over time, and rotating sectors through the business cycle hasn't held up well when the cycle isn't known in hindsight. R11-2's market-state features already cover the usable part.
6. *A History of Interest Rates*: already reviewed; reference only.

**Skip for this system:** the remaining bond-mechanics books (handbooks, curve trading, SOFR futures, relative value, the bond guides) and the four FX and banking books. They explain how those markets work, which is useful background, but they say nothing about choosing US stocks over 21 days.

No new tests come from this list.
