# R19-1: an R9-1-type model in the less-traded half, after real trading costs (plan for the noise run; nothing run)

Written 2026-12-04, 9:04 PM Central, by the research lead, in answer to development's questions. **Confirmed by the testing lead on 2026-12-04, 9:06 PM Central, and frozen with the conditions at the end of this file.** No R19-1 figure of any kind exists yet.

## The question

Derek wants edges that big funds can't use. The less-traded half of the universe (stocks below the day's median dollar volume, still above the $5M floor) is where a large fund can't take a meaningful position. Published effects are usually stronger there, and trading costs are higher. The question is whether anything is left after costs.

## What research has already seen

Test 41 and test 43 on the liquid half. Nothing on the less-traded half. One number that bears on it: over 2012 to 2024 the stocks the R9-1 model ranks earned 10.5% a year on average and the whole universe 8.0%, so the rest of the universe, which includes this half, earned less than either. SPY earned 14.5%.

## Design of the noise run (answers to development)

1. **Rows:** universe members below the day's median dollar volume, on the corrected (as-traded) basis, every 5th trading day from 2009. **Stocks matched to an SEC company only. Funds are out of the rows, the buckets and the pool.** This differs from test 41 (where funds stayed in the buckets). Reason: the idea is about companies, the model's inputs are company filings, and the less-traded half holds many small funds that would dilute the buckets.
2. **Model:** the same inputs, settings, yearly walk-forward, purge and embargo as R9-1, trained only on this half's rows, with inputs ranked within this half. It is a new model. R9-1 and its files are not touched.
3. **Buckets and target:** volatility-by-sector buckets formed within this half; target is the 21-day return from the next open less the bucket average.
4. **(a) Names with no spread estimate** are out of everything: training rows, judged periods and buckets. The pool is "names we could cost". With a 252-day window and a one-year history rule this should remove few names; the count is printed.
5. **(b) The measure is G1's:** the top fifth inside each bucket less the bucket average, on the same non-overlapping 21-day periods, before costs. That is the project's standard and it is measured inside the pool the model ranks from. The noise of the plain version (top fifth less the half's plain average) is printed beside it as description, because test 43 showed a book carries tilts that the bucket version removes.
6. **Printed by the noise run:** periods, SD and SE for both versions. No average is printed or saved.
7. **(c) Printed beside it, none of which is the model's result:**
   - the average cost drag per period for the top fifth, re-formed each period at equal weight: for each period, the share of names replaced times their round-trip cost (estimate + 0.10%, floor 0.25%); also the median round-trip cost for the top fifth and for the whole half, and the share replaced;
   - names per period in the half and in the top fifth, and the count removed for having no spread estimate;
   - the survivor-coverage table and the matched check, as for R9-1 (the same structural rules apply; a dropped input family stops the run);
   - the median daily dollar volume of the half (for position size against volume);
   - **the pool's own level:** the equal-weight return of this half's rows by year and over 2012 to 2024, beside SPY's. This is the yardstick, not the model. It is needed because Derek's target is SPY (see the gate below). If the testing lead judges that this print reveals too much, research will write the expectation without it and say so.

## Expectation, written before the noise run

- **Before costs:** +0.55% per 21 days (range +0.35% to +0.80%), about one and a half times R9-1's +0.39%. Basis: effects built on insider buying, filings and accounting are generally stronger in smaller, less-followed companies; in a large replication study most published effects weakened once tiny stocks were down-weighted (Hou, Xue and Zhang 2020), which is the same fact seen from the other side.
- **Costs:** I expect about half the top fifth to be replaced each period (R9-1's was 53%) at a round-trip cost of 0.35% to 0.45%, so about 0.20% a period. The measured figure replaces this guess.
- **After costs:** about +0.35% per 21 days (range +0.10% to +0.55%). **The formula is fixed now: expected net = 0.55% less the measured average cost drag.**
- **Noise:** SD of 1.4% to 1.8% a period, SE of 0.11% to 0.15% over about 154 periods. Expected t after costs about 2.3 to 3.2.

## Gates

1. **Counted test only if (0.55% less the measured cost drag) divided by the measured SE is 2.5 or more.** The counted test is then the same measure after costs, at the bar for the next test number. Otherwise the idea is parked.
2. **The SPY gate, because of Derek's target.** A passed model here still has to be held as a long-only book of small companies. If the pool's level over 2012 to 2024 is further below SPY than the expected net edge can make up (about 4 points a year), research tells Derek before a test is spent: a pass would then be an edge that still trailed SPY in this history, and whether to spend a test on it is his call.
3. Any book is a separate design and test, judged against this pool (the testing lead's rule).

## Confirmed and frozen (testing lead, 2026-12-04, 9:06 PM Central, before any R19-1 figure)

- **The pool-level print is allowed:** it is the yardstick, not the model. Conditions: (1) the pool definition above is frozen now and is not redefined after the print; a different pool would be a new idea, with the print counted as already seen. (2) The level is on untrimmed returns, from the next open to the open 21 trading days later, with the delisting rule, before costs, on the same periods as the measure, with the liquid half's level beside it. (3) The SPY gate stands and the choice is Derek's.
- **Order:** the spread check, then the data rules for this half (a miss of rule A, C, D or F blocks the run), then the noise run.
- **Cost drag, exact:** each period, the share of the top group replaced times the average round-trip cost of the names sold and bought. A counted test subtracts each period's own drag.
- **A low-end check beside gate 1:** 0.35% (the bottom of research's range) less the measured drag must be above zero. If it is not, the idea is parked even if the central figure clears 2.5.
- **For scoring later:** the testing lead recorded a lower expectation of its own (+0.40% before costs, about +0.20% after, t near 1.5). The gate uses research's figure.
