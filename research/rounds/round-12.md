# Round 12: Sweep of Derek's research sources

Date: 2026-12-04. Triggered by Derek's list of sources (SSRN, arXiv, Concretum, Quantocracy, QuantConnect, Alvarez, Chan, Robot Wealth, Unger). The sources were added to the kit (README, "Sources to scan"). Scanned overnight: Concretum's full paper list (15 papers), QuantConnect replications, and the blogs' main themes.

## Plain summary

Most of what these sources publish is either **intraday** (Concretum's best-known work) or **price-only short-term trading** (the blogs). Under Derek's speed rule the first goes to the intraday phase. Under the round 8 rule the second is already covered by four killed tests. The useful finds are small: one live news variant, one testing-method fix, and two context features.

## Ranked candidates

| Rank | ID | Idea | Speed | What happens |
|---|---|---|---|---|
| 1 | R12-3 | **Rebalance-day luck:** the same monthly momentum strategy differed by about 3.5% a year depending only on which day of the month it traded (Concretum 2025). | none | Testing reports every book result over 4 start-day offsets. It's free and makes every verdict more honest |
| 2 | R12-1 | **Momentum confirmed by LLM news tone** (Concretum 2025): S&P 500 momentum picks filtered by ChatGPT news scores did better than plain momentum. | mixed | Live only, using our R7-4 scores: the log splits momentum winners by news tone. R9-1 can learn it later |
| 3 | R12-4 | **Momentum works mainly in stocks that don't pay dividends** (Cannon & Lynch 2025). A replication found it only slightly beat SPY with no costs. | months | A "dividend payer" flag goes into R9-1's context |
| 4 | R12-2 | **Long-only trend following on sector ETFs** (Zarattini & Antonacci 2024: 48 industries since 1926, reported Sharpe 1.46). | weeks | Parked with R11-3 as a possible ETF sleeve. It mostly times market exposure rather than picking stocks |
| — | R12-X1 | Intraday opening-range breakout, SPY intraday momentum (reported 19.6% a year net, 2007–2024), VWAP rules. | immediate | Parked for the intraday phase. The breakout replication looked great in 2016 and poor in other years |
| — | R12-X2 | Single-stock breakouts and short-term pullback buying (blogs). | days | Dropped: price-only, already covered by killed tests |

No new test is spent. Nothing here beats R8-1 (insider clusters) as the next test.

## Derek's scope (2026-12-04)

Derek wants **daily strategies only**: decisions made from end-of-day data after the close, with no watching the market during the day and no intraday data. Holds of days to weeks are fine. So intraday ideas (R11-X2, R12-X1) stay parked with no plan to build them, and future scans skip intraday sources. The live log (R10-1) runs nightly, so it fits. Execution timing (R11-5) can only use order types placed the night before, such as an opening order or a market-on-close order.
