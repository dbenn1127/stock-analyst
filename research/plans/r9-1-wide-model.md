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
