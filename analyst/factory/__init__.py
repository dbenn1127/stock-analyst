"""Strategy factory: the nightly develop-test-validate loop for timing strategies.

In plain words: an idea is written down first (what it does, why it should work, who loses on
the other side, and the range of settings to try). Then deterministic code, never a person or a
language model, runs it through four gates in order, and stops at the first one it fails:

1. In-sample sweep: every setting in the grid on a development window. It has to do well AND
   the good results have to form a broad plateau, not one lucky spike. The setting used is
   the middle of the plateau, not the single best cell.
2. In-sample permutation test: shuffle the price history in blocks many times (same moves,
   order scrambled, so any real pattern is destroyed), rerun the WHOLE sweep on each shuffled
   copy, and ask how often luck alone beats the real result.
3. Walk-forward: step through later years; every 21 trading days (about 30 calendar days)
   re-pick the setting using only the previous years, then trade the next 21 days.
4. Walk-forward permutation test: the same walk-forward on shuffled copies of the later years.

What it covers: strategies that time one instrument or rotate among a few ETFs (hold or cash).
Stock-picking signals across thousands of names keep their own tests (`neutral`, `run`).

Safeguards (agreed with the testing lead, see testing/LEDGER.md "Factory family"):
* data on or after the locked holdout start is never read for a test;
* every spec that enters gate 1 counts as one trial in its own family, and every gate's p-value
  has to beat both the article's threshold and the Sidak bar for that family;
* permutation counts grow with the bar (at least 3 / bar), so a pass is attainable and honest;
* a spec is frozen once tested: changing it needs a new id, which counts as a new trial.
"""
