# Paper desk: a paper account traded by an agent

A $385,000 paper account that Claude trades by written orders. No real money moves and there is no
broker connection. The point is a forward record: over months it shows whether judgment applied to
what the system already finds (company ideas, model rankings, the main funds) does better than
simply holding SPY.

## Who does what

| | |
|---|---|
| **The engine** (`analyst/desk`) | Keeps the account, fills orders at the next open with real prices and the cost model, enforces the limits, and writes every number the agent sees. |
| **The agent** (Claude) | Reads tonight's packet and writes tomorrow's orders, each with a reason and an exit plan. It never supplies a price or a result itself. |
| **Derek** | Reads the nightly note, clears a halt, decides anything about real money. |

## What happens each night

1. **Settle.** Last night's orders fill at today's open (sells first, then buys with the cash there
   is). Everything is valued at today's close. Cash earns the overnight rate.
2. **Packet.** `runs/desk/packet.md` is written: the account, what happened to the orders,
   candidates with the reason each is there, the main funds, macro series, the limits, and the
   agent's own notes from earlier nights.
3. **Decide.** Claude reads the packet and writes `runs/desk/orders/<date>.json`.
4. **Note.** `runs/desk/note.md` says in plain words what was filled, what is written for tomorrow,
   and how the account stands against SPY.

Orders are written before the outcome is known and are never edited. A file written after the open
it would fill at is refused. If no orders are written (the call failed, the laptop was off), the
account holds what it has.

## Turning it on

The desk starts the first night `DESK_MAX_USD` is set. That number is the most one night's decision
may cost on your Anthropic key; a typical night is about 20 cents with the default model
(`desk.model` in settings, Claude Opus 5.5).

```bash
# one night, by hand (keeps the laptop awake)
DESK_MAX_USD=0.75 systemd-inhibit --what=sleep:handle-lid-switch ./factory.sh

# every night with the 9 pm timer: add this line to ~/.bashrc, next to your keys
export DESK_MAX_USD=0.75
```

The Anthropic key stays in `~/.bashrc` (`ANTHROPIC_API_KEY`), the same one the news scoring uses.
It is never written to a project file. The desk needs the `anthropic` package:
`pip install "anthropic>=2.0"`.

Other commands:

```bash
python -m analyst desk status     # account, holdings, halt, orders waiting
python -m analyst desk nightly    # settle and write the packet, no decision
python -m analyst desk decide     # cost estimate for tonight's decision; add --submit --max-usd 0.75 to send
python -m analyst desk check      # tonight's orders against the limits, before they fill
python -m analyst desk resume     # clear a halt (your decision)
python -m analyst desk judge      # how long the record has run, halts, the stop check (no figures before month 6)
```

## The limits (settings `desk:`)

- Long only, no borrowing, no leveraged or inverse funds.
- Buys only in names that trade $5M a day, cost over $5 and have a year of history.
- One stock at most 10% of the account, one fund at most 30%, SPY uncapped, at most 20 holdings.
- A change smaller than 0.5% of the account is skipped (a full exit never is).
- **Halt:** a day worse than -4%, or a fall of 15% from the account's high, writes `runs/desk/HALT`.
  While it exists only sells are accepted. Only you clear it.

An order that breaks a limit is clipped or refused, the reason is logged in `runs/desk/fills.csv`,
and the agent sees it in the next packet.

## Where candidates come from

- **Company ideas**: open picks in `research/companies/picks.csv`, with their written values and
  the conditions that would kill the thesis.
- **Feeds**: any CSV in `runs/desk/candidates/` with columns `ticker, source, note` (and `date`,
  to use only tonight's rows). This is how another part of the system hands names to the desk, for
  example the stock model's nightly ranking.
- **Factory**: strategies that passed all four gates, with tonight's target.
- **Funds**: the broad and sector funds on the factory's list.
- **Lookups**: tickers the agent asked about the night before.

## How it is judged (testing lead's rule, record D1 in `testing/LEDGER.md`)

The rule was written before the first order and does not change afterwards. In short:

- **Three yardsticks, logged from day one.** SPY bought the day the account opens. The
  **candidates book**: the same candidates held with no judgment (below). And SPY held at the
  account's own daily share not in cash (stocks, funds and SPY itself), which shows what came from simply holding more or
  less than 100%.
- **Two measures.** The account against SPY after costs. And picking judgment: on nights a stock
  is bought, the stocks bought against the eligible candidates passed over that night, each over the
  next 21 trading days.
- **Nothing is read as evidence before 6 months.** Reads at 12 and 24 months. The nightly note is
  for watching, not for judging.
- **Stop** if the account is more than 10 points behind SPY at a month-end from month 6, or behind
  SPY with no picking edge at 12 months, or the loss halt trips twice in 12 months.
- **Pass only at 24 months**, and a pass means "worth a small real-money pilot if Derek wants one",
  never "proven". One account against SPY is one path; a few points either way is luck.
- **One record.** A restart is a new record and raises the bar. Changes to the agent's
  instructions, model, limits or feeds are written in the ledger before they take effect.

### The candidates book

A second paper account run by the same engine (`analyst/desk/book.py`, files in
`runs/desk/candidates_book/`). Every 21st trading day it is set to equal weights in every stock
candidate in that night's packet that could be bought, not counting names the agent asked to look
up. Between resets, a name that leaves the list is sold into SPY and new names wait. With no
candidates it holds SPY. It answers the question the SPY line can't: did the agent's choosing add
anything to the list it was handed?

## What this record is, and is not

It is a live paper record, started on a known date and never rewritten. It is not a backtest: Claude
knows how past markets turned out, so its judgment can only be graded going forward. It spends no
test. Orders, packets and the account's files are pushed to the repository every night, so their
time is stamped by something other than the laptop.

## Files in `runs/desk/`

| File | What it holds |
|---|---|
| `note.md` | Tonight's note in plain words |
| `packet.md`, `packet.json` | What the agent was given tonight |
| `orders/<date>.json` | The agent's orders, view and notes, with the model and the cost of the call |
| `fills.csv` | Every order's outcome: filled, clipped or refused, with the reason |
| `equity.csv` | One row a day: account value, cash, the split between stocks, funds and SPY, and SPY bought on day one |
| `holdings.csv` | Every holding's value at every close |
| `packets/<date>.json` | A dated copy of every packet, never overwritten |
| `candidates_book/` | The no-judgment yardstick account, same layout |
| `account.json` | Cash and holdings as of the last day settled |
| `candidates/*.csv` | Feeds from other parts of the system |
| `HALT` | Exists while the loss limits are tripped |

The agent's standing instructions are in `config/desk/instructions.md`. Changing them changes how
it trades from that night on; each orders file records which version it was given.
