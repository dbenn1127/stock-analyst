# Round 6: Measure signals style-neutral, test the avoid list first, then one combined signal

Date: 2026-12-04. Inputs: the testing lead's power numbers (`testing/power.py`, 202 non-overlapping 21-day periods, 2008 to 2024-10, liquid half, gross, spread vs the liquid-half average). Exit design for every test: R5-2 (Derek's choice), sell when a name leaves the hold band, with a time limit only as a backstop.

## What the power numbers say

Standard error (SE) per 21-day period, with the edge needed for t = 2.5 in brackets:

| Portfolio | Random picks | ret 20d | atr_pct | ma_ratio | rel_volume |
|---|---|---|---|---|---|
| Top quintile | 0.04% (0.09%) | 0.18% (0.46%) | 0.29% (0.72%) | 0.25% (0.61%) | 0.07% (0.18%) |
| Top decile | 0.06% (0.14%) | 0.25% (0.63%) | 0.39% (0.97%) | 0.34% (0.85%) | 0.10% (0.24%) |
| Top 20 | 0.16% (0.40%) | 0.52% (1.30%) | 0.62% (1.54%) | 0.60% (1.50%) | 0.27% (0.68%) |

Three lessons:

1. **Most of a signal's noise is style, not luck.** Real signals' SEs are 4–7 times the random floor because a signal's top quintile is also a bundle of volatility, momentum and sector bets that swing together. Neutralize those and the same edge becomes far easier to see.
2. **The big, clearly detectable effects are on the losing side.** The 20 most volatile names trailed by 2.5% a month and the 20 biggest one-month winners by 2.7%, in liquid stocks. Round 1 predicted this: the edge is in the short leg, and a long-only book can collect it only by refusing to buy.
3. **A 20-stock book needs 1.3–1.5% a month to be detectable.** So book-level results are judged on economics only (gate G4), never on t.

## R6-0. One measurement standard for every future signal test (not a trial)

**Style-neutral spread.** Each period:
- sort the liquid half into 5 volatility buckets (63-day volatility) × sector, with buckets of at least 20 names; merge small sectors into "other"
- inside each bucket, rank the signal and take the top quintile minus the bucket average
- average across buckets, weighting each by its number of names

That's the G1 statistic. It compares each pick only with names of similar volatility in the same sector, the "characteristic-matched benchmark" approach standard in fund-performance research (Daniel, Grinblatt, Titman & Wermers 1997, *Journal of Finance*).

**Also report**, unchanged:
- the raw (not neutralized) spread
- the momentum exposure of the top quintile (its average 12-1 return rank), so a signal that is secretly momentum is visible

**Target SE:** 0.05–0.10% per 21-day period, so a 0.2–0.3% gross edge is detectable at t ≥ 2.5.

**Exception:** signals that *are* a style, like the avoid list below, are measured raw. Neutralizing volatility would remove the very thing being tested.

The testing lead should confirm the neutral SE on one already-screened indicator before any new test, as a calibration, not a trial.

## Ranked, with expected t

| ID | Idea | G1 statistic | Expected per 21 days | Assumed SE | Expected t | Spend? |
|---|---|---|---|---|---|---|
| R6-1 | Avoid list (R1-2 converted) | Vetoed names minus liquid-half average, raw | −0.8% | 0.30% | 2.7 | **Test 40** |
| R6-2 | Pre-registered composite | Style-neutral top quintile | +0.25% gross | 0.08% | 3.1 | **Test 41** |
| R5-1 | Smooth winners, monthly | Style-neutral top quintile | +0.15% gross | 0.08% (neutral, to confirm) | 1.9 | No alone; it's inside R6-2 |
| R2-2 | Insider clusters | Event portfolio | +0.40% per 63 days | not sized | | After data is built |

### R6-1 (test 40). The avoid list on the liquid half, 21-day horizon

**Rule:** a name is on the avoid list if it is in the liquid half's top decile on any of:
- 21-day realized volatility
- MAX, the largest daily return in the last 21 days (Bali, Cakici & Whitelaw 2011)
- the 21-day return (last month's biggest winners)

The three cutoffs are fixed in advance and not tuned.

**G1:** the vetoed names' 21-day return minus the liquid-half average, non-overlapping periods, Newey-West, before the holdout.

**Written down:** −0.8% per 21 days, expected t ≈ 2.7.

**Honest caveat:** the volatility and one-month-winner effects were already seen in this data (screens and power.py), so a walk-forward pass partly confirms what we know. The holdout can't settle it either. It's about 24 monthly periods, so its SE is about 0.9% and an expected −0.8% gives t ≈ 0.9. It would come back "can't tell" and use up the one clean look. So (amended 2026-12-04, before any test was run):

- **Confirmation is a sub-period check.** The spread must be ≤ −0.25% per 21 days in both 2008–2015 and 2016–2024-10.
- **The holdout is saved for one final combined system**: the R6-2 composite + R6-1 veto + R5-2 exit, judged in a single look.

**G4 economics, two uses, reported but not t-tested:**
- (a) As a veto on any future buy strategy: no extra trades, so it just raises the average of what's bought.
- (b) As a strategy of its own: an equal-weight book of the liquid half minus the avoid list, rebalanced monthly, vs the equal-weight liquid half. Report turnover; expect it to be low because volatility ranks change slowly. This is the most likely thing in the whole log to beat costs, because it barely trades.

**Kill if:** the walk-forward spread is above −0.25% per 21 days, or either sub-period (2008–2015, 2016–2024-10) is above −0.25%. **Inconclusive if:** the full-period range includes both −0.25% and −0.8% and the sub-periods disagree.

**Caveat for Derek:** use (b) leans toward calm, lower-beta stocks. In a sharp rally it will lag the market even if it's right on average. Round 1 found its earlier version made combo_v1's Sharpe look better only through low beta. So G4 must report beta and the result in up-markets and down-markets separately.

### R6-2 (test 41). One pre-registered composite of independent signals

Several weak signals that each earn 0.05–0.15% can't be detected alone, but an equal-weight average of their ranks can. Their noise partly cancels while their edges add, and combining also cuts turnover because their trades partly offset ([DeMiguel et al. 2020](https://www.london.edu/faculty-and-research/academic-research/a/a-transactioncost-perspective-on-the-multitude-of-firm-characteris): 15 characteristics mattered jointly after costs, against 6 before).

**Components** (signs come from the literature in rounds 1–4, not from this project's screens; equal weight on within-bucket ranks):

| Component | Sign | Source |
|---|---|---|
| Sector-relative 21-day return skipping 3 days, × high turnover | + | Medhat & Schmeling 2022 |
| Information discreteness (smooth path) | + smooth | Da, Gurun & Warachka 2014 |
| Price ÷ 52-week high | + | George & Hwang 2004 |
| Sector-relative 5-day return | − (reversal) | Dai et al. 2023 |
| MAX (largest daily return, 21 days) | − | Bali, Cakici & Whitelaw 2011 |
| Abnormal volume on calm-price days (top 10% of 50-day window, move < 1 ATR) | + | Gervais, Kaniel & Mingelgrin 2001 |

**G1:** the R6-0 style-neutral top-quintile spread over 21 days.

**Written down:** +0.25% gross, expected t ≈ 3.1 if the neutral SE comes in near 0.08%. If the calibration SE comes back above 0.10%, the expected t drops below 2.5 and R6-2 doesn't get a test. It would go back for a stronger design.

**Exit:** R5-2 (buy the top 20, hold while in the top 60, 42-day backstop), with the R6-1 avoid list applied. G4 is net of the cost model, with turnover reported.

**Kill if:** the neutral spread is ≤ 0, or negative after 2015. **Inconclusive if:** its range includes both 0 and +0.25%.

**Rule:** the component list, the signs and the equal weights are frozen in this file. Changing any of them is a new idea and a new trial.

## Order

1. Calibrate R6-0's neutral SE on one already-screened indicator (not a trial).
2. Test 40: R6-1 avoid list, walk-forward G1 with the sub-period check, then G4 (a) and (b). No holdout look.
3. Test 41: R6-2 composite, if the calibrated SE keeps its expected t at 2.5 or more.
4. The holdout: one look, at the final combined system (R6-2 + R6-1 veto + R5-2 exit), after it passes G1–G4.

## Queue for round 7

- If R6-1 passes: how best to use the avoid list in a long-only book. Options are equal weight minus the avoid list, low-volatility tilts, and how to stop it becoming a hidden low-beta bet (round 1's R1-X4 warning).
- Fundamentals from SEC XBRL (quality, accruals) as composite components at 21–63 days.
- R2-2 insider data, as a composite component once built.

## Amendment (2026-12-04, before any test): buy side first

Derek's point: an avoid list on its own isn't an edge, because it says what not to buy, not what to buy. That's fair for a stock-picking system. So:

- **Test 40 is now the R6-2 composite** (the buy-side signal), with the R6-1 avoid list applied as a filter in its G4 book. It's still gated on the SE-only run: SE ≤ 0.10% per 21 days, or a redesign first (round 7).
- **R6-1 gets no standalone test.** It runs only as a filter inside the composite's book. That saves a trial. Its G1 numbers can be reported as a description but aren't judged.
