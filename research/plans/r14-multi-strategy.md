# Plan: R14-0, a portfolio of strategies instead of one strategy

Status: plan. Written 2026-12-04 after Derek: "You've been focused on one instead of a portfolio."

## The idea in plain words

Split the account into a few **sleeves**, each run by its own simple rules from end-of-day data, and combine them by a fixed rule. Each sleeve earns money for a different reason or protects at a different time, so the total is smoother than any one of them.

One honest caveat shapes everything below: **diversifying only helps when each piece has a positive expected return.** Mixing several strategies that have no edge gives you the market's return minus extra costs. So a sleeve earns capital only once it has a reason to be there: either a passed test, or a well-documented risk-control job.

## Candidate sleeves (all daily, long-only, decisions after the close)

| Sleeve | What it does | Why it's in | Status | Judged on |
|---|---|---|---|---|
| **A. Core: volatility-managed index** | Hold SPY (or an equal-weight index ETF). Scale down to cash when volatility is high (R11-1 rule) | Earns the market return, which is the only premium we're sure of. Vol targeting cuts crash losses (Harvey et al. 2018) | **Can start now**; no edge test needed, it's the benchmark plus a risk rule | Drawdown and Sharpe vs plain SPY |
| **A2. Volatility premium (put-write / covered calls)** | Part of the core held as an S&P put-write or covered-call position, rolled monthly | Options are overpriced on average, so selling them earns a premium. Historically about SPY's return with less day-to-day swing | Backlog (R14-3): testable now with free CBOE index history | Risk-tool family: Sharpe and worst month vs SPY. **It still loses heavily in crashes**, so it's never more than half the core |
| **B. Trend across ETFs** | Sector, bond, gold and cash ETFs: hold the ones in an uptrend (e.g. above their 10-month average), otherwise cash. Monthly | Pays off in long bear markets, when everything else hurts (crisis alpha, book ch. 1–2). It's a diversifier, not a return engine | Backlog: one test as a risk tool (R12-2) | Drawdown in SPY's worst months; Sharpe not lower than A |
| **C. Stock picker (R9-1 combined model)** | 20 stocks from the wide model, signal-based exits | The main hoped-for edge | Waiting: built after R8-1 | Its own pre-registered test |
| **D. Insider clusters (R8-1)** | Buy names where 2+ insiders bought | Non-price information; next test | SE check is in morning.sh | Test 41 |
| **E. Calendar / forced flows** | Russell reconstitution movers (R14-1) | Index funds must buy on known dates | Research: expected t ≈ 2, needs more evidence | Own test if it clears t ≥ 2.5 |
| **F. Live news (R7-4)** | Shadow only | Forward trial | Live log | Ledger F1 |

C and D share the 20 stock slots. If D passes and C doesn't, D runs alone; if both pass, the combined model already uses insider data, so D becomes a feature rather than a separate sleeve.

## How the sleeves are combined (fixed rule, no optimising)

Weights are set by a rule written now, not tuned on backtests (tuning weights on history is one of the easiest ways to fool yourself).

1. **Start (today, nothing has passed):** A 80%, B 20% once B passes its risk test, otherwise A 100%. That's an honest default: a cheaper, safer version of owning the market.
2. **When an active sleeve passes (C, D or E):** it gets capital in proportion to **equal active risk**. Each sleeve's weight is set so that its expected tracking error (how far it strays from SPY) contributes equally, capped at 40% for any one active sleeve. The core keeps at least 40%.
3. **Rebalance between sleeves quarterly**, and only if a weight is off by more than 5 points (fewer trades).
4. **R11-4 drawdown rule per sleeve:** a sleeve that falls past its pre-set limit relative to SPY goes back to the core until it's reviewed.

## Measuring whether sleeves really diversify

Long-only sleeves all move with the market, so their raw returns will be 0.8–0.95 correlated. That number is useless. What matters is the part each one adds on top of the market:
- **Active return** = sleeve return − beta × SPY return, monthly.
- Report the correlation of active returns between sleeves, plus the same in SPY's down months only (diversification that vanishes in a crash isn't worth much).
- A sleeve whose active returns correlate above 0.7 with an existing sleeve over the test period counts as the same bet and shares its capital.

## Testing without blowing the budget

- **Each active sleeve still passes its own pre-registered test** (C, D, E). That's unchanged: one trial each, counted in the ledger.
- **Risk sleeves (A's vol rule, B)** are judged as risk tools: smaller drawdowns without a lower Sharpe. They go in a separate small family in the ledger (testing lead to confirm), not the alpha family.
- **The combination rule above is fixed before any combined result is seen,** so combining is not a new trial.
- **The one holdout look** (already reserved) is spent on the whole portfolio vs SPY: total return, Sharpe, max drawdown, worst month, active return.

## What changes for Derek now

The near-term useful step isn't another signal. It's sleeve A: a vol-managed index core that can run now, plus a test of sleeve B. That turns the paper account into something sensible today, while C, D and E are tested.

## Added after Derek's volatility and calendar tables (2026-12-04)

- **Volatility:** only the put-write/covered-call premium (A2) and vol targeting (A) fit. Short-VIX products and pre-earnings straddle selling are dropped: in Feb 2018 a popular short-VIX fund lost about 96% in one day.
- **Calendar:** these are one family, one test. The best survivor (turn of the month) has expected t ≈ 1.8 on post-2005 data, below the bar, so no calendar sleeve for now (R14-4). The pre-earnings premium is already an input to the combined model (R14-5).

## Ledger details (testing lead, 2026-12-04; frozen before any sleeve runs)

- **Risk-tool family:** its own count, and it stays at three trials (A, A2, B). **Rule corrected by the testing lead on 2026-12-04, before any sleeve was judged.** The first version asked for the lower end of the 90% range of (sleeve Sharpe minus SPY Sharpe) to be above −0.10. With about 19 years of data that range is plus or minus 0.2 to 0.4 wide, so the rule could only be met by a sleeve beating SPY's Sharpe by 0.1 to 0.3. That is an edge-sized claim, which a risk tool doesn't make. The corrected rule is easier to pass and is recorded as such. A sleeve now passes if all of these hold:
  - its Sharpe minus SPY's is −0.10 or better over the whole period, and −0.25 or better in each half (2006-2015 and 2016-2024);
  - its worst drawdown is no more than two thirds of SPY's;
  - its worst month is better than SPY's.
  The yearly return given up against SPY is reported, and more than 2 points a year is flagged for Derek. A pass reads "consistent with published evidence, and cut risk in our data". It is not new proof of an edge.
- **Neighbours, description only.** The factory's slow specs (f003 gold breakout, f005 sector rotation, f006 dual momentum, f007 vol-targeted SPY, f008 vol-scaled trend) are parked, not moved into this family: f007 is sleeve A under another name and the rest are trend rules like sleeve B, so judging them too would be picking the best of several versions. They may be shown in a table beside A or B for context, with no verdict.
- **A2** is judged on PUT/BXM index history with a cost haircut, then checked against the tradable ETF from its launch date.
- **The combination rule is not a trial.** Changing it after seeing any sleeve result counts as a new trial.
- **Holdout:** one look at the whole portfolio vs SPY once all sleeves are final. Over 24 months the SE of a Sharpe difference is about 0.7, so this look is a safety check, not proof. It fails if the portfolio's Sharpe is more than 0.5 below SPY's, or its drawdown is more than 1.5× SPY's.
- The diversification tables (active-return correlations, all months and SPY-down months) are descriptive only.

## Rules adopted from Carver (Systematic Trading) and Isichenko (Quantitative Portfolio Management), 2026-12-04, before any sleeve runs

1. **Hand-set weights, not optimised ones (Carver's "handcrafting").** Group similar sleeves first (core group: A and A2; diversifier: B; active stock group: C, D and E), weight equally within each group, then across groups by the equal-active-risk rule above. Optimised weights on short histories mostly fit noise.
2. **Cost speed limit:** a sleeve is not run if its expected yearly trading cost is more than a third of its expected yearly gain over SPY. The check uses R5-0 measured costs and the sleeve's turnover.
3. **No-trade buffer:** inside each sleeve, a position is only resized if it's more than 10% away from its target size (on top of the 5-point band between sleeves). That cuts small, pointless trades.
4. **Forecast scaling for the stock sleeves:** model scores are converted to a common scale and capped, so one extreme forecast can't take over a sleeve (applies to R9-1's output before sizing).
5. **Partial trading (Isichenko), noted for R9-1 v2 only:** move toward the target in steps paced by forecast horizon vs cost. R9-1 v1 keeps its frozen swap rule.

Long-only and unlevered, we can't use Carver's "diversification multiplier" (scaling up when sleeves diversify), so diversification here shows up as smaller drawdowns, not higher return.

## Rest of Derek's quant book list (one line each)

- Velu, Hardy & Nehren, *Algorithmic Trading and Quantitative Strategies*: broad survey, optional reference.
- Lai & Xing, *Statistical Models and Methods for Financial Markets*: stats textbook, optional.
- Skip for a daily long-only book: Bouchaud et al. *Trades, Quotes and Prices*; Guo et al. *Quantitative Trading*; Cartea et al. *Algorithmic and High-Frequency Trading*; Webster *Handbook of Price Impact Modeling* (our orders are small); Liu et al. *Kernel Adaptive Filtering*; Durbin & Koopman *Time Series Analysis by State Space Methods*; Björck *Numerical Methods for Least Squares Problems*.

## Pointer: three buckets (added 2026-12-04, nothing above is changed)

Derek set the overall shape of the account as three buckets: systematic 50%, options 25%, researched companies 25% (ceilings). How paper money moves into each is a deployment schedule in `r21-three-bucket-portfolio.md`. The sleeve rules, pass rules, combination rule and the one holdout look in this document are unchanged and apply inside the systematic bucket; the holdout is still scored on the combination exactly as frozen here.

