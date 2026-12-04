# Strategy factory

A nightly loop that develops, tests and validates **timing strategies** (hold one ETF or cash,
rotate among a few ETFs) on end-of-day data. It follows the workflow of the article "How to
Develop Trading Strategies 24/7", with this repo's own engine in place of the paid platform.

The division of labour is the article's: **people and Claude decide what to test; deterministic
code does every calculation.** No number on the dashboard or in the brief is typed by anyone.

## What it is for (learned on the first real run, 2026-12-04)

The luck tests need a lot of independent bets. On four years of daily prices, luck alone
produces a Sharpe near 1.0 often enough that a strategy has to beat that to pass. Short-hold
ideas that trade often can; slow ideas (trend following, rotation, volatility targeting) score
about 0.7 even when they are real, so the factory cannot tell them from luck. Slow ideas are
therefore parked here (`_parked-*.yaml`). That kind of idea is judged through sleeves A and B
under the risk-tool rules in `testing/LEDGER.md` (smaller drops without giving up much Sharpe).

**Power check.** Every spec states `expected_sharpe`, written before the run. The factory
shuffles the history first, without looking at the real result, to see what luck produces on
that instrument and window. If the expected Sharpe could not beat it, the idea is marked
"not testable here": no trial is spent and the real history stays unseen.

## The loop

1. **Idea.** A spec file in this folder (copy `_template.yaml`). It must say what the strategy
   does, why it should work, and **who loses on the other side**. It also fixes the range of
   settings to sweep. Research writes these; they arrive on your machine with `git pull`.
2. **Registry check.** Every ticker is checked against the price data each night (exists, still
   trades, liquid, not leveraged or inverse, few missing days). A spec with a bad ticker is not run.
3. **Four gates, in order, stop at the first failure:**

   | Gate | Question | Passes when |
   |---|---|---|
   | 1. Sweep | Does it work on the 4 development years, over a range of settings? | The middle of the best plateau has Sharpe of 0.5 or more, at least half of all settings make money, and the neighbours of the chosen setting all do. A single lucky spike fails. |
   | 2. Shuffle test | Could luck have done that? | Fewer than 1% of 1,000+ shuffled histories do as well, with the whole sweep rerun on each one. |
   | 3. Walk-forward | Does it work on later years, re-picking the setting every 21 trading days from the past only? | Positive Sharpe and gains bigger than losses, after costs. |
   | 4. Walk-forward shuffle test | Could luck have done that? | Fewer than 1% of 200+ shuffled histories do as well (5% if there is under 2 years). |

4. **Log.** Every spec, pass or fail, gets a row in `runs/log.csv` (kind `factory`) and
   `runs/factory/trials.csv`, with the reason.
5. **Dashboard and brief.** `runs/factory/dashboard.html` shows every strategy tested;
   `runs/factory/brief.md` lists survivors, rejections and one decision for you.
6. **Paper trading.** A survivor is paper traded automatically. Real money only by your decision.

## What keeps it honest

- **The holdout is never read.** Tests stop at the locked holdout start in `runs/holdout.json`.
- **Every spec is a trial.** The factory has its own family count, and the p needed gets
  stricter with every spec tried (Sidak): 1 spec p < 0.05, 5 specs p < 0.0102, 50 specs
  p < 0.00103. Each gate has to beat both the article's threshold and that bar.
- **Enough shuffles.** The smallest p a test can show is 1 / (shuffles + 1), so the number of
  shuffles is at least 3 / bar. Every p is reported with its count.
- **At most 3 new specs a night,** and only ones already written down. Nothing invents ideas
  and tests them unattended.
- **A spec is frozen once tested.** To change it, copy it under a new id (a new trial).
- **Results from the walk-forward never choose between strategies.** Each one passes or fails
  against thresholds fixed beforehand.
- **Size check.** Gate 2 is run on random-entry strategies that have no edge by construction;
  about 5% of them should get p below 0.05. The nightly run does this once for every
  instrument the queued specs trade and the brief reports it. If it is flagged for an
  instrument, a 4-gate pass there is **held for the testing lead** and does not start paper
  trading. The strict version (many separate no-edge histories) is a unit test.
- **Gate settings are frozen.** Thresholds, costs and windows are hashed into every trial row
  (`gate_config`); a change between trials is flagged in the brief.
- **Beating luck is not beating holding.** Every walk-forward result is shown next to buy and
  hold of the same instrument and of SPY (gain per year, Sharpe, worst drop). A strategy that
  trails both on return and Sharpe is labelled "beat luck, did not beat holding".

How a history is shuffled: single days are re-ordered (overnight gaps and the day's shape
separately), and each day is rescaled to the usual size of moves where it lands. So calm and
stormy spells stay where they were, the total move is identical, and every instrument gets the
same re-ordering, but the order of ups and downs is random. One known gap: the shuffle removes
the link between falling prices and rising volatility, so a rule that leaves when volatility is
high can beat it without skill. For the risk sleeves (A, A2, B in `research/plans/r14-multi-strategy.md`)
a factory pass is supporting evidence only; the testing ledger's risk-tool rules stay the verdict.

## From a pass to real money

| Stage | What happens | Who moves it on |
|---|---|---|
| PAPER | Nightly target logged in `runs/factory/paper/` for 10 trading days. An implementation check: do live signals and fills match what the backtest assumed? Ten days say nothing about whether the edge is real | automatic |
| MATCH | Paper result is inside the range the walk-forward saw for 10-day stretches | automatic |
| LIVE SMALL | You place the orders from the brief at a fraction of the planned size | you: `python -m analyst factory stage <id> live_small` |
| FULL SIZE | Only after weeks of clean results that keep matching | you: `... stage <id> full_size` |

There is no broker connection. The brief lists the orders for the next open.

The paper ledger is one plain CSV per strategy (`runs/factory/paper/<id>.csv`: date, ticker,
target weight, dollars, fill at the next open, mark at the following open, profit, stage), with
stages in `runs/factory/stages.json`. It is append-only and holds nothing strategy-specific, so
a later agent-driven paper trader can write the same ledger and come under the same limits and
kill switch.

## Risk limits (`factory.risk` in settings; defaults in `analyst/config.py`)

| Limit | Default | Meaning |
|---|---|---|
| Sleeve | 10% of $385,000 | each strategy's share of the account |
| Max risk per trade | 0.5% of the account | a position is cut down until a bad day (about the worst in a hundred) costs no more |
| Max open positions | 5 | across all factory strategies |
| Max daily loss | 1% of the account | trips the kill switch |
| Drift | below the walk-forward's 5th percentile | that strategy is stopped and you're alerted |

**Kill switch:** the file `runs/factory/KILL`. While it exists every target is cash. It is created
automatically on a daily-loss breach, or by you (`touch runs/factory/KILL`). Only you delete it.

## Commands

```bash
systemd-inhibit --what=sleep:handle-lid-switch ./factory.sh   # one nightly run now (factory.sh also keeps the machine awake by itself)
./scripts/install-factory-timer.sh        # every weekday at 21:00
python -m analyst factory status          # trials so far, verdicts, queue, kill switch
python -m analyst factory rules           # the rule library
python -m analyst factory registry        # refresh and show the asset registry
```

Rules live in `analyst/factory/rules.py`. A new kind of strategy needs a new rule there (a few
lines) plus a spec here.
