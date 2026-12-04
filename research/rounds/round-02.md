# Round 2: Stop mining published price patterns; look for under-used data

Date: 2026-12-04. Reviewers: Claude (scout, reader, skeptic roles). Papers reviewed: 11 (see `research/papers.csv`, round 2).
Builds on round 1 (`round-01.md`); it does not repeat it.

## The one finding that changes the plan

The strongest new evidence says published stock-return patterns have been close to useless for anyone not trading microcaps since 2005. Chen and Welch took about 200 published long-short anomalies and found a median return of 48 basis points (0.48%) a month in all stocks through 2005, 19 bps after 2005, and only **7 bps a month in non-microcap stocks after 2005**, which "modest allowances for luck or trading costs" erase ([Chen & Welch 2026](https://arxiv.org/abs/2607.06502)). An earlier study by Chen and Velikov reached the same place by a different road: 120 anomalies averaged 66 bps a month gross in their original papers, 38 bps after paying half the bid-ask spread, 13 bps after publication, 8 bps after publication and after 2005, and **4 bps (not distinguishable from zero) in the cost-optimized, size-weighted version** a real investor would use ([Chen & Velikov 2023](https://www.federalreserve.gov/econres/feds/files/2020039pap.pdf)). The signals themselves are real on paper: an open-source rebuild reproduced 158 of 161 clear predictors with t-stats above 1.96 ([Chen & Zimmermann 2021](https://www.federalreserve.gov/econres/feds/files/2021-037pap.pdf)). They just no longer pay in the stocks you can trade.

Your universe ($5+ price, $5M+ daily dollar volume, 2005 onwards) is exactly the "non-micro, post-2005" world those studies describe. So this round adopts three rules for all future rounds:

1. **A published price-or-volume pattern on its own starts with a low evidence score**, however strong its original t-stat. It earns a higher score only with post-2005 evidence in liquid stocks.
2. **Edges more likely come from three places:** conditioning and combining known effects (round 1's main point), data that is free but awkward to collect so fewer people use it, and cost control.
3. **Every idea's expected return is written down as a number before testing**, using the decay figures above as a haircut. That number goes in `ideas.csv` and is what the test result is judged against.

## Four new ideas, ranked

Scores use the rubric in `research/README.md` (0 to 100; round 1 ideas were re-scored on the same scale for comparison).

| ID | Idea | Score | New data | What the papers show | Biggest worry |
|---|---|---|---|---|---|
| R2-1 | High-volume return premium | 70 | None | Top-10%-volume days followed by 0.25–0.50% over 20 days in large NYSE stocks, 1963–1996 | Old sample; no post-2010 large-stock check |
| R2-2 | Insider purchase clusters (SEC Form 4) | 65 | Free (EDGAR) | Opportunistic insider trades 0.82%/month value-weighted, 1986–2007 | Monthly horizon; parsing effort |
| R2-4 | Short-volume veto (FINRA daily) | 61 | Free (FINRA) | Heavily shorted stocks trail by 1.3–2.2 bps/day in large stocks, 2010–2015 | Mostly a short-side signal; we can only avoid |
| R2-3 | Dividend-month premium | 58 | Probably in hand (EODHD dividends) | Predicted dividend months beat others by 0.53%/month, 1927–2009 | Monthly effect; thin modern evidence |

### R2-1. Buy calm stocks on unusually heavy volume

**In plain words:** when a stock trades much more than usual on a day its price barely moves, more people notice it, and new buyers tend to push it up over the next few weeks.

**Evidence.** Gervais, Kaniel and Mingelgrin defined a high-volume day as one in the top 10% of a stock's own 50-day window and found NYSE stocks rose afterwards: 0.50% over 20 days for large stocks and 0.94% for small ones on a zero-investment basis (0.25% and 0.47% by their stricter reference method), with t-stats around 3 or more, over 1963–1996, excluding stocks under $5 ([Gervais, Kaniel & Mingelgrin 2001](https://rodneywhitecenter.wharton.upenn.edu/wp-content/uploads/2014/04/9901.pdf)). They tested 1-, 10- and 20-day horizons, so this one was studied at your horizon directly. A 2022 working paper found the premium lives only in stocks where investors are *not* chasing a past run: 0.61% a month (t = 3.94) value-weighted for low-extrapolation stocks against 0.09% (t = 0.61) for the rest, 1965–2021 ([Wang 2022](https://acfr.aut.ac.nz/__data/assets/pdf_file/0018/712404/Huaixin-Wang.-2022.-The-Cross-Section-of-Extrapolative-Belief-and-the-High-Volume-Premium.-Working-paper.pdf)).

**Why it fits.** Long side, 10-day horizon, data in hand, and it is the mirror of round 1's Idea 1 (quiet reversal wants *normal* volume; this wants *abnormal* volume with a *calm* price). The two can be tested as one model with volume as the switch.

**Rules to test:** today's dollar volume in the top 10% of its 50-day window, sector-relative move under 1 ATR, and no top-20% 21-day run (the Wang condition).

**Expected return written down before testing:** 0.25% per 20 days gross in large stocks, halved for post-publication decay, so about **0.06% per 10 days**. That's below a 20 bp round trip, so it will probably only matter as a feature inside a combined model, not as a stand-alone strategy.

**Kill if:** the 10-day net excess is negative after 2010, or it exists only in the bottom dollar-volume third.

### R2-2. Follow clusters of insider purchases

**In plain words:** company officers and directors must report their own trades to the SEC within two business days (Form 4). Most insider trades are routine (same month every year) and say nothing. The unusual ones, especially several insiders buying in the same week, have historically been followed by gains.

**Evidence.** Cohen, Malloy and Pomorski split insiders into "routine" (who trade in the same calendar month year after year) and "opportunistic". Opportunistic trades earned about **0.82% a month** value-weighted while routine trades earned essentially zero, 1986–2007 ([Cohen, Malloy & Pomorski 2012](https://www.nber.org/papers/w16454)). A later study of 1986–2014 reportedly found purchases made within two days of another insider's purchase were followed by about 2.1% the next month, about 0.9 points more than lone purchases (Alldredge & Blank 2019, cited in [IBKR Campus](https://ibkrcampus.com/campus/traders-insight/securities/stocks/what-corporate-insider-buying-can-tell-investors-evidence-from-academic-research/); I could not read the paper itself, so treat the number as unverified).

**Why it fits.** Long side by nature (purchases), free data from EDGAR, which the project already calls for sector labels, and few retail systems parse it. It is also a different *kind* of information from prices, so it should combine well with everything else.

**Cost of building:** the biggest of this round. Form 4 has been machine-readable XML since mid-2003. A downloader needs: EDGAR's quarterly index files, one XML file per filing, open-market purchases only (transaction code "P"), the filing date as the knowable date (never the trade date), and a routine/opportunistic flag from each insider's past three years. Expect a few days of work and a one-time download of a few hundred thousand small files at the SEC's 10-requests-a-second limit.

**Expected return written down:** 0.82%/month halved for decay, so roughly 0.2% per 10 days, but only on the few days a name has a fresh cluster. It's an event signal, so it fills slots occasionally rather than every night.

**Kill if:** cluster purchases in the top two dollar-volume thirds don't beat the universe over 10 and 21 days after 2010.

### R2-4. Avoid stocks short sellers are piling into (FINRA daily short volume)

**In plain words:** FINRA publishes, free, each day's short-sale volume for every stock. When a big share of a stock's trading is short selling, professionals are betting against it, and they are usually right.

**Evidence.** Using FINRA's daily files for 2010–2015, Wang, Yan and Zheng sorted stocks on the prior 5-day short-volume ratio and found the most-shorted fifth trailed the least-shorted by 6.0% a year value-weighted (t = 4.03), and by 1.3–2.2 basis points a day among large stocks (about 0.13–0.22% per 10 days) ([Wang, Yan & Zheng 2020](https://www.lehigh.edu/~xuy219/research/Short_Final_Version.pdf)). An earlier study on 2005 SEC data found a similar daily effect but noted trading costs large enough to wipe out profits from trading it directly ([Diether, Lee & Werner 2009](https://www.cis.upenn.edu/~mkearns/finread/short_sellers_predict_returns.pdf)).

**Why it fits.** As a *veto* it costs nothing in trades (round 1's Idea 2 logic), and the files are free from 2009. It belongs inside `lottery_veto` as a second reason to refuse a buy.

**Caveat:** the FINRA files cover off-exchange (FINRA-reported) volume only, not all short selling, so the ratio is a proxy.

**Kill if:** vetoed names don't trail the universe by at least the cost of a round trip, after 2015, in the top two liquidity thirds.

### R2-3. Hold dividend payers in the months they're expected to pay

**In plain words:** stocks tend to rise in the weeks before a predictable dividend, probably because income-seeking investors buy ahead of it.

**Evidence.** Stocks in months when a dividend was predictable from their past schedule beat other stocks by 0.53% a month (the long side alone 0.41%), over 1927–2009 ([Hartzmark & Solomon 2013, via Alpha Architect](https://alphaarchitect.com/dividends-can-pay-without-paying/)). A German large-cap study (2003–2017) found 1.79% of extra return over the 45 days before the ex-date and said it held after the original paper was published ([Kreidl & Scholz 2021](https://link.springer.com/article/10.1057/s41260-021-00215-3)).

**Why it's last.** The modern US evidence I found is thin, and the effect is monthly. Its main use is probably as a feature (days to next expected ex-date), not a strategy. It's cheap to test if the EODHD dividend history is already stored with the prices.

## Dropped this round

| Idea | Why |
|---|---|
| Buying stocks added to the S&P 500 | The effect went from 7.59% in the 1990s to 0.80% (not significant) in 2010–2020, and about zero in 2020 without Tesla ([Greenwood & Sammon 2025](https://www.nber.org/system/files/working_papers/w30748/w30748.pdf)) |
| Chart patterns (head-and-shoulders, double bottoms, etc.) as trade signals | The classic study found patterns change the *distribution* of later returns in 1962–1996 data but reported no trading profits ([Lo, Mamaysky & Wang 2000](https://www.nber.org/system/files/working_papers/w7613/w7613.pdf)). Its useful lesson for price targets: set levels from what similar past setups actually did |
| Any single published anomaly, unconditioned | See the Chen & Welch finding above |

## How this changes the queue

Testing order across both rounds (status lives in `research/ideas.csv`):

1. Measure your real round-trip cost and add hysteresis (R1-3). Every result below depends on it.
2. Quiet reversal (R1-1) with the lottery veto (R1-2), first as simple rules, then as a model in the main backtest.
3. Fold the high-volume premium (R2-1) into the same model as a volume switch.
4. Add FINRA short volume to the veto (R2-4): a small downloader.
5. Smooth winners (R1-4).
6. Insider clusters (R2-2): the bigger build, worth it because it's a new kind of information.
7. Dividend months (R2-3) and earnings dates (R1-5) as features.

## Queue for round 3

Topics not yet reviewed, roughly in order of promise for your setup:

- **SEC 8-K text and filing timing** (free): do unscheduled 8-K filings mark "news" moves for Idea 1's news filter better than volume and gap proxies?
- **Retail order-flow measures** from public data (odd-lot and sub-penny trade proxies) and their post-2020 behaviour.
- **ETF flow and creation/redemption pressure** on the stocks inside sector ETFs.
- **Lead-lag between related stocks** (customer-supplier links, shared-industry laggards), using data you have.
- **Options-implied signals** (skew, put-call volume): strong literature, but needs a paid data source; check EODHD's options coverage first.
- **Post-2020 replications** of round 1's top ideas (reversal and VIX after 2010, MAX after 2005).
