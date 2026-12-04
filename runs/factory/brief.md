# Factory morning brief, 2026-12-04

Prices to 2026-12-03.

## Survivors

None.

## Rejections

- **Buy short, sharp dips in SPY while it is in an uptrend** (`f001-rsi-dip-spy`): rejected at gate 2. 10 of the first 156 shuffled histories of the development window did as well, so luck explains it (p at least 0.070, needed < 0.0100)
- **Hold SPY only while the VIX curve is calm** (`f002-vix-curve-spy`): rejected at gate 1. single spike or no plateau: middle of the best plateau has Sharpe 0.16 (needs 0.5); 52% of settings positive (needs 50%); plateau / best cell 0.25 (needs 0.5); all neighbours positive
- **Hold each of five big asset classes only while it is above its long-term average** (`f004-asset-trend`): rejected at gate 2. 10 of the first 75 shuffled histories of the development window did as well, so luck explains it (p at least 0.145, needed < 0.0100)

## Paper stage (an implementation check, not proof of an edge)

Nothing has passed all four gates yet, so nothing is being paper traded.

## Queue and budget

- 6 spec(s) waiting: f003-breakout-gold, f005-sector-rotation, f006-dual-momentum, f007-vol-target-spy, f008-vol-scaled-tsmom, f010-tlt-month-end.
- 3 factory trial(s) so far; the next one needs p < 0.0127.
- Honesty check of the shuffle test on SPY (100 no-edge strategies): 8% got p at or below 0.05 (about 5% expected), 57% at or below 0.50 (about 50%).
- Honesty check of the shuffle test on EFA (100 no-edge strategies): 8% got p at or below 0.05 (about 5% expected), 58% at or below 0.50 (about 50%).
- Honesty check of the shuffle test on IEF (100 no-edge strategies): 7% got p at or below 0.05 (about 5% expected), 51% at or below 0.50 (about 50%).
- Honesty check of the shuffle test on GLD (100 no-edge strategies): 1% got p at or below 0.05 (about 5% expected), 43% at or below 0.50 (about 50%).
- Honesty check of the shuffle test on VNQ (100 no-edge strategies): 12% got p at or below 0.05 (about 5% expected), 57% at or below 0.50 (about 50%). **Flagged: a pass on VNQ is held for the testing lead.**
- Honesty check of the shuffle test on XLK (100 no-edge strategies): 4% got p at or below 0.05 (about 5% expected), 58% at or below 0.50 (about 50%).
- Honesty check of the shuffle test on XLF (100 no-edge strategies): 4% got p at or below 0.05 (about 5% expected), 54% at or below 0.50 (about 50%).
- Honesty check of the shuffle test on XLE (100 no-edge strategies): 4% got p at or below 0.05 (about 5% expected), 53% at or below 0.50 (about 50%).
- Honesty check of the shuffle test on XLV (100 no-edge strategies): 8% got p at or below 0.05 (about 5% expected), 60% at or below 0.50 (about 50%).
- Honesty check of the shuffle test on XLI (100 no-edge strategies): 5% got p at or below 0.05 (about 5% expected), 54% at or below 0.50 (about 50%).
- Honesty check of the shuffle test on XLY (100 no-edge strategies): 2% got p at or below 0.05 (about 5% expected), 52% at or below 0.50 (about 50%).
- Honesty check of the shuffle test on XLP (100 no-edge strategies): 7% got p at or below 0.05 (about 5% expected), 64% at or below 0.50 (about 50%).
- Honesty check of the shuffle test on XLU (100 no-edge strategies): 5% got p at or below 0.05 (about 5% expected), 54% at or below 0.50 (about 50%).
- Honesty check of the shuffle test on XLB (100 no-edge strategies): 5% got p at or below 0.05 (about 5% expected), 57% at or below 0.50 (about 50%).
- Honesty check of the shuffle test on TLT (100 no-edge strategies): 2% got p at or below 0.05 (about 5% expected), 44% at or below 0.50 (about 50%).

## One decision for you

Nothing needs a decision today.

Dashboard: `runs/factory/dashboard.html`
