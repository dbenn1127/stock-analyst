# Round 3: Your exits are costing more than your stops

Date: 2026-12-04. Topic: exit and position-management rules for a 10-day, 20-slot, long-only book. Papers reviewed: 6 new (see `research/papers.csv`, round 3), plus round 1's stop and cost papers re-read for this question.
Triggered by: the `stopcheck` result on `combo_v1` (2008–2024), pasted 2026-12-04.

## What your own data already says

The stop check answered more than the stop question. Of 8,738 exits:

| Exit | Share | Avg days held | Avg return | Win rate |
|---|---|---|---|---|
| Swapped out | 75% | 6.5 | +1.39% | 69% |
| Stop | 20% | 4.7 | -4.45% | 0% |
| Hold period over | 5% | 12.8 | +1.35% | 65% |

Three things stand out:

1. **Swaps, not stops, decide how this book trades.** Three out of four trades end early because a "stronger" idea arrived, usually after 6.5 days, and those trades were mostly *winning* when they were cut. Each swap is a full round trip of costs, and it gives up the rest of a 10-day signal that was still working.
2. **The 2-ATR stop cost money in most years** (+0.32% per stop-out for holding instead; +0.15% after taking out the market, with a 90% range that crosses zero). **It saved money in 2008, 2020 and 2022**, the three crash years. That's the textbook pattern: stops lose in normal, mean-reverting markets and help only when prices trend down hard.
3. The book almost never reaches its planned 10-day exit (5% of trades). So the strategy being traded isn't really "hold 10 days"; it's "hold until something ranks 15 points higher", which was never tested as a hypothesis.

## What the research says

**Selling is where active managers lose money, even good ones.** A study of 783 professional long-only portfolios (2000–2016) found managers' buys beat a random-buy benchmark by over 100 bps a year, but their sells *lost* about 80 bps a year against simply selling a random holding. The reason: they sold their most extreme winners and losers at rates over 50% higher than everything else, a rule of thumb rather than a judgment ([Akepanidtaworn, Di Mascio, Imas & Schmidt 2023](https://www.nber.org/system/files/working_papers/w29076/w29076.pdf)). The lesson for you is a test, not a conclusion: compare each swap with what selling a *random* holding would have done instead.

**A buy/hold buffer is the single best cost cut that's been tested.** Across many strategies, buying at a strict rank cutoff and selling only at a looser one ("banding", e.g. buy in the top 10%, hold until outside the top 30%) was "the single most effective cost-mitigation technique" and consistently gave net gains. Rebalancing less often cut costs by about as much but gave up the same amount of gross return, so it netted nothing ([Novy-Marx & Velikov 2019, summarized by CFA Institute](https://rpc.cfainstitute.org/research/financial-analysts-journal/2019/ip-v4-n1-4-comparing-cost-mitigation-techniques)). Round 1 already noted the same paper family's 42% average cost cut ([Novy-Marx & Velikov 2016](https://www.nber.org/papers/w20721.pdf)).

**Trade partially, and let slow signals carry more weight.** The standard theory of trading with costs says: move only part of the way toward your ideal portfolio each day, and give more weight to signals whose edge fades slowly, because they don't need to be chased. In its futures example the net Sharpe ratio was about 20% better than the best static rule ([Gârleanu & Pedersen 2013](https://www.nber.org/papers/w15205)). When a turnover budget forces a choice, doing the most valuable trades first ("priority best") kept more of the premium than trimming everything proportionally ([Arnott, Li & Linnainmaa, via Alpha Architect](https://alphaarchitect.com/2024/09/can-smart-rebalancing-improve-factor-portfolios/)).

**Stops on individual US stocks: tight ones hurt, wide ones are roughly free insurance.** Over 1964–2014, with 0.2% costs, tight stops "significantly" lowered returns against buy-and-hold, while wide 10-day stops performed about as well risk-adjusted, mostly by cutting downside swings. Stock returns' day-to-day correlation turned negative in the second half of the sample, which is what makes tight stops sell into rebounds. Acting on the stop at the *next* day's open, rather than intraday, worked better, especially for tight stops ([Lo & Remorov 2017, via CXO Advisory](https://www.cxoadvisory.com/equity-premium/stop-losses-on-stock-positions-in-depth)). This matches round 1's reading of [Kaminski & Lo 2014](https://dspace.mit.edu/bitstream/handle/1721.1/114876/Lo_When%20Do%20Stop-Loss.pdf): stops add value only when prices trend, as they do in crashes.

## Five specs, ranked

Each spec says what to build, what to compare, the result written down before testing, and what kills it. Two are diagnostics (they measure, they don't choose a rule, so they don't count as trials). The other three are small, pre-registered sets of variants, each variant one logged trial: 9 trials in all.

| ID | Spec | Score | Kind | Trials |
|---|---|---|---|---|
| R3-1 | Rank-band hold rule instead of 15-point swaps | 87 | Rule test | 3 |
| R3-2 | Swap check: was each swap better than a random sell? | 82 | Diagnostic | 0 |
| R3-3 | Edge-decay curve: how long does the signal keep paying? | 76 | Diagnostic | 0 |
| R3-4 | Stop variants: none, wide, crash-only | 72 | Rule test | 3 |
| R3-5 | Holding period set from the decay curve | 65 | Rule test | 3 |

### R3-2. Swap check (run first; it's cheap and it explains R3-1)

**Build:** the swap equivalent of `stopcheck`. For every swap in the portfolio replay, record:
- (a) what the sold stock did from the swap to its planned exit day
- (b) what the bought stock did over the same days
- (c) what a randomly chosen *other* holding that wasn't sold would have done over the same days

Compare each against the market over the same days.

**Report:**
- **Swap value** = (b) − (a) − one round-trip cost. Positive means swaps helped.
- **Selection value** = (c) − (a). Positive means the rule sold the right holding.
- Both by year, and by how long the sold stock had been held.
- How often the sold stock was the book's best or worst performer, which is the selling-extremes test from the manager study.

**Written down before running:** swap value is negative on average, about −0.2% per swap (a round-trip cost plus a still-working signal given up).

### R3-1. Hold while still in the top band; stop swapping on conviction points

**Rule:** buy only names ranked in the top 20 by score, but keep holding a name until its rank drops below K, or its 10 days are up. When a slot frees, fill it with the best-ranked name not held. Replace `swap_margin`/`max_swaps_per_day` with this.

**Variants (3 trials):** K = 40, K = 60, and K = 60 with `min_days_before_swap: 10` (no early exits on rank at all; stops still apply).

**Compare against:** the current rules, same period, same costs.

**Metrics:**
- net excess return
- turnover
- average days held
- share of exits by reason
- maximum drawdown

**Written down before testing:** turnover falls 30–50% and net excess return rises 0.05–0.10% per trade, with the gross return roughly unchanged.

**Kill if:** net return falls in two of the three variants, or the gain exists only in the bottom liquidity third.

### R3-3. Edge-decay curve

**Build:** for every logged top-20 pick, the average excess return vs the universe from the next open to the close of day k, for k = 1 to 30, with a 90% bootstrap band. Draw it once with no costs and once with a round-trip cost spread over the days held.

**What it answers:** if the curve is still rising at day 10, the 10-day horizon (and every swap before it) cuts the signal short. If it peaks around day 5–7, swaps at 6.5 days are fine and the label horizon is too long.

**Not a trial:** it measures, it doesn't choose. It sets the variants for R3-5.

### R3-4. Stop variants

**Variants (3 trials), each compared with the current 2-ATR intraday stop:**
- (a) No stop.
- (b) A wide stop: 4 ATR. The portfolio code already checks stops at the close and sells at the next open, which is the delayed execution Lo & Remorov found better.
- (c) Crash-only: the 2-ATR stop is active only while the market itself is in a downtrend, defined as the equal-weight universe below its 50-day average and the stress brake on. Otherwise no stop.

**Metrics:**
- net excess return
- maximum drawdown
- worst 10-day loss
- CVaR (the average of the worst 5% of 10-day periods)
- the 2008, 2020 and 2022 results separately

**Written down before testing:** (a) and (b) beat the current stop on return by 0.1–0.3% per stopped trade but have a deeper drawdown in 2008 and 2020; (c) keeps most of the crash protection at about half the cost.

**Kill if:** (c)'s crash-year benefit comes entirely from one year. Three episodes is a thin sample, so prefer (b) unless (c) wins in all three crash years.

### R3-5. Holding period from the decay curve

**Variants (3 trials, chosen only after R3-3 is drawn):** three holding periods bracketing where R3-3's curve peaks net of costs (for example 7, 10 and 15 days), with `extend_if_high` off. If R3-3 shows the edge still rising at day 20, test 10, 15 and 20.

**Kill if:** no variant beats the current rule net of costs.

**Note:** changing the holding period also changes the label the model should be trained on. A winner here means retraining on the new horizon, which is a new experiment version.

## Order of work

R3-2 and R3-3 first, because they're measurements and they shape the rest. Then R3-1, which addresses the biggest leak, then R3-4, then R3-5. Every rule test runs through `python -m analyst portfolio --vary ...`, so each variant is logged as a trial.

## Queue for round 4

- Position sizing beyond inverse volatility: a discrete haircut on the most uncertain names (round 1), and how many positions a 10-day book really needs (10 vs 20 vs 30).
- Entry timing: next-open market orders vs limit orders vs a VWAP-style entry, and what fills at the open really cost in $5M–$20M volume names.
- The R2 queue: SEC 8-K timing as a news flag, ETF flows, lead-lag between related stocks.
