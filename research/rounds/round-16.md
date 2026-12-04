# Round 16: Source sweep while the morning run processes

Date: 2026-12-04. Triggered by Derek: "why is the research agent not researching". Swept his sources for daily-only ideas: ETF timing ideas for the factory and stock signals for the combined model. Eleven items checked; one new factory idea, two model features, the rest dropped with reasons.

## New factory idea

**R16-1 / f010: hold long-term Treasuries (TLT) only over the last few trading days of the month.**
- Why it might work: bond index funds and pension funds have to buy longer bonds at month-end, because bond indexes lengthen on the last day of the month and balanced funds rebalance. It's a forced flow on a known date, and we'd be standing in front of it.
- Evidence: Hartley & Schwarz (2019) on Treasuries; practitioner tests on TLT from 2002 to 2025 (holding the last 5 days earned about +0.33 percentage points per trade, with a Sharpe near 1 on those days).
- Caution: it went flat in 2023–2024, the tests are by bloggers rather than refereed, and none model slippage. That's what the factory's four gates are for.
- Status: spec written (`config/factory/_f010-tlt-month-end.yaml`); it needs one small new rule in the factory before it can be queued.

## New stock-model features (for a version 2 of the combined model; version 1 is frozen and running its noise check)

- **R16-2, overnight vs intraday split.** From each day's open and close we can split a stock's past-month return into the part earned overnight and the part earned during the day. Stocks that rose mostly during the day tended to do worse the next month, and overnight gains tended to persist overnight (Lou, Polk & Skouras 2019, US 1993–2013 without small caps, and nine other markets). Our earlier price tests never split the day, so this is information they didn't use.
- **R16-3, residual momentum.** Momentum measured only on the part of a stock's return that the market and its style don't explain. Historically about the same return as plain momentum with half the risk and much smaller crashes (Blitz, Hanauer & Vidojevic 2017), though weaker since the early 2000s.

## Checked and dropped

| Idea | Source | Why not |
|---|---|---|
| Copying or fading fund holdings (13F filings) | arXiv 2022 | Only works if you see holdings at quarter-end. After the real 45-day delay it isn't tradable, and nothing showed up in the 500 most widely held stocks |
| Credit-spread signal to time stocks | Klein 2011 via CXO Advisory | 14 years, about 28 independent bets, most of the gain from 2008, no later check |
| Market-breadth "risk-off" gate | ETF rotation dashboard | Its own out-of-sample windows (2024–26) show it cost performance |
| Weekly dual-momentum across 9 ETFs | Quantpedia 2026 | Settings chosen on the full backtest; overlaps f006 and f008 already queued |
| TLT long-short through the month | Valuelytica 2026 | Needs shorting; the first-half effect reversed in 2016–2025 |

## Queue status

The factory now holds f001–f008 (merged to main), which is nearly three nights of runs. f010 is next once its rule exists.
