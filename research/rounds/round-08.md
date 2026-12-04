# Round 8: Price and volume are exhausted here. Test information that isn't in prices, one detectable component at a time

Date: 2026-12-04. Triggered by test 40: the R6-2 price-and-volume composite was killed. Style-neutral top quintile −0.03% per 21 days, SE 0.10%, t = −0.29; the 90% range (−0.20% to +0.13%) excludes the pre-registered +0.25%. Together with tests 36 (screens), 39 (R1-1) and 40, that's consistent with round 2's headline: in non-microcap US stocks after 2005, published price patterns earn about nothing ([Chen & Welch 2026](https://arxiv.org/abs/2607.06502)).

**Rule from now on:** no more price-only composites unless there's a specific, written reason the last one missed. Each new component carries its own pre-registered neutral spread and expected t, and is spent only at expected t ≥ 2.5.

## SE assumptions

- Single non-momentum signals ran at 0.06–0.12% per 21 days at quintile level (round 6 calibration).
- Event signals cover fewer names, so their SE comes from the random-portfolio floor scaled by name count: about 0.04% × √(400 ÷ names).
- XBRL data starts in 2009–2011 (phased in by company size), so its sample is about 170 periods, not 202.

## Components, ranked by expected t

| ID | Component | Data | Expected neutral spread per 21d | Assumed SE | Expected t | Spend? |
|---|---|---|---|---|---|---|
| R8-1 | Insider purchase clusters | SEC Form 4 (free) | +0.30% | 0.09% (about 75 names a month) | 3.3 | **Yes, first** |
| R7-3 | Monthly "pure news" summaries | EODHD news (in plan), if the archive is deep | +0.30% | 0.08% | 3.7 | **Yes, if R7-1 passes** |
| R7-2 | Simple news count and tone | EODHD news | +0.08% | 0.07% | 1.1 | No: not detectable alone |
| R8-2 | XBRL gross profitability / accruals | SEC XBRL (free) | +0.10% | 0.09% | 1.1 | No: not detectable alone |
| R4-1 | 8-K "news happened" flag | SEC (built) | (conditioning only) | | | Not a buy signal; supports R8-1 and R7-3 |

### R8-1. Insider purchase clusters (test 41 candidate)

**Signal:** on each rebalance date, a stock qualifies if two or more distinct insiders (officers or directors, not 10% owners) made open-market purchases (Form 4 transaction code P) within the last 21 trading days. Date each one by its **filing date**; a filing accepted after 4 pm counts the next day.
- Exclude "routine" insiders: anyone who bought in the same calendar month in each of the prior 3 years (Cohen, Malloy & Pomorski 2012).
- Exclude purchases under $10,000.

**Test unit:** qualifying names minus their volatility × sector bucket average, per non-overlapping 21-day period, liquid half. Any period with fewer than 15 qualifying names counts as zero exposure, and that share of periods is reported.

**Written down:**
- Expected spread: +0.30% per 21 days, expected t ≈ 3.3.
- Basis: large-firm purchase evidence of +0.44% to +1.16% a month (1986–2017, [Biggerstaff, Cicero & Wintoki 2020](https://mbwintoki.github.io/files/21_JCF_2020_Wintoki.pdf)), halved for decay, with clusters assumed at the upper end.
- Main risk: the 2020–2025 vendor study's weak one-month number (0.12%) and its placebo result (round 4).

**Kill if:** the spread is ≤ 0, or ≤ 0 after 2015.
**Inconclusive if:** the 90% range includes both 0 and +0.30%.

**Data:** SEC Insider Transactions Data Sets (quarterly tables) where they reach back far enough, otherwise Form 4 XML from 2003. Build an SE-only check first: the number of qualifying names per period and the SE, with the mean hidden.

### R7-3. Monthly pure-news summaries (gated on R7-1)

**Signal:**
- Summarize each stock's last 21 days of EODHD articles with a sentence-embedding model.
- Remove the part explained by the stock's known characteristics: regress the embedding-based score on volatility, momentum, size proxy and sector each month and keep the residual (Didisheim et al.'s "pure news").
- Predict the next 21-day neutral return with a ridge model trained only on earlier years (walk-forward).

**Test unit:** the neutral top-quintile spread.

**Written down:**
- Expected spread: +0.30% per 21 days, expected t ≈ 3.7.
- Basis: their large-stock long-short Sharpe of 1.4, about 1.2% a month long-short at 10% volatility, halved for decay and halved again for long-only. Our news source is thinner than Reuters, which is a further risk.

**Kill if:** the spread is ≤ 0, or ≤ 0 after 2015.

**Gate:** R7-1 must show articles in at least 80% of liquid-half ticker-months from 2012 on, including delisted names. Otherwise park it.

**Cost to build:** embeddings for perhaps 5–10 million articles. A small open model on CPU is slow (days). This needs a build plan before it's committed to.

### Not spent alone

- **R7-2 simple news tone** and **R8-2 XBRL quality:** expected t near 1. They're kept as features for R7-3's model and for a later non-price composite, which would only be built if R8-1 or R7-3 passes, so it has a real signal to add to.
- **8-K flag:** used inside R8-1 (an insider buy after an 8-K is a different event from one before) and R7-3, not tested on its own.

## Order

1. R7-1 news depth probe (free, diagnostic).
2. R8-1 insider data build, then SE-only check, then test 41 if the SE is 0.12% or lower.
3. R7-3, if R7-1 passes the coverage gate and a build plan for the embeddings fits Derek's machine.
4. Only after a pass: a non-price composite (R8-1 + R7-3 + R7-2 + R8-2) as one frozen test.

## If both R8-1 and R7-3 fail

Then this system's honest conclusion is that a 20-stock long-only book on public daily data has no detectable edge after costs in liquid US stocks. The research would turn to lower-ambition goals that are still worth money: cheaper market exposure, tax-aware rebalancing, or risk control on Derek's real holdings.
