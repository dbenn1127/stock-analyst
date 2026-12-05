# Plan: R9-1, one model on many kinds of information

Status: plan, not built. Written 2026-12-04 (overnight). Test only when at least two non-price feature families exist (R8-1 insider plus either news or XBRL). The settings below are frozen now so that building the model involves no tuning.

## What it is, in plain words

One gradient-boosted tree model (the project's `hgb` or `lightgbm` kind). It learns how many pieces of information *combine*, for example "insiders are buying AND the stock fell on no news AND the company is profitable", rather than adding signals one at a time. In the big machine-learning study, all of the gain over simple models came from those combinations ([Gu, Kelly & Xiu 2020](https://www.nber.org/papers/w25398.pdf)). It needs information that isn't in prices, because tests 36–40 found the price-only versions empty.

## Target

The stock's 21-day return from the next open minus its volatility × sector bucket average (the R6-0 standard), converted to a cross-sectional rank each day (0–1). Ranks keep a few extreme stocks from dominating.

## Features (all point-in-time, all ranked within the day)

| Family | Features | Source | Built? |
|---|---|---|---|
| Insider (R8-1) | Cluster flag; number of distinct non-routine buyers in the last 21 and 63 days; dollar size ÷ dollar volume; days since the last purchase; officer vs director | SEC Form 4 | Building |
| Filings (R4-1) | 8-K in the last 5 and 21 days; Item 2.02 (earnings) in the last 5 and 21 days; days to the expected next earnings (same quarter last year + 365 days) | SEC 8-K index | Built |
| News (R7-2) | 21-day article count ÷ its own 252-day average; average sentiment over 21 days; change in sentiment vs the prior 63 days | EODHD news | Gated on probe |
| Fundamentals (R8-2) | Gross profitability; accruals; asset growth; share issuance over 12 months; market cap and turnover level (shares outstanding from XBRL) | SEC XBRL | Spec below |
| Price context | 5-day and 21-day sector-relative return; 12-1 momentum; 63-day volatility; MAX; price ÷ 52-week high (from closes); relative volume | Prices | Built |

Price features are included as context so the trees can condition on them, not as signals in their own right. A missing feature (no news, no XBRL yet) is left missing. Trees handle that natively, and "no news" is itself information.

## Model settings (frozen, no search)

- `hgb`: max depth 4, learning rate 0.05, 300 iterations, at least 2,000 rows per leaf, L2 0.1. These are the conservative settings the ML studies found robust; a large minimum leaf stops it fitting individual stocks.
- Rows: one per stock every 5th trading day (overlapping 21-day labels make daily rows nearly duplicates). That also cuts memory by 5×, which matters on a 14 GB machine.
- Walk-forward: expanding window, retrained each January, with a 21-trading-day purge and a 5-day embargo before each test year.
- Training starts once at least 3 years of non-price features exist.
- No feature selection after seeing results. Feature importance is reported only as a description.

## Portfolio layer (cost-aware, simple version)

This is the R5-2 exit with one cost rule, a light version of learning the portfolio with costs in mind ([Jensen, Kelly, Malamud & Pedersen](https://papers.ssrn.com/abstract=4187217)):

- Buy the top 20 by forecast rank and hold while in the top 60, with a 42-day backstop.
- Swap a holding only if the forecast gap between the candidate and the holding exceeds twice the round-trip cost, converted to forecast units from the training years' calibration of rank to return.
- Apply the R6-1 avoid list as a filter.

## Test (one trial)

- **G1:** the neutral top-quintile spread per non-overlapping 21-day period, out of sample.
- **Written down:** +0.30%, SE 0.08%, expected t ≈ 3.7.
- **Kill if:** ≤ 0, or ≤ 0 after 2015.
- **Inconclusive if:** the 90% range includes both 0 and +0.30%.
- **G4:** the 20-stock book net of the cost model, with turnover, beta, and up-market and down-market results.
- **The holdout:** not used here. R9-1 is judged on walk-forward G1 and G4 only. It reaches the holdout only as a sleeve of the final multi-strategy portfolio, in the one look defined in `r14-multi-strategy.md` (changed 2026-12-04, before any R9-1 run).

## Memory budget

About 4,000 liquid-half names × 3,400 rows (every 5th day over 17 years) × 30 features × 4 bytes is roughly 1.6 GB, plus training overhead. That fits in 14 GB if features are built one family at a time and stored as float32 parquet.

## Addition, 2026-12-04 (before any run)

Price context also includes the market state: index 1-, 3- and 12-month return and 21-day index volatility (R11-2, from round 11). Indicator names: `market_return:window=21`, `market_return:window=63`, `market_return:window=252` and `market_vol:window=21`, built on the equal-weight universe index. They're one value per date, so they're passed raw with no `@rank`. This lets the trees learn interactions such as "profitable firms do better when the market is falling". It was added before R9-1 was built or run, so it involves no tuning.

Also added before any run (R11-7, round 11): sector bubble signs `sector_runup` (504 days), `sector_acceleration` (126), `sector_vol_change` (63, lag 252) and `sector_issuance`. They have one value per sector per date and are passed raw.

Also added before any run (round 13): value (`book_to_market`, `earnings_yield`), quality extras (`roe`, `leverage`) and `sue` (seasonal EPS surprise), all from XBRL by filed date and ranked within the day. A simple equal-weight rank composite of the fundamental and momentum features (R13-6) is reported beside R9-1 as a description, not as a separate trial.

## Build choices confirmed, 2026-12-04 (before any real-data run; build 9264d70)

- Rows start 2009-01-01 (insider features are blank earlier), so the first out-of-sample year is 2012. That gives roughly 150 non-overlapping 21-day periods before the holdout.
- 38 features. Financial and price features are ranked within the day's liquid half. Flags, counts, day counts, market, sector and dividend values go in raw.
- No news family (no archive before 2021). Live news scores join later under the plan's 3-year rule.
- `leverage` = total liabilities ÷ assets. `sue` = EPS change vs the same quarter a year earlier ÷ the SD of that change over the prior 8 quarters (at least 4), capped at ±10.
- `days_to_earnings` = last year's Item 2.02 date + 252 trading days, blank beyond 126.
- A feature with no values in a fold's training years is left out of that fold.
- R13-6 benchmark = equal-weight average of ten signed ranks (+gross profitability, −accruals, −asset growth, −share issuance, +book-to-market, +earnings yield, +ROE, −leverage, +SUE, +12-1 momentum). A name with fewer than 4 of them gets the neutral rank and stays in the cross-section (it isn't dropped).
- The cost-aware portfolio layer (G4) is built only if G1 clears.

## Rules added 2026-12-04 at the testing lead's request (before any real-data run)

- **R13-6 counts as a trial.** Its mean is seen on the same run, so the ledger count goes up by 2. What its result can be used for:
  - To answer "do the trees add anything over a simple composite?" (R9-1's spread minus R13-6's).
  - It is **not promoted to a strategy on this result** unless it clears the full Sidak bar on its own as a counted trial (written down: +0.15% per 21 days, SE 0.08%, expected t ≈ 1.9, so that's unlikely). A result between zero and the bar means "not shown", and it stays a benchmark.
  - If R9-1 passes G1 but doesn't beat R13-6, R9-1 still stands on its own result; the note for Derek is that the extra complexity isn't proven to help.
- **Survivorship rule for feature families.** A family is left out of R9-1 if, in any training year, its coverage among names that later delisted is below 80% of its coverage among names that survived. That stops the trees learning "has data = survived". It's checked and printed before the test; the 8-K family is the one at risk (its data exists mainly for currently listed tickers) unless it's mapped through the historical CIK links.
- **SE gate:** the test is spent only if the SE-only run shows an SE at or below 0.12% per 21 days.
- The survivorship rule needs at least 100 later-delisted rows in a year before it can remove a family (so a handful of names can't trip it). Insider events are matched by issuer CIK through the historical symbol links, for R9-1 and for R8-1b, decided before either has shown a mean.

## Amendment after the first noise run, 2026-12-04 (only the SE has been seen, no mean)

**What happened.** Derek's `wide --se-only` run (old universe, before the HSBA and SBER exclusions) gave 154 out-of-sample periods, SD 1.37%, SE 0.11%. The gate is met, but the survivorship rule removed the whole fundamental family, so the model that ran had 27 features (insider, filings, price, market state, sector, dividend). The rule tripped only in 2009 (later-delisted coverage 13% vs 18% for survivors, ratio 0.72) and 2010 (42% vs 54%, ratio 0.78). Those are the years the SEC was phasing in machine-readable financial statements (XBRL), biggest companies first. From 2011 on the ratio is 0.93 or better.

**Choice (research lead, written before any mean is shown).** Keep the fundamentals, and hide them in the phase-in years instead of dropping the family:

1. **Phase-in masking.** If a family trips the survivorship rule only in an unbroken run of years at the start of the training data, its features are set to missing for every row up to the end of the last tripped year, and the family stays in from then on. Here that means the fundamental features are blank for all rows dated before 2011-01-01. A family that trips in any later year is still left out entirely, as before. Years where a family is blank for every row are skipped by the rule (there is nothing to compare).
2. **Everything else is unchanged.** Rows still start 2009-01-01, the first test year is still 2012, same model settings, same 154 or so periods, same SE gate of 0.12%.
3. **Why this is safe.** The target is a rank within each day, so every day has the same spread of targets. A feature that is blank for everyone on a day tells the trees nothing about who did well that day, so the blanked years can't teach "has data = survived". The cost is honest: the 2012 and 2013 test years lean on only one or two years of fundamentals.
4. **Expected spread, restated:** +0.30% per 21 days (unchanged, because the written-down model is the one being tested again). At SE 0.11% that is an expected t of about 2.7, above the 2.5 spend bar.
5. **Fallback, so nobody has to come back to research.** If the testing lead does not accept phase-in masking, then option (b) applies as they wrote it: all training rows start 2011-01-01, first test year 2014, about 130 periods, expected spread +0.30%, and the test is spent only if the rerun SE is at or below 0.12% (expected t about 2.5). Research will not propose a third version.
6. **Not chosen: testing without fundamentals.** A model with only insider and filing information is a different idea. Its insider half just showed, in R8-1b, that it is too noisy on its own, so research would write down about +0.20% for it, which at SE 0.11% is a t of about 1.8. That is under the spend bar, so it would be no test.

**R13-6 (simple composite).** It has no training step, so the rule is checked over the years its positions are held, which are the same test years as R9-1 (2012 on). Coverage is balanced there (ratio 0.93 or better), so it does not trip, and its fundamental inputs are blank before 2011 like R9-1's (which changes nothing from 2012 on). Still a counted second row: written down +0.15%, SE 0.08%, expected t about 1.9, not promoted unless it clears the full bar itself.

**Matched-company check (testing lead's ask to development).** 8-K and insider matching covers 85% of survivor rows against 76% of later-delisted rows through 2017. Research agrees with the free check: if "matched to an SEC company" against unmatched stocks shows a neutral spread outside about plus or minus 0.05% a period, the model's rows are restricted to matched stocks before the test. That is decided now, before the check's number is seen.

**Order before `wide --log`:** exclusions reviewed (HSBA, SBER and anything else the listing check suggests), matched-company check read, then one fresh `wide --se-only` on the cleaned universe with the masking in place. The test is spent only if that SE is at or below 0.12% and the survivor table shows no family removed.

**Accepted by the testing lead, 2026-12-04:** phase-in masking stands (the fallback is not needed). Development builds it by rule from the survivor table, not from hand-set dates, with a test that masked dates are blank for every row.

**Matched-stocks fallback, settled 2026-12-04 before the check has been run on real data.** If the matched-company check comes back outside plus or minus 0.05%, only the unmatched stocks are removed. Funds (ETFs) stay in the rows exactly as they are today. Reason: the problem the check looks for is that failing to match a stock to an SEC company is tied to it delisting later, which is hindsight. Being a fund is known on the day, so it is not hindsight, and taking funds out would be a second change the check gives no reason for. The removed stocks leave everything: training rows, test rows and the bucket averages the picks are compared with, so the model is judged only against names it was allowed to pick. It is a recorded setting, off by default, switched on only by that check result, and a fresh `wide --se-only` follows before any test.

Detail confirmed the same day (build c6b703f): the liquid half is still set on the whole universe before any unmatched stocks are removed, so the liquidity cut-off is the same one every other test uses.

## Correction after the clean noise run, 2026-12-04 (only noise levels seen, no mean)

- **"20-day dollar volume" means dollars as traded:** the price the stock traded at times the shares that traded that day. The code had multiplied the adjusted close by the vendor's volume, which goes badly wrong for companies with large later reverse splits (DryShips showed $3.3 trillion a day). The same fix applies to the `turnover` feature. This number sets the $5M universe filter and the liquid half, so it is fixed before the test whatever its size, because the test can't be rerun. Decided by the testing lead and agreed by research.
- The reverse-split companies themselves are **not** excluded: removing stocks known to do badly later would be hindsight too. Only wrong series (foreign lines, test symbols, spliced tickers) are excluded, by the testing lead's review.
- **Fund-labelled lines with no ISIN:** if the count development reports is large, they come out of R9-1's rows before the test, as a narrow exception to "funds stay". Reason: a fund with no ISIN is most likely a foreign line under a US label, not a US fund. Written now, before the count or any mean is seen; the testing lead decides what "large" is.
- Nothing else in the plan changes. One more `wide --se-only` follows the fix, with the gate at 0.12% as before.

**The number for "large" (testing lead, 2026-12-04, set before the count is seen):** if more than 25 fund-labelled tickers with no ISIN were ever in the universe, all of them leave R9-1's rows by rule. At 25 or fewer, the testing lead reads the names and the foreign ones go into the exclusions file by hand.

## Notes after the volume-fix run, 2026-12-04 (only noise levels seen, no mean)

- **Fund rule, reasoning corrected.** The count of fund-labelled tickers with no ISIN was 63, so by the rule they all left R9-1's rows. The reason written above ("most likely a foreign line") turned out to be wrong: most are real US funds and notes that later closed. The rule stays as written because it was fixed before the count was seen, and the tilt from removing 63 small funds is tiny. Changing it now, after seeing which names it caught, would be the worse habit.
- **Noise level with as-traded dollar volume:** SE 0.09% over 154 periods, matched rule and fund rule applied, nothing blanked or left out. The model's own conditions are met.
- **Test 41 is still not cleared**, for a data reason, not a model one: reading each ticker's volume basis from the jump around its splits was too noisy (one stock wrongly dropped from most of its past, DryShips dropped as unclear, a few impossible numbers left). Development is on version 2 with the testing lead's bound: at most 0.5% of liquid-half rows a year on specially treated tickers, and no SEC-matched stock with an impossible number.
- **What the fix showed:** the dividend part was real. Before 2015, 7 to 10% of liquid-half rows a year were missing because dividends had shrunk the old dollar-volume numbers.
- **Caveat on tests 39 and 40:** they ran on a liquid half that differs from the corrected one by 2 to 13% of rows a year. They stand as failed. Anywhere they are cited as evidence that price-only signals are used up, that caveat goes with them.

- **Frozen bars (testing lead, 2026-12-04, before any result):** bars where the vendor's adjusted close is frozen at a placeholder value (stocks with extreme later reverse splits, such as DryShips before March 2016) are removed, because they show a false zero return every day. Data cleaning only; no plan setting changes.

**Pass mark pointer (added 2026-12-04 at about 20:46 UTC, 2:46 PM Central, before research has seen any result):** Derek chose to run tests 41 and 42 now with the testing lead's stricter pass mark. The pass mark and its three zones (passed, marginal, failed) are written in `testing/LEDGER.md`, not here. This plan's hypothesis (+0.30% per 21 days) and kill rules are unchanged.

## After G1: what was found, and what is written down next (2026-12-04, about 3 PM Central)

Written by the research lead **after** seeing the results of tests 41 and 42, and **before** the delay check, the 20-stock book test (G4, test 43) or any forward record has been run or seen.

**Results (testing lead's verdict, ledger PR 14).**
- Test 41, R9-1: **passed G1.** +0.39% per 21 days, SE 0.09%, t 4.26 over 154 periods. After 2015: +0.33%. 12 of 13 years positive (worst 2022 at −0.43%, best 2020 at +0.95%). The written-down expectation was +0.30%, so the result is one SE above it. It met both the program's bar and the testing lead's stricter mark.
- Test 42, R13-6 (the simple average of ranks): **failed.** +0.10%, SE 0.08%, t 1.36; about zero after 2015. It stays a benchmark and is not promoted.

**What does not change.** The tested model is the model: no change to features, settings, rows or rules. Nothing in the version-2 input list is added to it. Any idea that starts from what this model found (which inputs mattered, which years worked) is a new idea with its own test and its own place in the count.

**Still to come, in this order (testing lead's rules):** a delay check (the same model with every input delayed one extra trading day; if the spread falls below +0.19% the pass is suspended while a leak is hunted), then G4.

### Expectation for G4, the 20-stock book (test 43)

> **Superseded 2026-12-04, about 3:35 PM Central.** Derek redesigned the book before it was ever run. This section is kept as the record of what was written; the design and expectation that count are in "G4 as redesigned by Derek" at the end of this file.

G1 measures about 280 stocks at a time against similar stocks, before costs. The book holds 20 and pays costs, so it is a much noisier thing. What I expect, written before it is run:

- **Against the equal-weight universe, after costs:** about +3% a year (a range of +1% to +5%). Reasoning: +0.39% a period is about 4.7% a year for the top fifth; the top 20 should do a little better than the top fifth before costs (call it 5 to 6%); the hold rule turns the book over about 6 to 8 times a year at 0.25% a round trip, which costs about 1.5 to 2% a year.
- **Against SPY, after costs:** about level, anywhere from 2% a year behind to 2% ahead. The reason is not the model: an equal-weight basket of mid-sized US stocks trailed the S&P 500 over 2012-2024 because the largest companies led. I expect the book to be bumpier than SPY (roughly 20% yearly swings against 15%), with a Sharpe 0.1 to 0.3 lower and a deeper worst drawdown.
- **Size of the evidence:** twenty stocks drift about 8 to 10% a year away from the universe by luck alone, so over 13 years a true +3% a year gives a t of only about 1 to 1.5. G4 can show the economics. It cannot prove anything, and it is not read as proof.
- **Other things I expect to see:** beta close to 1 (1.0 to 1.1), most of the gain in up markets, average holding time of 30 to 40 trading days.

**What would make me drop the 20-stock book as designed** (the model's G1 pass would stand; the book would not be traded, and a different book would be a new pre-registered test, not a variant):
1. After costs, the average of the four start-date books does not beat the equal-weight universe over the whole test period.
2. The same comparison is at or below zero after 2015.
3. Costs take more than half of what the book earns over the universe before costs.

**Against SPY (worded to match the ledger's rule 6, which is Derek's; tightened 2026-12-04 before the delay check or G4 has run):** if the four-offset average trails SPY after costs, by any amount, the book is not recommended stand-alone. Whether it enters as a capped sleeve is decided by the combination rule in `r14-multi-strategy.md`, which was fixed before any sleeve result. The testing lead also treats a result that holds on only some of the four start dates as luck.

### Forward paper record (outside the F1 to F3 family; rules written before it starts)

A walk-forward pass is strong evidence, not a guarantee. The paper account gives a live check that costs nothing.

- **Starts:** only after the delay check passes and G4 has been read, on the first rebalance day after that. Not before.
- **What runs:** the model exactly as tested, retrained each January as the plan says, and the same book rule as G4 (as redesigned by Derek, see the end of this file). No changes while the record runs; a change ends this record and starts a new one.
- **What is recorded each 21 trading days:** the same measure as G1 (top fifth against similar stocks, before costs), and the paper book against the equal-weight universe and SPY after costs.
- **How it is read.** Live noise is about 1.1% a period, so the record is slow: 12 periods give an SE of about 0.32%, 24 about 0.22%, 36 about 0.19%. It cannot re-prove +0.39% in a year. Its job is to catch a model that has stopped working. It is flagged for review if the live average of the G1 measure is more than two SEs below +0.39% at a scheduled look: below −0.25% after 12 periods, below −0.05% after 24, below 0.00% after 36. Looks happen only at those three points.
- **Real money:** nothing in this record authorises real money. That is Derek's decision, and the drawdown rule for going live (R11-4) has to be written first.

### G4 design, confirmed before any real-data run (2026-12-04, about 3:25 PM Central)

> **Superseded 2026-12-04, about 3:35 PM Central.** Derek redesigned the book before it was ever run. This section is kept as the record of what was written; the design and expectation that count are in "G4 as redesigned by Derek" at the end of this file.

Development asked how to read the plan's three-line portfolio layer before building test 43. Research has seen G1 and nothing of G4. This is the one design; there is no second version afterwards. Where the plan's wording was open, the reading below is tied to text or code that existed before today's result.

1. **Days.** A 21-day cycle, four books starting 0, 5, 10 and 16 days into it, read as one entry. Forecasts come from test 41's yearly models, unchanged.
2. **What can be bought and how much.** Test 41's rows. Sizing is the account's standard rules exactly as in test 40's book (20 slots, volatility scaling, caps, the brake). No stop. The avoid list blocks buys only. The report prints the average share of the account invested.
3. **Cost rule.** A holding inside the top 60 is never swapped. One that has left the top 60 is sold only if the best unused top-20 candidate's expected return beats its own by more than twice the cost of selling it and buying the candidate; otherwise it stays to the next rebalance. A holding with no forecast that day is sold. Empty slots are filled from the top 20 without this rule.
4. **"Calibration of rank to return"** means: one number per test year, taken from that year's training rows only, saying how much realised 21-day return (against similar stocks) goes with one unit of realised rank. It is expected to be about 0.3. The model's forecast is a predicted rank, so a forecast gap times that number is an expected return gap. This is development's reading. The other reading offered (return per unit of where a forecast sits among the day's forecasts) is not used, because it could only be measured on the model's own test-year forecasts and the plan says "training years". In practice, with a 0.25% round trip, the hurdle is 0.5%, which is a forecast gap of about 0.017 in rank. Nobody has seen how widely the real forecasts spread, so how often this rule blocks a sale is unknown.
5. **The 42-day backstop (as ruled by the testing lead, 2026-12-04, about 3:30 PM Central).** At the second rebalance after the buy decision (42 trading days), the holding is sold whatever its rank. It is not bought back that same day, and it can be bought again at the next rebalance if it is in the top 20 then. In settings terms: `hold_days: 42` with `extend_if_high: false`, the same as test 40's book.
   **Why this reading, from text written before test 41's result:** idea R5-2 says "hold_rank band + max hold ~2x horizon"; the experiment template for this exit design sets `extend_if_high: false` with the comment "the band does the extending" (commit 03f3447, written before the result); and test 40's book, the one earlier book with this exit, ran with `hold_days: 42` and `extend_if_high: false` (`r6_2_composite.yaml`). The `extend_if_high` default that is on belongs to the older conviction-score books, not to this design. The G4 expectation written above (holds of 30 to 40 days, six to eight turns a year) also fits this reading.
   **What this replaces:** for about ten minutes this item said a 42-day-old holding would be kept if it still ranked in the top 20. Research flagged that as the more favourable reading, confirmed after seeing G1, and asked the testing lead to rule. The ruling is the stricter reading, and research accepts it; the claim that test 40's book ran with the time limit skipped for high scores was wrong. No real-data run happened under the earlier wording. Keeping a still-top-20 holding past 42 days would be a new exit design with its own idea row and its own test after this one; it is not part of G4.
   **Note on the cost rule (item 3), same ruling:** frozen as development wrote it. The slope in item 4 treats the forecast as perfectly calibrated (a forecast gap of 0.017 is taken to mean a real gap of 0.017 in rank). Real forecasts are usually a little over-confident, so the rule will let through some swaps that do not quite pay for themselves. That is accepted and not tuned. The testing lead's earlier remark to development that the rule needed a rank gap of about half the scale was withdrawn as an arithmetic slip. The report counts exits by reason.
6. **Report.** The three drop conditions (after costs against the universe over the whole period and after 2015; costs as a share of the gross gain), plus SPY, each of the four books, turnover, beta, up-market and down-market months, average holding time, average invested share, and exits by reason.

### Delay check, read 2026-12-04 (about 3:25 PM Central)

Derek ran the delay check on real data: the same model with every input read one trading day late. It is a bug check, not a test, and nothing was logged.

- **Result:** +0.35% per 21 days, SE 0.09%, t 3.79 over 154 periods (the tested model: +0.39%, t 4.26). After 2015: +0.31%. 11 of 13 years positive (2018 −0.10%, 2022 −0.32%).
- **Against the rule written beforehand** (testing/LEDGER.md: below +0.19% suspends the pass): it is above the line, so the pass stands, no stronger than before. The testing lead gives the official reading.
- **What it means in plain words:** losing a day cost about a tenth of the gain. That is what slow inputs (quarterly financials, insider windows of 21 and 63 days) should lose. An input that peeked at the future would have lost nearly everything. It does not prove there is no leak; it removes the most common kind.
- **What it does not change:** the tested model is still the model. The delayed version is not a second model and is not used for G4.

### How many stocks the book holds: expectation for each choice, written before Derek picks (2026-12-04, about 3:45 PM Central)

> **Superseded 2026-12-04, about 3:35 PM Central.** Derek redesigned the book before it was ever run. This section is kept as the record of what was written; the design and expectation that count are in "G4 as redesigned by Derek" at the end of this file.

Derek said he never required 20 holdings; 20 was the old paper account's default. The testing lead ruled that the count may be changed now, because no book result exists, and put the choice to Derek (50, 30 or 20). Conditions from that ruling: one count only, fixed before the build is frozen; the hold band stays three times the count (60, 90 or 150); no run at two counts and no table of results by count; everything else in the design above is unchanged. Wherever this plan says "top 20" and "top 60", read the chosen count and three times it.

Research sees no reason in anything written before the result why the count has to be 20. The plan said 20 only because the account had 20 slots. More holdings sit closer to what test 41 actually measured, which was the top fifth (about 290 stocks at a time).

The expectation for each count, so that whichever Derek picks, the number was written before the run:

| Holdings | Before costs, against the universe | After costs, against the universe | Against SPY, after costs | Drift from luck alone (testing lead's figures) | t if the expectation is exactly right |
| --- | --- | --- | --- | --- | --- |
| 20 | 5% to 6% a year | about +3% (range +1% to +5%) | about level (−2% to +2%) | about 8.4% a year | about 1.3 |
| 30 | 5% to 5.75% | about +2.75% (range +1% to +4.5%) | about level (−2% to +2%) | about 7.2% | about 1.4 |
| 50 | 4.75% to 5.5% | about +2.5% (range +1% to +4%) | about level (−2% to +1.5%) | about 5.9% | about 1.5 |

- **Why the expected gain shrinks a little with more names:** the first expectation assumed the very top of the ranking does a little better than the top fifth as a whole. With 50 names less of that extra is kept. How much extra the very top really earns is not known; test 41 did not measure it.
- **Costs** are a share of what is traded, so they are about the same at any count: 6 to 8 turns a year at 0.25%, about 1.5% to 2% a year.
- **What more names buy:** a steadier result. The chance that a book with a real +2.5% to +3% edge still trips drop rule 1 by bad luck over 13 years is roughly 10% at 20 names and 7% at 50.
- **The price:** more orders at each rebalance and smaller positions. On the paper account that is about $7,700 a position at 50 names; on a first real slice of 10% of capital it would be about $770.
- **Unchanged:** the three drop rules, beta of 1.0 to 1.1, holding time of 30 to 40 trading days, a Sharpe 0.1 to 0.3 below SPY's (the gap should be at the small end with 50 names), and the reading that G4 shows economics and proves nothing.

### G4 as redesigned by Derek, before any book result (2026-12-04, about 3:35 PM Central)

**What happened.** Before any book had been run, Derek changed the design himself (his messages and his choice on the testing lead's card, "Score bar: 0 to 50 stocks"). His reasons are his own and are not results: he wants the number of holdings to float with how many stocks score well ("one month 10, another 40"), and he wants fewer trades. The testing lead ruled the change is allowed because no book result exists. This replaces the top-20, top-60, 42-day design and the 20/30/50 table above. Those were never run and will not be. Research has seen test 41 and the delay check, and nothing of any book.

**The one design for test 43:**

1. **Days and models.** A 21-trading-day cycle. Four books starting 0, 5, 10 and 16 days into it, read as one entry. Forecasts come from test 41's yearly models, unchanged, on test 41's rows.
2. **Buy bar.** One number per test year, fixed before the year starts: the 98th percentile of that year's model's forecasts on its own training rows. At each check, every stock whose forecast is at or above the bar is bought if a slot is free, highest forecast first. At most 50 holdings. No minimum; the book can hold nothing.
3. **Size.** Each holding is 2% of the book (one fiftieth), with no volatility scaling. Money not in stocks sits in SPY, as in the three-bucket plan.
4. **Hold and sell (wording as ruled by the testing lead, 2026-12-04, about 3:40 PM Central, before any run).** At each check a holding is kept if it is in the top fifth of its own volatility-by-sector bucket that day (the group test 41's verdict measured), or if its forecast still clears that year's buy bar. It is sold when both fail, which includes a stock that is no longer ranked at all, or at the time limit. The time limit is the 13th check after the buy decision (273 trading days, about 13 months), so a holding in a taxable account is never forced out a few days short of a year. A holding inside the band is never swapped for a better candidate. There is no cost-swap rule and no calibration slope any more. (Research's first wording said the top fifth of the whole ranked group and 252 days; the testing lead corrected the first to the group that was actually tested and took the tax point on the second. Both changes were made with no result in hand.)
5. **Other rules.** The avoid list blocks buys only. No stop. The sector cap (30% of the book) and the leveraged-fund cap stay as standard. The market brake is left out (research's suggestion, agreed by the testing lead): it halves new positions on stressed days, which contradicts "2% each", the money it holds back would sit in SPY anyway, and it mixes a market-timing effect into a test of stock selection.
6. **Count check first.** One free run on real data that prints counts only and no returns: names clearing the bar at each check, holdings, trades per month, how long names stay in the band. The testing lead's reset rule, exact and written beforehand: if at the 98th percentile the median number of holdings is under 10, or the cap of 50 binds at more than half the checks, the bar becomes whichever of the 95th, 96th, 97th, 98th, 99th or 99.5th percentile gives median holdings closest to 25 (ties go to the higher bar). Otherwise 98 stays. Done once, then frozen.
7. **Report.** After costs, for the four books together and each alone: the book against SPY; the book against its matched blend (below); the stock part alone against the equal-weight universe; costs as a share of the gain before costs; turnover; beta; up-market and down-market months; average holding time; average share in stocks; number of holdings over time; exits by reason.

**Two things Derek should know about this design, in plain words:**

- The model ranks stocks against each other on the same day. A high score means "likely to beat similar stocks", not "the market looks good". So the count will float with how strongly the model separates stocks that day, not with the market outlook. A month with 40 names is not a safer month than one with 10.
- The bar is set on the rows the model was trained on, where its forecasts spread wider than on new data. So fewer than 2% of stocks will usually clear it. Two percent of about 1,470 ranked stocks is about 29; expect fewer. The count check exists to catch this before any return is seen.

**The matched blend.** Because the book is partly SPY, it needs a yardstick with the same mix. Each day: the share of the book in stocks times the equal-weight universe's return, plus the rest times SPY's return. The book minus this blend is what stock selection added after costs, and nothing else. It also takes out any luck from when the book happened to hold more or fewer stocks. That timing effect is reported separately as description (the matched blend against a blend held at the average share).

**Expectation, written before the count check and before any return:**

- **The stock part, per dollar in stocks, against the equal-weight universe after costs: about +3.5% a year (range +1.5% to +5.5%).** Reasoning: a holding is, for most of its life, an ordinary member of the top fifth, and test 41 measured the top fifth at +0.39% a period, about 4.7% a year before costs; entering at the very top may add a little (call it 4.7% to 5.5%). I expect names to stay in the top fifth for 60 to 90 trading days, so 3 to 4 turns a year at 0.25%, about 0.75% to 1% a year in costs.
- **The whole book against its matched blend:** the stock-part figure times the average share in stocks. At half in stocks (about 25 names), about +1.75% a year (range +0.75% to +2.75%).
- **The whole book against SPY:** about level. At half in stocks, within about 1% a year either way. Beta 1.0 to 1.05, a Sharpe within 0.15 of SPY's, most of the difference in up markets.
- **Holding time and share in stocks are guesses.** The count check shows both before any return is seen. The formula is fixed now: stock-part expectation = 4.7% to 5.5%, less turns per year times 0.25%; whole-book expectation = that times the average share in stocks. After the count check, research writes the numbers the formula gives, and nothing else changes.
- **Size of the evidence:** about 25 names drift about 7% to 8% a year from the universe by luck. Over 13 years a true +3.5% on the stock part gives a t of about 1.6. This shows the economics. It proves nothing.

**What would make me drop this book** (the model's pass would stand; a different book would be a new test written up beforehand, not a variant):

1. The four books together, after costs, do not beat the matched blend over the whole period.
2. The same measure is zero or less after 2015.
3. Costs take more than half of the gain before costs (the gain measured against the matched blend).

With a true edge of the size expected, rule 1 would still trip by bad luck about 1 time in 18.

**SPY, as before:** if the whole book trails buy-and-hold SPY after costs by any amount, it is not recommended as a stand-alone book (ledger rule 6), and whether it enters as a capped slice is decided by the R14 rule. A book that is partly SPY trails SPY by less, but it trails exactly when its stock part trails, so the line is no easier to cross.

**Not changed by the redesign:** the model, the forward paper record's rules (it now runs this book), and the three-bucket ladder. One consequence for the ladder: a 10% slice in this book is partly SPY, so the money actually in picked stocks is smaller than the slice.

**The time limit and tax:** research pointed out that 252 trading days is almost exactly one calendar year, and a taxable US account needs more than a year for the lower long-term rate. The testing lead moved the limit to the 13th check (273 trading days) for that reason. It should rarely bind either way, and the expectation above does not change. The keep rule's wording change (bucket top fifth, or still above the bar) does not change the expectation either: the two groups are nearly the same stocks.

**Does the very top earn more than the top fifth? Expectation written before the run (2026-12-04, about 3:40 PM Central).** Derek's view is that the best-scored companies outperform. The testing lead declined a separate look before the test, because it would preview the book. Instead the one logged book run also prints, as description only, the test-41-style measure for the names at or above the buy bar beside the whole top fifth, and their difference period by period with its SE. No design choice follows from it.

- **What I expect:** a small extra, about +0.1% a period (anywhere from −0.2% to +0.4%). If the gain rose in a straight line with rank, the top 2% would earn about +0.09% a period more than the top fifth (testing lead's arithmetic). It could also be lower: the most extreme scores from this kind of model often land on unusual, jumpy stocks, where it is least reliable.
- **What it can show:** very little. The top-2% group is about 30 names, so its SE is about 0.17% a period, and any difference under about 0.35% will read "not shown". I expect it to read "not shown".
- **What that means for the book:** the expectation above already assumes the average holding earns about the top-fifth figure, because a stock is at the top 2% only when bought and can drift anywhere in the top fifth while held. The book does not depend on the very top being better.

**How two of the measures are read (2026-12-04, about 4:10 PM Central, before the count check came back and before any return).**

- **"The stock part against the universe"** counts the universe only on days the book has money in stocks, and is stated per year invested, so stretches when the book holds nothing do not distort it (testing lead's reporting fix). The +3.5% a year expectation is read on that measure. This is what "per dollar in stocks" meant.
- **Drop rule 3 (costs take more than half of the gain)** is read on the whole book, as written above: one minus (the book after costs, less the matched blend) divided by (the book before costs, less the matched blend). Costs include the small cost of moving spare money in and out of SPY, because that is a real cost of this design. The testing lead proposed reading it on the stock part alone, which leaves the SPY costs out; that version is a little easier to pass, so research keeps the written one and the stock-part version can be shown beside it as description.

**Correction to the clock times in this file (2026-12-04, 4:30 PM Central).** Several headings written this afternoon gave a time one hour too late ("4:35", "4:40" and "5:10 PM" should have read 3:35, 3:40 and 4:10 PM Central). They are corrected above. The order of events is not affected, and the commit times in git are the record: the redesigned book was committed at 3:34 PM, the top-2% expectation at 3:35 PM, the rulings at 3:36 PM, the reading of the two measures at 4:09 PM, and the count check came back at about 4:26 PM.

### Expectation with the counts filled in (2026-12-04, 4:30 PM Central, after the count check and before any return)

The count check printed counts only. The buy bar stayed at the 98th percentile by the written rule and is frozen. Nothing in the design changes. What the counts were (testing lead's figures, ledger PR 25):

- Median holdings 27 (yearly medians from 15 to 50; at the cap of 50 for much of 2012 and 2022). So about 55% of the book in stocks in a typical period.
- About 10 buys and 10 sells at each 21-day check for one book. That is about 4.4 turns a year for each dollar in stocks.
- Why holdings left: 4,601 fell out of the keep band (half of them within 42 trading days of the buy decision), 1,220 were no longer ranked (half within 21 days), 132 stopped trading, 83 reached the 273-day limit.
- A stock in its bucket's top fifth is still there 47% of the time one check later, 37% after three checks, 24% after thirteen.

**Where my guesses were wrong.** I guessed names would stay 60 to 90 trading days and the book would turn over 3 to 4 times a year. The typical stay is about 42 days and the turnover is about 4.4. This is not a long-hold book. It trades less than the old top-20 design was expected to (6 to 8 turns) but not by a wide margin.

**The numbers the fixed formula gives, and nothing else changed:**

- Costs: 4.4 turns at 0.25% is about 1.1% a year on the stock part (my guess had been 0.75% to 1%).
- **Stock part against the universe, after costs:** 4.7% to 5.5% less 1.1% is **3.6% to 4.4% a year**. The headline written beforehand, about +3.5%, was already a little under the formula and stays where it is; I am not raising it. The wide range (+1.5% to +5.5%) stays.
- **Whole book against its matched blend:** that times 55%, so about **+1.9% a year** on the +3.5% headline (the formula's own range gives +2.0% to +2.4%; the wide range is +0.8% to +3.0%).
- **Cost rule (rule 3):** on these counts I expect costs to take roughly a fifth to a quarter of the gain before costs, well under the half that would drop the book.
- **Against SPY:** unchanged, about level, within about 1% a year either way.
- **Size of the evidence:** about 27 names; a true +3.5% on the stock part gives a t of about 1.7 over 13 years. Still economics, not proof.

**Why the faster turnover does not change the before-cost figure.** At every check, every holding that is kept is in its bucket's top fifth at that moment (or still above the bar), and test 41 measured exactly that: how the top fifth on a given day does over the next 21 days. So the expected gain before costs does not depend on how long names stay. Only the cost line moves.

**What Derek should know.** He asked to trade less. This design does about 10 buys and 10 sells every 21 trading days, and a typical holding lasts about two months. One in five exits happens only because the stock dropped out of the ranked group (usually by falling below the trading-volume line), not because its score fell. A slower book, for example one that keeps a name until it falls well out of the top fifth, would be a new design with its own test, written up after this one has been read. It is not allowed as a change now.

### Test 43 read against what was written (2026-12-04, about 5:05 PM Central)

One logged run by Derek, 2012-01-03 to 2024-11-01, four start days, after costs. The testing lead's verdict is in testing/LEDGER.md; this is research's reading against its own written expectation.

| Measure | Written beforehand | Result |
| --- | --- | --- |
| Stock part against the equal-weight universe, after costs | about +3.5% a year (formula +3.6% to +4.4%; wide range +1.5% to +5.5%) | **+4.29%** (4 of 4 start days; +3.41% after 2015) |
| Whole book against its matched blend, after costs | about +1.9% a year (wide range +0.8% to +3.0%) | **+2.51%** (4 of 4; +2.28% after 2015) |
| Costs as a share of the gain before costs | a fifth to a quarter | 17% |
| Whole book against SPY | about level, within 1% a year | **-0.41%** (14.06% against 14.47%; ahead on 1 of 4 start days) |
| Sharpe against SPY's | within 0.15 | 0.71 against 0.90, so 0.19 lower: **outside what I wrote** |
| Beta | 1.0 to 1.05 | 1.09 to the universe: a little outside |
| Names over the bar against the top fifth | +0.1% a period, "not shown" | +0.10% (SE 0.27%), not shown |

- **Drop rules: none tripped.** The book beat its matched blend over the whole period and after 2015, and costs took 17% of the gain.
- **SPY line: tripped.** The book trailed buy-and-hold SPY after costs, so by the ledger's rule 6 it is not recommended as a stand-alone book, and under the three-bucket plan it earns no first rung. The systematic bucket stays at 0%, all in SPY.
- **Why it trailed.** The average stock in the universe earned 8.0% a year over these years and SPY earned 14.5%, because a handful of very large companies led the market. Picks that beat the average stock by about 4 points a year end up level with SPY.

**Three things research did not expect or did not say clearly enough, stated now:**

1. **The picks are riskier than the stocks they are compared with.** Against the universe the stock part was +34 points in 2020, -19 points in 2022 and -7 points in 2018. The book fell 31% in 2022 against SPY's 18%, and it was fullest (50 holdings) that year. The matched blend does not adjust for this extra risk. The model was tested against similar stocks inside volatility-and-sector groups; the book does not hold its picks in that balanced way, so it carries a tilt that test 41 had taken out.
2. **Part of the +4.29% is the pool, not the picks.** The report's line "every ranked name, equal weight" earned 10.5% a year before costs, against 8.0% for the equal-weight universe the drop rules used. The stocks the model is allowed to pick from (the more heavily traded, SEC-matched half) did 2.5 points a year better than the whole universe on their own. Against its own pool the stock part earned about +2.4% a year before costs (12.95% against 10.51%), so roughly +1.8% after costs. My drop rules named the equal-weight universe as the yardstick, and they stand as written, but the fairer reading of what picking added is about 2 points a year, not 4.
3. **The Sharpe gap was wider than I wrote** (0.19 against "within 0.15").

**What does not change:** the model's pass (test 41) stands. No variant of this book is run. Any new use of the edge, for example in a pool of large companies, is a new design with its own expectation, drop rules and counted test, and it would be partly a reaction to the numbers above (the size gap and 2022), which research has now seen. The forward paper record can start; it costs no test.

### Forward paper record: the rules it is built to (testing lead, copied here 2026-12-04, 9:27 PM Central)

The purpose and the flags written earlier in this file are unchanged: looks only at 12, 24 and 36 periods; flagged below -0.25%, -0.05% and 0.00%; the record can catch a model that has stopped working and cannot re-prove the edge. Added by the testing lead, and accepted by research:

- **The model** is the yearly walk-forward carried on: trained through the prior year-end and refitted each January. That means the live model has been trained on returns from the holdout period (December 2024 on). Research does not object, on two conditions that keep the holdout clean: nothing from before the record's start is printed (no fit statistics, input rankings or forecasts for holdout dates), and the single holdout look, when it comes, uses for each holdout year only the model trained on data before that year, as the walk-forward always has.
- **Forecasts are saved the night of the decision** in dated files pushed to the repo, and the measure is computed from those files only. Up to 5 trading days late is allowed; later than that is a skipped period. If an input is stale that night, the period is marked that night.
- **The R23-1 measure** (top 100 of the 500 most-traded companies against that pool) sits beside it with its own -0.40% flag at 12 periods. Not being flagged is not a pass.
- **The test-43 book is not run live now.** It can be rebuilt later from the saved forecasts. This replaces the earlier line in this file that said the record runs "the same book rule as G4". Nothing is lost: the saved forecasts are enough to reconstruct the book exactly.

### Forward paper record: keeping the live inputs as fresh as the tested ones (2026-12-04, 9:32 PM Central, before the record is built)

Development found that, as the code stood, the live model would have run on out-of-date inputs. In the test the model knew every insider filing up to the day before. Live, the insider data came only from the SEC's quarterly tables, which arrive weeks to months late, so the model would have seen no insider buying for the last two to four months. Company announcements (8-K filings) and financial statements were also refreshed only by hand. Prices were already fetched nightly. A record run that way would have tested a weaker model than the one that passed, and a poor record would have said nothing about the edge.

The testing lead's rulings, accepted by research. This is the same information delivered sooner, not a new input, but it is a new source, so it is written here:

1. **Insider filings:** the quarterly tables as now, plus the nightly filing files for the days after the last table, read by the same rules as the tested inputs. A one-time fill covers the gap.
2. **Announcements and financial statements** are refreshed on each decision night before the forecasts are made.
3. **Each decision file records every input family's latest date** after the refresh. A family more than 5 trading days behind marks the period "inputs stale".
4. **An agreement check before the start, with no returns in it:** over a stretch that both insider sources cover (at least one full quarter), at least 95 in 100 of the tables' purchases must also be in the nightly files with the same company, insider, date and size; the nightly files may hold no more than 5 in 100 that the tables lack; and the share of stock-days where the model's insider inputs differ is printed. A miss goes to the testing lead.
5. **The first decision day** is the first trading day after the fill, the check and one refresh have run on Derek's machine.

**Stale nights (testing lead's ruling, which replaces a reading rule research first wrote here):** on a stale night no forecasts are made at all. The file is a marker with the reason and each family's latest date. The command retries inside the 5-day window, and a forecast made then carries its real day. If the window closes still stale, the period is skipped and counted as "stale". The mark is made on the decision night, before any outcome exists, so no period is ever dropped after it has been seen. The scheduled looks are read on every period that has forecasts, with the counts of stale and skipped periods shown beside them.
