# Plan: R7-4, an LLM reads the news, scored live (forward paper trial)

Status: plan for development. Written 2026-12-04. Decided by Derek after the R7-1 probe: news goes **live**, not into a backtest.

## Why live, not backtested

The R7-1 probe (20 tickers, 2008–2024) showed EODHD's archive is essentially empty before 2020–21: AAPL had 1 article in 2008–2012 and 11 in 2013–2018, then thousands a year from 2021. Delisted names had a median of 6 articles in 2019–2024. A backtest on that archive would cover about four years of survivors only. R7-2 and R7-3 can't pass their coverage gate on this data.

Live scoring also removes the worst LLM problem. In a backtest the model has read about what later happened to each company (hindsight from its training data). On articles published after its training cutoff it can't know the outcome, so every live score is clean.

## What runs each night

1. **Fetch.** After the close, pull the day's EODHD articles for the liquid half (the names that can enter the book). Budget: each request costs 5 calls plus 5 per ticker; development to check this fits the daily limit next to price downloads, and if not, fetch for the top 300 by forecast rank plus every holding.
2. **De-duplicate** syndicated copies (same headline within 24 hours).
3. **Score** each article with Claude Haiku 5.5, one fixed prompt, JSON out:
   - direction for the company's future earnings: −1 / 0 / +1
   - surprise: 0 repeat, 1 some new information, 2 major new information
   - type: earnings, guidance, product, legal, management, M&A, analyst, macro/other
   - horizon: days or months
   Company name and ticker stay anonymised ("Company A") so the score reflects the news, not what the model thinks of the company.
4. **Store** append-only: article id, published time, ticker(s), scores, model id, prompt version, scored-at time. Never rewritten.
5. **Features** per stock (knowable at the next open): 21-day surprise-weighted direction, count of material articles vs its own 63-day average, share of "months"-horizon news. A stock with no news gets missing, not zero.

## How it's used and judged

- **Shadow mode first.** The features go into the nightly brief as a column and into a shadow ranking. The paper book keeps trading on whatever has passed (nothing yet) until the trial is read.
- **Pre-registered trial (frozen now):** the neutral top-quintile spread of the 21-day news score, per non-overlapping 21-day period, liquid half, from the first full month of scoring. Expected +0.30% per period. Per-period spread volatility is about 1%, so:
  - after 12 months, SE about 0.29%: a description only, no verdict;
  - after 24 months, SE about 0.20%: kill if the mean is ≤ 0;
  - pass needs t ≥ 2.5, which takes roughly 3–4 years at the expected size.
  Plain words: live news is cheap to run but slow to prove. That's why it runs alongside the faster tests (insider R8-1, XBRL inside R9-1) rather than instead of them.
- When R9-1 is built, the live news features are added as a family once 3 years exist, following its rules.

## Cost

About 5,000–20,000 de-duplicated articles a day for the liquid half (to be measured in the first week) × about 600 tokens in, 40 out. With the Batch API (half price, results within hours, fine for an overnight run) on Haiku 5.5 at $0.05 / $0.25 per million tokens: roughly **$5–20 a month**. Sonnet 5.5 would be about 20× that; not needed for classification. First week: score 500 articles with both models and report agreement and token counts.

Keys: the Anthropic key goes in `~/.bashrc` (or `ant auth login`), like the EODHD key. Never in a project file.

## Backtestable text, separately

SEC filings are deep (2004 on), free, timestamped and include delisted companies, so they can be backtested now:
- **R7-5, Lazy Prices:** year-over-year change in 10-K/10-Q text (plain similarity code, no LLM). Feature for R9-1.
- **R7-6, 8-K press releases read by an LLM** (earnings and other Exhibit 99 releases). Backtest with anonymised text; report before and after the model's training cutoff. About $4 a year of history on Haiku batch. Feature for R9-1.

## Later (Derek: not now)

Intraday news trading would need intraday prices, faster news and different execution. Revisit after the end-of-day work.
