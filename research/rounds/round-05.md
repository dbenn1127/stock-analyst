# Round 5: At 0.25% a round trip, a 10-day hold can't pay. Hold longer, trade less, and check the cost itself

Date: 2026-12-04. Triggered by test 39: R1-1 rules version killed. Net −0.30% vs the market per 10 days (90% range −0.41% to −0.19%), about −0.05% gross, implied cost about 0.25% a round trip. No new papers this round; it re-reads rounds 1–4 against the measured cost.

## The arithmetic

A 10-day hold means about 25 round trips a year. At 0.25% each that's **about 6% a year of cost** before any edge. After the decay rules, every idea in the queue expected 0.10% or less per 10-day trade. So by our own pre-registered numbers, none of them could pass. The testing lead is right to stop spending tests until one idea's expectation clears cost.

There are three ways out, and this round uses all of them:

1. **Hold longer.** At a 21-day hold the same 0.25% is paid about 12 times a year. At 63 days, 4 times.
2. **Trade less within the hold.** A buy/hold band (enter in the top 20, keep while in the top 60) replaces about half the book per rebalance instead of all of it ([Novy-Marx & Velikov 2019](https://rpc.cfainstitute.org/research/financial-analysts-journal/2019/ip-v4-n1-4-comparing-cost-mitigation-techniques): the most effective cost cut tested).
3. **Check that 0.25% is real.** It's the cost model's charge, inferred from the "costs doubled" rerun, not a measured spread. A $385k account trading $5M+ volume names may pay far less. That matters because the cost number now decides everything.

## Re-scored queue at 0.25% per round trip

Expected gross returns are after the decay rules (round 2: halve published numbers; long-only gets the long leg). "Net" subtracts cost once per trade, or per rebalance turnover where a band applies.

| ID | Idea | Hold | Expected gross per trade | Cost per trade | Expected net | Verdict |
|---|---|---|---|---|---|---|
| R1-1 | Quiet reversal | 10d | measured −0.05% | 0.25% | −0.30% (measured) | **Killed** (test 39) |
| R4-1 | 8-K news flag for R1-1 | 10d | | | | **Dropped**: a filter can't rescue a negative gross |
| R2-1 | Volume shock | 20d | 0.12–0.25% | 0.25% | ≤ 0 | Fails |
| R2-3 | Dividend months | 21d | ~0.20% | 0.25% | < 0 | Fails |
| R5-1 | Smooth winners, monthly, banded (R1-4 converted) | 21d rebalance, ~42d average hold | ~0.30%/month | ~0.125%/month at 50% turnover | **+0.10 to +0.20%/month** | **Passes on paper → test 40** |
| R2-2 | Insider clusters | 63d | ~0.40% | 0.25% | +0.15% | Passes on paper; data not built; placebo evidence weak |
| R1-2, R2-4 | Vetoes | n/a | +0.04–0.05% saved | none | small plus | Attach only to a strategy that already passes |
| R3-1..R3-5 | Exit and swap rules | | | | | Parked until a signal has positive gross |

### Where R5-1's numbers come from

- Short-term momentum among the most heavily traded stocks earned 0.42% a month (t = 4.91) in the 500 largest stocks, all on the long side, and more when the last 3 days are skipped ([Medhat & Schmeling 2022](https://repec.cepr.org/repec/cpr/ceprdp/DP15857.pdf)). Its sample includes 2005–2018.
- Momentum built from many small moves avoided the reversals of jumpy momentum ([Da, Gurun & Warachka 2014](https://academicweb.nd.edu/~zda/Frog.pdf)). Nearness to the 52-week high adds without long-run reversal (round 1).
- Volatility-managed momentum passed real-time out-of-sample tests where most strategies failed ([Cederburg et al. 2020](https://www.lehigh.edu/~xuy219/research/COWY.pdf)).
- Momentum kept 0.68% a month after costs at 35% monthly turnover, one of the few anomalies that did ([Novy-Marx & Velikov 2016](https://www.nber.org/papers/w20721.pdf)).
- Halving 0.42% gives about 0.21%/month long-short. With the profit on the long side and the smoothness and 52-week-high conditions adding a little, **0.30% a month gross for the long-only top 20** is the written-down expectation. It's optimistic enough to be worth one test and modest enough to be killed by a bad result.

## Recommendation for test 40: R5-1

**Rule (pre-registered, one trial):**
- **Universe:** the project's universe, restricted to the top half by 63-day median dollar volume. That's where both the evidence and the lowest costs are.
- **Signal:** sector-relative return over days t−24 to t−3 (21 days, skipping the last 3), kept only for names in the top 30% of 21-day turnover, with smooth paths (information discreteness ≤ −0.05) and price at or above 90% of the 52-week high. Rank the survivors by the sector-relative return.
- **Book:** monthly rebalance. Buy the top 20, and hold while a name stays in the top 60. Inverse-volatility sizing as now.
- **Stops:** none, or a 4-ATR catastrophe stop. Stops do make sense for momentum, but keep it to one setting.
- **Panic filter:** no new buys while the universe is down over 2 years and its 6-month variance is in the top fifth of its history (Daniel & Moskowitz).
- **Label:** 21-day excess return vs the equal-weight universe, entry at next open.
- **Vetoes:** the R1-2 lottery veto stays off, so the result is clean.

**Written down before testing:** +0.30%/month gross excess, +0.10 to +0.20%/month net at the system's cost model, monthly turnover 40–60%.

**Kill if:**
- net excess is ≤ 0 over the walk-forward period
- or it's negative after 2010
- or it's positive only in the lower half of the liquidity range tested
- or the result depends on a single year (drop the best year: it must still be > 0)

The second test of momentum in this project would be R1-4 itself, so there's one trial left in this family after test 40, not a sweep.

## Before test 40: a cost audit (diagnostic, not a trial)

Estimate what the project's picks actually cost, using the daily high, low and close the project already has.

**Method:**
- The Abdi–Ranaldo close-high-low spread estimator (Abdi & Ranaldo 2017, *Review of Financial Studies*), with the Corwin–Schultz high-low estimator (Corwin & Schultz 2012, *Journal of Finance*) as a cross-check.
- Compute it by dollar-volume bucket for the names actually picked, by year.
- Compare with the cost model's charge per bucket.

**If the estimated spread is well below the model's charge:** recalibrate the cost model, then re-score the queue. Some 10-day ideas could come back. The change should be made on spread evidence alone, before any strategy result is looked at again, and logged.

**If it's close:** the 0.25% stands, and R5-1 is the right bet.

This doesn't count as a trial, because it measures cost, not a signal.

## Second in line: R2-2 insider clusters at 63 days

R2-2 is the only other idea that passes on paper. It needs the data built first: the SEC's structured insider data sets, then purchases by two or more distinct insiders within 10 trading days. The 2020–2025 placebo result (round 4) is the main worry. Expected +0.40% gross, +0.15% net per 63-day trade. Kill if the 63-day excess is ≤ 0.25% after 2010 in the top two liquidity thirds.

## Queue for round 6

- Low-turnover stock selection with post-2010 large-cap evidence: quality and profitability from free SEC XBRL data, held 3–12 months.
- Sector and ETF rotation at a monthly horizon (few names, low cost) with post-2010 evidence.
- Whether to make the project's target horizon 21 days, not 10, if R5-1 passes. That changes the label, the brief and the portfolio defaults, so it's Derek's call.

## Addendum: the power check (same day)

The testing lead pointed out that at test 40 the bar is about t ≥ 3. A 20-stock monthly book's excess return has a monthly standard deviation of about 2.5–3.5%, so its standard error over roughly 200 months is about 0.2% a month. R5-1's expected net of +0.10–0.20% a month gives an expected t of about 0.5–1.0, so even a real edge would pass less than 5% of the time. R2-2 is weaker still: about +0.07% a month net, expected t about 0.35.

**So neither is spent as a 20-stock book.** The method now has a "detectable?" check (research/README.md): spend a test only when expected t ≥ 2.5. Kills should say whether the range ruled out the edge (`killed`) or just couldn't see it (`inconclusive`). R1-1's range (−0.41% to −0.19%) excludes zero and its expected edge, so `killed` stands.

**Where R5-1 goes instead:** a signal-level test (the top-decile or top-quintile spread vs the universe across the whole liquid half, about 200–400 stocks a side each month) has a much smaller standard error than a 20-stock book. Or it becomes one part of a pre-registered composite. Round 6 designs that composite and sizes its expected t from the testing lead's standard errors.
