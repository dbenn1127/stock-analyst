# Research queue for the factory (not yet runnable)

Specs waiting on a new rule or data (f007 and f008 are now queued as spec files) in `analyst/factory/rules.py`. Each becomes one trial when queued.

| Planned id | Idea | Needs |
|---|---|---|
| f010-tlt-month-end | Hold TLT only over the last 3-7 trading days of the month (R16-1); spec drafted in `_f010-tlt-month-end.yaml` | rule `month_end(last_days, first_days)`: in the market from the close of the `last_days`-th trading day before month-end through `first_days` trading days of the new month. Days left in the month must come from the calendar (weekdays, ideally minus exchange holidays), never from future rows of the price data |
| f009-putwrite-vs-spy | Sleeve A2: put-write index in place of part of the core (R14-3) | CBOE PUT/BXM history: needs an EODHD index symbol with full history, or a separate loader. Left until sleeve A2 is next |

Not queued, with reasons: pairs and cointegration trades need a short leg (long-only account);
short-volatility ETF rotation (R14-6: simulated history, crash risk); calendar effects (R14-4:
expected t about 1.8).
