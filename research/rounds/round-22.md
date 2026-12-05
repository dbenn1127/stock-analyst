# Round 22: Long/short strategies driven by the macro environment (short note, queue item)

Date: 2026-12-05, about 1:05 AM Central. Derek: "Also up for long short strategies based on macro environment". This relaxes the long-only rule for fund-level strategies. Written lean, from general knowledge; **nothing here was sourced or run today**, and the figures are from memory until a later batch checks them.

## What "long/short macro" can mean for an end-of-day account

| Idea | What it does | Evidence | Fit |
| --- | --- | --- | --- |
| **Trend, long and short, across asset classes** | Hold funds for stocks, foreign stocks, bonds, gold, commodities, the dollar. Long the ones rising over the past year, short the ones falling | The strongest on this list: over a century across many markets (Moskowitz, Ooi and Pedersen 2012; Hurst, Ooi and Pedersen 2017). Made money in 2008 and 2022, roughly flat 2012 to 2019 | Good. Monthly decisions, big liquid funds. It is sleeve B plus the ability to profit from falls |
| **Macro momentum** | Lean towards assets that improving growth, inflation or central-bank news favours | One long study (AQR, "A Half Century of Macro Momentum", 2017) reports good results, but across many countries' futures | Poor. Needs futures in many countries; a one-country fund version is untested |
| **Business-cycle sector rotation** | Long the sectors that "should" do well in this phase, short the others | Weak. A well-known study found little gain even with perfect knowledge of the cycle (Stangl, Jacobsen and Visaltanachoti 2009) | Poor. Mostly a story |
| **Timing stocks from rates, the yield curve or credit spreads** | In or out (or short) of stocks on macro readings | Weak out of sample (Welch and Goyal 2008) | Poor |

## How shorting works here, in plain words

- **Shorting a big fund** needs a margin account. Borrowing cost is small for funds like SPY or TLT, but losses are not capped and the broker can demand more money.
- **Inverse funds** avoid margin but reset daily and lose ground in choppy markets. Not suitable for holds of months.
- **A managed-futures fund** (several exist as ETFs since 2019 to 2020) is long/short trend run by someone else, bought like a stock. It is the simplest route, and too new to test in our window.

## How it fits the plan to beat SPY

Honestly: it does not beat SPY alone. Expect 3% to 5% a year with swings of 8% to 10% (a Sharpe above cash of 0.3 to 0.5). Its value is that it moves independently of stocks and tends to pay in long declines, including 2022, when stocks and bonds fell together and nothing long-only helped. Beside SPY it should make the whole portfolio steadier, the same job as sleeve B, done more completely.

## Proposal (queued, nothing built)

**R24-1: long/short trend across about eight asset-class funds, monthly.** It waits until sleeve B has been read, because B is the long-only version of the same idea and its result is the natural first look. It would be a new idea outside the closed risk-tool family, judged as a slice beside SPY, with its rule and expectation written first. Expectation recorded now: stand-alone Sharpe above cash 0.3 to 0.5 over 2006 to 2024; positive in 2008 and 2022; flat or slightly negative 2012 to 2019; correlation with SPY between -0.1 and +0.2.

## One more use of shorting, not macro, noted because it bears directly on beating SPY

**R24-2: hold SPY, and on top of it hold the R9-1 picks against a matching short in a broad fund.** The picks beat the stocks they are chosen from by about 2 points a year after costs, and lost to SPY only because ordinary stocks lagged the giants. Hedging the picks removes that lag, so the result would be roughly SPY plus the edge, less borrowing costs. The catches: it needs margin (about twice the account in total positions), the hedge is imperfect (2022 showed the picks are riskier than their pool), and it is a new design needing its own counted test. Parked until Derek says he would accept that kind of leverage.
