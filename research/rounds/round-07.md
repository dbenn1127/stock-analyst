# Round 7: News works as slow, monthly information, not as a fast trigger

Date: 2026-12-04. Triggered by Derek's question: when does news get rolled in, and where would useful data come from? Papers and data sources reviewed: 6 (see `research/papers.csv`, round 7).

## What the research says works

- **Fast news trading doesn't fit a next-open, end-of-day system.** Daily news sentiment moves prices mostly on the same day (a 1.99% quintile spread on day 0), and only 0.17% is left the next day. Effects summed weekly last up to 13 weeks, but **they're concentrated in small stocks; in the largest tenth the effect was 0.04% and not significant** (2003–2010, [Heston & Sinha 2016](https://www.federalreserve.gov/econresdata/feds/2016/files/2016048pap.pdf), Fed working paper). A 2025 model using AI-extracted events earned 10.9% a year long-short on daily rebalancing, but one day's delay erased it ([Li, Qiao & Zheng 2025](https://arxiv.org/pdf/2512.19484), preprint). A night-before decision with a next-open fill is that delay.
- **Slow, aggregated news is where the evidence fits Derek's horizon.** A 2026 working paper by Kelly and co-authors summarized each stock's Reuters articles over a month with a language model, stripped out what known characteristics already explain ("pure news"), and rebalanced monthly. The out-of-sample long-short Sharpe ratio was 3.1, and **1.4 in stocks above the NYSE median size**, against 0.9 for the best known factor. Predictability roughly halved after a month but stayed significant for at least 18 months. Turnover was about 75% a month, and the authors say performance net of 10 bp costs still beat every known anomaly ([Didisheim, Kelly, Pourmohammadi & Tian 2026](https://fbe.unimelb.edu.au/__data/assets/pdf_file/0005/5620136/The-Inefficient-Pricing-of-News.pdf), working paper). This is the strongest buy-side evidence in the whole log for liquid stocks, but it needs years of full-text news for every stock, including companies that later disappeared.
- **News as a flag:** round 1 found that reversal pays on moves without news (51 bps a month) and barely at all with news (6 bps). That use needs only event dates.

## Where the data can come from

| Source | What | History | Cost | Point-in-time? | Survivorship |
|---|---|---|---|---|---|
| SEC EDGAR 8-K index | Filing dates and item numbers (Item 2.02 = earnings results) | 2004 on | Free | Yes (acceptance time) | Yes, every filer including delisted |
| EODHD earnings calendar | Report date, before/after market, actual and estimate EPS | "Back to the 1990s" (estimates thin in old years, round 1) | Not in the $19.99 plan: $19.99/mo add-on, or the $59.99 Fundamentals plan | Report dates yes; estimates may be backfilled | Unknown; check delisted names |
| EODHD news API | Full article text, tickers, tags, per-article sentiment; daily sentiment endpoint | **Not stated; must be probed** | **Included in the current $19.99 plan**; 5 API calls per request + 5 per ticker | Article timestamps, yes | Unknown; check delisted names |
| FNSPID (research dataset) | 15.7M news records, 4,775 S&P 500 companies | 1999–2023 | Free download (licence to check) | Timestamped | S&P 500 names only, so it misses most of the universe |
| Reuters/Bloomberg/RavenPack | Institutional news feeds | 2000 on | Thousands a year | Yes | Yes |

Sources: [EODHD news API](https://eodhd.com/financial-apis/stock-market-financial-news-api), [EODHD earnings calendar](https://eodhd.com/financial-apis/calendar-upcoming-earnings-ipos-and-splits), [EODHD pricing](https://eodhd.com/pricing), [FNSPID](https://arxiv.org/abs/2402.06698v1).

## Plan

| Step | Idea | What | Cost | Counts as a test? |
|---|---|---|---|---|
| 1 | R4-1 data (already specced to development) | Download SEC 8-K dates and items. Gives a "news happened" flag and free earnings dates, point-in-time, survivorship-safe | Free | No: data only |
| 2 | R7-1 | Probe EODHD news depth. For about 20 tickers (10 current, 10 delisted), count articles per year 2008–2024 and check sentiment fields exist in old years | About 2,000 API calls from the existing plan | No: diagnostic |
| 3 | R7-2 | If coverage is good from about 2012 for most of the liquid half: a **monthly news component** for the composite. Per stock, the last 21 days' article count and average sentiment, ranked within volatility × sector buckets (round 6's standard), with the news-volume shock separated from tone | Download time; storage. One full-history download is about 4,000 names × 15 years of monthly requests, roughly 1M calls (10 days of the daily limit) | One composite version: added to R6-2 as a new frozen version, not a separate sweep |
| 4 | R7-3 (parked) | "Pure news" language-model summaries, following Didisheim et al. Only if step 2 shows full text back to about 2010 with delisted names, and step 3 shows the simpler news features carry information | Computer time for embeddings (a GPU helps) | Yes, one test |

**Write down before step 3:**
- R7-2 adds +0.10% per 21 days to the neutral top-quintile spread.
- Kill R7-2 if the news component's own neutral spread is ≤ 0 after 2015.

**When news arrives in the brief:** the 8-K flag can be in the nightly brief within the build after round 6's work (a "news in the last 5 days" column). Sentiment comes after step 3 passes. LLM summaries come later, if at all.

**Main risk:** EODHD's news archive may be thin before the late 2010s or missing for delisted companies. Backtesting on it would then test survivors only, which flatters results. Step 2 exists to catch that before anything is built.

Reminder: the EODHD API key stays in `~/.bashrc`; nothing here needs it in a project file.

## Queue for round 8

Depends on R6-2's SE-only result. If it's too noisy: Fama-MacBeth slopes, momentum de-duplication, and non-momentum components (XBRL quality, insider, news from this round).

## Update 2026-12-04: probe result and Derek's decision

- **R7-1 result:** EODHD's news archive is essentially empty before 2020–21 (AAPL: 12 articles in 2008–2018, thousands a year from 2021) and thin for delisted names (median 6 articles in 2019–2024). R7-2 and R7-3 fail the coverage gate and are parked.
- **Derek's decision:** news goes live, not into a backtest. **R7-4:** an LLM (Claude Haiku 5.5) reads each day's articles with company names hidden and scores direction, surprise, type and horizon. Scores are stored append-only and run as a shadow column for a pre-registered forward trial. Live scoring also avoids the LLM's hindsight problem. It's cheap (about $5–20 a month) but slow to prove: about 3–4 years at the expected size. Plan: `research/plans/r7-4-llm-news-scoring.md`.
- **Deep text that can be backtested:** SEC filings. R7-5 (Lazy Prices, 10-K/10-Q language changes) and R7-6 (LLM-read 8-K press releases) become R9-1 features.
- Intraday news stays a later phase.
