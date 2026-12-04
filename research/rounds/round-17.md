# Round 17: Daily sweep, 2026-12-04 (afternoon)

Scheduled sweep of Derek's sources for new daily, long-only ideas. Nine items read. **Nothing cleared the bar for a new factory spec or a new test.** Three inputs are noted for a version 2 of the combined model, one idea is parked for the live news trial, and the rest are dropped with reasons.

What changed in how ideas are screened today: the factory can only confirm short-hold rules with many separate bets a year, and each spec needs an honest expected Sharpe written first. Slow trend and rotation ideas no longer go to the factory.

## Looked like a factory fit, dropped

**Buy a short dip in an uptrend across six ETFs, hold one day** (Quantpedia, June 2026: above the 200-day average and two or three down days in a row, on SPY, EEM, IEF, FXE, GLD, DBC). On paper it is what the factory can see: about 50 to 100 one-day trades a year, long only, reported Sharpe near 0.95.

Why it isn't queued:
- It was found by an AI-assisted search over rule variants, so it is mined by construction, with no source paper and no later check.
- It buys at the same close that creates the signal. We decide after the close and buy at the next open, which gives up the overnight part of a one-day bounce.
- No trading costs, at 50 to 100 round trips a year.
- Each ETF alone has a Sharpe of 0.11 to 0.22. Nobody can name who is on the losing side for dips in gold, bonds or the euro.
- It is the same idea as f001 (dip-buying on SPY), which the factory already rejected. An honest expected Sharpe after next-open entry and costs is about 0.4 to 0.5, under what the power check needs.

## Inputs for version 2 of the combined model (version 1 is frozen)

- **R17-1, news-day vs quiet-day split of the past month's return.** A new paper (Baldi-Lanfranchi, Collin-Dufresne and Daniel, NBER, October 2026) finds that the part of a stock's move that comes with public news tends to continue, while the part that comes on quiet days tends to reverse, and that falls on quiet days bounce back faster than rises fade. We already hold every 8-K filing date, so we can split each stock's past 21-day return into "filing days" and "other days". Caveat: our own quiet-reversal test (test 39) failed, on a liquid half since corrected by 2 to 13% of rows a year.
- **R17-2, where we are in the month.** Momentum in sectors is strong from about ten to five trading days before month-end and on the last day, and reverses in the first days of the new month (Nathan, Suominen and Tasa 2026; Quantpedia's ETF version, 1998 to 2026). Reported only long-short, Sharpe about 0.5 before costs, so it is not a strategy for us. As a context input (trading days to month-end) it lets the model learn when momentum can be trusted.
- **R17-3, how often a company files 8-Ks over a year.** Companies that file many 8-Ks earned about 4% a year less than quiet filers in one published study. Version 1 only counts filings over 5 and 21 days. Old sample, one study, so it is a cheap extra input, not a signal.

## Parked for the live news trial

- **R17-4, an AI agent that searches the web and ranks stocks each night.** Chen and Pu (arXiv, January 2026) had an AI agent rate every Russell 1000 stock daily from April 2025, in real time. Only the top 20 showed skill (reported Sharpe 2.4, costs small). It is under a year of data, daily turnover, and running a web-searching agent over a thousand stocks every night costs far more than the $5 to $20 a month agreed for news scoring. It supports two choices already made: test AI news reading live, and judge only the top of the ranking. Revisit after the first read of the live trial.

## Read and dropped

| Item | Source | Why not |
|---|---|---|
| 168 short-term price and volume signals from China tested on S&P 500 stocks | Du, Walter, Ulrich, arXiv 2026 | Only 3 of 168 hold up. Matches our own finding that price-only signals are thin |
| Machine-learning ETF picking from technical indicators | Gong and Muller 2026 (via QuantSeeker) | Long-short, strongest in China, fades with horizon |
| Events pulled from news by an AI model | Li, Qiao, Zheng, arXiv 2025 | No trading rule; it supports the "type of event" field already in the live news plan |
| Review of AI models for stock forecasting | Zhang and Zhang 2026 (via QuantSeeker) | A caution, not an idea: many published AI results shrink once leaks, short samples and costs are handled |

## Queue status

One spec waits in the factory: f010 (TLT month-end, expected Sharpe 0.6). The slow specs are parked. This is the first scheduled sweep that added nothing testable.
