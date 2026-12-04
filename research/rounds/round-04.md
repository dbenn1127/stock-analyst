# Round 4: Filings and short-sale data are worth building, but as filters, not as engines

Date: 2026-12-04. Topic: information beyond price and volume, with post-2010 evidence in liquid US stocks. This was requested by the testing lead after combo_v1 failed (R0-1). Papers reviewed: 7 new (see `research/papers.csv`, round 4).

## Headline

Some free data does carry information that prices don't, and the evidence still holds after 2010: insider purchases, daily short-sale volume, and 8-K filing dates. But every one of them gets weaker in the largest stocks, and none of them on its own beats a 20 bp round trip over 10 days. Their best use is the one round 1 found for the lottery veto: **refuse bad buys and sharpen the reversal signal**. They add no extra trades, and their information is different from the price and volume features that have failed so far. Expected gains are small: 0.03–0.10% per 10-day trade each.

## Evidence

**Insider purchases still predict returns, but slowly and mostly in smaller stocks.** Over 1986–2017, months with isolated insider purchases were followed by +1.19% to +1.43% abnormal returns, and the end of a run of purchases by +1.59% to +1.87%. In large firms these fell to +0.44% (isolated) and +1.16% (end of a run), equal-weighted ([Biggerstaff, Cicero & Wintoki 2020](https://mbwintoki.github.io/files/21_JCF_2020_Wintoki.pdf), peer-reviewed). A 2020–2025 study of 47,458 purchases by a data vendor, not peer-reviewed, found a median abnormal return of only 0.12% after one month (t = 1.47), rising to 2.56% after a year, and its placebo test (the same stocks at a random date) showed no clear timing premium ([Equibles 2026](https://equibles.com/research/what-happens-after-an-insider-buys-evidence-from-47-458-open-market-purchases)). Together: the signal is real but slow (months, not days) and recent short-horizon evidence is weak. This lowers R2-2's evidence score from 3 to 2 and its expected 10-day return from 0.20% to 0.08%.

**Daily short-sale volume still helps, except in the biggest stocks.** Over 2010–2022, stocks whose lowest daily short-volume ratios stayed lowest beat those with the highest by 0.468% a month value-weighted; the effect faded after about three months and **was insignificant in the largest 20% of firms** (Zhu, summarized by [Swedroe, IBKR Campus 2024](https://ibkrcampus.com/campus/ibkr-quant-news/when-shorts-dont-short/), not peer-reviewed). Round 2's source found the effect in large stocks at 1.3–2.2 bps a day over 2010–2015 ([Wang, Yan & Zheng 2020](https://www.lehigh.edu/~xuy219/research/Short_Final_Version.pdf)). Retail short selling predicted −0.68% risk-adjusted over trading days 2–20, but only with proprietary 2003–2007 data ([Kelley & Tetlock 2017](https://business.columbia.edu/sites/default/files-efs/pubfiles/6123/Kelley_Tetlock_Retail_Short_Selling.pdf)), so it can't be reproduced here.

**8-K filings don't produce a drift to trade, but they mark "news".** Companies must file a Form 8-K within four business days of a material event. 8-Ks filed on their own were followed by essentially zero abnormal return over 30–90 days in 2005–2006 (−0.02% at 30 days) ([Lerman & Livnat 2008](https://archive.nyu.edu/bitstream/2451/27579/2/SSRN-id1126816.pdf)). Across 114,468 single-item 8-Ks in Russell 3000 stocks over 2010–2018, drift after filing was small, and moves driven by retail attention partly reversed within about four trading days ([Ben-Rephael, Da, Easton & Israelsen 2021](https://academicweb.nd.edu/~zda/8k.pdf), working paper). That is exactly what R1-1 needs: round 1 found that reversal pays on drops *without* news (51 bps a month for stocks without earnings news against 6 bps for those with it). An 8-K date is a direct, free "news happened" flag. It replaces the volume-and-gap guess R1-1 uses now.

**Retail order flow has faded.** The best-known public measure of retail buying (signed off-exchange trades with sub-penny price improvement) predicted returns over about 4 weeks in 2016–2021, about half as strongly as in 2010–2015, and no longer predicts large-cap returns or makes money long-short ([Ardia, Aymard & Cenesizoglu 2024](https://arxiv.org/abs/2403.17095), preprint). It also needs trade-level data we don't have. Dropped.

## Ideas, ranked

| ID | Idea | Score | Data | Expected per 10-day trade | Use |
|---|---|---|---|---|---|
| R4-1 | 8-K news flag for quiet reversal | 73 | SEC EDGAR index (free; filing dates only) | +0.05% added to R1-1 | Filter |
| R2-4 | FINRA short-volume veto (updated) | 61 | FINRA daily files (free) | +0.04% from avoided names | Veto |
| R2-2 | Insider purchase clusters (downgraded) | 60 | SEC insider data (free) | +0.08% on event days only | Feature / tie-breaker |
| R4-X1 | Retail order imbalance | dropped | TAQ (paid) | | |

### R4-1. Use 8-K filing dates as the "news" flag in quiet reversal

**Why first:** of the three, it's the cheapest to build and it plugs straight into the idea already being built (R1-1). The data is only filing dates and item numbers from EDGAR's daily or quarterly index files. No document parsing is needed.

**Rule:** a stock with an 8-K filed in the reversal window (the last 5 trading days), or within one day before it, is treated as "news" and excluded from R1-1 buys. Item 2.02 (earnings results) counts too, which also gives R1-1 an earnings flag without paying for an earnings calendar (round 1's R1-5).

**Knowable date:** the filing's acceptance time. If it's after 4 pm, it belongs to the next trading day.

**Test:** R1-1 with the current volume-and-gap news proxy vs R1-1 with the 8-K flag vs both together. That's 2 trials (the baseline is R1-1's own trial).

**Written down before testing:** +0.05% per trade net over R1-1, and the stocks it excludes underperform the ones it keeps by at least 0.2% over 10 days.

**Kill if:** the excluded group does no worse than the kept group, after 2010, in the top two liquidity thirds.

### R2-4 (updated). FINRA short-volume veto

**Rule:** for each stock, take the 5-day average short-volume ratio from FINRA's daily files. Veto a buy if it's in the universe's top 10% that day.

**Knowable date:** FINRA posts each day's file that evening, so use day t's file for decisions at t's close only if it's posted before the brief runs. Otherwise lag it one day.

**Test:** the system with the lottery veto vs the lottery veto plus short-volume veto (1 trial). Report results by liquidity third, because the effect fades in the largest stocks.

**Written down before testing:** vetoed names trail the universe by at least 0.25% over 10 days, and the system gains +0.04% per trade.

**Kill if:** vetoed names don't trail by at least a round trip (0.20%) after 2015 in the top two liquidity thirds.

**Caveat:** FINRA's files cover only short sales reported to FINRA (off-exchange and some exchange volume), and much of that is market makers hedging rather than bearish bets. The ratio is a noisy proxy.

### R2-2 (downgraded). Insider purchase clusters

**Change:** evidence 3 → 2, expected 0.20% → 0.08% per 10 days, used as a feature or tie-breaker rather than a strategy. It now ranks behind R4-1 and R2-4.

**Build note:** the SEC publishes structured quarterly "Insider Transactions Data Sets" (Forms 3, 4 and 5 as tables), which should avoid parsing hundreds of thousands of XML files. Check the coverage start year before building; older years may need the XML route.

**Test when built:** stocks with two or more distinct insiders making open-market purchases (code P) within 10 trading days, dated by the last filing date. Measure their 10- and 21-day excess return after 2010, by liquidity third.

**Kill if:** the 21-day excess return isn't positive after 2010 in the top two liquidity thirds.

## Order of work (rounds 1–4 combined)

1. Round 3's swap check and decay curve (diagnostics, no trials).
2. R1-1 rules version (being built), then R4-1 added to it.
3. R3-1 rank band (the biggest cost leak).
4. R1-2 lottery veto, then R2-4 short-volume veto on top.
5. R3-4 stop variants.
6. R2-1 volume shock folded into the R1-1 model; R1-4 smooth winners.
7. R2-2 insider clusters when the data is in.

## Queue for round 5

- Analyst-free fundamentals from SEC XBRL (free): quality and accruals as *vetoes* for 10-day buys, with post-2010 large-cap evidence.
- Options-implied signals: check whether EODHD's options data goes back far enough to test; if not, park.
- Position count and sizing (10 vs 20 vs 30 names) and entry-order type: moved from round 3's queue.
- Lead-lag between related stocks (sector leaders to laggards) using data in hand.
