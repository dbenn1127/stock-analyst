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

## Sleeve A2: the details, written before any A2 number is printed (2026-12-04, about 3:40 PM Central)

Derek's machine now has the free Cboe history (`python -m analyst cboe-check`: BXM 6,213 daily rows from 2002-03-22; PUT 5,019 rows from 1991-03-04; VIX as the control). The testing lead asked research to fix the exact series and the cost haircut here before development prints anything. The judging rule itself (the risk-tool rule above, and "judged on PUT/BXM index history with a cost haircut, then checked against the tradable ETF from its launch date") is not changed. Research has seen no A2 figure from our own data. It has seen published figures, listed below so the reader knows what was known.

1. **The series that is judged: BXM**, the Cboe S&P 500 BuyWrite index (hold the S&P 500, sell a one-month at-the-money call each month). Two reasons, neither about results:
   - The rule's window starts in 2006. Cboe's PUT factsheet says PUT's daily values begin on 2007-01-03, which is why its file has too few rows for daily data since 1991. BXM is daily for the whole window.
   - It is what Derek would actually do. The three-bucket plan keeps unearned money in SPY, and selling calls against SPY already held is BXM. PUT (hold cash, sell puts) means leaving SPY.
   A2 is one trial, so it is one series. **PUT is printed beside it from 2007 as description only and gets no verdict.** If BXM fails, PUT is not a second try.
2. **Window:** 2006-01-03 to 2024-11-29. It stops the day before the holdout starts (2024-12-02, `runs/holdout.json`), and development's command must refuse later dates (testing lead's correction, same day, before any number). Halves as the risk-tool rule above wrote them: 2006 to 2015, and 2016 to 2024-11-29. (Confirmed by the testing lead, who withdrew a suggestion to split at the midpoint.) **The pass rule, quoted from the ledger's corrected risk-tool rule, all parts:** Sharpe minus SPY's at or above −0.10 over the whole window and at or above −0.25 in each half; worst drawdown no more than two thirds of SPY's; worst month better than SPY's; the yearly return given up against SPY is reported, and more than 2 points a year is flagged for Derek. The older bootstrap wording is not used. Compared against buy-and-hold SPY with dividends over the same days. Sharpe is measured above the cash rate for both the sleeve and SPY (FRED series DFF, the daily rate divided by 252, taken off for the Sharpe only), as the testing lead ruled for all three risk-tool sleeves on 2026-12-04 before any sleeve number existed. The reason: without it, simply holding part of the money in cash would score better than SPY, which a "no worse than SPY" rule must not reward. Drawdown and worst month use plain returns. The expectation in item 5 came from published above-cash figures, so it does not change.
3. **Cost haircut: 0.5% a year, taken off BXM's return evenly every day** (0.5% divided by 252). SPY gets no haircut (its fee is already in its price). Where the number comes from: the index assumes trades at its own reference prices with no costs. Doing it by hand means about two option trades a month. On published retail figures (about $0.70 a contract in commission on SPY options and quoted spreads of a cent or a few cents, per the Early Retirement Now option-writing series, 2021) that is roughly 0.1% a year of the amount covered. 0.5% is about four times that, to cover worse fills on roll days, early assignment and the occasional missed roll. It is a round, deliberately cautious number, not a measurement.
4. **The fund check:** PBP (Invesco S&P 500 BuyWrite, listed 2007-12-20) from its first day, total return, beside BXM less the haircut over the same days. Reported as the yearly gap between the two. It is a check on the haircut, not a second judge (Derek's decision of 2026-12-04). If the fund trails the haircut index by more than 1 point a year, the report says the haircut was too small and shows what the verdict would be on the fund's own returns.
5. **What is expected, written before the run.** Published figures seen today: Cboe's PUT factsheet (month-end values, 2007-01 to 2026-10) gives PUT 7.1% a year at 10.7% volatility, worst drawdown −32.7%, Sharpe 0.52, against the S&P 500's 11.0% at 15.4%, −50.9%, 0.61. So PUT's Sharpe gap was −0.09, its drawdown 64% of the index's, and it gave up 3.9 points a year. BXM has usually done a little worse than PUT (from memory, not checked today for this window). **Expectation for BXM less 0.5%: Sharpe gap about −0.15 to −0.25, worst drawdown about 65% to 75% of SPY's, about 4 to 5 points a year given up.** On those numbers the sleeve is more likely to fail the risk-tool rule than pass it (the rule wants a gap of −0.10 or better and a drawdown of two thirds or less), and the give-up would be flagged for Derek either way (more than 2 points a year).
6. **If it fails:** bucket 2 (options) stays at 0% and its money stays in SPY. A different option strategy (for example a collar, or selling calls only part of the time) is a new idea with its own expectation and its own place in the count, written up before anything is run. Re-running A2 on another index, another window or another haircut is not allowed.

### Sleeve A2: judged and failed (2026-12-04, about 4:35 PM Central)

Judged 2026-12-04, one logged run (0a4763d), risk-tool family: DID NOT MEET the rule. BXM less 0.5% a year, 2006-01-04 to 2024-11-29: Sharpe above cash 0.32 against SPY's 0.54, a gap of -0.22 (needed -0.10 or better); first half -0.11 (met), second half -0.36 (missed, needed -0.25); worst drawdown -40.5% against -55.2%, which is 73% of SPY's (needed 67% or less); worst month -15.1% against -16.5% (met); 5.3% a year against 10.7%, so 5.4 points a year given up. Inside the expectation written beforehand. PBP trailed the haircut index by 0.14 a year, so the haircut was fair. PUT, description only: 0.41 against 0.53.

In plain words: selling covered calls on the S&P 500 gave a smoother ride than SPY but gave up about half the return, and it still fell about three quarters as far as SPY in the 2008 crash. The risk rule asked for a fall of no more than two thirds and a risk-adjusted return close to SPY's. It missed both, mostly because of 2016 to 2024, when the market rose fast and the sold calls capped the gains.

What follows, as written before the run (item 6 above): the options bucket stays at 0% and its money stays in SPY. A2 is not re-run on another index, window or haircut. The put-selling index did better than the call-selling one but is description only and is not a second try. A different option strategy is a new idea with its own written expectation. The risk-tool family has two trials left (A, volatility targeting, and B, trend).

## Sleeve B (trend-following across asset classes): the details, written before any B number is printed (2026-12-04, 8:06 PM Central)

Sleeve B is the last of the original three risk-tool trials. Its row above said only "hold the ones in an uptrend (e.g. above their 10-month average), otherwise cash. Monthly". This section fixes the rest. The judging rule is the frozen risk-tool rule and is not changed.

**What research has already seen, stated first.** (a) The factory ran a version of this idea (spec f004: the same five funds, a grid of average lengths) on 2006-04 to 2010-04 only: Sharpe 0.69 against 0.22 for simply holding, and it did not beat the factory's luck test. That is 4 of the 19 years in the window. I do not know which grid setting was best and have not looked. (b) Published results for the well-known version of this rule: Concretum's 2026 update reports that Faber's five-asset rule earned 6.05% a year from 2006 to March 2025 with a Sharpe of 0.68 and a worst fall of 11.7%. (c) Today's covered-call run printed SPY's own figures for the window. So this trial is not blind in the way sleeve A is; the guard is that every setting below is the published one or was written before any of those numbers.

1. **Funds:** SPY (US stocks), EFA (foreign stocks), IEF (Treasury bonds), GLD (gold), VNQ (real estate), one fifth each. These are the five written into f004 as "sleeve B" before any result. They differ from Faber's 2007 paper in one place: gold stands in for a broad commodity fund, because the commodity fund (DBC) only began in February 2006 and would miss the start of the window. **This is the more favourable of the two choices by public knowledge** (gold has done better than broad commodities since 2006). It was made for a data reason before any result; the testing lead may rule for the commodity fund instead, with its fifth in cash until it has enough history.
2. **Rule (Faber 2007, the published setting, not chosen from the factory grid):** on the last trading day of each month, after the close, compare each fund's price including dividends with the average of its last 10 month-end prices. Above: that fifth is held for the next month. At or below: that fifth sits in cash. Trades at the next open. Held fifths are reset to equal size each month.
3. **Fixed details, as the testing lead fixed them for sleeve A:** cash earns the Fed funds rate (divided by 252 each day); trades pay the cost model; a fund needs 10 month-ends of history before its first signal, and its fifth is in cash until then; window 2006-01-03 to 2024-11-29, halves at 2016; Sharpe above cash; drawdown and worst month on plain returns. One run, logged once. No other average length, fund list or schedule afterwards.
4. **Expectation, written before the run:**

| | Sleeve B | SPY (seen today) |
| --- | --- | --- |
| Yearly return | 5% to 6.5% | 10.7% |
| Sharpe above cash, whole window | 0.50 to 0.70 | 0.54 |
| Sharpe above cash, 2006-2015 | 0.55 to 0.90 | 0.37 |
| Sharpe above cash, 2016-2024 | 0.25 to 0.55 | 0.76 |
| Worst fall | 10% to 18% | 55% |
| Worst month | -5% to -8% | -16.5% |

   **Against the rule:** the whole-window Sharpe part, the drawdown part and the worst-month part should all be met comfortably. The part I expect to miss is the second half: from 2016 to 2024 SPY's Sharpe was 0.76, and I expect B's to be 0.2 to 0.5 below it, where the rule allows 0.25. **So I expect it to fail, by about two chances in three, on that one part.** It will give up about 4 to 6 points a year against SPY, which is flagged for Derek either way.
5. **What a failure would and would not mean.** The rule compares each sleeve alone with SPY. A diversifier's job is different: it is meant to make a portfolio that already holds SPY steadier. Derek's target for this round is "beats SPY after costs, or improves a SPY-based portfolio". To answer the second half of that, research asks that the same run also print, **as description only, with no verdict**, a mix of 70% SPY and 30% sleeve B, reset monthly, against SPY alone. Expectation for the mix: 9% to 9.5% a year (1 to 1.5 points less than SPY), Sharpe above cash 0.55 to 0.62 (about the same or slightly better), worst fall about 38% to 42% against 55%. The 70/30 split is not tuned; it is the size the plan's "diversifier" slot was given. If B fails its rule, it stays out of the frozen plan, and any proposal to judge diversifiers on what they do to a SPY mix is a change to a frozen judging rule, which goes to Derek.

### Sleeve B: the testing lead's rulings, and research's expectation against the slice rule (2026-12-04, 8:13 PM Central, before any B number)

- **Confirmed as written:** rule, funds and details. Gold stays, because it was named for this sleeve before any number and swapping now would itself be a choice made with knowledge. Recorded: it is the favourable choice, and a pass speaks for this five-fund version, not Faber's list.
- **The mix is not description only.** The testing lead put the choice of verdict rule to Derek, before any B number: **(a)** the frozen stand-alone rule, or **(b)** a slice rule. No answer means (a). The other one is printed as description. The run waits for Derek's choice.
- **Slice rule (b):** a mix of 70% SPY and 30% sleeve B, reset monthly, passes when (1) its Sharpe above cash is at least SPY's over the whole window; (2) it is no more than 0.075 below SPY's in each half; and (3) its worst fall is no deeper than that of 70% SPY and 30% cash.

**Expectation against (b), written now:**

| Part | What I expect | Chance it is met |
| --- | --- | --- |
| (1) Mix Sharpe at least SPY's, whole window | 0.56 to 0.60 against SPY's 0.54. Arithmetic: adding B helps whenever B's own Sharpe is above about half of SPY's (0.27), and I expect 0.50 to 0.70 | about 85% |
| (2) Each half within 0.075 | First half comfortably ahead. Second half 0.71 to 0.77 against 0.76, so between 0.05 behind and level | about 90% |
| (3) Worst fall no deeper than 70% SPY and 30% cash | About 40% to 42% for both; the mix within a point or two of the cash version, either side | about even |

**Overall: a little under an even chance of passing (about 40% to 45%), and the part that would miss is the worst-fall part.** The reason is specific. SPY's worst fall ran from October 2007 to March 2009. For the mix to beat a plain cash cushion, sleeve B has to have done better than cash over those 17 months. I expect it to have been about level with cash: Treasury bonds helped, but the rule would still have been holding SPY for the first month or two of the slide and gold during its 2008 drop. A trend rule protects by getting out, and getting out takes a month or two.

For the record, against (a) my expectation is unchanged: about one chance in three of passing, missing on the 2016 to 2024 Sharpe part.
