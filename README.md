# Stock Analyst: starter codebase

A toolkit for testing stock indicators quickly without fooling yourself. You write an indicator as a few lines of Python, then one command tests it, logs the result and tells you whether it passed the design doc's gates.

It runs offline on synthetic data out of the box, so you can learn the workflow before paying for anything.

## Setup

Requires Python 3.11 or newer.

```bash
pip install -r requirements.txt       # pyarrow is optional but makes storage faster
python -m analyst fetch --source synthetic   # fake market: 400 stocks + 15 ETFs, 2014-2026, works offline
python -m pytest                      # 75 checks: lookahead, labels, purging, holdout, portfolio, brief, downloaders, key safety
```

## The loop

This is the part you'll repeat. Each step takes seconds.

```bash
# 1. Write or edit an indicator in analyst/indicators/mine.py (template inside)

# 2. Screen it on its own: does it sort stocks at all?
python -m analyst screen "my_indicator@rank"

# 3. Sweep it: does it add anything on top of the current model?
python -m analyst sweep config/experiments/baseline.yaml --add "my_indicator@rank" "rsi:window=7@rank"

# 4. If it helps, add it to config/experiments/baseline.yaml and run the full backtest
python -m analyst run config/experiments/baseline.yaml

# 5. See everything you've tried and how strict the bar is now
python -m analyst log

# 6. Trade it: run the portfolio manager over the test years and compare settings
python -m analyst portfolio config/experiments/baseline.yaml
python -m analyst portfolio config/experiments/baseline.yaml --vary max_positions=10,20,30

# 6b. Diagnostics of the current rules (not counted as tests)
python -m analyst stopcheck config/experiments/baseline.yaml
python -m analyst stopcheck config/experiments/baseline.yaml --set stop_atr=3
python -m analyst swapcheck config/experiments/baseline.yaml   # did swaps help? sold vs bought vs kept
python -m analyst decay config/experiments/baseline.yaml       # top picks' excess return, day 1 to 30 (--days 60; setups too)
python -m analyst costcheck config/experiments/baseline.yaml   # picks' spreads estimated from high/low/close vs the cost model

# 7. Once, when everything is final: test it on the locked holdout years
python -m analyst holdout config/experiments/baseline.yaml
python -m analyst portfolio config/experiments/baseline.yaml --holdout
```

`python -m analyst indicators` lists every indicator and its parameters.

## Strategy factory (nightly)

A second, automated loop for timing strategies on ETFs: written-down ideas go through a
parameter sweep with a plateau check, two shuffle (permutation) tests and a walk-forward, then
paper trading. One command, safe to leave running: `./factory.sh`. Details, the promotion path
and the risk limits are in `config/factory/README.md`.

## Paper desk (agent-run paper account)

A $385,000 paper account that Claude trades by written orders, decided after the close and filled
at the next open. The engine keeps the account, enforces the limits and writes every number; the
agent only chooses. It starts when `DESK_MAX_USD` is set for `./factory.sh`. The nightly note is
`runs/desk/note.md`; the guide is `config/desk/README.md`.

## Why it's fast

- **Cached features.** Each feature is cached under a key built from its own source code, its parameters and the data version. If you edit one indicator, only that one is recomputed. If nothing changed, everything loads from disk.
- **One table per field.** Prices are held as date × ticker tables, so an indicator is one vectorized line across all stocks.
- **Parallel sweeps.** Candidates run side by side. An unchanged baseline is reused from the log instead of rerun.
- **Typical times on a 2-core machine** (2,000 synthetic stocks, 13 years): a screen takes about 5 seconds, a full walk-forward backtest about 6 seconds, and a sweep of 3 candidates about 16 seconds.

## Why the results can be trusted

These come from the design doc's safeguards, and they're built in so you can't skip them:

| Trap | What the code does |
| --- | --- |
| Survivorship bias | Delisted stocks stay in the data. If a stock delists while you'd hold it, the exit is its last traded price, cut by a penalty when it collapsed on the way out. Shareholders of a failed bank rarely got its last quote. |
| Lookahead | Entry is the next day's open. Macro series are shifted by their release lag. `tests/test_no_lookahead.py` checks every indicator automatically, including yours. |
| Rising market posing as skill | The target is the return relative to the market over the same window. |
| Costs | Costs are charged by liquidity bucket, and every result is also rerun with costs doubled. |
| Overlapping windows, clustering | Returns are averaged per day before averaging across days. Confidence intervals use a block bootstrap over days, and p-values use Newey-West standard errors. |
| Bad prints in vendor data | One-day spikes, impossible opens and broken highs/lows are cleaned at build time. 10x jumps that don't reverse are flagged and their windows skipped. Each day's most extreme 0.5% of returns is winsorized for testing. |
| Data mining | Every test is logged, failures included. The significance bar tightens with each one (Šidák correction). |
| Peeking | The last 2 years are locked. `holdout` allows one look and records it. |
| Overfitting to one period | Walk-forward testing: each year is predicted by a model trained only on earlier years, with a purge gap between them. |

Each run gets a report (`runs/<run id>/report.md`) with its gates, regime and year breakdowns, and calibration table, plus a row in `runs/log.csv`.

## Conviction scoring

Every stock gets a 0–100 conviction score each day, built from four questions:

1. **Expected value (50%):** how big is the predicted move after costs?
2. **Agreement (25%):** do the indicators point the same way?
3. **Certainty (25%):** does the prediction hold up when the model is refit on resampled history?
4. **Edge:** is the chance of beating the market above the base rate? This one is a filter, not a weight.

High is 80 and above, Medium is 60 to 79, and anything lower is no trade. Every model run reports realized returns by tier, and a gate checks that High beats Medium. If it doesn't, the score isn't adding anything. Weights and cutoffs live under `conviction:` in `config/settings.yaml`.

## Portfolio manager

`portfolio` trades the model's daily scores with a fixed account ($385,000 by default), day by day. Orders fill at the next open and costs are charged on every trade. The rules, all under `portfolio:` in `config/settings.yaml`:

| Rule | Default |
| --- | --- |
| Positions | up to 20 |
| Entry | conviction of 60 or more, into a free slot |
| Size | 1/20 of equity, scaled 0.5× to 2× for volatility; Medium conviction gets 60% |
| Caps | 10% per position, 30% per sector, 10% in leveraged and inverse funds combined |
| Swaps | when full, replace the weakest holding (held at least 5 days) for an idea 15+ points stronger, up to 3 a day |
| Exits | holding period ends (extended while conviction stays High), or a stop 2 ATR below entry. Early exit when conviction fades is optional (`exit_conviction`). |
| Market brake | new positions at half size when the VIX curve inverts or credit spreads jump |

**The risk monitor** reports the last day's exposure, beta, expected volatility and drawdown. It also shows what a rate rise, a stronger dollar, an oil move or wider credit spreads would do to the account in dollars. It raises alerts for breached limits and counts how many days each limit was breached during the test.

Each run saves `portfolio.png` (account value, drawdown, exposure), plus `daily.csv`, `trades.csv` and `holdings.csv`, next to the report.

`--vary` compares settings: `--vary max_positions=10,20,30 brake.enabled=true,false` runs all six combinations. Every combination counts as a test, because picking the best of many settings is data mining too.

## The daily brief

```bash
python -m analyst brief --open
```

One HTML page in `runs/briefs/` (`latest.html` is always the newest), built from the last close. It works offline and needs nothing installed beyond the requirements. It covers the stock-level work; the wider macro picture is left to a research pack. Sections:

| Section | What it shows |
| --- | --- |
| Market check | Whether the portfolio's stress brake is on and why (VIX term structure, credit spreads), the market's trend and breadth, and the 10-year yield's monthly move |
| Today's picks | High and Medium conviction names from the experiment, with odds, expected gap vs the market after costs, ETF / leveraged labels, and how each has typically moved when the 10-year yield rose 0.25 pt |
| Paper portfolio | The portfolio rules trading only the logged picks from $385,000: orders for the next open, holdings, risk, what a macro shock would cost, and the account vs the market |
| Scorecard | Every logged pick graded once its 10 days are up, by conviction tier, plus calibration |

A banner at the top says whether the experiment has passed its model test, portfolio test and holdout. Until it has, the picks are a paper trial.

**The prediction log is write-once.** The first brief for a date saves that day's scores to `data/paper/<experiment>-<version>/`. Running the brief again that evening reuses them, so the paper portfolio and scorecard are graded on what the system said at the time. Editing an experiment's features or model gives it a new version, and a fresh track record. `--force-log` overwrites the day's entry (use it only if the data was wrong).

Options: `--experiment FILE` picks whose picks to show (default `brief.experiment` in settings, `baseline.yaml`), `--top N` sets how many are listed, and `--as-of YYYY-MM-DD` rebuilds the brief for an earlier evening using only data up to then. Days logged that way are marked as replayed in the scorecard.

Nightly routine, after the close:

```bash
python -m analyst fetch && python -m analyst fetch-macro && python -m analyst brief --open
```

The first brief after new data recomputes the indicators the model uses over the full history, so expect a few minutes on the full market. Old cache entries are cleaned up automatically.

## Feature specs

```
rsi                         default parameters
rsi:window=7                one parameter changed
rsi:window=7@rank           percentile rank among universe stocks that day (usually what you want)
atr_pct@z                   z-score among universe stocks that day
macro_level:series=DGS10@z252   z-score against its own past 252 days
```

Market-wide features such as VIX or breadth have the same value for every stock on a given day. In a linear model they can't change which stocks rank on top. Use them in one of three ways:

- with `kind: hgb`
- through `macro_exposure` (a stock's sensitivity × the latest move)
- as setup conditions

## Experiment files

**Model** (`config/experiments/baseline.yaml`): a list of features plus a model. There are four kinds:

- `linear`: the default and the best place to start
- `hgb`: gradient-boosted trees
- `mlp`: a small neural network, about 15 times slower
- `lightgbm`: only if you install it

The more flexible kinds tend to fit noise when the signal is weak, so compare them against linear with the gates.

`target: excess` ranks stocks by the expected size of the move, and `target: win` ranks by whether a stock beats the market.

**Setup** (`config/experiments/oversold_uptrend.yaml`): plain rules with no model. Every past match is scored. The operators are `>`, `>=`, `<`, `<=`, `==` and `between: [lo, hi]`.

Write a one-line `hypothesis:` for each experiment. It's one of the gates.

**Exit rules per strategy.** A model experiment can carry its own exit rules in a `plan:` block. They override `portfolio:` in the settings for that experiment's portfolio runs, stop check and brief; `--vary` still overrides both.

The default exit design for new experiments is signal-based (see `config/experiments/_template.yaml`): keep a holding while it ranks in the day's top `hold_rank`, sell it the day it drops out (`band_exit: true`), with `hold_days` only as a backstop.

```yaml
plan:
  hold_rank: 60               # keep while ranked in the day's top 60 (about 3x the slots)
  band_exit: true             # sell the day it drops out of the top 60
  hold_days: 20               # backstop: about 2x the label horizon
  extend_if_high: false
  stop: {kind: atr, atr: 4}   # or {kind: none} to hold to the planned exit;
                              # add only_when: stress for a crash-only stop (market below its 50-day
                              # average and the stress brake's conditions on)
```

## Real data

Prices come from **EODHD** ($19.99/month, EOD Historical Data — All World plan): US stocks and ETFs from 2005 on, including companies that later delisted. Macro data comes from **FRED** and sector labels from **SEC EDGAR**, both free.

**One-time setup**

1. Put your keys in `~/.bashrc`, never in the project. Open it with `code ~/.bashrc` and add at the bottom:

   ```bash
   export EODHD_API_KEY="..."
   export FRED_API_KEY="..."
   ```

   Then open a new terminal.
2. In `config/settings.yaml`, set `source: eodhd`. Under `sec:`, set `user_agent` to your name and email. The SEC requires it.
3. Download, in this order:

   ```bash
   python -m analyst fetch-macro       # FRED, about a minute
   python -m analyst fetch-reference   # ticker list: active and delisted stocks and ETFs (4 calls)
   python -m analyst fetch             # full history per ticker, then daily updates
   python -m analyst fetch-sectors     # sector labels, about 15 minutes
   python -m analyst fetch-filings     # 8-K filing dates and items (optional; for filing_8k), about 20-30 minutes
   ```

**How `fetch` works**

- The first run downloads full history for every ticker: one call each, 8 at a time, under EODHD's limit of 1,000 a minute. It stops before the 100,000-a-day call limit, so if it doesn't finish, rerun it the next day and it continues. Ctrl+C is safe at any point.
- After that, each run adds the missing days with one bulk call per day. Any stock that split or paid a dividend that day gets its history re-downloaded, so adjusted prices stay consistent.
- Run `fetch` each evening, or have it scheduled, to stay current.

**Notes**

- The panel keeps only tickers that were tradable at some point under the universe rules (price, dollar volume, history), and stores prices as float32 to save memory. Expect roughly 6,000–10,000 tickers.
- EODHD's own help pages say a paid plan doesn't guarantee complete history for every ticker. Spot-check a few known delistings and splits before trusting results.
- **Distress delistings:** a stock that disappears after falling more than 50% in its last 60 days, or below $1, is sold at its last price minus 50% (`delisting:` in the settings). Buyouts and ticker changes keep their last price.
- **Reused symbols:** when a ticker was reused by a newer company, only the current company's history is downloaded. For example, BBBY is the former Overstock, not the retailer that went bankrupt in 2023. `fetch-reference` reports how many symbols this affects.
- **Memory:** with the full 2005–2026 history, expect peaks of roughly 5–7 GB during screens and backtests. On a machine with 8 GB, set `panel: start_date: "2010-01-01"` or raise `min_dollar_volume` in `config/settings.yaml`, then run `python -m analyst build`. Both make every table smaller. Keep `n_jobs: 1` for sweeps on a smaller machine.
- **Partial days:** downloads stop at yesterday, and the panel leaves out any trailing day that only a few tickers have prices for.
- **8-K filings** (`fetch-filings`) give the `filing_8k` indicator: 1 if an 8-K became knowable in the last few days (accepted at or after 4 pm Eastern counts the next trading day; `earnings=1` keeps only Item 2.02). Like sectors, filings are matched through the SEC's current ticker list, so delisted companies have none and read as 0; `filing_coverage` marks which stocks were looked up. Rerun it to add new filings; each rerun changes the data version, so cached features recompute once.
- Sector labels come from SEC industry codes mapped to 11 sectors. That's approximate, and delisted companies stay unlabelled.
- ETFs are in the universe by default. Leveraged and inverse funds are labelled from their names and can be switched off with `include_leveraged: false` or `include_inverse: false`. To fix any label, add it to `config/asset_overrides.yaml`:

  ```yaml
  SH: {inverse: true}
  JPST: {leveraged: false}
  AAPL: {sector: Technology}
  ```

- The Massive downloader is still available (`source: massive`). It's free, but only goes back 2 years.

## Morning run

`./morning.sh` pulls the latest code and runs the free diagnostics the testing lead has cleared, stopping at the first error, then prints the path of one combined report to paste back. Nothing in it spends a test. To keep a laptop awake while it runs: `systemd-inhibit --what=sleep:idle --why="morning run" ./morning.sh`. Today it runs:

1. the listing check (`listing-check`: universe members on non-US exchanges or in another currency, plus stocks whose numbers don't fit a US label, such as a foreign listing the vendor files under NYSE; 4 API calls). Confirmed names go in `config/universe_exclusions.yaml` and never enter the universe. It also counts fund-labelled members with no ISIN and how many warrants, units, rights and baby bonds the rule below keeps out. Then the volume check (`volume-check`): how many tickers trip each level test, every specially treated ticker with both readings of its dollar volume, old against new by year, and year-by-year timelines of the raw numbers for a few named tickers (`--tickers A,B` adds more)
2. the insider files re-read once to store officer/director roles (no new download), and the count of purchases dropped for impossible dates
3. the 8-Ks fetched once more so delisted and renamed companies are covered too (15-30 min), then the acceptance hours in New York time
4. the XBRL file re-read once for the R9-1 fields (no new download), then a coverage table by year
5. the R8-1b noise level (`neutral insider_cluster:min_insiders=1 --matched --se-only`)
6. the R9-1 model's noise level (`wide --se-only`); the first run computes about 38 features (30-60 min), later runs read the cache
7. a cache cleanup: cache files not used in the last 5 days are deleted (`cache-prune`; each cache file belongs to one data version, so old ones are never read again). The nightly run does the same

**Dollar volume means the money that changed hands.** The $5M universe filter, the liquid half and the `turnover` feature (dollar volume over market value) all use one number, built with the panel (`analyst/data/dollarvolume.py`). Every ticker starts on the documented reading: adjusted close times the vendor's volume, with the scaling from later dividends taken out (the vendor documents its volume as split-adjusted, and across thousands of splits it is). Before 2026-12-04 the dividend scaling was left in, so a stock that went on to pay a lot of dividends looked less liquid in the past than it was (tests 39 and 40 ran on that). For a few tickers the adjusted close carries factors the volume was never adjusted for, and the documented number comes out impossible. Impossible is a level test, printed by the volume check: (T1) on the days a 12-for-1 or larger reverse split still lies ahead, a median above $5B a day; (T2, stocks only) a lifetime median above $15B a day or above SPY's. Only then is raw close times volume used instead, and if that fails the same tests the ticker's dollar volume is left missing and it never enters the universe. How volume moves around each split is printed but decides nothing.

**Pinned adjusted prices are removed.** The vendor caps its adjusted close at $1,000,000, so for a ticker with huge later reverse splits (Weatherford before 2009, DryShips before 2016, UVXY before 2017) the adjusted price sits still for years while the real price moves: every return is zero, then one cliff. Where the adjusted close is unchanged while the raw close moved on 8 or more of the 21 days around a day (for a ticker with 20 or more such days), the panel removes the bar: no return, no dollar volume, not in the universe. The volume check lists every such ticker with its first and last pinned day.

**Warrants, units, rights and baby bonds are not shares.** The vendor files them as common stock. A ticker ending in -WS, -WT, -W, -U, -UN, -R or -RT, or a name that says warrant, units, rights, notes due, debentures and the like, gets the asset type `not shares` and never enters the universe. `config/asset_overrides.yaml` can put one back.

R9-1 (`analyst/wide.py`, plan in `research/plans/r9-1-wide-model.md`) is one gradient-boosted tree model on insider buying, 8-K filings, company financials and price context, with every setting frozen. `python -m analyst wide --se-only` prints only how noisy its out-of-sample result is (the average is hidden); `wide --log` is the test and counts as two in the run log (the model and the plain composite it's compared with), so run it only when the testing lead clears it. `wide --delay 1` is the delay check for after the test: the same run with every input read one trading day late (a result that depends on seeing a day ahead falls apart, a real one barely moves). It is not a test: it refuses `--log`, writes nothing to the run log, and stops if the setup differs from the counted run's. The model's book (`analyst/widebook.py`, one frozen design) has two commands. `wide --book-counts` prints counts only, with no returns and nothing logged: how many names clear the buy bar at each check, how many are held, buys and sells per check, and how long holdings last. `wide --book --log` is the book's test, counted once in the run log, and it refuses to run a second time. The rule: each test year has a buy bar fixed before the year starts (the 98th percentile of that year's model's forecasts on its own training rows); every 21 trading days the book buys each ranked name at or above the bar, highest forecast first, up to 50 holdings of 2% each in fractional shares; a holding is kept while it is in the top fifth of its volatility and sector bucket or still over the bar, and sold at 273 trading days at the latest; money not in stocks sits in SPY; four books start on different days of the cycle and the result is their average. The report reads the cost rule on the whole book (how much of the gain over the matched blend, before any trading cost, the costs took) and compares the stock part with the equal-weight universe only on days the book had money in stocks, per year invested. `python -m analyst wide --pool-se` is R23-1's noise run (`analyst/widepool.py`, plan in `research/plans/r23-1-large-company-pool.md`): the same forecasts among the 500 most-traded SEC-matched stocks, top 100 against the whole 500; it prints only how noisy that measure is and the counts, hides the average, and is never logged. All three commands stop unless their forecasts reproduce the counted run's spread period by period. Before fitting, it checks each data family's coverage for names that later delisted against names that survived. A year trips if the delisted coverage is under 80% of the survivors'. If the tripped years are one unbroken run at the start of training (the years the data was being phased in, 2009 and 2010 for financial statements), the family's features are blanked for every row through the end of the last tripped year and the family stays in after that. A trip in any later year leaves the family out, and `wide --log` then refuses to run. `python -m analyst wide --match-check` is a free data check: stocks matched to an SEC company against unmatched stocks. If that gap is outside plus or minus 0.05% per period, `wide` takes the unmatched stocks out of its training rows, test rows and comparison buckets by itself (funds stay) and the report says so with the row counts before and after. If more than 25 fund-labelled tickers with no ISIN were ever in the universe (most likely foreign lines under a US label; the count comes from the last listing check), they all leave the model's rows too; at 25 or fewer they stay and the testing lead reviews the names. `wide --log` only runs after a `wide --se-only`, and refuses if the matched-stocks decision, the fund rule's outcome, the exclusions file or the blanked families differ from that noise run. The training start is a recorded setting in `config/r9_1_wide.yaml`. Indicators from XBRL: `gross_profitability`, `accruals`, `asset_growth`, `share_issuance`, `market_cap`, `turnover`, `book_to_market`, `earnings_yield`, `roe`, `leverage`, `sue` (earnings surprise against the same quarter a year before). From insider filings: `insider_cluster`, `insider_buyers`, `insider_buy_size`, `insider_days_since`, `insider_officer_share`. From 8-Ks: `filing_8k`, `days_to_earnings`.

Sleeve A and R23-2 (`analyst/sleeve_vol.py`, written up in `research/rounds/round-20.md`) are one rule with two ceilings: after each close, hold 15% divided by SPY's recent volatility (a day 20 trading days back counts half as much as today), at most 100% of the money for sleeve A and 150% for R23-2; trade at the next open, and only when the target is more than 10 points from what is held. Money not in SPY earns the cash rate (FRED's DFF), money borrowed above 100% pays that plus 1% a year, and trades pay the cost model. `python -m analyst sleeve-vol --log` runs both over 2006-01-03 to 2024-11-29, works both out before showing either, records each once in the run log as a sleeve and refuses a second run. Sleeve A is judged by the risk-tool rule; R23-2 by its own (more return than SPY, Sharpe above cash not much worse, no deeper worst fall, no worse worst month), and a pass there means more return for more risk, not an edge. There are no switches and no unlogged look.

`python -m analyst spread-check` (`analyst/spread.py`, fixed in `research/rounds/round-21.md`) estimates the gap between buying and selling prices from daily open, high, low and close with the published EDGE estimator, through its authors' package (`pip install bidask`, no API key): 252 trading days of bars per estimate, at least 126 of them present. It prints the median estimate by tenth of dollar volume beside each tenth's daily swing and the blank reading (what the estimate shows with no gap at all, about 0.06 x the swing), for the liquid and the less-traded half, by year, and in a table of dollar-volume fifths by daily-swing thirds that says whether it is seeing gaps or only volatility (in each third the least-traded fifth must read above the most-traded fifth by more than its extra daily swing explains). Costs only: no return is computed and nothing is logged. A stock with no estimate would not be bought.

`python -m analyst volume-check --less-traded` (`analyst/data/lesstraded.py`) reads the data rules A to F as the testing lead restated them for the less-traded half of the universe, the half R19-1 works in: the split slopes for names in that half, rows on specially treated tickers and universe rows removed for a pinned price as a share of that half's rows by year (each at most 0.5% in every year 2009 to 2024, tickers named; every missing or pinned universe row counts, whichever half the old dollar volume put it in), and two description tables by year: rows with a missing bar in the next 21 trading days, and rows with no spread estimate (needs `bidask`). No return is computed and nothing is logged. If any of the rules is missed, nothing is run on returns until the testing lead rules on what it prints.

`python -m analyst wide-small --se-only` (`analyst/widesmall.py`, frozen in `research/plans/r19-1-less-traded-half.md`) is the noise run for R19-1: an R9-1-type model trained and measured in the less-traded half of the universe (members below the day's median dollar volume, stocks matched to an SEC company, with a spread estimate that day). It prints how noisy the measure is (periods, SD, SE) and never its average; what trading the top group would cost each period from the estimated spreads; counts; and the pool's own equal-weight return by year beside the liquid half's and SPY's, which is the yardstick and not the model. Nothing is logged. It runs only after the spread check and the data rules for this half have been read and hold. R9-1's own code path is unchanged: `wide.py` takes the pool as an optional argument and uses the liquid half when it is left out.

`python -m analyst refresh-inputs` and `python -m analyst insider-check` (`analyst/data/liveinputs.py`, `analyst/data/insiders_live.py`; rules in `research/plans/r9-1-wide-model.md`, "keeping the live inputs as fresh as the tested ones") get R9-1's inputs ready for its forward paper record. In the test the model knew every insider filing, 8-K and financial statement filed up to the day before; run live on the stored files it would have read insider purchases two to four months late (the SEC's quarterly tables) and the rest as of the last manual fetch. `refresh-inputs --fill` (once, about 5 hours, can be stopped and restarted) reads every day's Form 4s since the start of the last quarter the tables cover, by the tables' own rules, one row per transaction. `insider-check` then compares the two sources over the days both cover: at least 95 in 100 of the tables' purchases must be in the nightly files with the same filing number, company, insider, dates, shares and price, the nightly files may hold at most 5 in 100 the tables lack, and it prints the share of stock-days where the model's insider inputs would differ. It reads no returns. `refresh-inputs` with no flag is what a decision night runs (1 to 1.5 hours): the SEC company list, the Form 4 days not read yet, each company's recent 8-Ks, and the financial statements downloaded again and re-read; it then prints each input family's latest date. A family more than 5 trading days behind, or a step that failed (an error, or more than 1 in 100 requests unread), makes the night "inputs stale". `refresh-inputs --insiders` only tops up the Form 4 days. Once nightly files exist, `insiders.load` adds the purchases filed after the tables' last quarter; every earlier day's inputs are unchanged. Stored files are now replaced only when the new one is complete. None of this needs a key: the SEC asks only for a name and email in the request header, read from `sec.user_agent` in your local `config/settings.yaml`; prices use the key in `~/.bashrc` as always.

Sleeve B (`analyst/sleeve_b.py`, details in `research/plans/r14-multi-strategy.md`) is trend-following across five funds (SPY, EFA, IEF, GLD, VNQ): on the last trading day of each month a fund above the average of its last 10 month-end prices gets a fifth of the money for the next month, otherwise that fifth sits in cash at the cash rate; trades happen at the next open and pay the cost model. `python -m analyst sleeve-b --log` is the one run, logged as a sleeve, and it refuses a second. The report prints two rules, each with its own checklist: stand-alone (the risk-tool rule) and as a slice (70% SPY and 30% sleeve B against SPY alone and against 70% SPY with 30% cash). Which one gives the verdict is the constant `VERDICT` in the file, set once before the run.

Sleeve A2 (`analyst/sleeve_a2.py`, details in `research/plans/r14-multi-strategy.md`) judges covered calls on the S&P 500 as a risk tool, not as an edge: Cboe's BXM index less 0.5% a year for costs, against SPY with dividends, 2006-01-03 to 2024-11-29. `python -m analyst cboe-check` fetches the free index files first. `python -m analyst sleeve-a2 --rows` prints row counts per year only. `python -m analyst sleeve-a2 --log` is the one trial: it is recorded in the run log as a sleeve (the risk-tool family has its own count, so it doesn't raise the bar for the alpha tests), it refuses a second run, and it refuses a window that reaches the holdout. Its Sharpe is measured above the cash rate (FRED's DFF from `fetch-macro`, each day's rate / 100 / 252, taken off both the sleeve and SPY), so a holding watered down with cash earns no credit; it refuses to run when DFF doesn't cover the window, and `--rows` shows whether it does. The PUT index is shown from 2007 as description only, and the fund PBP checks whether the cost haircut was large enough.

Related pieces:
- `type: score` experiments trade one feature as it is (conviction = the day's percentile), with no fitted model. Example: `config/experiments/r6_2_composite.yaml`.
- `plan: rebalance_days: 21` trades only every 21 days; stops still act daily.
- `portfolio FILE --book-for N` logs a test's economics (kind "book") under test N without counting a new test.
- `neutral SPEC --matched` measures a 0/1 flag against look-alikes in the same volatility x sector bucket; periods with fewer than 15 flagged names count as zero.

## Nightly live run (shadow only)

`./nightly.sh` after the close: prices, then live news read by Claude (R7-4) and the fast-event log (R10-1). Nothing in it trades or spends a test.
- `news fetch` pulls the day's EODHD articles for the liquid half (about 20,000 of the 100,000 daily calls). `news score` prints a cost estimate only; it sends the Claude Haiku batch only with `--submit --max-usd X` (in the script: `NEWS_MAX_USD=1.00 ./nightly.sh`). `news collect` stores the scores the next night. Company names are replaced by "Company A" before scoring, and scores are stored append-only with the model and prompt version.
- The brief shows a "News (shadow)" column once scores exist. It is never used to pick or trade until its pre-registered trial is read (research/plans/r7-4-llm-news-scoring.md).
- `edgar-daily` reads tonight's Form 4s, 8-Ks, first Schedule 13Ds (a holder discloses 5% or more) and late-filing notices (NT 10-K, NT 10-Q) straight from EDGAR with their acceptance times (and catches up on any missed weekday). Earnings 8-Ks keep their press release, which `news score` sends to Claude with the same prompt as news.
- `events update` logs each news item, 8-K, insider buy, first 13D and late-filing notice with its real time (the last two for description only, in no trial), forward from the first run only, and fills in market-adjusted returns up to our next-open fill and 1, 5 and 21 days after it. `events report --month YYYY-MM` is the monthly summary by event type.
- Keys: `ANTHROPIC_API_KEY` in ~/.bashrc, or `ant auth login`; install the SDK with `pip install -e ".[news]"`.

## Research group

`research/` is where trading papers get turned into ideas worth testing, one "round" at a time. `research/README.md` explains the method and the scoring sheet, `papers.csv` and `ideas.csv` record every paper and idea reviewed, and `rounds/` holds each round's write-up.

```bash
python -m analyst.research status      # ideas ranked by score, with status
python -m analyst.research check       # catch mistakes in the two logs
python -m analyst.research new-round   # start the next round (then see research/PROMPT.md)
```

## Layout

```
config/settings.yaml            universe rules, horizon, costs, gates, data sources
config/experiments/*.yaml       experiments
analyst/indicators/library.py   starter indicator pool
analyst/indicators/mine.py      your indicators
analyst/data/                   EODHD, Massive, FRED, SEC and synthetic loaders; the panel
analyst/features.py             feature cache and transforms
analyst/labels.py               forward excess returns and costs
analyst/backtest.py             walk-forward, purging, models, calibration
analyst/experiments.py          screen, setup, model, sweep, portfolio, holdout
analyst/conviction.py           conviction scores and tiers
analyst/portfolio.py            portfolio simulator and risk monitor
analyst/stopcheck.py            did the stop help? stop-outs vs holding to the planned exit
analyst/diagnostics.py          swap check, decay curve, and helpers shared with the stop check
analyst/live.py                 tonight's scores and the write-once prediction log
analyst/macro.py                market check and each stock's sensitivity to macro series
analyst/brief.py                the HTML brief
analyst/metrics.py              bootstrap, calibration, multiple-testing bar
analyst/runlog.py               experiment log and holdout lock
tests/                          lookahead, labels, purging, holdout guard, portfolio rules
```

## Not built yet

- Your real holdings in the brief (it runs a paper account today)
- Scheduling the nightly fetch and brief
- Earnings dates and news event labels (phase 4)
- Peer-group shrinkage for single-stock setup statistics
- ALFRED vintages for revised macro series
