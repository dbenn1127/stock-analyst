# Research queue for the factory (not yet runnable)

Specs waiting on a new rule in `analyst/factory/rules.py`. Each becomes one trial when queued.

| Planned id | Idea | Needs |
|---|---|---|
| f007-vol-target-spy | Sleeve A: hold SPY at min(1, target / recent volatility), cash otherwise (R11-1; Harvey et al. 2018) | rule `vol_target(lookback, target)` returning a fractional weight. A factory pass is supporting evidence only (the shuffle breaks the fall-in-price / rise-in-volatility link) |
| f008-vol-scaled-tsmom | Time-series momentum with each asset sized to equal risk (Moskowitz, Ooi and Pedersen 2012) on SPY, EFA, IEF, GLD, VNQ | rule `tsmom_volscaled(lookback, vol_window)`, weights capped so they sum to at most 1 |
| f009-putwrite-vs-spy | Sleeve A2: put-write index in place of part of the core (R14-3) | CBOE PUT/BXM history loaded as an instrument |

Not queued, with reasons: pairs and cointegration trades need a short leg (long-only account);
short-volatility ETF rotation (R14-6: simulated history, crash risk); calendar effects (R14-4:
expected t about 1.8).
