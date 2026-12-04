# The research group

A repeatable way to turn trading research papers into tested (or killed) ideas for this project. Each pass through it is a **round**. Rounds build on each other through two files, so nothing is reviewed twice and nothing is forgotten:

| File | What it holds |
|---|---|
| `papers.csv` | Every paper reviewed, with its key number, sample period, and whether it holds in liquid stocks |
| `ideas.csv` | Every idea, its rubric scores, its expected return written down *before* testing, and its status |
| `rounds/round-NN.md` | The write-up of each round |
| `SOURCES.md` | Where to look, and how much to trust each place |
| `PROMPT.md` | The prompt that starts a new round with Claude |

`python -m analyst.research status` shows the ranked idea list. `python -m analyst.research check` checks both files for mistakes. `python -m analyst.research new-round` starts the next round file.

## The roles

The "group" is a set of roles. Claude can play all of them in one session, but they are separate steps on purpose, because the person who finds an idea is the worst judge of it.

| Role | Job | Output |
|---|---|---|
| **Scout** | Find candidate papers on the round's topics (see `SOURCES.md`). Skip anything already in `papers.csv`. | A list of 10–20 papers |
| **Reader** | For each paper: the trade in one sentence, the headline number, sample period, universe (all stocks or liquid only), long or short side, holding period, whether it was tested out of sample or after publication. | Rows in `papers.csv` |
| **Skeptic** | Attack each idea: does it survive costs, post-2005 data, liquid stocks only, long-only? Is the "edge" really a risk you'd be paid for taking? Look for a failed replication. | Notes and a lower evidence score where earned |
| **Engineer** | Can it be built from data we have? What would new data cost? How long to build? | The data score and a build note |
| **Judge** | Score with the rubric, write the expected return and the kill rule, set the status. | Rows in `ideas.csv`, and the round write-up |

## How a round runs

1. **Pick topics.** Start from the "Queue for round N+1" at the end of the last round, plus anything new: a paper you saw, a strategy that failed, a question from the nightly brief.
2. **Scout and read.** Prefer papers with post-2005 data in liquid stocks. Record every paper read in `papers.csv`, including ones that lead nowhere; a dead end recorded is a dead end not revisited.
3. **Be the skeptic.** Apply the decay rules below before scoring anything.
4. **Score** each idea with the rubric. Write down the expected 10-day return after decay, *before* any test. That's the pre-registration: the test is judged against this number, not against whatever looks good afterwards.
5. **Write the round** in `rounds/round-NN.md`: the headline finding, new ideas ranked, what was dropped and why, how the testing queue changed, and the queue for the next round.
6. **Hand off to testing.** The top idea gets features (`analyst/indicators/mine.py`) or a setup/experiment file, then the project's full gates (`python -m analyst run`, then the holdout) as the real test. Update its status in `ideas.csv` with the result, pass or fail.

A good cadence is one round a month, or whenever the queue of untested ideas drops below three.

## Decay rules (apply before scoring)

These come from the large replication studies in rounds 1 and 2.

- A published long-short return shrinks by about a third out of sample and by about 58% after publication (McLean & Pontiff 2016). Start by **halving** any published number.
- For non-microcap stocks after 2005, the median published anomaly earned about 7 bps a month (Chen & Welch 2026). A plain published price or volume pattern on its own therefore starts at **evidence 1 or 2**, unless a paper shows it working after 2005 in liquid stocks.
- A long-only book earns only the long leg. If a paper reports long-short, find the long-side number; if it isn't reported, assume **a third** of the spread.
- 10 trading days is about half a month. Convert monthly numbers by halving.
- If turnover is high, subtract your round-trip cost (20 bps until you've measured yours) once per 10-day trade.
- A t-stat needs to be above 3, not 2, to count as a new finding (Harvey, Liu & Zhu 2016).

## The scoring rubric

Each criterion is scored 0 to 5. The total is a weighted average on a 0–100 scale. `python -m analyst.research status` computes it, so `ideas.csv` stores only the six scores.

| Criterion | Weight | 5 means | 1 means |
|---|---|---|---|
| **Evidence** | 25% | Replicated after publication or after 2005, in liquid stocks, t > 3 | One paper, in-sample, or gross of costs only |
| **Fit** | 20% | Pays on the long side, over days to weeks, in $5M+ volume stocks | Short side only, or monthly-plus horizon, or microcaps |
| **Cost survival** | 20% | Low turnover or a veto (no extra trades); edge many times the cost | Edge smaller than a round trip |
| **Data** | 15% | Already in the project | Paid data we don't have (2 = free but needs a new downloader) |
| **Mechanism** | 10% | A clear reason someone keeps paying for it (forced sellers, limits to arbitrage, a real risk) | "It worked in the backtest" |
| **Novelty** | 10% | New data or a combination few people use | A famous single anomaly everyone trades |

Bands: 75+ test next; 60–74 queue; 45–59 keep as a feature idea; under 45 drop.

### Detectable? (the power check)

A good score isn't enough to spend a test. Before a test, write down the **expected net edge per period** (`expected_net_pct`) and the **standard error of that period's average over the test sample** (`se_assumed_pct`; the testing lead supplies it from real runs). `status` shows expected t = edge ÷ standard error. **Spend a test only when expected t ≥ 2.5.** The bar at around test 40 is t ≥ 3, so an idea below 2.5 will almost never pass even if it's real.

If an idea is real but too small to detect, it has three routes:
- test it at the **signal level**, across thousands of stocks a day (top-minus-universe spread), where the standard error is far smaller, and keep the 20-stock book for the economics gate
- or test it as one component of a **pre-registered composite** of several weak signals, which counts as a single test
- or leave it in `backlog` with a note

When a test's confidence range includes both zero and the expected edge, record it as `inconclusive` ("can't tell"), not `killed`. `killed` means the range rules out the expected edge.

## Statuses in `ideas.csv`

`backlog` (scored, not built) → `building` → `testing` → `passed` or `killed`. `parked` means waiting on data or on another idea. `dropped` means rejected at review, never built. Killed and dropped ideas stay in the file forever, with the reason, so the group doesn't rediscover them. `live` means the idea is judged only by a forward paper test (see the speed rule).

## The speed rule (Derek, 2026-12-04)

Every idea gets a `speed`: how soon after the information appears most of the price move happens. Values: `immediate` (within about a day), `days`, `weeks`, `months`, `mixed` (a fast reaction plus a slower drift), or `none` (exits, audits, probes).

- **`immediate` ideas are not backtested.** Our system decides after the close and buys at the next open, so most of a fast move is gone before we can trade it. Historical news timestamps are also often wrong or backfilled, which flatters backtests. These ideas get status `live`: events are logged nightly with their real timestamps, and the log measures how much of the move happens before and after our next-open fill (R10-1). After 6 months of events, an event type that still moves after the open gets one pre-registered paper trial. The log also tells us whether an intraday version would be worth building later.
- **`mixed` ideas** split: the slow drift after the next open can be backtested where the data is deep enough; the fast part goes to the live log.
- **`days`, `weeks`, `months`** are backtested as before. `python -m analyst.research check` refuses an `immediate` idea in backlog, building or testing.

## Rules that protect the results

- Every variant tested counts as a trial for the multiple-testing bar, including the ones that fail and quick checks run in any tool.
- The holdout years are opened once, only after an idea passes everything else.
- An idea's expected return and kill rule are written before its first test and never edited afterwards. If you change your mind, add a new idea row.

## Sources to scan (Derek's list, 2026-12-04)

| Source | What it's good for | Expect |
|---|---|---|
| SSRN (ssrn.com) and arXiv q-fin (arxiv.org/archive/q-fin) | Academic papers, free | The main source; check sample, liquid stocks, costs, out-of-sample |
| Concretum Group (concretumgroup.com/papers) | Practitioner papers, many intraday (ORB, intraday momentum, VWAP) | Mostly the intraday or live bucket under the speed rule |
| Quantocracy (quantocracy.com) | Daily aggregator of quant blogs | Discovery of new authors |
| QuantConnect research (quantconnect.com/research) | Community replications of papers | Useful as a second opinion; usually no cost model |
| Alvarez Quant Trading, Ernie Chan, Robot Wealth, Unger Academy | Tested short-term equity, mean reversion and futures ideas | Mostly price-only; round 8 rule applies |

Blog backtests are treated like unrefereed working papers: halve the result, and require costs and a period after the idea was written down.
