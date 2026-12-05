# Results ledger

The testing side of the research → build → test loop. Research (`research/`) proposes ideas and
writes down the expected return before any test. The build side turns an idea into an experiment
file. This ledger records what each real-data run showed and the verdict, in plain words, so a
result is judged once and not re-argued later.

`runs/log.csv` stays the official, append-only count of tests (it sets the significance bar).
This file is the human-readable judgement on top of it.

## How a result is judged

1. **Is it a bug?** Look for impossible numbers (a decile spread of +1,000% in 10 days), empty or
   frozen years (`python testing/years.py`), and anything that uses tomorrow's data today.
2. **Is there an edge before tuning?** The picks must beat the market after costs in the model
   test. A better Sharpe that comes only from holding calmer, lower-beta stocks is not an edge
   (research idea R1-X4, dropped).
3. **Did it clear the bar?** p below the Sidak bar for its test number, and the gates.
4. **Does it match the pre-registered expectation** in `research/ideas.csv`? A result far above
   it is a reason to look for a bug, not to celebrate.
5. **Only then tune exits and sizing.** Stop width, hold length and swap rules are tested only on
   a strategy that has already shown an edge. Tuning a strategy with no edge spends tests and
   finds noise.
6. **Does the book beat simply buying the S&P 500?** Every portfolio-level (G4) verdict shows two
   benchmarks: the equal-weight universe (what the signal is measured against) and buy-and-hold
   SPY with dividends reinvested and one round trip of cost (Derek, 2026-12-04). A strategy that
   trails SPY after costs is not worth running, whatever its edge over the universe.

## Test budget

| As of | Tests in the log | Bar (Sidak, alpha 5%) | Distinct ideas actually tried |
|---|---|---|---|
| 2026-12-04 | 39 | p < 0.0013 | about 14 (23 of the 35 screens ran on prices before the cleaning fix, and 11 of those repeat each other exactly) |
| 2026-12-04, after tests 41-42 | 42 | test 43 needs p < 0.00119 | about 17. One pass so far: R9-1 at G1 (test 41) |
| 2026-12-04, after test 43 | 43 | test 44 needs p < 0.00117 | about 17. One pass so far: R9-1 at G1 (test 41); its book (test 43) survived costs but trailed SPY |

Every further test lowers the bar a little: test 50 needs p < 0.00103, test 100 needs p < 0.00051.
Spend tests on ideas research scored highest, one pre-registered version each.

## Factory family (timing strategies, agreed 2026-12-04)

`analyst/factory` tests hold-or-cash and small-rotation strategies on single ETFs through four
gates (sweep with plateau check, in-sample shuffle test, walk-forward, walk-forward shuffle
test). Rules frozen before its first real-data run:

- **Own family.** Rows have kind `factory` in `runs/log.csv`. They do not change the alpha
  family's count or bar above. Gate results are in the row's headline and in
  `runs/factory/trials.csv` (columns g1 to g4).
- **Every spec that enters gate 1 is one trial.** The sweep is the search, so it is counted
  whether or not the spec gets further. The bar for trial n is 1 - 0.95^(1/n), and each
  shuffle test has to beat the stricter of that bar and the article's threshold (1%; 5% for a
  walk-forward under 2 years).
- **The shuffle tests rerun the whole sweep and the same selection rule on every shuffled
  history,** and compare the real selected result with that distribution.
- **Shuffles: at least 3 / bar** (and at least 1,000 in-sample, 200 walk-forward). p is
  reported with its count. A run stops early once it can no longer pass; its p is then a lower bound.
- **Null: volatility-preserving single-day shuffle,** the same day order for every instrument
  in a spec. A 20-day block shuffle was tried first and rejected: a planted 1-day momentum
  pattern was invisible to it (`tests/test_factory.py`). The shuffle mode is part of the spec;
  block mode only if the spec names it before the run. Running both is two trials.
- **Size check** (`python -m analyst factory sizecheck TICKER...`, no trial; run automatically
  once per instrument the queued specs trade): gate 2 on random-entry rules on that
  instrument's real history. If it is flagged or missing for an instrument, a 4-gate pass there
  is reported as "held for the testing lead" and starts no paper trading. About 5% of p-values should be at or below 0.05. It is
  reported in the brief and flagged when high, but does not block: the runs share one history,
  so a history with long trends gives random holds extra lucky and unlucky results. The strict
  check, on many independent no-edge (GARCH, fat-tailed) histories with a real price rule swept
  as gate 2 does, is a unit test: measured 3-4% at p <= 0.05 over 150 histories x 59 shuffles.
- Fixed while building: the first version of the volatility rescaling shrank big days (each
  day was in its own volatility estimate), which made shuffled histories too smooth and p too
  small in falling markets (16% at p <= 0.05). Now each day is left out of its own estimate and
  the shuffled history's overall bumpiness is matched to the real one.
- **Known limitation.** The shuffle removes the link between falling prices and rising
  volatility. A rule that goes to cash when volatility is high, or when price is below an
  average, can beat this null partly from that link. For sleeves A, A2 and B a factory pass is
  supporting evidence only; the risk-tool judgment (Sharpe gap vs SPY, drawdown, worst month)
  stays the verdict.
- **Gate settings frozen:** thresholds, cost, windows and shuffle mode are hashed into each
  trial row and results file (`gate_config`); a change from the previous trial is flagged.
- **Benchmarks:** walk-forward results are shown next to buy and hold of the same instrument
  and of SPY. Trailing both on return and Sharpe is labelled "beat luck, did not beat holding".
- **Paper stage** (10 days) is an implementation check only; it says nothing about edge.
- **Holdout:** never read by the factory. **At most 3 new specs a night,** each written down
  in `config/factory/` beforehand. A tested spec is frozen; a changed one needs a new id.
- A factory pass leads to paper trading, not to money. See `config/factory/README.md`.

## Entries

### 2026-12-03 · Screens batch 1 and 2 (23 runs) · VOID, data bug
Decile spreads of +150% to +1,046% per 10 days are impossible. They came from vendor price errors,
fixed in `32793ee` (Clean vendor price errors). They still count in the log, which makes the bar
stricter than it needs to be (safe, not harmful).

### 2026-12-03 · Screens batch 3 (12 single indicators) · NO EDGE ON THEIR OWN
After the fix, every top-minus-bottom-decile spread is under half a percent per 10 days, before
costs. The only ranges that exclude zero point the "wrong" way for a buyer (calm beats volatile:
atr_pct -0.44%, bb_width -0.35%; recent losers bounce: ret -0.22%) or are tiny (rel_volume
+0.10%). None is big enough to pay a 10-50 bps round trip alone. Expected from research round 2.

### 2026-12-03 · combo_v1 model (test 36) · FAILED
Top 10% picks: -0.23% vs market per 10 days after costs (90% range -0.37% to -0.11%), AUC 0.510.
Combining four weak signals did not make a strong one; after costs the picks lose.

### 2026-12-03 · combo_v1 portfolio (tests 37-38) · FAILED
$385k to $1.00M, 5.8%/yr vs market 6.4%. Sharpe 0.51 vs 0.39 and the smaller drawdown come from
beta 0.41 (calm stocks, ~87% invested), not from skill: daily excess return is slightly negative,
p = 0.75. Test 37 was the same run with a benchmark bug, fixed in `707566f`.

### 2026-12-04 · combo_v1 stop check (diagnostic, no test) · INCONCLUSIVE, DON'T TUNE YET
- Raw: holding stopped-out trades to day 10 would have been +0.32% of the position better
  (90% range +0.01% to +0.61%). The tool's headline says "the stop cost money" from this number.
- But much of that is just the market drifting up over the extra days. After taking it out:
  +0.15% (range -0.14% to +0.41%), which includes zero. Can't tell.
- The stop helped in crash years (2008, 2020, 2022) and cost money in calm ones. That is what a
  stop is for: insurance, which costs a little in normal years.
- The comparison assumes the trade would have been held to day 10, but 75% of trades are swapped
  out after about 6.5 days, so the real alternative is shorter.
- **Data check (2026-12-04, `testing/years.py`):** the book was **empty**, not frozen. 2010 had
  3 buys and 0.4 positions on average (3% invested); 2011 had 4 buys and 0.2 positions (1%).
  Every other year: 400-750 buys, 12-18 positions, ~99% invested. No sell in any year was held
  60+ days, so the "stale stop" idea is ruled out. Almost no stock reached conviction 60 in the
  2010 and 2011 test folds. Likely cause: those folds calibrate on the late part of their
  training window, which is the 2008-09 crash and rebound, so calm-market predictions in
  2010-11 look weak by comparison. Next check: `python testing/conviction_years.py
  config/experiments/combo_v1.yaml` shows which filter shut the door.
- **Cause found (2026-12-04, `testing/conviction_years.py`):** the "chance of beating the
  market above the base rate" filter passed almost no stock-day in 2010 (under 0.05%) and 2011,
  against 54-96% in other years. Expected value and conviction looked normal. That filter compares
  a probability calibrated on the late training window (2008-09 for these folds) with a base rate
  from the earlier, fitting part of the window. In 2008-09 the model's ranking did not line up
  with winners (risky, beaten-down stocks led the rebound; the model prefers calm ones), so the
  calibration went flat at a win rate just below the base rate, and nothing qualified. It is not
  lookahead. It is partly the filter doing its job (the model had no recent evidence of an edge)
  and partly a mismatch (two different windows). Asked development to take the base rate from the
  same window as the calibration and to warn when a fold's calibration is flat.
- **Consequence:** 2 of the 17 years in every portfolio result so far were held in cash, which
  distorts CAGR, Sharpe and drawdown. The model test is unaffected (it scores the top 10%
  every day regardless of conviction).
- **Verdict:** no stop-width tests on combo_v1. Revisit stops on the first strategy with an edge.

### 2026-12-04 · R1-1 quiet sector-relative reversal, rules version (test 39) · KILLED
744,357 matches on 4,751 days (about 157 a day). -0.30% vs market per 10 days after costs (90%
range -0.41% to -0.19%); -0.55% with costs doubled, so costs average about 0.25% a round trip
and the return before costs is about -0.05%. Negative in all three market regimes, win rate
48.5% vs 49.4% base, p = 1.0. Pre-registered expectation was +0.10%; it came in below zero
before costs, so there is nothing for a filter (R4-1 8-K flag) to sharpen. R4-1 is not run.

**What this says about the queue.** Average round-trip cost on these picks is about 0.25%, but
every pre-registered expectation in `research/ideas.csv` is 0.10% or less per 10 days. By
research's own numbers, no idea in the queue can clear costs at a 10-day hold. Until that
changes, further tests are expected to fail. The free diagnostics (edge-decay curve, swap check,
measured cost) should come first, and research should look for signals that are larger, last
longer (so the cost is spread over more days), or trade less.

### 2026-12-04 · Power check (`testing/power.py`, free) · WHAT A TEST CAN SEE
202 non-overlapping 21-day periods, 2008 to Oct 2024, liquid half of the universe, before costs.
Edge needed per period for t = 2.5 (the research rule for spending a test):

| portfolio | random picks | real signals (ret 20d, atr_pct, ma_ratio, rel_volume) |
|---|---|---|
| top quintile vs average | 0.09% | 0.18% to 0.72% |
| top decile vs average | 0.14% | 0.24% to 0.97% |
| top 20 names vs average | 0.40% | 0.68% to 1.54% |

- Real signals are 4-7 times noisier than random picks because they lean on a style (calm vs
  volatile, recent winners). Measuring a signal against similar stocks (same volatility bucket)
  should cut the noise toward the random floor, and makes 0.2-0.3% edges testable.
- A 20-stock book needs about 1.3-1.5% a month to be detectable. Book results are for economics,
  not for proving an edge.
- Clear effects are on the losing side: the 20 most volatile names trailed by about 2.5% a month
  and the 20 biggest one-month winners by about 2.7% (t about -4 and -5). Useful as an avoid list
  for a long-only book (idea R1-2).

### Exit rule for new tests (Derek, 2026-12-04)
Signal-based exits (R5-2): sell when a name leaves the hold band, with a time backstop. Each test
uses that one exit design, written into its spec beforehand; exits aren't tuned per test.

### 2026-12-04 · Cost audit, combo_v1 top 20 a day (`costcheck`, free) · KEEP THE COST MODEL
99% of picks are $50M+ names, charged 10 bps a round trip. Spread estimated from daily prices:
27 bps (Abdi-Ranaldo), 35 bps (Corwin-Schultz). The yearly Abdi-Ranaldo numbers swing from 0 to
75 bps, so for very liquid stocks these estimators mostly pick up volatility, not the spread (both
run high when prices swing). They give no evidence that the cost model overcharges, so there is no
case to lower it. If anything, 10 bps is on the cheap side for volatile years. Costs stay as set,
and the "costs doubled" gate stays as the guard. The fixed calibration now warns on flat folds:
2010, 2011 and 2014 for combo_v1.

### 2026-12-04 · Neutral power check (`testing/power.py --neutral`, free) · GATE FOR TEST 41 NOT MET YET
Standard error per 21 days of the style-neutral top-quintile spread: random 0.04%, rel_volume 0.06%,
atr_pct 0.12%, ret 20d 0.14%, ma_ratio 0.19%. Neutralizing cut the noise by more than half for the
volatility signal, but much less for momentum-type signals. Round 6 spends test 41 (R6-2 composite)
only if its SE is 0.10% or lower. For a composite that leans on momentum-type parts, 0.10-0.15% is
more likely, which would put its expected t near 1.7-2.5. The composite's own SE should be measured,
with its average hidden so the pre-registration stays clean, before deciding.

### 2026-12-04 · R6-2 six-signal composite, style-neutral (test 40) · KILLED
Style-neutral top quintile vs similar stocks: -0.03% per 21 days before costs, SE 0.10%, t = -0.29,
202 periods (2008 to Oct 2024), p = 0.74. Pre-registered: +0.25%. The 90% range (about -0.20% to
+0.13%) includes zero but excludes the expected edge, and the kill rule (spread at or below zero)
is met.

**Version note.** Derek ran it on commit 00a34c4, a few minutes before the spec was frozen at
e030467. Two definitions differ: the 52-week high used daily highs instead of closes, and
information discreteness was signed by the sector-relative return instead of the stock's own. These
are small changes to two of six parts, and they can't plausibly move a -0.03% result to +0.25%. The
result stands as test 40. The frozen version is **not** rerun: rerunning after seeing a result is
the kind of retry the test count exists to stop.

**What it means.** Six published price-and-volume signals, combined and measured fairly against
similar stocks, show no edge in liquid US stocks since 2008. Together with tests 36 and 39, that
closes off price-and-volume signals as a buy-side edge for this system. The remaining route is
information that isn't in prices: filings, news, insider trades, fundamentals (research rounds 2, 4
and 7).

### Forward paper trials (Derek's speed rule, 2026-12-04)
Ideas whose move happens within about a day (earnings, headlines, filing-day reactions, news
scores) are never backtested. They are logged forward (R10-1, R7-4) and stay descriptive for 6
months. After that, each event type gets one pre-registered paper trial. Those trials are their own
family, with their own Sidak count starting at 1, because forward data has never been searched.
The backtest count (`runs/log.csv`) is unchanged by them. A paper result is judged on the same
style-neutral spread, after the next-open fill and costs.

| Forward trial | Idea | Expected per 5 days (net of 0.25%) | Reads | Spec |
|---|---|---|---|---|
| F1 | LLM-scored news (R7-4) | +0.10% | 12 and 24 months | `research/plans/r10-1-live-event-trials.md` |
| F2 | LLM-scored earnings 8-K | +0.15% | 12 and 24 months | same |
| F3 | Insider purchases, live | +0.10% | 12 and 24 months | same |

Registered 2026-12-04, before any event was logged; closed to additions. Measure: style-neutral
5-day non-overlapping spread, entry at the next open, weeks with under 10 names count as no
exposure. Killed if at or below zero at either read. Bar: Sidak over 3 trials (p < 0.017), split
across the two reads (p < 0.0085 at each), so the 12-month look can't pass an idea on a lucky
year. With about 52 weekly periods by month 12, the first read is mainly a kill-or-continue check;
a pass is realistic only at 24 months.

### Book results use 4 rebalance offsets (R12-3, 2026-12-04)
Which day a monthly book rebalances can move its yearly return by several points on luck alone. So
every G4 book result is reported as four books, each starting on a different day of the
rebalance cycle (spread evenly across it), counted as **one** test. The headline is their average
(equivalent to one book split into four staggered parts), shown with the best and worst offset. A
result that only works on some offsets is treated as luck. Scope: end-of-day strategies only (Derek,
2026-12-04); intraday ideas are parked.

### Multi-strategy portfolio (R14, 2026-12-04)
- **Risk-tool family (own Sidak count, 3 trials, p < 0.017):** A vol-managed SPY core (R11-1), A2
  put-write / covered-call (R14-3), B ETF trend (R12-2). These aren't claims to beat the market,
  so each is judged as "not worse than SPY": the 90% bootstrap range of (sleeve Sharpe minus SPY
  Sharpe) must have its lower end above -0.10, and the worst drawdown and worst month must improve
  on SPY's. All three ideas are published and their history has been seen, so a pass means
  "consistent with the papers", nothing stronger. A2 is judged on index history (CBOE PUT, BXM)
  with a cost haircut, and on the tradable ETF from its launch as a check.
- **Combination rule, fixed before any sleeve result (not a trial):** equal active risk across
  the active sleeves that passed, each capped at 40%, core at least 40%, rebalanced quarterly
  with a 5-point band. Changing it after seeing sleeve results would count as a new trial.
- **Holdout:** one look, at the whole combined portfolio vs SPY, after every sleeve is final. Two
  years is too short to prove an edge (a Sharpe gap's error over 24 months is about 0.7), so this
  look is a **guard, not a proof**. Pre-registered fail: portfolio Sharpe more than 0.5 below
  SPY's, or a drawdown more than 1.5 times SPY's in the same window.
- **Diversification** is measured on monthly active returns (sleeve minus beta times SPY), over
  all months and separately over months when SPY fell. It's descriptive, not a test.

### 2026-12-04 · Data: mislabelled foreign listings in the universe · FIX IN, RERUN NEEDED
The listing check found HSBA (HSBC's London line, priced in pence) labelled as a US dollar stock,
with a "dollar volume" near $194 billion a day. It is now excluded through
`config/universe_exclusions.yaml`, and the check suggests others by their numbers (median dollar
volume over $15B, or no ISIN and no SEC id while trading over $1B a day). Names are added only
after review, with a reason.

- **Effect on tests 36-40:** a handful of names among about 4,000 a day, with returns winsorized,
  so those verdicts stand. They would not move a -0.30% or -0.03% result to a pass.
- **Effect on pending checks:** the R8-1b and R9-1 noise runs done before the exclusions are
  provisional. The gate decisions use a run made after the exclusion file is reviewed.
- **R9-1 (`wide --log`) stays uncleared** until: the listing check is clean, the survivor-coverage
  table is clean (a feature family is dropped if later-delisted names have under 80% of the
  survivors' coverage in any training year), and the post-exclusion SE is at or below 0.12%.
  The run logs two counted rows (R9-1 and the R13-6 simple composite).

### 2026-12-04 · Morning checks (free), run before the HSBA exclusion · PROVISIONAL
- **Data fixes confirmed.** Filing times now look like New York time (busy 6-9 am and 4-5 pm).
  1,933 insider purchases (0.48%) with impossible dates were dropped. 8-K coverage now includes
  delisted companies (9,249 tickers, up from 4,680).
- **Listing check.** SBER (Sberbank) has the same signature as HSBA: labelled NYSE and USD, no ISIN,
  peak "dollar volume" $72 billion. It should be excluded too. The 39 US-listed foreign companies
  with real ISINs (AZN, DB, TTE and so on) are fine.
- **R8-1b (any insider buy) · NO TEST.** Median 47 names a period, 99% of periods active, but SE
  0.13% per 21 days against a gate of 0.08%. At the expected +0.20% that is t of about 1.5.
  Insiders stay a model feature and forward trial F3.
- **R9-1 (wide tree model) · SE GATE MET, TEST NOT CLEARED.** SE 0.11% over 154 periods (gate
  0.12%). But the model that produced it is not the one written down:
  1. The survivor rule dropped the whole accounting (XBRL) family, because in 2009 and 2010
     companies that later delisted had under 80% of the survivors' coverage (XBRL was being phased
     in, large companies first). From 2011 the ratio is 93% or higher. The +0.30% expectation was
     written for a model with accounting data. Research must either restate the expectation for the
     model without it, or start training in 2011 so the family stays in, in writing, before any
     result is seen.
  2. 8-K and insider matching covers 85% of survivor rows but 76% of later-delisted rows through
     2017. That passes the 80% rule, but a tree can still see who is unmatched (for example a
     missing "days to earnings"). Needed: a free check of whether "matched to an SEC company" by
     itself predicts returns against similar stocks. If that spread is near zero, the gap is
     harmless.
  3. The noise run must be repeated after the exclusions.
- **R13-6 (simple composite)**: SE 0.08%; it rides with R9-1 as a counted second row.

### 2026-12-04 · R9-1 design amendment (after the noise run, before any result)
Research amended the R9-1 plan after seeing only its noise level (SE), never its result:
- **Phase-in masking.** The accounting (XBRL) family tripped the survivor rule only in 2009 and
  2010, while XBRL was being phased in. Its features are now blank for every row before 2011 and
  stay in afterwards. A feature that is blank for everyone on a day can't tell the model who
  survived. A family that trips in any later year is still dropped, and the test refuses to run if
  anything is dropped.
- **Matched-company rule.** If "matched to an SEC company" alone predicts returns against similar
  stocks by more than about 0.05% a period, unmatched stocks leave the training rows, test rows and
  comparison buckets. Funds stay.
- `wide --log` refuses to run unless these settings and the exclusions file are identical to the
  last noise run. Expected spread restated at +0.30%; gate SE 0.12% or lower on the clean rerun.

### 2026-12-04 · Factory, first real run (factory trials 1-3) · ALL REJECTED
f004 asset trend: gate 1 pass (Sharpe 0.69 vs 0.22 for holding, 2006-2010), gate 2 fail (10 of 75
shuffles did as well). f001 RSI dip on SPY: gate 1 pass (0.74), gate 2 fail (10 of 156). f002 VIX
curve: gate 1 fail, as expected for a risk rule under this null. Size check: about 5.5% of no-edge
p-values at or below 0.05 across 15 instruments; only VNQ (12%) is flagged.

**Power finding and rulings.** On a 4-year window the shuffled-history "best plateau" reaches a
Sharpe near 1.0 one time in a hundred, so only a development Sharpe above about 1.0 can pass. A
real slow rule sits near 0.7, and a longer window doesn't fix that.
- Slow ideas (f003, f005, f006, f007, f008) leave the factory queue. They are **parked, not moved**
  to the risk-tool family: f007 is sleeve A under another name and the others are trend rules like
  sleeve B, so adding them would be picking the best of several versions.
- The three finished trials stand whatever is changed later. The window stays at 4 years.
- **Power check before a trial is spent:** the shuffles are run first without computing the
  real-order result. A spec is tested only if the expected Sharpe research wrote in it beforehand
  is at or above the level the shuffles reach at the trial's bar. Otherwise it is marked "not
  testable here" and costs no trial.
- A spec marked "not testable here" may not come back under a new id with a higher expected
  Sharpe. The same idea returns only with a changed rule or instrument and new published evidence
  named in the spec. Raising the number alone is treated as a spent trial.

### 2026-12-04 · Risk-tool rule corrected (before any sleeve was judged)
My first rule asked for the lower end of the 90% range of (sleeve Sharpe minus SPY Sharpe) to be
above -0.10. With about 19 years of data that range is roughly plus or minus 0.2 to 0.4 wide, so
the rule could only be met by a sleeve beating SPY's Sharpe by 0.1 to 0.3. That is an edge claim,
which risk tools don't make, and no amount of our data could show it. The corrected rule asks what
the data can answer. It is easier to pass than the first one, and it is recorded as such. The only
related number seen before this change is f004's gate-1 Sharpe above.

A sleeve (A, A2, B; the family stays at these three) passes as **"consistent with the published
evidence, and it cut risk in our data"** when all of these hold:
1. Sharpe minus SPY's is -0.10 or better over the whole period, and -0.25 or better in each half
   (2006-2015 and 2016-2024). The bootstrap range is shown beside it so nobody reads it as proof.
2. Its worst drawdown is no more than two thirds of SPY's, and its worst month is better.
3. Its yearly return minus SPY's is reported. Giving up more than 2 points a year is flagged for
   Derek to decide; it is a price, not a failure.
A pass never reads "proven". These sleeves are adopted on long published histories; our data is
only asked whether it contradicts them.

### 2026-12-04 · Clean morning run (free) · TEST 41 NOT CLEARED: DOLLAR VOLUME IS ON THE WRONG BASIS
Derek reran the morning checks with HSBA and SBER excluded (data version 6a3e28798021). No result
was shown; every figure below is a noise level or a data check.

**The four agreed conditions were met.**
- Noise level: R9-1 SE 0.10% over 154 periods (gate 0.12%); expected +0.30% would show at t about
  3.0. R13-6 SE 0.08%.
- Matched-company check: matched minus unmatched stocks +0.20% a period (SE 0.17%). That is
  outside the pre-set 0.05% band, so by the plan's rule the 1,716 unmatched stocks left the rows
  (funds stay). Unmatched stocks are 86-100% later-delisted in every year, so this removes a
  hindsight channel. The cost is a universe slightly tilted to survivors; the effect on the
  bucket average is about 0.02% a period (9% of names x 0.20%), small against 0.30%.
- Survivor table: nothing blanked and nothing left out. The amendment expected the accounting
  family to be blank before 2011. With the unmatched stocks gone, the pre-registered table (all
  names) no longer trips, so the rule as written blanks nothing. The stocks-only table still
  shows a gap in 2009 (17% against 22%) and 2010 (54% against 66%). That gap is the SEC's
  size-based phase-in of XBRL, which was public at the time, and it is gone by 2011, before the
  first test year. Accepted as written; research accepts it too.
- Exclusions reviewed: see below.

**Why the test is still not cleared.** The review of the 37 suggested exclusions found a data
problem that is not about foreign listings. Eleven of them (DRYS, IGOI, PACD, WFT, PSTV, NVIV,
DCAR, KEG, FBNK, OCNW, OCHTQ, probably SDRL_old) are real US companies that later did very large
reverse splits. The panel computes dollar volume as the adjusted close times the vendor's volume
(`analyst/data/panel.py:88`, `analyst/data/eodhd.py:346`). For these names the product is
impossible ($3.3 trillion a day for DryShips), so price and volume are not on the same split
basis for at least some tickers. Only the extreme cases were caught (over $15B a day); milder
ones are invisible in this report. Dollar volume decides three things:
1. the $5M universe filter,
2. the liquid half that every style-neutral test (39, 40, and 41) ranks inside,
3. the `turnover` feature in R9-1 (share volume over shares outstanding).
A stock that will reverse-split later (usually a future loser) gets an inflated past dollar
volume; later forward splits and dividends push the other way. That is hindsight in who is
eligible, and possibly in a model feature. Its size is unknown, and test 41 can't be rerun once
its result is seen, so it is fixed first. Research raised the same point independently.

**Asked of development (free, no returns):**
- A volume-basis check: around each split, is the vendor's share volume as traded or
  split-adjusted? Then, per year, how many liquid-half rows and universe rows change when dollar
  volume is rebuilt as traded (raw close x shares as traded), and how many `turnover` values
  differ by more than 2x.
- The fix: dollar volume as traded everywhere it is used, `turnover` on one basis.
- This is a correction to how "20-day dollar volume" is measured, made after seeing only noise
  levels. The plan's other settings don't change.

**Exclusions decided (wrong series, not a company we could have traded):**
- Approved, foreign lines or test symbols with no ISIN and no SEC company id, and dates that
  don't match the US company named: HVN, KLS, KDH, ISA, CELSIA, CMPC, HAI, TNI, CDO, TNT, PVX,
  ISF-CL, ZBZZT. From the wider no-id list: PVD, VGS, DXP (labelled funds, so they were still in
  R9-1's rows), ZAZZT, IVL, NIND, HUMANSOFT, MABANEE, BOUBYAN, NLMK, PLZL, BDO, KAHOT, DMC_old,
  SHA, EOAN, UCG. Spliced series: ACL (not Alcon after 2011), GEG_old, RENX_old.
- **Not approved: the reverse-split US companies above, and GRTUF until the fix shows what it
  is.** They were real and tradable. Removing them would delete known future losers from history,
  which is hindsight of its own. Their dollar volume gets fixed instead.
- Not common stock (warrants, units, baby bonds: LHC-WS, LHC-UN, BAC-WS-A, BAC-WS-B, C-WS-A,
  ACIC-WS, DTY, PCGU and others like them): to be removed by a rule on security type, not by a
  hand list. They have no SEC id, so they are already outside R9-1's rows.
- 847 other members have no ISIN and no SEC id. They are outside R9-1's rows by the matched rule.
  They still sit in the universe average other tests use; better matching is development's to
  improve over time, and the count of fund-labelled lines with no ISIN is to be printed.

**Before `wide --log` (tests 41 and 42):** the fix and the approved exclusions are in, one more
morning run, and on that run: SE at or below 0.12%, the matched check and survivor table read
again with the rules as written, nothing left out.

**Earlier tests.** Tests 36-40 used the old dollar volume. They all failed and are not rerun. If
the volume check shows the liquid half changed by more than a few percent of rows, tests 39 and
40 get a note here saying so.

**Fund-labelled lines with no ISIN (threshold set before the count is seen).** If more than 25
such tickers were ever in the universe, all of them leave R9-1's rows by rule. At 25 or fewer,
the testing lead reads the names and the foreign ones go in the exclusions file. Research wrote
this exception into the plan the same day.

### 2026-12-04 · Dollar-volume fix reviewed (build 010efcf) · HOW THE NEXT RUN WILL BE READ
Development's fix: dollar volume is now the raw close times shares as traded, in the universe
filter, the liquid half and the load-time filter; `turnover` uses the same split reading as the
share count. The vendor says its volume is split-adjusted, so that is the default; a ticker with
splits large enough to tell (about 12-for-1 in total) is read on its own evidence, and one whose
evidence is unclear has no dollar volume before its last split. I read the code and tried it on
made-up forward and reverse splits with known answers: the signs are right and dollar volume comes
out flat across a split. One known limit: a ticker whose volume is really as traded but whose
splits are small is still read as split-adjusted. For such a ticker the new number is no worse
than the old one.

Written before Derek's run, so the reading can't bend to the output:
1. **Default basis.** In the volume check, the slope for 2x to 10x splits must be within 0.15 of
   zero in each size group. If it is near 1, or in between, the default is wrong or mixed: no
   test, development changes it first.
2. **Unclear tickers.** More than 60 tickers left with missing dollar volume is too many (they
   are mostly later reverse-splitters, so dropping them from the past is hindsight): no test until
   handled.
3. **The trillion-dollar names.** DRYS, WFT, KEG and the others must no longer appear in the
   listing check's "over $15B a day" catch.
4. **R9-1.** SE at or below 0.12%; matched rule, survivor rule and fund rule applied as written;
   no family left out.
5. **Fund-labelled lines with no ISIN.** Over 25: removed by rule. At 25 or fewer they stay for
   tests 41-42 (too few to matter among about 1,400 names a period) and the review for the
   exclusions file happens after the test, so the run that is tested is the run that was measured.
6. **Earlier tests.** If more than 5% of liquid-half rows change in any year, tests 39 and 40 get
   a note. They are not rerun.
If 1 to 4 hold, `python -m analyst wide --log` is cleared as tests 41 and 42.

### 2026-12-04 · Run with the dollar-volume fix (free) · TEST 41 STILL NOT CLEARED: 2 OF MY 4 RULES FAILED
Derek's run on build 010efcf, data version 2c679b757a5c. No result was shown. Read against the
rules written before the run (entry above).

| rule | outcome |
| --- | --- |
| 1. Slope for 2x to 10x splits within 0.15 of zero | **Failed as written**: -0.20 (10x to 100x: -0.19). See below. |
| 2. At most 60 unclear tickers | Held: 17. |
| 3. Trillion-dollar names gone from the listing check | **Failed**: WFT, KEG, IGOI, PACD, DCAR, SDRL_old, GRTUF are still there, plus DCIX. DRYS is gone only because it was dropped. |
| 4. R9-1: SE at or below 0.12%, rules as written | Held: SE 0.09% over 154 periods (R13-6 0.08%); matched rule applied (+0.21%, 1,703 unmatched stocks out); nothing blanked or left out; fund rule applied (63 tickers out). |

So the test is not cleared. I wrote the rules so the reading couldn't bend, and it doesn't.

**What the run did establish.**
- The vendor's volume is split-adjusted for nearly everything: 3,106 forward splits give a slope
  of 0.05, and Apple's 2010 volume is in today's shares. The negative slope on reverse splits
  means trading picks up after a reverse split. It cannot come from as-traded volume, which
  would push the slope towards +1. My rule should have been one-sided; it is restated below.
- The dividend part of the fix is real and large. The old number shrank past dollar volume for
  every later dividend, so 868 tickers were understated by more than 2x and 7-10% of liquid-half
  rows a year were missing before 2015. That is fixed and stays.
- **Tests 39 and 40 ran on a liquid half that differs by 2-13% of rows a year.** Both failed
  and are not rerun; the note is here as promised.

**What went wrong with the split part.** Reading each ticker's basis from the jump in volume
around its splits is too noisy. Volume really does change by several-fold around reverse splits
(measured spread 1.1 to 2.5, against the 0.5 the build assumed). Three kinds of error follow:
- Wrongly read "as traded": Acorda (ACOR), a real mid-cap biotech whose old numbers were
  plausible, lost 2,180 of 3,100 universe days. Probably also EIGR, ALBO, TGC. That drops a
  future loser from its own past, which is the hindsight I refused in the exclusions.
- "Unclear" and dropped: DryShips, which really was heavily traded in 2007-2010.
- Not caught: WFT, KEG, IGOI and the others above still show impossible numbers. For IGOI
  neither reading is possible, so that data is simply bad.
- Separately, RGSE, CHFS, SPEX, EGLE_old and UVXY are on the documented basis yet their new number
  is far above the old one, so our own reading of splits from the two price series over-counts
  for some tickers.

**Size.** The 40 worst tickers account for about 11,000 liquid-half days out of roughly 7
million, so the whole split tail is a fraction of a percent of rows. It is small. It still gets
fixed before a test that can't be rerun, and the next reading rule is about bounding it rather
than getting every ticker right.

**Asked of development (version 2).**
- Keep the dividend fix. Default every ticker to the documented basis.
- Use the as-traded reading only when the documented-basis number is impossible and the
  as-traded one is not. The jump score is reported, not used on its own.
- Neither reading possible: dollar volume missing, ticker named in the report.
- The documented-basis number must not depend on our own split detection where the vendor's two
  series already agree (the RGSE group).
- Print per year the share of liquid-half rows on specially treated tickers, and a year-by-year
  timeline for ACOR, DRYS, WFT, KEG, IGOI, PACD, DCIX, RGSE, UVXY, CHFS and AAPL.

**How the next run will be read (written before it).**
- A. No size group's slope above +0.15. (Restated one-sided after seeing this output; no
  returns were involved.)
- B. No stock with an SEC company id in the listing check's "over $15B a day" or "more than
  SPY" catches.
- C. Liquid-half rows on specially treated tickers (as traded or missing): at most 0.5% in
  every year from 2009 to 2024.
- D. No ticker is read as traded or left missing while its documented-basis number is possible.
  Acorda must be back on the documented basis.
- E. R9-1: SE at or below 0.12%, every rule applied as written, nothing left out.
If A to E hold, `python -m analyst wide --log` is cleared as tests 41 and 42. Tickers with mild
errors that no rule can see (a small stock overstated by 10x or so) remain; my estimate is about
0.2% of names, which moves the average of a bucket by roughly 0.01% a period.

**Fund rule: my premise was wrong.** I assumed a fund with no ISIN was a foreign line. Most of
the 63 are real US funds and notes that later closed (FNGA, UKW, RKH, SJH and others); the vendor
just has no ISIN for them. The rule was set before the count and stays as written, so they are
out of R9-1's rows. That is a small tilt towards surviving funds: 63 mostly short-lived tickers
among about 1,470 names a period, and funds carry none of the model's company information.

**Warrants, units and rights rule: approved.** 129 members; the 40 most traded are all warrants,
units, rights or when-issued lines. Development can switch it on with version 2.

### 2026-12-04 · Version 2 run (free) · TEST 41 NOT CLEARED YET: 3 RULES UNREAD, AND FROZEN PRICES FOUND
Derek's run on build 63c4816 (code d75fa9d), data version 78ac55b55437. No result was shown.

| rule | outcome |
| --- | --- |
| A. No size group's slope above +0.15 | **Unread.** The combined morning report cut off the top of the volume check (slopes, level tests, rows by year). The full file is on Derek's machine; asked for it. |
| B. No stock with an SEC id in the "over $15B" or "more than SPY" catches | Held. Those catches are empty; the four names left have no SEC id. |
| C. Specially treated tickers at most 0.5% of liquid-half rows a year | **Unread**, same reason. |
| D. Nothing read as traded or left missing while its documented number is possible | **Unread**, same reason. Holds by construction in the code I reviewed; to be confirmed on the table. |
| E. R9-1: SE at or below 0.12%, rules as written | Held. SE 0.09% over 154 periods (R13-6 0.08%); matched rule applied (+0.17%, 1,449 unmatched stocks out); fund rule applied; nothing blanked or left out. |

**New finding from the per-ticker timelines: the vendor freezes the adjusted close.** For
stocks with extreme later reverse splits the adjusted close sits at exactly 1,000,000 (or
1,000,000 divided by a later factor) for years while the raw close moves. Checked by
multiplying raw close by the adjusted/raw ratio in the timelines:
- DRYS: 1,000,000 from 2005 to March 2016.
- WFT: 1,000,000 from 2005 to 26 Feb 2009.
- UVXY: 1,000,000 from 2011 through 2016.
- RGSE: 1,000,000 from 2008 through 2014 (its "raw" close is also wrong: $13,000 to $70,000).
- DCIX: 6,667 from 2011 to 2016. CHFS: 285.7 from 2012 to 2017.
The panel's returns come from the adjusted close, and nothing in the cleaning rules catches a
price that never moves. So these stocks show a return of zero every day for years, in the
universe, in the labels a test is scored on, and in every price feature. DryShips lost most of
its value in 2008-2010; the data says it didn't move.

Size: a few dozen tickers at most, a fraction of a percent of rows, and the 10x jump when the
freeze ends is already flagged. My estimate of the effect on a bucket average is about 0.02% a
period. It is still wrong data in the returns themselves, the fix is a short cleaning rule, and
the test can't be rerun, so it goes in first. Tests 36-40 ran with these rows; they failed and
stand.

**Asked of development.**
- Cleaning rule (development's thresholds, set the same hour and accepted): a day is frozen when
  the adjusted close is unchanged while the raw close moved on 8 or more of the 21 days around it,
  for tickers with 20 or more such days. Frozen bars are blanked (no price, no return, not in the
  universe), so later price features don't reach back into zeros. Count per year and names in the
  volume check. Development found the same defect independently, and that the frozen days also
  corrupted version 2's dividend drift (RGSE came out at $0.4B to $4.4B a day).
- The morning report must not cut any section short.
- Named known limits, not fixed now: KEG's vendor volume is adjusted for one of its two steps, so
  its as-traded number is about 50x too low and it drops out of 2009-2015; RGSE after 2014 and
  IGOI have a vendor "raw" close that isn't raw.

**Rule F, added before the next run:** no universe row with a frozen adjusted close; the rows
removed for it are at most 0.5% of liquid-half rows in every year 2009-2024, and the tickers are
named. Removing them takes a few known future losers out of their own past. That is the lesser
error next to scoring them at zero, and the count bounds it.

`python -m analyst wide --log` is cleared when A to F hold on one run.

### 2026-12-04 · Sleeve A2 (covered calls): the Cboe index rule stays (Derek)
Research couldn't get the Cboe covered-call index history and asked Derek whether to judge A2 on
the PBP fund instead. Derek chose to keep the Cboe index rule, as research reported to me. So the
rule in `research/plans/r14-multi-strategy.md` is unchanged, PBP is not the judge, and nothing
about PBP against SPY is run or printed for a verdict. A2 waits until development can pull the
Cboe history from Derek's machine. Nothing about A2 has been run or looked at.

### 2026-12-04 · Run with the frozen-price fix (free) · TEST 41: 2 OF 6 RULES MISSED AS WRITTEN, CHOICE PUT TO DEREK
Derek's run on build ee11662 (code 606c213), data version 030bd9924f60. No result was shown. The
report is whole this time.

| rule | outcome |
| --- | --- |
| A. No size group's slope above +0.15 | **Missed.** Splits under 2x: slope 0.31 over 1,053 splits (median score 0.17, 39% score over 0.6). Every other group is at or below 0.04. |
| B. No stock with an SEC id in the "over $15B" or "more than SPY" catches | Held. Only OCHTQ, ASMI, DTY, PCGU are left; none has an SEC id. |
| C. Specially treated tickers at most 0.5% of liquid-half rows a year | Held. At most 0.34% in any year 2009-2024. 12 tickers: 11 read as traded (IGOI, PACD, WFT, SDRL_old, NVIV, KEG, OCNW, TNT, CHK, BRCD, YRCW), 1 left missing (GRTUF). |
| D. Nothing read as traded or left missing while its documented number is possible | Held as written. AIG, Citigroup, Apple, Tesla, NVIDIA, SPY and Acorda are all on the documented basis. See the Acorda note below. |
| E. R9-1: SE at or below 0.12%, rules as written | Held. SE 0.09% over 154 periods (R13-6 0.08%); matched rule applied (+0.19%, SE 0.18%, 1,449 unmatched stocks out); fund rule applied (63 out); nothing blanked or left out, on the stocks-only table too. |
| F. No universe row with a frozen adjusted close; removed rows at most 0.5% of liquid-half rows a year; tickers named | **Missed on the size limit.** Universe rows on a frozen day: 0. 95 tickers named, 101,559 bars removed. But the removed days held 0.61% of the old liquid half in 2013. Every other year 2009-2024 is at or below 0.46%; the average over the test years 2012-2024 is 0.18%. |

**What the two misses mean.**
- A, splits under 2x. A wrong volume basis across a split smaller than 2x moves dollar volume by
  less than 2x, so the harm is capped by the size of the split; only stocks sitting near the
  liquid-half line can change sides. A slope of 0.3 here is also what real trading does: a 10%
  rise in trading after a 3-for-2 split scores 0.25. I can't tell the two apart from this table
  and no fix follows from it. In the last run this group read -0.05 over 2,020 steps; the group
  shrank because frozen-day steps and breaks in the adjusted series are no longer counted.
- F, 0.61% in 2013. The removed stocks are later extreme reverse-splitters, so removing them takes
  future losers out of their own past, from the model's picks and from the average they are
  compared with alike. It only moves the spread if the model would have held them more or less
  often than chance. At twice the chance rate the effect is about 0.01 to 0.02% a period, and the
  sign is unknown (a model that avoided them loses credit). Many of the 95 are funds or notes that
  the matched rule already keeps out of the model's rows.

**A third thing, which no rule covers: the vendor's volume changes basis inside one ticker.**
Acorda's timeline shows share volume around 4,000 a day through 2015 and 600,000 a day from 2016
to 2020, with the price flat. So the vendor's volume is split-adjusted before 2016 and as traded
after, and the documented reading is 120x too high for 2016-2020 ($1.9B a day against about
$16M). I called Acorda a false as-traded reading two runs ago; that was half wrong, and rule D
as I wrote it forces the wrong number for those five years. The $5B level test doesn't catch it.
From the earlier jump scores my guess is 5 to 10% of reverse-split tickers have a stretch like
this. They are in the liquid half when they shouldn't be, and their turnover feature is far too
high, in the years before a collapse. Known limits that also stay: KEG read as traded is about
50x too low (liquid-half days 2,640 to 85); RGSE after 2014 and IGOI have a "raw" close that
isn't raw.

**Ruling.** By the letter, `wide --log` is not cleared: A to F did not all hold on one run. I am
not going to restate the rules a second time to make them pass. What is left can't be finished by
another short fix: A has no fix, F needs prices rebuilt from raw closes and the vendor's split
list (whose raw closes are themselves wrong for some tickers), and the Acorda kind needs a
detector for a change of basis in mid-history. Each is a build plus a run, and the tail of this
vendor's data will not become clean. My sizing of everything left, taken together, is about 0.03%
a period, sign unknown. That is my estimate, not a measurement. The test's SE is 0.09% and the
plan expects +0.30%, so 0.03% is small against the noise but matters for a result near the bar.

So the choice is Derek's, asked today:
1. **Run now, with a stricter pass mark written here before any result exists** (my recommendation).
2. **Fix the data further first**, then read a new run against restated rules.

**Pass mark if Derek picks 1 (set before the result; applies to both rows, tests 41 and 42).**
- *Passed*: the program's own bar is met (p below 0.0012, the Sidak bar after 42 tests; about
  t = 3.2) **and** (average minus 0.03%) divided by the printed SE is 3.23 or more. At SE 0.09%
  that is an average of about +0.32% a period or better.
- *Marginal*: the program's bar is met but mine is not. Recorded as not passed. No rerun, no
  variants. The model may go to a forward paper record, and that record decides.
- *Failed*: the program's bar is not met. *Killed* as the plan says: 0 or below, or 0 or below
  after 2015.
- Rules A and F are recorded as missed, not waived, and the misses go in the run's note.
The plan's expected +0.30% sits between the two bars, so a result exactly as expected would be
"marginal". That is the honest state of this data.

**Added the same hour, before any result (research lead's two questions).**
- *Odds, if the idea is exactly as good as the plan says (+0.30%, SE 0.09%):* passed about 4 in
  10, marginal about 1 in 10, failed about 5 in 10. With 42 tests the bar sits almost on top of
  the expected edge, so a true edge of that size fails about half the time. The stricter mark
  moves about 1 chance in 10 from "passed" to "marginal". Derek was told before choosing.
- *What "marginal" leads to:* a forward paper record of R9-1 as built, nothing changed. It is not
  a fourth fast-idea trial: the F family is for ideas never backtested, and this is one
  confirmation of one hypothesis already written down, so it sits outside that family with its
  own rules written before it starts. It will be slow. One period's spread has an SD of about
  1.1%, so a year of paper (12 periods) has an SE of about 0.32% and three years about 0.19%.
  A marginal result therefore means "unproven for a long time", with no money on it meanwhile.

**Derek chose option 1 (2026-12-04, about 20:44 UTC): run now with the stricter pass mark.**
`python -m analyst wide --log` may be run once, as tests 41 and 42, on the data as it stands.
The pass mark above applies. Rules A and F stay recorded as missed. No result existed when this
was written.

### 2026-12-04 · R9-1 wide model (test 41) · PASSED G1 · R13-6 composite (test 42) · FAILED
Derek's one run of `python -m analyst wide --log`, after PR 13 was merged (data version
030bd9924f60, the same as the last noise run; the setup matched or the run would have stopped).
First pass in this ledger.

| | R9-1 tree model (test 41) | R13-6 plain composite (test 42) |
| --- | --- | --- |
| Style-neutral top-quintile spread per 21 days, before costs | **+0.39%** | +0.10% |
| SE, periods | 0.09%, 154 | 0.08%, 154 |
| t, p (Newey-West, two-sided) | 4.26, below 0.0001 | 1.36, 0.175 |
| Program's bar (p < 0.0012 after 42 tests) | met | not met |
| My mark: (average - 0.03%) / SE at or above 3.23 | **3.9, met** (3.93 to 3.94 whatever the rounding) | not reached |
| After 2015 | +0.33% | -0.00% |
| Written down beforehand | +0.30% | +0.15% |
| Verdict | **Passed** | **Failed**; after 2015 is not above zero, so closed as a strategy. Stays as the benchmark. |

Read against "How a result is judged":
1. *Bug?* No impossible numbers. 12 of 13 years positive (2022: -0.43%); no empty years; 38
   features in every fold. The raw spread against the whole liquid half is +0.40% (SE 0.12%), so
   the result does not come from the style adjustment. After seeing the result I re-read the
   dating of every non-price input: insider purchases count from the trading day after the filing
   date; 8-Ks by acceptance time, next day if after the close; financial values from the trading
   day after filing, never replaced by a later restatement of an older period; the routine-insider
   rule uses prior years only; dividends by ex-date; expected earnings day from last year's date.
   Market and sector inputs are the same for every stock in a bucket and can't sort stocks inside
   it. I found nothing that uses later information. A code reading is not proof; see the delay
   check below.
2. *Bar.* Cleared with room: the 0.03% deduction for the data's known faults leaves t at 3.9.
3. *Expectation.* +0.39% against +0.30% written down: one SE above. Not "far above".
4. *Trees against the simple composite.* +0.39% against +0.10%. The gap was not a pre-registered
   test, so it is a description: the combinations appear to carry the result, not the ingredients.

**What the pass is, and is not.**
- It is G1: the top fifth of about 1,470 scored stocks (roughly 290 names) beat similar stocks by
  about 0.39% a period, about 4.7% a year, **before costs**, over 2012-2024.
- It is not a portfolio result. Whether 20 stocks keep it after costs and beat SPY is G4, not run.
- Rules A and F stay recorded as missed. The data version carries the known faults listed above.
- It is one pass out of 42 tests. The bar was set for that, and the result clears it with room.
- No money decision follows from G1.

**What follows (in this order).**
1. *Shape check, free, same result:* the run saved `periods.csv` and `composite_periods.csv`.
   Asked Derek for them. Written before I see them, to be reported as description only: share of
   periods above zero, median, the average with the best 5 periods removed, first half against
   second half, and R9-1 minus R13-6 period by period. None of these can change the verdict; a
   pass that rests on a handful of periods will be said so plainly.
2. *Delay check, a bug check that can only take the pass away.* Same model, same settings, every
   input delayed one extra trading day (decide on day t with what was known on day t-1), labels
   unchanged. Not logged, not a counted test, never a replacement for the tested model: the
   tested model stays the model whatever this shows. **Written now: if the delayed spread is
   below +0.19% (half), the pass is suspended and development hunts for the leak before anything
   is built on it. At or above +0.19%, the pass stands, no stronger than before.** Reason: these
   inputs are slow (quarterly financials, 21- and 63-day insider windows) and the hold is 21 days,
   so a real edge loses little from one day; an input that peeks ahead loses nearly everything.
3. *G4, the plan's 20-stock book* (top 20, hold while in the top 60, 42-day backstop, cost-aware
   swaps, avoid list as a filter). Development may build it now on synthetic data. It is test 43:
   four rebalance offsets as one entry, net of the cost model, against the equal-weight universe
   and buy-and-hold SPY. A 20-stock book can't reach the Sidak bar (power check), so it is read as
   economics: does it beat SPY after costs, on every offset. No exit or sizing variants.
   It is run on real data only after the delay check has been read.
4. *Forward paper record* of the model as built can start at any time; it spends no test.

**R13-6.** Not promoted, as written beforehand. Its 2016-2020 years are negative; 2021-2024
positive. It stays in reports as the benchmark the trees are compared with.

### 2026-12-04 · Shape of the test 41 result (free, same run) · NOT CARRIED BY A FEW PERIODS
Derek uploaded `periods.csv` and `composite_periods.csv` from the counted run. The files reproduce
the report (R9-1 +0.390%, SE 0.092%, t 4.26; R13-6 +0.103%, t 1.36; 154 periods, 29 to 33 days
apart). Read against the list written before I saw them. Description only; the verdict is unchanged.

| | R9-1 spread per period |
| --- | --- |
| Periods above zero | 95 of 154 (62%) |
| Median | +0.42% (the average is +0.39%, so a few big periods are not lifting it) |
| Best 5 periods removed | +0.29%, t 3.6 |
| Best 5 and worst 5 removed | +0.38%, t 5.3 |
| Best 10 removed, nothing else | +0.23%, t 2.9 |
| First half (Jan 2012 to May 2018) | +0.42%, SE 0.10% |
| Second half (Jun 2018 to Oct 2024) | +0.36%, SE 0.15% |
| R9-1 minus R13-6, period by period | +0.29%, SE 0.11%, t 2.7; the two move together only loosely (correlation 0.20) |
| Worst 12 periods in a row | -0.59% a period, ending October 2022; 90% of 12-period stretches are above zero |

What it says in plain words:
- The result is broad. The typical period is as good as the average, and trimming both tails
  leaves it unchanged.
- The best single period is May 2020 at +5.99%, and four of the best eight are in 2020. The five
  best periods make up 28% of the total. Without them the spread is +0.29%, still above zero by
  3.6 times its noise. Removing only the best periods is a harsh one-sided cut.
- Recent years are noisier, not weaker: the second half averages about the same with an SD of
  1.3% a period against 0.9% in the first half. 2022 was a bad year throughout (three of the
  eight worst periods), and 2023 had only 4 periods of 12 above zero.
- The trees beat the simple composite by +0.29% a period. That gap was not a pre-registered test,
  so it stays a description, at t 2.7.
- Expect losing stretches when this is traded on paper: about 4 periods in 10 lose, and a full
  year below zero has happened once in thirteen.

### 2026-12-04 · Three-bucket portfolio proposal (R21-0) · RULING: ALLOWED AS A DEPLOYMENT SCHEDULE, WITH CONDITIONS
Research proposed ceilings for three buckets (systematic, options, researched companies; Derek
chooses the split) and "ladders" that move paper money out of SPY one rung at a time. Asked: does
this change the R14 combination rule after a sleeve result (R9-1's G1 is now known)?

- **Ceilings are the owner's preference and not a trial**, on two conditions: they are set once,
  now, before G4 or any sleeve verdict, and they are not revisited because one bucket did well.
- **The ladder is a schedule for how fast paper money moves, not a new combination rule.** It is
  allowed because every rung is at or below what the frozen R14 rule permits (30% for R9-1 against
  the 40% cap) and rungs move only at scheduled looks by rules written beforehand.
- **The holdout look is unchanged.** It is still one look at the R14 combination as frozen, at its
  full weights, whatever rung the paper account is on. Scoring the holdout on the three-bucket
  weights instead would be a change after a sleeve result and would need Derek's decision first.
- **Rule 6 still gates the first rung.** If the G4 book trails buy-and-hold SPY after costs, R9-1
  gets no rung as a stand-alone book; it can enter only as a sleeve under the R14 rule.
- **A rung is time served without a red flag, not evidence.** With zero true edge, R9-1 is "not
  flagged" at its 12-period look about 78% of the time (the flag is -0.25%, the SE is 0.32%), and
  company picks are "ahead of their controls" at 12 months about half the time. The plan must say
  so, and real money must never key off a rung. The plan's real-money conditions stand as written.
- **Bucket 3 has no test behind it.** Derek decided the same day that company research is ideas
  only (entry below), so that bucket is his discretionary money up to its ceiling. Research
  removed the plan's bucket-3 ladder the same hour (326474b): that bucket now has a ceiling and a
  plain purchase record, which is a record and not a test.
- **Derek's ceilings, chosen 2026-12-04 before G4 or any sleeve verdict: systematic 50%,
  options 25%, researched companies 25%**, "we can adjust later if we choose". They are his to
  change, with a date and a reason written down. A change made because a bucket did well or
  badly is performance chasing and will be recorded as such here.

**R19-1 (the R9-1 kind of model on the non-liquid half, net of spreads):** a new idea and a new
alpha test, after G4. Before any SE-only run is read: the spread estimate from end-of-day data is
fixed in writing; the data checks of rules A to F are rerun on that half, where the vendor's
faults concentrate; and the expected net gain is written down. The spend rule (expected t of 2.5
or more) applies.

### 2026-12-04 · Company research (R20) is ideas only · NO F4 TRIAL, NOTHING SCORED (Derek)
A formal forward paper trial of the company picks (a family "F4") was drafted and agreed with the
company-research thread today, and Derek first chose to run it. Minutes later he decided against
it: "I just want good ideas that we can dig into further and decide where we want to allocate."
So there is no F4. No pick was ever logged under it.

What that means for this ledger:
- Company write-ups are **ideas for Derek to read**. They are not tested, and nothing about them
  may be described as tested, proven, or "ahead of its benchmark" in any report.
- Money in the researched-companies bucket is **Derek's own judgment**, pick by pick. No rule in
  this ledger backs it, and no ladder rung can be "earned" there, because nothing is scored.
- The judging rules written into `research/companies/README.md` (main f314696) no longer apply
  as a trial. If Derek later wants to know whether the reading works, the trial is registered
  then, before the first pick that counts; picks made in the meantime never count.
- Still worth keeping, as plain record-keeping and not as a test: every write-up dated and
  committed before the outcome is known, and the price on that day written down.

### 2026-12-04 · How test 43 (the R9-1 20-stock book, G4) will be read · WRITTEN BEFORE IT IS BUILT
Development's reading of the plan's book, sent to me and to research before building on
synthetic data: 21-day rebalance cycle, four books starting 0, 5, 10 and 16 days into it; ranked
on test 41's rows with test 41's yearly models; buy the top 20, never swap a holding inside the
top 60, sell one outside it only if the best unused top-20 candidate's expected return beats its
own by more than twice the round trip (rank turned into return by one slope per test year, fitted
on that year's training rows); sold at the second rebalance after the buy decision (42 days) even
if still top 20; the account's standard sizing (20 slots, volatility scaling, name and sector
caps, stress brake); no stop; avoid list blocks buys only.

Design choices in that list are research's and must be confirmed in the plan before any real-data
run, so that no second version is asked for later.

**Swap rule (correction of my first note to development).** I told development the rule would
need a rank gap of about half the scale. That was wrong: I had used return per unit of forecast
percentile. Development's slope is the training rows' realized return on realized rank (about
0.3 per 21 days), applied to the forecast, which is a predicted rank in a narrow range around
0.5. A 0.5% hurdle is then a forecast gap of about 0.017, and how far down the ranking that
reaches depends on how spread out the forecasts are on real data, which nobody has seen. This
conversion treats the forecast as perfectly calibrated; out of sample, forecasts are usually
spread too wide, so the rule will trade somewhat more than break-even. That is a cost risk the
book carries, not a testing problem. It is frozen as development wrote it; the run prints the
slope per year and exits by reason.

**Backstop ruling (research asked; decided on text written before test 41's result).** The
plan's line "with a 42-day backstop" can be read two ways: (i) at 42 days sell only if the name
ranks 21 to 60, keep it if still top 20; (ii) sell at 42 days whatever its rank. Research meant
(i) and said plainly that (i) is the more favourable reading and that it has seen G1. **Ruling:
(ii), the literal reading.** The record before the result says so: idea R5-2 is "hold_rank band +
max hold ~2x horizon"; the experiment template for this exit design sets `extend_if_high: false`
with the comment "the band does the extending"; and test 40's book, the one earlier book with
this exit, ran with `hold_days: 42` and `extend_if_high: false`. The `extend_if_high` default
that is on belongs to the older conviction-score books, not to this design. Counting the 42 days
from the buy decision (development's choice) follows the plan's words "2x the 21-day label";
test 40's code counted from the fill and in effect fired at 63 days, which was an artefact. A
name sold at the backstop is not re-bought that day and can be at the next rebalance, as the
existing code does. If research wants reading (i), it is a new exit design with its own test,
after this one.

**How I will read the one run:**
- Headline: the average of the four offsets, net of the cost model, 2012 to the start of the
  holdout. All four offsets shown.
- "Beats" the equal-weight universe or buy-and-hold SPY means the average is ahead **and** at
  least three of the four offsets are ahead. Split offsets are read as luck.
- Research's drop rules, written 2026-12-04 before the build: dropped as designed if the average
  does not beat the equal-weight universe after costs over the whole period; or is at or below
  zero against it after 2015; or costs take more than half of the gross gain over the universe.
- Rule 6: if it trails SPY after costs it is not recommended stand-alone; a sleeve role is R14's
  rule to decide.
- It is economics, not a significance pass. A 20-stock book can't reach the Sidak bar (power
  check), so no result here "proves" the book. It is still logged and counts as test 43.
- Conventions unchanged from tests 37 to 40: cash earns nothing, delisting handling as in
  `portfolio.py`, universe benchmark as before. Average cash share is reported, because the brake
  and volatility scaling hold cash and that moves the SPY comparison.
- One run. No unlogged look at the book on real data. No exit, sizing or threshold variants.
- Order: delay check read, then development's frozen commit recorded here, then the run.

### 2026-12-04 · Delay check on test 41 (free, not a test) · THE PASS STANDS
Derek's run of `python -m analyst wide --delay 1` (code ba9baf6, reviewed by me before the run),
data version 030bd9924f60, the same as the counted run; the setup matched or it would have
stopped. Every input was read one extra trading day late, in training and test rows alike.

| | counted run (test 41) | inputs one day late |
| --- | --- | --- |
| R9-1 spread per 21 days | +0.39%, t 4.26 | **+0.35%, t 3.79** (SE 0.09%, 154 periods) |
| R9-1 after 2015 | +0.33% | +0.31% |
| R13-6 composite | +0.10%, t 1.36 | +0.11%, t 1.39 |

Rule written before the run: below +0.19% the pass is suspended for a leak hunt; at or above, the
pass stands and is no stronger. **+0.35% is above +0.19%, so the pass stands.** About nine tenths
of the spread survives a day's delay. That is what slow information looks like (quarterly
financials, insider windows of 21 and 63 days), and the small drop is in line with the few fresh
inputs losing a day (5-day relative strength, 8-Ks in the last 5 days). An input that peeked a
day ahead would have lost most of the spread.

What this does and does not show:
- It rules out the most common leak, an input dated one day too early. It does not rule out a
  leak with a longer reach (a value restated months later and stored under its first date, or
  survivorship in which companies have data). Those were covered by the survivor rule, the
  matched-company rule and my reading of the code, not by this check.
- The delayed number is not a result and replaces nothing. The tested model is the model.
- A practical point for the paper record: the edge does not depend on acting the same evening.
  A day's delay costs about a tenth of it.

**Next:** development freezes the G4 book; I record its commit here; then Derek's one run of
test 43, read by the rules in the entry above.

**Sleeve A2 note.** The same command ran the Cboe check: free history for the PUT index (from
1991) and the BXM index (from 2002) can be pulled on Derek's machine. That is the data Derek's
rule for A2 needs. A2 is still unjudged; research and development prepare its run under the
risk-tool rule as frozen.

### 2026-12-04 · The R9-1 book is redesigned by Derek before any book result · SCORE BAR, FLOATING COUNT, LONG HOLDS
Derek said he never required 20 holdings (it was the old paper-portfolio default), that he wants
the count to move with how many stocks are good ("one month we have 10 and another we have 40"),
and that he does not want many trades. On my card he chose "Score bar: 0 to 50 stocks". No book
result exists and none of his reasons is a result, so this is the owner's design, made before
the test. It replaces the top-20 / top-60 / 42-day book in the entry "How test 43 will be read",
which was never built to completion or run. My backstop ruling applied to the plan as then
written; it is overtaken, not reversed.

**The design sent to research and development (research writes it into the plan with its
expectation; nothing runs until then):**
- Buy bar, set per test year before the year starts: the 98th percentile of that year's model's
  forecasts on its own training rows. Every ranking-set name at or above it is bought when a slot
  is free. At most 50 holdings, no minimum.
- Equal positions of 2% of the book, no volatility scaling. Money not in stocks is held in SPY.
- A holding is kept at a check if it is in the top fifth of its volatility x sector bucket (the
  group G1 measured) or its forecast still clears that year's buy bar. It is sold when both fail,
  or at the 13th check after the buy decision (273 trading days). Checked every 21 trading days;
  four offsets as before. No cost-swap rule. When more names clear the bar than there are free
  slots, the highest forecasts are bought first.
- Avoid list blocks buys only. Sector cap 30% and the leveraged-fund cap stay. The stress brake
  is left out: with idle money in SPY it no longer lowers market exposure. Fractional shares.

**Why 98, the top fifth and 273.** 98 gives about 30 names over the bar in a typical month, the
middle of what Derek described. The top fifth is the only group with a measured edge. The time
limit is a pure backstop, set at the 13th check so that a taxable holding is never forced out a
few days short of one year (research's point; a reason with no result in it). They are picked
blind and get one try. Research would not move any of them and wrote the design into the plan
(8b8eb53) with its expectation: the stock part about +3.5% a year over the universe after costs.

**Count check first (free, no returns).** One command prints only counts on real data: names
clearing the bar per rebalance, holdings, trades per month, how long names stay in the top fifth.
It also prints the same counts for bars at the 95th, 96th, 97th, 99th and 99.5th percentiles.
Written now, exact: if at the 98th percentile the median holdings are under 10, or the cap of 50
binds at more than half the checks, the bar becomes whichever of those six percentiles has median
holdings closest to 25 (ties to the higher); otherwise 98 stays. Applied once, from that one run,
then frozen. Nothing else may be changed after the count check. Holdings are inflow times how
long names stay, so with long holds the cap may bind often even when few names clear the bar at
each check; the check exists to show that before a test is spent.

**How the one run will be read (replaces the reading rules above where they differ).**
- Headline: the four-offset average, net of costs. "Beats" still means the average and at least
  three of four offsets.
- Rule 6 is read on the whole book (stocks plus the SPY it parks in) against buy-and-hold SPY.
- Research's drop rules (restated for this design, 8b8eb53) are read against a matched blend:
  each day, the share in stocks times the equal-weight universe plus the rest times SPY. Dropped
  if the four books together don't beat it after costs, or are at or below zero against it after
  2015, or costs take more than half the gain before costs. The stock part per dollar invested
  is shown as description.
- Economics, not a significance pass. One run. No variants of the bar, the band or the limit.

**What I told Derek, for the record.** The test showed the top fifth beats similar stocks on
average. It did not show that the model knows when there are more good trades, so the floating
count is an untested extra. Nothing measured shows the very top ranks earn more than the rest of
the top group; I have not looked, because choosing the count after seeing which did best would
inflate the result. Holding fewer stocks mainly raises the swings (noise about 8.4% a year at 20
names, 7.2% at 30, 5.9% at 50, against a gross edge near 4.7%). The clearer gain is from trading
less, at about 0.25% a round trip.

**A hindsight channel found in the book simulator, to be fixed in this book.** `portfolio.py`
sizes in whole shares at the adjusted open and skips a buy whose price is above its slot. A
stock that later reverse-splits has an adjusted price inflated by the later factor, so with small
slots the simulator cannot buy exactly the stocks that later collapse into reverse splits, while
later winners are never blocked. Asked of development: fractional shares in this book, with a
synthetic test. Tests 37, 38 and 40 ran with the channel at $19k slots; they failed and stand.

**Added the same hour: "do the very top ranks earn more?" (Derek: "the best companies
outperform").** No separate look before the test: it would preview the book and invite refitting.
Instead the one logged book run also prints a description: the G1-style spread of the names at or
above the buy bar next to the whole top fifth, and their period-by-period difference with its SE
(offset 0, before costs, test 41's rows and buckets). It cannot be run on its own, it changes
nothing in the book, and no design choice follows from it. Written now: I read it only as shown
higher, shown lower, or not shown (two SEs of the difference). With about 30 names in the top
group its SE is about 0.17% a period, so a true gap under about 0.35% will read "not shown";
linear ranking would give about +0.09%. Derek was told to expect "not shown".

### 2026-12-04 · R9-1 book code reviewed (2621acc) · COUNT CHECK CLEARED · ONE REPORTING FIX ASKED BEFORE THE BOOK RUN
Development built the redesigned book in `analyst/widebook.py` (commit 2621acc). I read all of it,
the changes to `analyst/wide.py` and the command line, and ran its 7 tests (all pass). No real
data, no result.

**The trading and counting rules are frozen at 2621acc.** They match the design above:
- Forecasts on the book's decision days (each G1 period day and 5, 10, 16 trading days after it)
  come from the same yearly models as test 41. Training rows are unchanged; a day is forecast by
  the model of its own calendar year, trained only on rows ending 27 trading days before 1 January.
  The buy bar is a percentile of that model's forecasts on its own training rows, so it is known
  before the year starts. The last decision day is before the holdout.
- Decisions at the close of day t fill at the open of t+1. Slots are equity/50 in fractional
  shares. Kept while in the bucket's top fifth or at or over the year's bar; sold when both fail,
  when no longer ranked, or at 273 trading days from the buy decision. Spare money buys SPY the
  next morning, SPY is sold to pay for buys, costs on both, no borrowing. Sector cap 30%,
  leveraged cap 10%, avoid list blocks buys, no brake, no swap rule.
- Both commands stop unless the setup is the counted run's and the forecasts reproduce test 41's
  saved periods (same dates, average within 0.02%, correlation at least 0.99).
- `wide --book-counts` prints and saves counts, days held and forecast levels only. No return,
  price or dollar figure; nothing logged. The reset rule in code is the one written above
  (stays at 98 unless median holdings are under 10 or a name over the bar went unbought for want
  of a slot at more than half the checks; then the listed percentile with median holdings closest
  to 25, ties to the higher). "Median holdings" is over every day of all four books from each
  book's first check.
- `wide --book --log` runs once, refuses without `--log` and refuses a second run. The
  top-2%-against-top-fifth description exists only inside that run.

**One reporting fix asked of development before the book run (trading untouched).** The report's
"stock part against the equal-weight universe" counts days with nothing in stocks as flat for
the book but lets the universe keep moving on those days. With no minimum holdings the book can
be empty for stretches, and the comparison would then be wrong by the universe's return on those
days. Asked: count the universe only on days the book has money in stocks, and state both per
year invested (whole period, after 2015, each start day, before and after costs). Found by
reading the code, before any number exists.

**How the cost rule is read (corrected the same hour, before the count check came back).** I
first wrote it on the stock part alone. Research pointed out its plan wrote rule 3 on the whole
book, which also counts the cost of moving money in and out of SPY and is a little harder to
pass. The written, stricter version is the rule: "costs take more than half the gain before
costs" = 1 minus (whole book after costs minus the matched blend) / (whole book before all
trading costs minus the matched blend), four books together, yearly rates. If the book before
costs does not beat the blend, the rule counts as failed. The stock-part version (1 minus stock
part after costs against the universe / before costs against the universe) is printed beside it
as description. The program's own list of "gates" in the report (including Sharpe against SPY)
is not the verdict; the reading rules above are.

**Next:** Derek runs the count check once; I apply the reset rule; the bar is then frozen.

### 2026-12-04 · Sleeve A2 code reviewed (1913c71) · ROW COUNT CLEARED · SHARPE IS MEASURED ABOVE THE CASH RATE
Development built A2 in `analyst/sleeve_a2.py` (1913c71) on made-up data. I read it and ran its 4
tests (pass). Nothing about A2 has been printed on real data.

It matches the rule and research's details: BXM less 0.5% a year taken off daily, SPY with
dividends, days both have a value, 2006-01-03 to 2024-11-29, halves split at 2016-01-01, refuses
a window that reaches the holdout, one logged run that refuses a second, kind "sleeve" (not an
alpha test; the risk-tool family's own count of three). PUT from 2007 and the fund PBP are
description and a check on the haircut. Drawdown from daily levels and worst calendar month are
as I would compute them. `sleeve-a2 --rows` prints row counts only and is cleared to run now.

**One thing the rule never said, fixed now for sleeves A, A2 and B before any sleeve number:
Sharpe is the return above the cash rate, divided by volatility.** The code used the project's
usual ratio (average return over volatility, nothing taken off). That ratio rewards a sleeve for
simply holding less stock: SPY mixed half and half with Treasury bills gets a higher ratio than
SPY, with no skill at all. A rule that asks "is this risk tool no worse than SPY" must not be
passable by dilution. Measured above the cash rate, a plain mix scores exactly SPY's Sharpe. The
published figures research quoted (0.52 against 0.61) are also above cash. Cash rate: the
effective Fed funds rate from FRED (DFF, already in the data), each day's rate divided by 252,
taken off both the sleeve and SPY for the Sharpe only. Yearly return, drawdown and worst month
are unchanged. This makes the rule a little harder for a lower-volatility sleeve (about 0.03 to
0.04 on the gap by my arithmetic from typical volatilities, not from A2's data). Only this
version is printed. Asked of development; A2 runs after I have checked that change.

### 2026-12-04 · Count check for the R9-1 book (free, counts only) · THE BUY BAR STAYS AT THE 98TH PERCENTILE, NOW FROZEN
Derek ran `wide --book-counts` once (code 2621acc's rules, data version 030bd9924f60, the same as
test 41; forecasts reproduce test 41's periods with correlation 1.0000). No return, price or dollar
figure was printed and nothing was logged.

**The reset rule, applied as written.** At the 98th percentile the median holdings are 27 (not
under 10) and a name over the bar went unbought for want of a slot at 14% of checks (not over
half). The bar stays at 98. It is frozen; nothing else in the book may change before the run.

| bar | median holdings | cap binds | median over the bar | median buys | median sells |
| --- | --- | --- | --- | --- | --- |
| 95 | 49 | 69% | 61 | 15 | 14 |
| 96 | 48 | 49% | 47 | 14 | 13 |
| 97 | 40 | 29% | 33 | 12 | 11 |
| **98** | **27** | **14%** | **20** | **7** | **8** |
| 99 | 14 | 5% | 8 | 3 | 4 |
| 99.5 | 7 | 3% | 4 | 1 | 2 |

**What the counts say about the frozen book (98th percentile).**
- Holdings float as Derek wanted: yearly medians run from 15 (2023) to 50 (2022), never empty
  after the first weeks, at the cap of 50 for much of 2012 and 2022 (cap binding at 42% and 65%
  of checks in those years, under 30% in every other year).
- It trades more than "low turnover" suggests. One book makes about 10 buys and 10 sells at each
  monthly check (averages 9.7 to 10.5 by start day; medians 7 and 8). Of about 6,000 holdings
  that ended, 4,601 left their bucket's top fifth (median 42 trading days from the buy decision),
  1,220 dropped out of the ranked set (median 21), 132 stopped trading (median 23; mostly
  takeovers by the look of it, 1 in distress), 83 reached the 273-day limit, 1 data break. The
  reason is in the forecasts: only 47% of the top fifth is still there one check later, 37% after
  three, 24% after thirteen.
- My arithmetic from these counts, not a result: 10 buys of 2% each is about 20% of the book a
  month, about 2.4 times the book a year, or about 4.4 times a year per dollar that is in stocks.
  At the roughly 0.25% round trip assumed earlier that is about 1.1% a year per dollar in stocks.
  The run measures the real figure.
- The long-hold rule mostly does not bind. This is a consequence of the frozen design, recorded
  so nobody is surprised. A slower-trading book would be a different design and a new test,
  after this one is read.

**Sleeve A2 row count (same command, free).** BXM is daily for the whole window: 4,757 of SPY's
4,760 trading days from 2006-01-03 to 2024-11-29 have a value (missing 2018-12-03, 2019-07-05,
2020-10-16; those days are skipped for both series). PUT is daily from 2007-01-03 with no gaps.
The data fits the rule as written. A2 still waits on the Sharpe-above-cash change.

**Next:** development's reporting-only fix to the book, my check that it touches no trading
rule, then Derek's one logged run (test 43).

### 2026-12-04 · Test 43 (the R9-1 book) and sleeve A2 are cleared to run · CODE FROZEN AT 0a4763d
Written before either run. Development's one commit 0a4763d is checked against the versions I
reviewed (2621acc for the book, 1913c71 for A2). I ran both modules' tests (13 pass).

**Book.** The diff to `analyst/widebook.py` is entirely in the report section: nothing changed in
the trading simulator, the inputs, the top-fifth pick, the price tables, the count check, the
reset rule or `analyst/wide.py`. The buy bar and every trading constant are as counted. The
report now prints the cost rule on the whole book (1 minus the gain over the matched blend after
costs / the gain before all trading costs; "no gain before costs" counts as failed) and the stock
part against the universe only on days the book held stocks, per year invested, as description.
One change beyond my ask, accepted: the money base of the stock-part description counted money
sold and re-bought at the same open twice; it now counts it once. Description only, made on
made-up data, before any result.

**What research expects (plan b932db2, filled in from the counts with no return seen).** Whole
book against the matched blend about +1.9% a year (wide range +0.8 to +3.0); stock part about
+3.5% a year over the universe after costs; costs a fifth to a quarter of the gain before costs;
about level with SPY.

**How test 43 is read (all written above, gathered here).** One run, four start days together,
after costs. Not recommended stand-alone if the whole book trails SPY buy and hold (rule 6).
Dropped if the whole book does not beat the matched blend, or is at or below zero against it
after 2015, or costs take more than half the gain before costs. "Beats" needs the average and at
least three of four start days. Economics, not a significance pass. The program's own gates line
is not the verdict. Top-2%-against-top-fifth is description: shown higher, shown lower or not
shown at two standard errors.

**A2.** The change to `analyst/sleeve_a2.py` does what I ruled: Sharpe above the Fed funds rate
(FRED DFF, each day's rate / 100 / 252, last value carried forward) for the sleeve and SPY, in
the whole window, both halves, the resampling range and the description tables; yearly return,
drawdown and worst month untouched; only that Sharpe printed; the run refuses if the rate does
not cover the window. A half-and-half mix of SPY and cash scores exactly SPY's Sharpe in its
test. Research expects BXM less 0.5% to show a gap of about -0.15 to -0.25, a drawdown of 65% to
75% of SPY's and 4 to 5 points a year given up: more likely to miss the rule than meet it. One
run; if it misses, the options bucket stays at 0% and no other index, window or haircut is tried.

### 2026-12-04 · Sleeve A2 (covered calls, BXM less 0.5% a year) · DID NOT MEET THE RISK-TOOL RULE
One run of `sleeve-a2 --log` by Derek (code 0a4763d, data version 030bd9924f60), 2006-01-04 to
2024-11-29, 4,756 days. Risk-tool family: one of its three trials is used.

| part of the rule | needed | result | |
| --- | --- | --- | --- |
| Sharpe above cash minus SPY's, whole window | -0.10 or better | -0.22 (0.32 against 0.54) | missed |
| the same, 2006-2015 | -0.25 or better | -0.11 | met |
| the same, 2016-2024 | -0.25 or better | -0.36 (0.39 against 0.76) | missed |
| worst drawdown | no more than 67% of SPY's | 73% (-40.5% against -55.2%) | missed |
| worst month | better than SPY's | -15.1% against -16.5% | met |

Yearly return 5.3% against SPY's 10.7%: 5.4 points a year given up. Resampling range of the
Sharpe gap -0.35 to -0.07.

**Reading.** Three of five parts missed, so the sleeve does not pass. It did cut risk somewhat
(a shallower worst drawdown and a slightly better worst month), but it gave up half of SPY's
return to do it, so per unit of risk it was clearly worse, and worse still since 2016. It came
out where research expected before the run (gap -0.15 to -0.25, drawdown 65% to 75% of SPY's, 4
to 5 points given up).

**Did the Sharpe-above-cash ruling decide it? No.** The drawdown part does not use Sharpe and
missed on its own. The whole-window gap missed by 0.12, and the ruling moves the gap by about
0.03 to 0.04 by my earlier arithmetic.

**Checks on the run.** The fund PBP (from 2007-12-20) earned 0.14 points a year less than BXM
less the haircut over the same days, so the 0.5% haircut was about right and not too small.
PUT less the haircut, shown as description from 2007: Sharpe above cash 0.41 against SPY's 0.53,
drawdown -37.4%. It gets no verdict and is not a second try.

**What follows (written before the run, research plan and ledger).** The options bucket stays
at 0% and its money stays in SPY. A2 is not rerun on another index, window or haircut. A
different option strategy would be a new idea with its own written expectation and its own place
in the count; with A2 used, the risk-tool family has two trials left (sleeves A and B).

### 2026-12-04 · R9-1 book (test 43, G4) · THE EDGE SURVIVES COSTS AGAINST ITS FAIR BENCHMARK · THE BOOK TRAILS SPY: NOT RECOMMENDED STAND-ALONE (rule 6)
One run of `wide --book --log` by Derek (run 20261204-163856-r9-1-book-7c97, code 0a4763d, data
version 030bd9924f60), 2012-01-03 to 2024-11-01, four start days together, after costs. Forecasts
are test 41's (same 154 dates, correlation 1.0000). Holdings and trade counts match the count
check exactly. Read by the rules written before the run.

| rule written beforehand | result | reading |
| --- | --- | --- |
| Rule 6: whole book against SPY buy and hold | 14.06% a year against 14.47% (-0.41); ahead on 1 of 4 start days | **trails: not recommended stand-alone** |
| Whole book beats the matched blend after costs, average and at least 3 of 4 | +2.51% a year (14.06% against 11.54%); 4 of 4 (+1.73 to +3.17) | met |
| At or below zero against the blend after 2015 | +2.28% a year | not dropped |
| Costs take more than half the gain before costs | 17% (+3.02% before costs, +2.51% after) | not dropped |

$385,000 became $2,076,752; SPY buy and hold became $2,172,593. Sharpe 0.71 against SPY's 0.90,
worst drawdown -36.9% against -33.7%, volatility 21.9% a year. On average 59% in stocks (median
27 holdings) and 41% in SPY. Turnover 2.2 times the book a year; costs 0.33% (stocks) plus 0.08%
(SPY) of the book a year, lower than my estimate from the counts.

**Against what research wrote beforehand:** blend +1.9% expected (range +0.8 to +3.0), got
+2.51; stock part +3.5% over the universe expected, got +4.29 (+3.41 after 2015); costs a fifth
to a quarter expected, got 17%; "about level with SPY", got -0.41. Everything landed inside the
written ranges.

**Verdict, both halves.**
1. The G1 edge survived a real book after costs. Per dollar in stocks the picks earned 12.3% a
   year against 8.0% for the average stock on the same days, on all four start days. R9-1 is
   not dropped.
2. The book as designed is not recommended as a stand-alone portfolio (Derek's rule 6). It
   ended behind plain SPY with more risk. The reason is not the picks, it is the pool they come
   from: the average stock in our universe earned 8.0% a year over these 13 years against SPY's
   14.5%. A 4-point edge over a pool that lagged SPY by 6.5 points still loses to SPY. Every
   dollar moved from SPY into the picks earned 12.3% instead of 14.5%, with bigger swings.

**Honest limits.**
- This is economics, not proof. A book of about 27 names is noisy: by my earlier arithmetic the
  +2.5% against the blend is about two standard errors over 13 years. The program's own figure
  (p 0.0027 against a bar of 0.00119) is not a pass and was never the rule. The evidence for the
  edge is still test 41; this run says costs did not eat it.
- The picks were riskier than the average stock, which the matched blend does not adjust for.
  Stock part against the universe by year: +34 points in 2020, -19 in 2022, -7 in 2018; whole
  book beta to the universe 1.09 with only 59% in stocks. Some of the gain over the universe may
  be pay for extra risk. Test 41 compared like with like and is the cleaner number.
- Not carried by one year, but 2020 is the largest: book minus blend was positive in 9 of 13
  years and averages +3.5 points with 2020, +2.2 without. Stock part minus universe was positive
  in 10 of 13.
- 2022 was the bad year: book -31.1% against SPY's -18.2%, stock part -37.7% against the
  universe's -18.4%. It was also the year the book was fullest (median 50 holdings). The
  floating count put the most money in stocks in the model's worst year. In the other full
  year, 2012, the stock part was +1.9 over the universe. Two years prove nothing, but nothing
  here shows that "more names over the bar" means a better time to be invested, as Derek was
  told before the run.

**Description written beforehand (names over the bar against the whole top fifth).** +0.49% a
period (SE 0.30%) against +0.39% (SE 0.09%); difference +0.10% (SE 0.27%). Read as written:
**not shown**. Nothing measured says the very top ranks earn more than the rest of the top
group. The estimate equals what a straight-line ranking would give (+0.09%).

**Exits (four books).** Left the top fifth 4,601 (average gain $182 each); no longer ranked
1,220 (average loss $130); stopped trading 132 (131 ordinary at +$247 on average, 1 in distress);
time limit 83 (+$1,445 on average); data break 1. Four sales had no opening price and used the
last price.

**What follows.**
- No real-money use of this book. No variants of this book: the bar, the band, the limit and the
  count had their one try.
- R9-1 stays alive as a stock-picking edge. Any new way to use it (for example, taking away the
  bet on smaller stocks against large ones) is a new design from research with its expectation
  written first, and a new counted test. The forward paper record and the single holdout look
  are still ahead and unchanged.
- Test count is 43. Test 44 needs p < 0.00117.

### 2026-12-04 · Test 43 addendum · THE FAIRER SIZE OF THE EDGE IS ABOUT 2 POINTS A YEAR, NOT 4 (research's caveat, accepted)
Research pointed out, the same hour as the verdict, something I should have flagged myself. The
drop rules named the equal-weight universe (8.0% a year) as the yardstick for the stock part. But
the model only ranks the liquid half of the universe, and the report's own description line,
"every ranked name, equal weight, before costs", earned 10.5% a year. So about 2.5 of the stock
part's 4.3 points over the universe came from the pool the model fishes in, not from its picks.

| per year, 2012-2024 | |
| --- | --- |
| Equal-weight universe (the yardstick the rules named) | 7.99% |
| Every name the model ranked, equal weight, before costs | 10.51% |
| The book's stock part, before costs | 12.95% |
| The book's stock part, after costs | 12.29% |
| Stock part over its own pool, before / after costs | about +2.4 / +1.8 |

For the whole book, a blend built from the pool instead of the universe would have earned about
1.5 points more (59% in stocks times 2.5), so the book is about +1.0% a year ahead of that fairer
blend rather than +2.5, and costs are about a third of the gain rather than 17%. These are my
arithmetic from the printed lines, not printed figures; the pool line resets monthly with no
costs, which flatters it slightly.

**What changes and what does not.**
- The verdict by the written rules stands in both halves. The rules named the universe before
  the run and are not re-read against another yardstick afterwards, in either direction. On the
  fairer yardstick no drop rule would trip by my arithmetic (still ahead, costs under half), but
  after-2015 and per-start-day figures on it do not exist and are not being computed: the run is
  spent and a second look is not allowed.
- Rule 6 is untouched: the book trails SPY.
- Every statement of the edge's size from this run should say about 2 points a year per dollar
  in stocks, not 4. Test 41 measured about 4.7 points a year for the whole top fifth against
  like stocks before costs; the book kept roughly half of that, which is within its noise (about
  2 points a year either way).
- Rule from now on: a book is compared with the pool its model ranks from, never with a wider
  universe. I reviewed this report's code and did not catch that the two differed.

### 2026-12-04 · Sleeve A gets one frozen setting; leverage in calm markets (R23-2) is admitted as a fourth trial · RULED BEFORE ANYTHING IS RUN
Research wrote both up in `research/rounds/round-20.md` (892a442) before any run. No
volatility-target result on real data exists: the factory's version (f007) was parked unrun, and
sleeve A never had a single setting, only a grid. A2's result has been seen; that is the only
related number.

**The rule, one setting, for both.** Each day after the close: SPY's recent volatility from its
daily returns with a 20-trading-day half-life (at least 252 days of history before the first
day), yearly rate. Target share in SPY = 15% divided by that volatility, floor 0. Trade at the
next open, to the target, only when the target is more than 10 points from the share actually
held. Sleeve A caps the share at 100%. R23-2 caps it at 150%. The 15% is SPY's long-run
volatility from a published factsheet, not fitted. Confirmed as sleeve A's setting.

**Money rules, fixed now.** Money not in SPY earns the cash rate (FRED DFF / 252 a day). Money
borrowed above 100% pays the cash rate plus 1% a year. SPY trades pay the cost model. Window
2006-01-03 to 2024-11-29, halves at 2016-01-01, SPY with dividends as the comparison, Sharpe
above cash, drawdown from daily levels, worst calendar month: all as A2 was measured.

**Sleeve A** is judged by the risk-tool rule as frozen. It uses the second of that family's
trials. Research expects 8.5% to 10% a year, Sharpe above cash 0.55 to 0.65, worst fall 30% to
40%, worst month -8% to -11%.

**R23-2 is a fourth trial, and that is an exception recorded as one.** The family was frozen at
three so that nobody could try versions until one passed. R23-2 is sleeve A's rule with another
ceiling, so it is exactly the kind of neighbour that freeze was for. It is admitted because it
makes a different claim (more return than SPY, not less risk), research reports Derek asked for
it, and its rule is written before either version is run. The family is now four: A, A2 (used,
missed), B, R23-2. No fifth.
- Its rule, one run, all four parts: after financing and trading costs, (1) yearly return above
  SPY's; (2) Sharpe above cash no more than 0.10 below SPY's overall and no more than 0.25 below
  in each half; (3) worst fall no deeper than SPY's; (4) worst month no worse than SPY's. The
  worst single day, the average share held and 2012-2024 figures are description.
- Part (1) alone means little: holding more than 100% of a rising market raises the return by
  itself. Parts (2) to (4) are the test. A pass reads "more return for more risk, without a
  deeper fall than SPY in this history". It never reads "edge".
- Research expects 10.7% to 12.2% a year, Sharpe 0.52 to 0.62, worst fall 35% to 50%, worst
  month -10% to -16%.
- A pass leads to a paper record only. Real money is Derek's decision, with a written drawdown
  rule first. The history has no one-day crash from a calm market at 150% (1987 is outside it),
  which is the main risk and cannot be tested here.

**How they are run.** One command runs both, each logged once as a sleeve, each refusing a
second run, no settings on the command line. Both run whatever the other shows, so nobody
decides on the second after seeing the first. No other ceiling, target, half-life or band is
tried afterwards, for either.

### 2026-12-04 (evening) · Sleeve B details, the large-company pool (R23-1) and the spread estimate for R19-1 · RULED BEFORE ANYTHING IS BUILT OR RUN
Research's plans at 03f63a1. Nothing here has been run on real data.

**Sleeve B (trend-following across five funds): details confirmed, one question put to Derek.**
- Rule as research wrote it: on the last trading day of each month after the close, each of SPY,
  EFA, IEF, GLD, VNQ is held for the next month if its price with dividends is above the average
  of its last 10 month-end prices, otherwise that fifth sits in cash. Trades at the next open,
  held fifths reset to equal size monthly, cash earns the Fed funds rate, trades pay the cost
  model, window and measures as A2. One run, logged once. No other average length, fund list or
  schedule afterwards.
- Gold stays. It is the favourable choice by public knowledge (gold beat broad commodities since
  2006), and Faber's paper used a commodity index. But gold was named for this sleeve in the plan
  and in the factory spec f004 before any number existed, and swapping it now would itself be a
  choice made with knowledge. A pass therefore speaks for this five-fund version, not for
  Faber's exact list.
- Not blind, recorded: research has seen f004's first-gate Sharpe on 2006-2010 (0.69 against
  0.22), published figures for Faber's rule (6.05% a year, Sharpe 0.68, worst fall 11.7%,
  2006-2025) and SPY's figures for the window. The setting is the published one, not a grid
  pick.
- Research expects: 5% to 6.5% a year; Sharpe above cash 0.50 to 0.70 (0.55 to 0.90 in
  2006-2015, 0.25 to 0.55 in 2016-2024); worst fall 10% to 18%; worst month -5% to -8%. It
  expects the frozen rule to be missed about two times in three, on the 2016-2024 part only.
- **Two rules are written now; Derek chooses which one is the verdict before the run.**
  (a) The frozen risk-tool rule, sleeve alone against SPY, as A2 was judged. (b) A slice rule
  for a sleeve that would only ever be held beside SPY. Mix = 70% SPY + 30% sleeve B, reset at
  each month-end. It passes when: the mix's Sharpe above cash is at least SPY's over the whole
  window and no more than 0.075 below SPY's in each half (the frozen 0.25 times the 30% share);
  and the mix's worst fall is no deeper than that of 70% SPY + 30% cash. Return given up
  against SPY is reported and flagged past 2 points. A pass reads "as a 30% slice next to SPY
  it did better than holding that 30% in cash, in this history". Since a mix with cash has
  SPY's Sharpe by construction, the first part asks whether the sleeve added anything beyond
  simply holding less stock.
- The slice rule is easier for this sleeve to pass than the frozen one; that is said plainly.
  It is allowed only because it is chosen by Derek before any B number exists. Whichever rule
  is not chosen is printed as description with no verdict, and neither is revisited after the
  run. 70/30 is the size the plan gave the diversifier slot; no other split is printed.
  Research expects the mix at 9% to 9.5% a year, Sharpe 0.55 to 0.62, worst fall 38% to 42%.
- If Derek does not choose, the frozen rule (a) is the verdict. The run waits for his answer.

**R23-1 (the R9-1 model among the 500 most-traded matched stocks): noise-only run allowed; expect a paper record, not a test.**
- Design as research wrote it: test 41's forecasts unchanged; pool = the 500 matched stocks with
  the highest 63-day median dollar volume (on the corrected dollar-volume basis) on each of test
  41's 154 dates; measure = the 100 highest forecasts, equal weight, minus the pool's equal-weight
  average over the next 21 days, before costs. The yardstick is the pool. Expected +0.20% a
  period, expected t about 1.2 to 1.5.
- The noise-only run (SD, SE and counts; average hidden; nothing logged) is free and may be
  built. It must reuse the identity check against test 41's saved periods.
- A counted test (test 44, p < 0.00117) only if 0.20% / SE is 2.5 or more. The measure may not
  change between the noise run and a test. Even then: the pool is a subset of rows whose overall
  result is already known to be positive, so a pass would not be independent evidence and
  would lead to a paper book, never to money.
- Otherwise a paper record beside the main R9-1 record, flagged if the live average is below
  -0.40% a period at 12 periods. **"Not flagged" is not a pass.** With live swings near 1.8% a
  period, 12 periods cannot tell +0.20% from zero (a strategy with no edge stays unflagged about
  four times in five), and showing +0.20% at two standard errors would take about 27 years. So
  this record can warn, but it cannot prove the large-company version by itself. No book is
  designed from it without a new written plan.

**R19-1 spread estimate: confirmed, with two additions.**
- Estimator: EDGE (Ardia, Guidotti and Kroencke 2024) through the authors' `bidask` package,
  over the previous 63 trading days of adjusted open, high, low and close, at least 21 traded
  days, absolute value. Round trip = estimated spread + 0.10%, never under 0.25%. A stock with
  no estimate is not bought. The fallback estimator is used only if the package cannot be
  installed, and which one is in use is recorded before the first cost figure prints.
- Addition 1: before real data, a made-up-data test must plant a known spread and recover it,
  and show what removed frozen-price bars do to the estimate.
- Addition 2: the first real-data check prints the median estimate by dollar-volume tenth
  across the whole universe, costs only, no returns. Research's band stands for the liquid half
  (about 0.05% to 0.20%; above 0.5% means it is misbehaving). In addition the estimate must
  rise as dollar volume falls; if it does not, it is not measuring trading cost here and
  nothing further runs on it.
- A stock with no estimate also leaves the comparison pool, so picks are always compared with
  names that could have been bought.

### 2026-12-04 (evening) · Volatility sleeves' code reviewed (48f0057) · SLEEVE A AND R23-2 CLEARED TO RUN, ONE COMMAND
Development built both in `analyst/sleeve_vol.py` on made-up data. I read all of it and ran its
tests with A2's (10 pass). Nothing has been printed on real data.

It matches the ruling: volatility from squared daily returns with a 20-day half-life, known at
each close; target 15% / volatility, floor 0, ceilings 100% and 150%; decided at the close,
filled at the next open, only when the target is more than 10 points from the share held; idle
money earns the Fed funds rate; borrowed money pays that plus 1% a year; SPY trades pay the cost
model; window, halves and measures are A2's own code. Every setting is a constant with no
switch. The command refuses without `--log`, refuses a second run, and works out and logs both
sleeves before showing either.

Development's five choices, accepted: the fill is sized so the share equals the target after
the fee (sleeve A never borrows); a day's interest accrues on the cash held after that
morning's trade; the sleeve starts in cash and its first day is outside the measured returns,
as SPY's own purchase is; "252 days of history" means 252 closes before the first window day;
if a crash leaves only one sleeve logged, the other still runs and says it was not blind.

Read as written above: sleeve A by the frozen risk-tool rule (five parts); R23-2 by its own six
parts. Research's expectations are in the entry above this one's predecessor ("Sleeve A gets
one frozen setting"). No other ceiling, target, half-life or band afterwards.

**Sleeve B, research's expectation against the slice rule (plan 4a62514, written before any B
number and before Derek's choice).** Mix Sharpe at least SPY's over the whole window: 0.56 to
0.60 against 0.54, about 85% to be met. Each half within 0.075: about 90%. Worst fall no deeper
than 70% SPY + 30% cash: about even, both near 40% to 42%; it turns on whether the sleeve beat
cash from October 2007 to March 2009. Overall about 40% to 45% to pass, against about one in
three for the stand-alone rule. So the slice rule is somewhat easier, not a walkover.

### 2026-12-04 (evening) · The agent-run paper account ("paper desk", record D1) · HOW IT IS JUDGED, WRITTEN BEFORE THE FIRST ORDER
The factory thread built a $385,000 paper account that an AI agent trades by written orders
(`analyst/desk`, 0eb445f, not yet merged or started). Each night the engine fills last night's
orders at the open with the cost model and enforces the limits; the agent only writes target
sizes with a reason and an exit plan. I read the guide, the agent's instructions and the
engine's timing and fill code: orders are refused unless stamped before the open they fill at,
limits are checked on data through the decision day, and holdings move by one-day price ratios.

**What family.** Its own: discretionary paper records, "D". This is D1. It spends no alpha test
and no factory trial, and it is not one of the forward event trials F1 to F3 (those are closed).
It is a forward record only. The agent is never backtested: it knows how past markets went.

**What it can and cannot show, said first.** One account against SPY is one path. With a few
dozen positions it will wander 5 to 10 points a year from SPY by luck alone, so being a few
points ahead after one or two years proves nothing. The account's line against SPY can catch a
clear failure. It cannot prove skill. The only measure here with any power is the pick-level
one below.

**Yardsticks, all logged from the first day.**
1. SPY bought on day one. Derek's bottom line.
2. The candidates book: what the system found, with no judgment. Same engine and costs. Every
   21st trading day it is set to equal weights in every stock candidate in that night's packet
   that passes the engine's buy filter (not names the agent asked to look up). A name that
   drops out of the packet or fails the filter is sold at the next open into SPY; new names
   wait for the next reset. No candidates means SPY. No position caps.
3. SPY held at the account's own daily share in stocks and funds, the rest in cash. Shows what
   came from simply holding more or less than 100%.

**Measures.**
- M1: the account against SPY since the start, after costs. Also its worst fall against SPY's.
- M2, picking judgment: on each night with a new stock bought, the average return of the
  stocks bought minus the average of the eligible stock candidates in that night's packet that
  were passed over (not held, not bought, not the agent's own look-ups), each from the next
  open to the open 21 trading days later, before costs. Nights with fewer than 5 passed-over
  names are skipped. Night figures are averaged within each calendar month; the read is the
  mean of the monthly figures and its t. Like-for-like and blind to the market's direction.
- Description only: the candidates book against SPY; yardstick 3; picks against SPY; turnover
  and costs; the cost of the agent's calls; orders clipped or refused; halts; whether exits
  followed the written exit plans.

**Reads.** Nothing is read as evidence before 6 months. Reads at 12 and 24 months from the first
order. Derek sees the nightly note throughout; that is not a read.

**Stop.** The record is stopped (the account goes to SPY and the result is written here) if:
the account is more than 10 points behind SPY at any month-end from month 6 on; or at the
12-month read it is behind SPY and M2 is at or below zero; or the engine's own loss halt trips
twice within 12 months.

**Pass, at 24 months and not before.** All of: ahead of SPY after costs; worst fall no deeper
than SPY's over the same days; M2 above zero with t of 2.0 or more on at least 12 monthly
figures. A pass reads "worth a small real-money pilot if Derek wants one". It never reads
"proven". Anything between stop and pass continues as paper with no conclusion. No real-money
step rests on this record before the 24-month read, and never on the account's line alone.

**What I expect, written now.** About SPY less its trading costs (level to 1 point a year
behind), and M2 near zero. Nothing measured so far says an AI choosing among the system's
candidates adds anything.

**Rules for keeping it honest.**
- One record. A restart (new start date, account reset) is a new record D2: D1 stays here with
  its result, and the pass bar rises with each record started (two records need t 2.3, three
  2.4).
- The agent's instructions, model, limits and candidate feeds may change, but every change is
  recorded here with its date and reason before it takes effect, and the reads use the whole
  record. The yardsticks, measures, reads, stop and pass rules do not change after the first
  order.
- Missed nights hold. Orders are never edited or back-filled.
- From day one, kept append-only and never rewritten: a dated copy of every packet (with every
  candidate, its source and whether it could be bought that night); every orders file; a daily
  list of holdings with their values; the daily split of the account between stocks, funds,
  SPY and cash; the candidates book's daily value. Orders and packets should reach the
  repository each night, so their time is stamped by something other than the laptop.

### 2026-12-04 (evening) · Sleeve B's code reviewed (37d3c3a) · READY, WAITING FOR DEREK'S CHOICE OF RULE
Development built sleeve B in `analyst/sleeve_b.py` on made-up data. I read all of it and ran
its 6 tests (pass). Nothing has been printed on real data.

It matches the ruling: five funds; on each month's last trading day the close with dividends is
compared with the average of the last 10 month-end closes including that one; filled at the
next open; held funds reset to a fifth of the money each month, the rest in cash at the Fed
funds rate; cost model on every trade; never borrows; A2's window, halves and measures. Both
rules print with their own checklist. The slice rule is coded as written (mix reset monthly;
Sharpe above cash at least SPY's overall and within 0.075 in each half; worst fall no deeper
than 70% SPY + 30% cash built the same way), and a sleeve that is pure cash scores exactly the
cash mix in its test. One logged run, no switches.

The verdict rule is one constant, `VERDICT`, now "stand-alone". When Derek answers, development
sets it in a commit that changes that line only, I check the diff, and then Derek gets the
command. Development's five choices are accepted (equal fifths after fees so it never borrows;
month-ends from the trading calendar; starts in cash on the December 2005 signals with the
first day outside the measure; refuses if a fund is missing or thin; the mix's monthly resets
are not charged, for the cash mix as well).

### 2026-12-04 (evening) · R23-1 noise-only run's code reviewed (f00dfe0) · CLEARED TO RUN ONCE, NO TEST SPENT
Development built `python -m analyst wide --pool-se` (`analyst/widepool.py`). I read the code
and ran its tests (10 pass in `tests/test_widebook.py`, two of them new). It is as ruled:

- Test 41's forecasts, refitted with the noise run's setup, and the run stops unless its G1
  spread matches test 41's saved periods (same dates, average within 0.02%, correlation 0.99).
- Pool: the 500 names with the highest median dollar volume (dollars as traded) over the 63
  trading days ending on the period day, among that day's forecast rows that are SEC-matched
  stocks. Nothing after the day is used; the test reverses later data and the pool is unchanged.
- Measure: the 100 highest forecasts in the pool, equal weight, less the pool's equal-weight
  average over the next 21 trading days, before costs. The returns are test 41's labels (tails
  trimmed the same way), so this is the measure research's +0.20% was written on.
- Only periods, SD, SE and counts are printed, saved or returned. The average is computed
  nowhere outside the noise figures, and the test checks it appears in no output. Nothing is
  logged.

Development's four choices, ruled before the run:
1. A name needs 47 traded days of the 63 to be ranked. Accepted (the panel's own rule).
2. A name with no 21-day return is left out of both averages and counted. Accepted. A stock
   that stops trading still has a return here (last price carried, with the distress cut), so
   these should be rare. If more than 2 in 100 of the top group lack a return in any year,
   development tells me before the figure is read.
3. A period day without a full 500 is not measured. Accepted; if more than 8 of the 154 are
   unmeasured the SE is not read and research is told.
4. Ties keep row order. Accepted.

How the one figure is read, unchanged: 0.20% divided by the SE of 2.5 or more allows a counted
test (test 44, p < 0.00117, same measure, not independent of test 41, paper book only); an SE
above 0.25% drops the idea; anything else is a paper record that can warn and cannot prove.

Command for Derek: `cd ~/Projects/stock-analyst && git pull && systemd-inhibit
--what=sleep:idle:handle-lid-switch --why="pool noise run" python -m analyst wide --pool-se`

### 2026-12-04 (evening) · Paper desk (D1): day-one logging checked (f7da437, PR 35) · MATCHES THE RULE; NOT STARTED
The factory thread built what the D1 rule needs kept from the first day. I read the diff
against 0eb445f and ran `tests/test_desk.py` (16 pass).

- A dated copy of every packet, never overwritten (a rerun that saw something different is kept
  beside it), and each orders file names the packet it was given. Each candidate carries its
  sources, whether it could be bought, whether it is there only by the agent's look-up, and
  `eligible_stock` (a stock, buyable that night, not a look-up). The candidates book and M2
  both use that one field.
- `holdings.csv`: every holding's value at every close. `equity.csv` now splits the account
  into stocks, funds, the core fund and cash.
- The candidates book runs on the same engine and costs, as written in the rule above.
- Orders and packets are pushed with the nightly results.
- A run made after the next open has passed places nothing, for the agent and the book alike.

Two choices by the factory thread, accepted before the start: a reset missed because the
machine was off happens the next night it runs, and later resets stay on the original 21-day
grid; idle cash above 0.1% of the book goes into SPY.

Fixed now so it cannot be chosen later: yardstick 3 is, for each day, SPY's return times the
share of the account that was not in cash at the previous close (stocks, funds and the core
fund together), with the rest earning what the account's cash earned that day.

Not built yet: the commands that compute M2 and the month-end stop check. Both need only the
dated packets, orders, fills and prices, and their definitions are fixed above, so they are
not needed before the start. They are needed before month 6, and they are built and tested on
made-up data before any real figure from the record is looked at.

The record has not started. The start date goes here when Derek picks it.

### 2026-12-04 (evening) · R19-1 spread check's code reviewed (8c66356) · ESTIMATOR ACCEPTED · ONE ADDITION BEFORE THE REAL CHECK IS RUN
Development built `python -m analyst spread-check` (`analyst/spread.py`). I read the code, read
the published package's estimator, and ran the tests (3 pass). Nothing has been run on real data.

As ruled: EDGE through the authors' `bidask` package with its default; the 63 trading days
ending on the day; bars adjusted for splits and dividends with one factor for open, high, low
and close; at least 21 days with a bar; round trip = estimate + 0.10%, never under 0.25%; no
estimate means no cost and no purchase. The check uses one day in 21 from 2009 to the start of
the holdout, computes no return and logs nothing.

The plant-and-recover test I asked for is there: made-up trades with a 1% and a 3% gap read
0.99% and 2.97% from daily bars alone, and days with no trade barely move it.

**A limit development found, which I confirmed with my own made-up trades.** When the true gap
is small, the estimate does not go to zero. With no gap at all it reads about 0.08 times the
stock's daily swing: 0.08% for a stock moving 1% a day, 0.16% at 2%, 0.31% at 4%. A true gap of
0.5% or more is read correctly at 1% to 2% a day. So for most of our universe (stocks trading
over $5 million a day, where true gaps are probably 0.05% to 0.30%) a single 63-day estimate is
largely a reading of how much the stock swings. It errs towards overstating the cost, which is
the safe direction for a test, but it changes what the real check can show:

- The liquid-half band (0.05% to 0.20%) is kept as description only. A reading inside it cannot
  confirm the estimator, because the blank reading is in the same band.
- "The median must rise as volume falls" could be passed by volatility alone, because
  less-traded stocks swing more.

**The addition, fixed before the check is run.** The report also prints, beside each tenth,
the median daily swing (same 63 days) and the blank reading (0.08 times it), and a two-way
table: fifths of dollar volume by thirds of daily swing, formed each day, with the median
estimate in each cell. It is read this way:
1. Liquid-half median above 0.5%: the estimator is misbehaving; stop and tell research. Unchanged.
2. Within each third of daily swing, the least-traded fifth's median must be above the
   most-traded fifth's. If that holds in all three, the estimator is seeing gaps beyond
   volatility and is used as written.
3. If it fails in any third, the estimate is recorded as "an upper limit set mostly by
   volatility". It may still be used as the cost in R19-1, because it overstates, but research
   writes its expected net gain knowing that, and the estimate is not used to rank or choose
   stocks by cost.

The cost rule itself does not change (estimate + 0.10%, floor 0.25%). No other window, sign
setting or estimator is tried after the check is read.

Still to build, as development says: the rerun of the data rules on the less-traded half, and
names with no estimate leaving the comparison pool once R19-1 has one.

### 2026-12-04 (evening) · R19-1 spread estimate: window changed to 252 days by research · ACCEPTED, BEFORE ANY REAL RUN
Research changed one thing in writing (`research/rounds/round-21.md`, ea6feb4) before the real
check has been run: the estimate uses 252 trading days in place of 63, needing at least 126
days with a trade. Everything else stays (same estimator, package and default; round trip =
estimate + 0.10%, floor 0.25%; no estimate means not bought and not in the pool). Accepted:
it is a change made on made-up data only, before any real figure exists, and it is now closed.

One correction to research's reason. The blank reading does not halve. I measured it on made-up
trades with no gap: about 0.08 times the daily swing at 63 days and about 0.06 times at 252 days
(0.056%, 0.119% and 0.236% for stocks moving 1%, 2% and 4% a day). It falls with the fourth
root of the days, not the square root. A true gap of 0.20% is read correctly at 252 days for
stocks moving up to 2% a day (0.207%, 0.206%), which it was not at 63 days (0.231% at 2%).
So the longer window helps, by less than research wrote.

The report's blank reading is therefore 0.06 times the daily swing. My rulings in the entry
above stand unchanged: the band is description, the rising check is read within thirds of
daily swing, a failure makes the estimate an upper limit that is still the cost and never a
ranking input. Derek's command waits for development's commit with the 252-day window and the
two-way table.

### 2026-12-04 (evening) · Spread check with the one-year window and the volatility table (4ed1356) · REVIEWED · THE READING IS TIGHTENED ONCE MORE BEFORE ANY RUN
Development made the changes (window 252, at least 126 bars; daily swing and blank reading
beside each tenth; fifths of dollar volume by thirds of daily swing; the band as description).
I read the diff and ran the tests (4 pass). The blank reading is now measured by a test in the
repository (0.062 times the swing at 1%, 2% and 4% a day). `estimate()` and `round_trip()` are
unchanged. Development's choice that a name needs 125 daily returns to have a swing, and sits
outside the thirds without one, is accepted.

One thing I tighten, still before any real run. Inside a third, stocks do not have exactly the
same swing, and the most volatile third has no upper end, so its least-traded fifth can swing
more than its most-traded fifth. The report already prints each cell's median swing. So the
reading in each third is: the least-traded fifth's median estimate must be above the
most-traded fifth's **by more than 0.06 times the difference in their median swings** (when
the least-traded fifth swings more; otherwise simply above). All three thirds yes: used as
written. Any no: an upper limit, still the cost, never a ranking input. This is the last
change to how the check is read.

Derek's command waits for that one line and a wording fix in the file's opening note (it still
says the longer window halves the blank reading; it cuts it by about a quarter).

### 2026-12-04 (evening) · R19-1: the data rules restated for the less-traded half · WRITTEN BEFORE THE RERUN
Rules A to F were written for test 41, which used the liquid half (A to E under "How the next
run will be read", F under "Rule F" above). R19-1 works in the less-traded half of the
universe, where the vendor's faults concentrate, so the rules are restated here before
development reruns them. No return is involved in any of them.

- A. No size group's slope above +0.15, with the size groups formed among less-traded-half rows.
- B. Unchanged, whole universe: no SEC-matched stock in the listing check's "over $15B a day"
  or "more than SPY" catches.
- C. Less-traded-half rows on specially treated tickers (as traded or missing): at most 0.5% in
  every year from 2009 to 2024, names printed.
- D. Unchanged: no ticker read as traded or left missing while its documented-basis number is
  possible.
- E. Does not carry over (it was R9-1's noise figure). R19-1 gets its own noise run later.
- F. Rows removed for a frozen adjusted close: at most 0.5% of less-traded-half rows in every
  year from 2009 to 2024, tickers named.
- Printed as description, no threshold: per year, the share of less-traded-half rows whose
  next 21 trading days contain a missing or blanked bar, and the share with no spread estimate.

The thresholds are the liquid half's, kept on purpose: I have no figure for this half and will
not pick one after seeing it. If C or F is missed in any year, nothing is run on returns; the
years and tickers come to me and I rule on a written exclusion before any noise run is read.

### 2026-12-04 (evening) · Spread check: the allowance for extra swing is 0.08, not 0.06 · RULED BEFORE ANY REAL RUN
Development showed on made-up trades that my tightened reading sat exactly on the line: with no
gap at all, the least-traded fifth reads above the most-traded fifth by about 0.06 times its
extra swing, so an allowance of exactly 0.06 says "yes" or "no" by chance (about half the time
in each third). With an allowance of 0.08 times the extra swing, a no-gap market says "yes" in
a third 0% to 4% of the time at 200 names a cell and never at 1,000, and never in all three.

So the reading in each third is: the least-traded fifth's median estimate is above the
most-traded fifth's by more than **0.08 times the difference in their median swings** (no
allowance when the least-traded fifth is the calmer one). The blank reading printed beside each
tenth stays at 0.06 times the swing; that is a description. The price of the margin is small:
for cells half a percentage point apart in daily swing it asks for 0.04% of extra gap.

My error: I asked for a test case that the rule as I wrote it could not pass reliably, and
development measured that before building on it. Nothing has been run on real data. This
closes how the check is read.

### 2026-12-04 (evening) · Spread check final code reviewed (7fa39c2) · CLEARED TO RUN (costs only, no test spent)
The 0.08 allowance is in as ruled (one constant, used only in the two-way reading; the blank
reading beside each tenth stays 0.06). I read the diff and ran the tests (6 pass). The case I
asked for is now asserted honestly: a made-up market with no gap at all, where the less-traded
names swing more, reads "upper limit" in every third, and would have read "yes" in every third
without the allowance. A planted 0.5% against 1.5% still reads "yes" everywhere.

How the real output is read, all written above and closed: liquid-half median above 0.5% stops
everything; the tenth-by-tenth rise and the band are description; the two-way reading decides
between "used as written" and "upper limit, still the cost, never a ranking input". The cost
rule is unchanged either way.

Command for Derek (the package needs no API key): `cd ~/Projects/stock-analyst && git pull &&
python -m pip install bidask && systemd-inhibit --what=sleep:idle:handle-lid-switch
--why="spread check" python -m analyst spread-check`

### 2026-12-04 (evening) · Data rules for the less-traded half (41b1763) reviewed · TWO RULINGS BEFORE IT IS RUN
Development built `python -m analyst volume-check --less-traded` (`analyst/data/lesstraded.py`;
7 tests pass here). No return is computed and nothing is logged. Its four readings, ruled
before any real number:

1. **Rule A** is read on the volume check's four split-size groups, using splits of names that
   were in the less-traded half within 21 trading days either side of the split. Accepted.
2. **Rules C and F use the widest count, not the mirrored one.** Development pointed out that
   a ticker left missing, or a row with a pinned price, usually had an old dollar volume that
   was far too high, which puts it in the liquid half. So counting only the ones that fall in
   this half gives a small share by construction, and a rule that cannot be missed is not a
   check. Where those rows truly belong is unknown, and the vendor's faults concentrate in
   less-traded names. So:
   - C = rows on as-traded tickers (share of the half's rows now) plus **every** missing
     ticker's universe rows as a share of this half's rows: at most 0.5% in every year 2009 to
     2024.
   - F = **every** pinned universe row as a share of this half's rows: at most 0.5% in every
     year 2009 to 2024.
   The mirrored shares are printed beside them as description.
3. Bars missing in the next 21 days, split into "stops trading for good" and "a hole, trading
   resumes", with the liquid half beside it. Accepted, description only.
4. Share with no spread estimate, every 20th trading day. Accepted, description only.

**What blocks.** A miss of A, C, D or F, not only C or F: nothing is run on returns for R19-1
and the years, groups and tickers come to me first. This is what clearing test 41 required
(A to F on one run). B is read from the listing check as before.

I picked the stricter count for C and F knowing it may be missed. If it is, the next step is a
written exclusion of the named tickers from R19-1's pool, ruled with returns unseen.

### 2026-12-04 (evening) · R19-1 (the model in the less-traded half, after costs): noise-run plan · CONFIRMED WITH FOUR ADDITIONS, BEFORE ANY FIGURE
Research's plan is `research/plans/r19-1-less-traded-half.md` (497e24b). No R19-1 figure exists.
Confirmed as written: SEC-matched stocks below the day's median dollar volume, no funds in
rows, buckets or pool; names with no spread estimate out of everything; a new model with
R9-1's inputs and settings trained on this half only; G1's measure inside this half; the noise
run prints periods, SD and SE and no average; a counted test only if (0.55% less the measured
cost drag) divided by the measured SE is 2.5 or more, at the bar for the next test number.

**The print research asked about: allowed.** The pool's own equal-weight return by year and
over 2012 to 2024, beside SPY, is the yardstick's level and says nothing about whether the
model's top names beat their bucket. Derek's target is SPY, so he should know the level before
a test is spent. Three conditions:
1. The pool's definition is frozen now. After the print it is not redefined for R19-1 (no
   other cut of dollar volume, no dropped years). A different pool is a new idea, with this
   print counted as already seen.
2. The level is computed on untrimmed returns (trimming the tails changes a level), next open
   to the open 21 trading days later, with the delisting rule, before costs, on the same
   periods as the measure. The liquid half's level is printed beside it on the same basis.
3. The SPY gate stands as research wrote it: if the pool trails SPY by more than about 4 points
   a year, Derek is told before a test is spent and the choice is his.

**Additions.**
- Order: the spread check is read first (its alarm stops everything), then the data rules for
  this half (a miss of A, C, D or F stops everything), and only then is the noise run read.
- Cost drag, fixed now: for each period, the share of the top group replaced times the average
  round-trip cost of the names sold and bought. A counted test subtracts each period's own
  drag from that period's figure. Re-weighting the names that stay is not charged, which
  understates the cost a little; the spread estimate overstates it, by more.
- A low-end check beside the gate: at the low end of research's own range (+0.35% before
  costs) the net figure must still be above zero after the measured drag. If costs eat the low
  end entirely, the idea is parked even if the central figure clears 2.5.
- The usual identity and hiding rules: the average appears nowhere, nothing is logged, and a
  dropped input family stops the run.

**My own expectation, written now, for scoring later.** Lower than research's: about +0.40%
per 21 days before costs, not +0.55%. The only measured figure is the liquid half's +0.39%,
which is itself a little flattered by having been the one that passed; this is a new model
trained on about half the rows; and nothing has been measured in this half. After a cost drag
near 0.20% that leaves about +0.20%, a t of about 1.5 at the expected noise. The gate uses
research's figure because it was written before any number and is consistent with what
research wrote for the large-company pool; if the counted test is run and fails, that is one
test spent and the bar moves from p < 0.00117 to a slightly tighter one.

### 2026-12-04 (evening) · Data rules for the less-traded half, final code (72b60cd) · CLEARED TO RUN (no returns, no test spent)
Both rulings are in: C and F count every missing ticker's and every pinned universe row
against this half's rows, with the mirrored shares beside them as description; a miss of A, C,
D or F blocks and the report names the rule, the years and the tickers. I read the diff and
ran the tests (7 pass). Nothing else changed.

Derek gets one command for the three free checks now waiting (the large-company pool's noise
run, the spread check and these data rules): `cd ~/Projects/stock-analyst && git pull &&
python -m pip install bidask && systemd-inhibit --what=sleep:idle:handle-lid-switch
--why="free checks" sh -c 'python -m analyst wide --pool-se; python -m analyst spread-check;
python -m analyst volume-check --less-traded'`. None of them computes a strategy result or
spends a test. I read the spread check before the data rules, as ruled.

### 2026-12-04 (evening) · R19-1: how R9-1's code is reused for the other half · PROPOSAL ACCEPTED BEFORE ANY CHANGE
Development proposed, before touching anything: one optional `pool` argument on the three
functions in `wide.py` that pick a day's members, defaulting to today's liquid half; a new
file and command for R19-1 (`wide-small --se-only`, name `r19_1_small`, no logged path yet);
R9-1's inputs, settings and walk-forward reused as they are. Accepted, with these conditions:

- With `pool` left out the code path is the present one. A repository test shows each of the
  three functions gives the same output with `pool` left out as with the liquid half passed
  in, and that forecasts on made-up data are identical before and after the change.
- No extra run is asked of Derek for this. Every use of test 41's forecasts (the book, the
  large-company pool, any later record) already stops unless they match test 41's saved
  periods, so a change that altered them could not go unnoticed.
- Tests on made-up data for the new file: the pool uses nothing after the day; funds, unmatched
  names and names with no spread estimate are out of training rows, buckets and periods; the
  average appears in nothing printed, saved or returned; a dropped input family stops the run.
- The pool's level and the liquid half's level beside it use the same filters (matched stocks
  with a spread estimate) and untrimmed returns, so the two are like for like.
- The matched check is R9-1's own, run inside this half.
- Derek is not sent the noise-run command until the spread check and the data rules for this
  half have been read and hold.

### 2026-12-04 (evening) · R19-1 noise run's code reviewed (7c91906) · ACCEPTED · HELD UNTIL THE TWO CHECKS BEFORE IT ARE READ
Development built `python -m analyst wide-small --se-only` (`analyst/widesmall.py`; there is no
logged path). I read the change to `wide.py` and the new file, and ran the tests (9 pass).

- `wide.py`: the three functions that pick a day's members take an optional pool; left out,
  the line is the liquid half as before. A repository test shows the outputs are identical
  either way, and development compared forecasts, spreads and folds on a made-up market before
  and after the change: identical. Test 41's own path is unchanged.
- The pool, model, measure, cost drag, gate and low-end check are as frozen in the plan. The
  pool on a day uses that day's universe, dollar volume and spread estimate only; the tests
  truncate and scramble later data and the pool does not move.
- Only periods, SD, SE, costs, counts and the pool's level leave the function. The measure's
  average, its t and every single period's value appear in nothing printed, saved or returned.
- Accepted choices: the level chains open to open so periods compound with nothing left out
  (a name with no closing open gets its last price with the delisting rule); the first period
  has no cost drag; a name sold with no estimate that day is costed at its estimate from the
  period before; spread estimates are kept on disk for a second run.

Not sent to Derek yet. The order ruled above holds: the spread check is read first, then the
data rules for this half, and only if both hold does he get this command.

### 2026-12-04 (evening) · R9-1's forward paper record: the rules it starts under · WRITTEN BEFORE IT IS BUILT
Research wrote the record's purpose and flags before test 43 (`research/plans/r9-1-wide-model.md`,
"Forward paper record"): each 21 trading days the live G1 measure is recorded; it is flagged if
its average is below -0.25% after 12 periods, -0.05% after 24, or 0.00% after 36; looks happen
only at those points; it cannot re-prove the edge, only catch a model that has stopped working.
Those stand. Nothing records it yet, so these are the rules development builds to. It spends no
test and belongs to no test family. "Not flagged" is not a pass, and no real money rests on it.

1. **Which model.** The model exactly as tested: the yearly walk-forward carried on. Forecasts
   in a calendar year come from the model fitted on rows up to the end of the year before, with
   the same purge and embargo, the same inputs and settings, refitted each January. The fitted
   model is saved and its fingerprint is written with every period's forecasts.
2. **The holdout.** Carrying the walk-forward on means the 2026 model is trained on returns
   from December 2024 to 2025, which are inside the locked holdout. That is training, not
   looking: the one holdout look will need those same yearly models. It is allowed on one
   condition, enforced by a test: the forward command prints, saves and returns no return-based
   figure for any day before the record's first decision day. No fold scores, no period
   figures, no averages from the holdout window. The holdout look itself stays unspent.
3. **Forecasts are stamped before the outcome.** On a decision day the command writes that
   day's forecasts, the liquid half, the buckets and the top group to a dated file that is never
   overwritten, with the time it was written, and the file is pushed to the repository with the
   nightly results. A file written after the next open is not used. The measure is later
   computed from the saved file, never from a refit.
4. **Schedule.** Every 21st trading day from the first decision day. If the machine was off,
   the decision moves to the next night it runs, up to 5 trading days late, and later decisions
   stay on the original grid; later than that, the period is skipped and counted as skipped.
5. **Stale inputs.** With each period's forecasts the command writes the latest date in each
   input family's data. If any family is more than 5 trading days behind, the period is marked
   "inputs stale" that night, before any outcome, and is left out of the scheduled looks.
6. **What is measured, 21 trading days later.** The G1 measure exactly as test 41 defined it
   (top fifth of each volatility-by-sector bucket less the bucket average, before costs). Beside
   it: the R23-1 measure (top 100 of the 500 most-traded matched stocks less those 500), flagged
   below -0.40% at 12 periods; the liquid half, the 500 and SPY over the same days. The test-43
   book is not run live now; it can be rebuilt later from the saved forecasts and prices.
7. **Same code path.** A repository test shows that, for a day inside the tested window, the
   forward command's forecast equals the walk-forward forecast test 41 used.
8. **One record.** Any change to the model, inputs or rules ends this record with its figures
   written here, and starts a new one from zero.

Development told me nothing on main can make today's forecasts yet (the code only forecasts
period days before the holdout). The first decision day is the first trading day after the
command is on Derek's machine and has run once.

**Added the same evening, from research (afa3a89), accepted:** nothing from before the record's
start is printed, including fit statistics, input rankings and forecasts for holdout dates; and
the single holdout look uses, for each holdout year, only the model trained on data before that
year. When the record goes live it is described to Derek as the model's record, with the
test-43 book rebuildable from it, not as the book's own paper record.

### 2026-12-04 (evening) · R9-1's forward record cannot start on stale inputs · INPUT REFRESH RULED BEFORE ANYTHING IS BUILT
Development found, before writing any code, that on a live day the model's inputs would be out
of date: insider purchases come only from the SEC's quarterly tables (weeks to months late),
8-K filings are fetched only by hand, and the company financials file was downloaded once.
Prices are current. In the backtest the model knew every filing up to the day before. A live
record fed stale inputs would not be a record of the model that passed test 41.

Ruled, all before any build or figure:
1. **Insiders:** the quarterly tables as now, plus the nightly Form 4 files for the days after
   the last quarterly table, under the same R8-1 rules, with a one-time fill of the gap.
2. **8-K filings and company financials:** refreshed on each decision night before forecasts
   are made.
3. **Each decision file records every family's latest date after the refresh.** Rule 5 of the
   forward record (a family more than 5 trading days behind marks the period "inputs stale")
   is read on those dates.
4. **An agreement check before the record starts**, with no returns in it: over a stretch that
   both insider sources cover (at least one full quarter), at least 95 in 100 of the purchases
   in the quarterly tables are also in the nightly files with the same company, insider, date
   and size, and the nightly files hold no more than 5 in 100 that the tables lack. The model's
   insider inputs built from each source are compared on the same stretch and the share of
   stock-days where they differ is printed. A miss comes to me with the differences; the record
   does not start until it is settled.
5. **The first decision day** is the first trading day after the fill, the agreement check and
   one refresh have all run on Derek's machine. Nothing is recorded before that.

Research writes the refresh into the plan's forward-record section so it is frozen in one
place. This is a new delivery of the same data, not a new input.

### 2026-12-04 (evening) · R9-1's forward record: development's build proposal · ACCEPTED BEFORE ANY CODE
Development's proposal (a new file and command `wide-forward`; records in `runs/forward/r9_1/`
pushed nightly; the walk-forward takes saved yearly models; test 41's grid carried on; rows
under the counted run's recorded setup; a schedule file written on the first run; one decision
file per decision day that refuses to be overwritten; nothing return-based computed between
looks; `--look` only at 12, 24 or 36 usable periods, from the saved files and prices) is
accepted as written. One point ruled:

- Test 41 took the top fifth among names that turned out to have a 21-day return. The flags
  were written for that measure, so the flagged figure at a look is computed test 41's way from
  the saved forecasts. The group exactly as saved on the decision night is measured beside it.
  If the two differ by more than 0.05% a period on average at a look, that comes to me as a
  finding. Neither is tuned afterwards.

Tests asked for, on made-up data: nothing return-based for any day before the first decision
day is printed, saved or returned; a forecast for a day inside the tested window equals the
walk-forward one; a decision file cannot be overwritten; the late and skipped rules; the stale
flag, including a refresh that fails part-way; `--look` refuses at any other count and reads
only the saved files (changing the forecasts in memory changes nothing).

**Stale nights (ruled the same evening, before any code):** when a refresh fails or a family is
more than 5 trading days behind, that night's file is a marker with the reason and each
family's latest date, and **no forecasts**. The command tries again on the following nights
inside the 5-day window, and a forecast written then carries the day it was really made. If
the window closes still stale, the period is skipped and counted as "stale". No forecast is
ever made from stale or half-refreshed inputs. Development's estimate for a decision night is
1 to 1.5 hours on Derek's machine once every 21 trading days, with a one-time fill of about 3
hours; no API key is needed beyond the price key already in `~/.bashrc`.

**Input refresh, development's readings (accepted the same evening, before any code is run on
real data):** the nightly Form 4 files Derek already has cannot feed the model (no transaction
date, price or officer flag), so development adds a transaction-level reader with the
quarterly tables' exact rules and a one-time fill of about 5 hours, restartable. "In both"
means the same filing number, company, insider, transaction date, filing date, shares and
price, and a miss prints which field differed. A family's latest date is the last day of
unbroken coverage. A refresh step that stops with an error, or cannot read more than 1 in 100
of its requests, marks the night stale. When a new quarterly table is fetched, that quarter's
nightly rows give way to the table's, and each decision file says where the tables end. On
decision day D the model uses filings dated through D-1, as in the test.

### 2026-12-05 · Sleeve B: Derek chose the slice rule · FIXED BEFORE THE RUN
Derek answered the card on 2026-12-04 at 10:48 PM Central, before any sleeve B number exists:
the trend-following sleeve is judged **as a 30% slice next to SPY**. The verdict is the slice
rule as written above: 70% SPY + 30% sleeve B, reset monthly, passes if its Sharpe above cash
is at least SPY's over the whole window, at least SPY's less 0.075 in each half, and its worst
fall is no deeper than 70% SPY + 30% cash; return given up is flagged past 2 points a year.
The stand-alone rule's figures are printed as description only. I said when asking that this
rule is the easier of the two to pass; research expects a pass about 40 to 45 times in 100.
A pass reads "consistent with published evidence", never proven, and it is one run.

Development sets the one constant (`VERDICT = "slice"`) in a commit that changes that line
only; I check the diff; then Derek gets `python -m analyst sleeve-b --log`.

### 2026-12-05 · Paper desk (D1): who writes the orders · RECORDED, NOT STARTED
Per the factory thread: Derek chose that Claude decides nightly on his laptop (one call a
night through the API, the model named in the settings), and merged PR 35. The record starts
the first night `factory.sh` runs with the spending limit set; the date of the first order
goes here when it appears on main. An open fix (PR 36) only makes a missing package or a
rejected setting end in a plain message and a hold; it changes no instruction, model, limit
or feed, so it is not a change to the record.

**Sleeve B cleared to run (2026-12-05):** development set the verdict to the slice rule at
5e522a4. I checked the diff: one line in `analyst/sleeve_b.py`, and the test that pins the
setting; 6 tests pass. Command for Derek, one logged run: `cd ~/Projects/stock-analyst && git
pull && systemd-inhibit --what=sleep:idle:handle-lid-switch --why="trend sleeve" python -m
analyst sleeve-b --log`

### 2026-12-05 · Paper desk (D1): how M2 and the stop check are computed · READINGS FIXED BEFORE THE FIRST ORDER
The factory thread built the command that computes the record's measures (`desk judge`,
b1f6eb3 on PR 36) before any real figure exists, and sent its readings of the D1 wording.
Accepted: a pick is a buy of a stock not held at that night's close, including one the agent
looked up itself; adds and fund buys do not count; passed over means eligible that night, not
held and not bought; returns run from the next open to the open 21 trading days later, with
the delisting rule; nights with fewer than 5 priced passed-over names are skipped; night
figures are grouped by the calendar month of the decision and t is the mean over its standard
error across months; months are counted in full calendar months from the first night; yardstick
3 as fixed above.

One reading changed: the factory thread would apply the 12-month stop at any read from month
12. The rule has two reads, at 12 and 24 months, and no others. So the read command works
only in the month after each of those marks and refuses at any other time; the 12-month stop
is applied at the 12-month read, and the 24-month read applies the pass rule. Every read is
appended to a file so the number of looks is on record.

I have not reviewed the code yet. That is owed before month 6 and before any real figure from
the record is looked at.
