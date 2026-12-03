# Stock Analyst: starter codebase

A toolkit for testing stock indicators quickly without fooling yourself. You write an indicator as a few lines of Python, then one command tests it, logs the result and tells you whether it passed the design doc's gates.

It runs offline on synthetic data out of the box, so you can learn the workflow before paying for anything.

## Setup

Requires Python 3.11 or newer.

```bash
pip install -r requirements.txt       # pyarrow is optional but makes storage faster
python -m analyst fetch               # synthetic market: 400 stocks, 2014-2026, works offline
python -m pytest                      # 25 checks, including the lookahead test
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

# 6. Once, when the model is final: test it on the locked holdout years
python -m analyst holdout config/experiments/baseline.yaml
```

`python -m analyst indicators` lists every indicator and its parameters.

## Why it's fast

- **Cached features.** Each feature is cached under a key built from its own source code, its parameters and the data version. If you edit one indicator, only that one is recomputed. If nothing changed, everything loads from disk.
- **One table per field.** Prices are held as date × ticker tables, so an indicator is one vectorized line across all stocks.
- **Parallel sweeps.** Candidates run side by side. An unchanged baseline is reused from the log instead of rerun.
- **Typical times on a 2-core machine** (2,000 synthetic stocks, 13 years): a screen takes about 5 seconds, a full walk-forward backtest about 6 seconds, and a sweep of 3 candidates about 16 seconds.

## Why the results can be trusted

These come from the design doc's safeguards, and they're built in so you can't skip them:

| Trap | What the code does |
| --- | --- |
| Survivorship bias | Delisted stocks stay in the data. If a stock delists while you'd hold it, the exit is its last traded price. |
| Lookahead | Entry is the next day's open. Macro series are shifted by their release lag. `tests/test_no_lookahead.py` checks every indicator automatically, including yours. |
| Rising market posing as skill | The target is the return relative to the market over the same window. |
| Costs | Costs are charged by liquidity bucket, and every result is also rerun with costs doubled. |
| Overlapping windows, clustering | Returns are averaged per day before averaging across days. Confidence intervals use a block bootstrap over days. |
| Data mining | Every test is logged, failures included. The significance bar tightens with each one (Šidák correction). |
| Peeking | The last 2 years are locked. `holdout` allows one look and records it. |
| Overfitting to one period | Walk-forward testing: each year is predicted by a model trained only on earlier years, with a purge gap between them. |

Each run gets a report (`runs/<run id>/report.md`) with its gates, regime and year breakdowns, and calibration table, plus a row in `runs/log.csv`.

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

**Model** (`config/experiments/baseline.yaml`): a list of features plus a model. `kind: linear` is the default and the best place to start, because trees tend to fit noise when the signal is weak. `target: excess` ranks stocks by expected size of the move, and `target: win` ranks by whether a stock beats the market.

**Setup** (`config/experiments/oversold_uptrend.yaml`): plain rules with no model. Every past match is scored. The operators are `>`, `>=`, `<`, `<=`, `==` and `between: [lo, hi]`.

Write a one-line `hypothesis:` for each experiment. It's one of the gates.

## Switching to real data

1. Get a free key from Massive (formerly Polygon) and from FRED.
2. In `config/settings.yaml`, set `source: massive`.
3. Delete the synthetic data and results: `rm -rf data cache runs`. The holdout lock and the test count start over.
4. Fetch the data:

   ```bash
   export MASSIVE_API_KEY=...  FRED_API_KEY=...
   python -m analyst fetch          # first run about 2 years of days at 5 calls/min (~100 min); later runs only fetch new days
   python -m analyst fetch-macro
   ```

The Massive and FRED downloaders are written against their documented endpoints, but they haven't been run against live keys yet. Check that your plan includes the daily market summary endpoint. Two years of history is enough to build and debug the pipeline, but not enough to trust results. For 20+ years, see the cost plan in the design doc.

## Layout

```
config/settings.yaml            universe rules, horizon, costs, gates, data sources
config/experiments/*.yaml       experiments
analyst/indicators/library.py   starter indicator pool
analyst/indicators/mine.py      your indicators
analyst/data/                   synthetic, Massive and FRED loaders; the panel
analyst/features.py             feature cache and transforms
analyst/labels.py               forward excess returns and costs
analyst/backtest.py             walk-forward, purging, models, calibration
analyst/experiments.py          screen, setup, model, sweep, holdout
analyst/metrics.py              bootstrap, calibration, multiple-testing bar
analyst/runlog.py               experiment log and holdout lock
tests/                          lookahead, labels, purging, holdout guard
```

## Not built yet

- Sector mapping, so excess return is measured against the stock's sector instead of the whole market
- Earnings dates and news event labels (phase 4 in the design doc)
- The nightly `brief` command and prediction log (phase 3)
- Peer-group shrinkage for single-stock setup statistics
- ALFRED vintages for revised macro series
