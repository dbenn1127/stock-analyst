# Pre-registration: R10-1 live fast-event paper trials

Written 2026-12-04, **before any live event is logged**, at the testing lead's request so the descriptive months can't steer the choice of event type. Forward paper trials have their own Sidak family in the ledger, starting at 1. This file is frozen: changes need a new version with a date, and the old one stays.

## Common rules

- **Event time:** the real publish or acceptance timestamp. An event after 4 pm ET counts for the next trading day.
- **Entry:** the next open after the event is knowable. No earlier fill is ever assumed.
- **Measure:** the style-neutral spread (R6-0): qualifying names' return minus their volatility × sector bucket average, liquid half, net of 0.25% per round trip.
- **Primary horizon:** 5 trading days, non-overlapping weekly periods. Secondary (reported, not judged): 21 days.
- **Weeks with fewer than 10 qualifying names** count as zero exposure; that share is reported.
- **Descriptive log (months 0–6):** timing of the move (event → close → next open → +1d, +5d, +21d) by event type. It's for description only; it doesn't change the trials below.
- **Verdict:** read once at 12 months of live data, and again at 24 if inconclusive. Kill if the mean is ≤ 0 at either read. Pass needs the family's Sidak bar (Sidak over 3 trials, p < 0.017), split across the two looks: p < 0.0085 at each read, so a lucky first year can't pass an idea. With about 52 weekly periods at month 12, that read is realistically kill-or-continue; a pass is plausible only at 24 months. Ledger ids: F1–F3 (testing/LEDGER.md).

## The trials (fixed now; no others are added from what the log shows)

| # | Event type | Qualifies when | Expected net spread per 5d | Basis |
|---|---|---|---|---|
| T1 | News, LLM-scored (R7-4) | 5-day surprise-weighted direction in the top quintile, at least one article with surprise ≥ 1 | +0.10% | Large-stock next-day news drift is small (Heston & Sinha: 0.04% in the largest tenth); LLM reads may do better |
| T2 | Earnings 8-K (Item 2.02), LLM-scored press release (R7-6 prompt) | Direction +1 and surprise ≥ 1, filed in the last 5 days | +0.15% | Post-earnings drift, halved for decay; long side only |
| T3 | Insider open-market purchase (Form 4 code P, officer/director, ≥ $10k) | Filed in the last 5 days | +0.10% | The fast part of R8-1; R8-1 itself stays a backtest |

Expected weekly SE is about 0.10–0.15% per period mean after a year, so at these sizes a 12-month read is a kill check, not a pass. Plain words: these trials mainly tell us whether anything survives our next-open delay, and whether an intraday phase is worth building.

## Clarification, 2026-12-04 (before any event logged)

T1's top quintile is taken among liquid-half names with at least one scored article that week, and the score must also be above 0. Decision dates fall every 5 trading days from the log's start. Form 4 and 8-K events come from the nightly EDGAR feed, timed by acceptance time. Run nightly.sh after about 10:30 pm ET.
