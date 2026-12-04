# Round 15: Filling the nightly factory queue

Date: 2026-12-04. Triggered by Derek: "Why are you not using resources to research". The nightly strategy factory tests up to 3 written-down ETF timing ideas a night on Derek's machine. Research's job is to keep that queue filled with ideas that have a reason to work, because every spec tested raises the bar for all the others.

## Queued tonight (config/factory/)

| Spec | Plain idea | Source | Honest expectation |
|---|---|---|---|
| f004-asset-trend | Five asset classes (US stocks, foreign stocks, bonds, gold, real estate), each held only while above its long-term average | Faber 2007; Strategic Risk Management ch. 1 and 4 | Most likely to pass. Smaller crashes rather than a higher return. This is sleeve B of the portfolio plan |
| f005-sector-rotation | Hold the 2–4 strongest of nine US sectors, cash if they're falling | Moskowitz & Grinblatt 1999; Zarattini & Antonacci 2024 | May beat luck but trail simply holding SPY |
| f006-dual-momentum | Hold the best of US stocks, foreign stocks or bonds, cash if all are falling | Antonacci 2014; the momentum rule on openvibes.si/quant-math | Published in 2014, so the years since are a fair check. Lagged SPY in the 2010s |

Already in the queue from the factory's own build: f001 (buy dips in SPY), f002 (VIX curve), f003 (gold breakouts).

## Next in line (needs a small new rule from development; see config/factory/_queued-next.md)

- f007: SPY sized down when volatility is high (sleeve A, R11-1).
- f008: time-series momentum with each asset sized to equal risk (Moskowitz, Ooi & Pedersen 2012).
- f009: put-write index in place of part of the core (sleeve A2, R14-3).

## Not queued, and why

- **Pairs and cointegration trades** (openvibes.si/quant-math): they need a short leg, and the account is long-only. Profits also fell sharply after the 1990s (round 9).
- **Short-volatility rotation** (R14-6) and **calendar effects** (R14-4): reasons in round 14.

## The open-source repos on Derek's chart

| Repo | What it is | Use for us |
|---|---|---|
| pysystemtrade (Rob Carver) | The code behind *Systematic Trading*: futures trend and carry rules, forecast scaling, volatility-based sizing | Rules already adopted in the sleeve plan. Its trend rule (fast vs slow moving-average crossover) is a candidate for a later factory spec |
| qlib (Microsoft) | A machine-learning research platform with a standard set of about 160 price and volume features and tree-model baselines | A cross-check for R9-1's pipeline. Its features are price-only, which our tests found exhausted, so no new features from it |
| mlfinlab (Hudson & Thames) | Implementations from López de Prado's book: purged cross-validation, meta-labeling. Now a paid licence | We already purge and embargo. Meta-labeling is noted for R9-1 v2 (R14-7) |
| TradingAgents, ai-hedge-fund | Teams of LLM "analysts" that debate and pick trades | For the later agentic paper-trading phase only. Their backtests can't be trusted: the model already knows what happened. They'd run forward on the factory's paper ledger, under its limits and kill switch |
| openvibes.si/quant-math | A free list of 70 formulas with Python (no results reported) | A reference. Its vol-scaled momentum rule is f008 |

## Stock model

R9-1 (the combined model) is now the main stock-side build: insider and SEC-financials features give it the two non-price families it needed. Development builds it on synthetic data, then Derek's morning run does an SE-only check before its one test.
