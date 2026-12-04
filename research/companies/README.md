# Company research (R20): reading businesses the way an analyst would

Status: **ideas only (Derek, 2026-12-04).** This is an idea pipeline for Derek to dig into and
decide allocations himself. It is not a formal test: there is no F4 trial, no pass/fail verdict,
and nothing here enters `testing/LEDGER.md`. The dated logs are kept for reference only.

## What this is for

Two kinds of opportunity that the price-based work in this project can't see:

1. **Things the big funds can't trade well.** A $5 billion fund can't build a useful position in a
   $150 million company: buying 1% of its portfolio would mean owning a quarter of the company, and
   getting out would take months. So small, neglected companies get little professional attention
   and can stay mispriced longer. Derek's $385k book doesn't have that problem.
2. **Asymmetric upside.** A business where the downside looks limited (cash, assets, a steady
   core business) and the upside is large if something specific goes right (a new product, a
   contract, a spin-off unlocking value, a turnaround). Finding these means reading what the
   company does, who it sells to, and why customers choose it. That's where an LLM helps.

## The one honesty rule

Claude already knows how most past companies turned out, so **LLM company judgments are never
backtested.** Every pick is written down, dated and committed to git *before* the outcome is known,
and judged forward against a benchmark. The git commit time is the proof of when it was written.
`picks.csv` and `passes.csv` are append-only: a row is never edited or deleted. A thesis that
changes gets a new row that points to the old one.

## The process (one batch every week or two)

### 1. Screen: find names worth reading

Hard limits (the "big funds can't" zone, and still tradable for us):

| Rule | Value | Why |
|---|---|---|
| Listed on | NYSE, Nasdaq, NYSE American (no OTC) | Real disclosure, real quotes |
| Market cap | $50M to $2B | Below most funds' minimums, above shell-company land |
| Average daily dollar volume (63 days) | $250k to $15M | A $20k paper position is under 10% of one day's volume, so we can get in and out; too thin for a big fund |
| Price | above $1 | Avoids delisting-notice stocks |
| History | at least one 10-K filed | Something to read |
| Going concern | no going-concern warning in the latest 10-K or 10-Q | Too likely to raise money or fail |
| Cash runway | if losing cash: 18+ months of cash at the current burn | Same |
| Late filings | no NT 10-K / NT 10-Q in the last 12 months | Late-filing notices are followed by months of decline |
| Dividend | no dividend cut or omission in the last 6 months | Omissions are followed by about -11% over a year |

"Asymmetric" must not mean "lottery ticket": small, unprofitable, story-driven stocks have the
worst average returns of any group. The bear case has to be backed by something real (cash,
assets, a profitable core business).

Then each name must fit at least one **situation type**, places where published studies or
long practitioner experience say small mispricings cluster:

| Situation | Why it can be mispriced |
|---|---|
| Spin-off (first 12 months) | Index funds and holders of the parent sell shares they never chose (forced sellers) |
| Post-bankruptcy new stock | Old creditors who never wanted stock sell it; no analysts yet |
| Insider cluster buying | Several officers or directors buying with their own money within a few weeks |
| Mutual bank / thrift conversion | Stock often priced well below the bank's book value |
| Cash-rich or asset-rich (price near net cash or tangible book) | Ignored until something forces a value event |
| Neglected, growing | Revenue growing, no or one analyst covering it, little press |
| Business change | New product, contract, segment sale or management change the market hasn't absorbed |
| Big buyback / tender offer by a small company | Company itself thinks shares are cheap and is acting on it |

Sources for the screen: the project's own data (prices, dollar volume, XBRL market cap and
fundamentals, insider buys) on Derek's machine, plus SEC filing searches (Form 10 for spin-offs,
Form 4 clusters, conversions) and news.

### 2. Triage: a quick read of each screened name (about 10 minutes each)

One paragraph per name: what the company does, the situation, the obvious bull and bear case.
Most names stop here. **Every triaged name is logged** in `passes.csv` (dropped) or goes on to a
full write-up. The dropped names are the control group: if Claude's reading has value, the picks
should beat the passes.

### 3. Full write-up (one file per company in `notes/`, from `TEMPLATE.md`)

Reads the latest 10-K and 10-Q, recent 8-Ks and press releases, the latest earnings call (if
available), the proxy (who owns it, how management is paid), and the main competitors. The
write-up covers:

- the business in plain words: who pays, for what, and why they pick this company over others
- the opportunity: what the market seems to miss, and why it hasn't been noticed (size, neglect,
  forced sellers, complexity)
- three values per share with odds: **bear, base, bull**
- **catalysts** with rough dates: what would make the market notice
- **what would prove it wrong**: specific, checkable events (e.g. "gross margin below 30% in
  any quarter", "the FDA decision is negative", "they issue more than 10% new shares")
- **red flags** checked: dilution history, going-concern language, related-party deals, auditor
  changes, promotional press releases, insider selling
- **liquidity**: average dollar volume and how many days a $20k position takes to exit
- **recent news** (required, Derek 2026-12-04): see "News check" below

#### News check (every write-up, every recheck, and the same day as any recommendation)

1. **Last 60 days:** search the ticker plus "stock" and the month. Record every item that could move
   the value: guidance changes, analyst rating or target changes, lawsuits or regulator probes,
   acquisitions, executive departures, big insider or fund sales, customer wins or losses.
2. **Same day:** before any recommendation or answer about price, search again for today's and
   yesterday's news. If the stock moved more than 3% that day, find out why before replying.
3. **Sources, in this order:** the company's own press releases and 8-Ks (investor relations page);
   Investing.com, Reuters, Yahoo Finance and Nasdaq.com news for the ticker; the stockanalysis.com
   news tab. Plaintiff law-firm "investigation" alerts are routine after big drops. Note them, but
   they matter only if a real suit or regulator action follows.
4. **Write it down:** a "News checked" line in the write-up (date, sources, what was found, and
   whether it changes the values). "Nothing found" is recorded too.

### 4. Decide

A name becomes an **idea for Derek** (a row in `picks.csv`) when:

- the probability-weighted value is at least 30% above the price, **and**
- the bull case gain is at least 3 times the bear case loss (that's the "asymmetry"), **and**
- no red flag is unresolved.

Otherwise it's a pass (logged with the reason).

### 5. Log (append-only), after the close

A row in `picks.csv` for each pick and `passes.csv` for each pass, then a commit. Entry is the next
day's open. The full write-up is committed in the same commit.

### 6. Follow up

After each 10-Q, 10-K or major 8-K for a held name: check the "proves it wrong" list. If one
triggers, the pick is closed at the next open (a row in `closes.csv`). Otherwise it is held to the
horizon. There is no price stop: a thesis exit is the signal-based exit Derek prefers, and the
horizon is the backstop.

## Tracking (reference only, no formal test)

Derek decided on 2026-12-04 that single company ideas aren't something to backtest or score
formally; he wants good ideas to dig into and to decide allocations himself. So:

- Every idea and every pass is still written down with its date, price and thesis, before the
  outcome is known, in the append-only logs. That's cheap and keeps Claude honest: a write-up can't
  be quietly rewritten after the fact.
- Twice a year Claude adds a short look-back to `batches/`: how each idea did against IWM (the
  Russell 2000 ETF) and whether its "proves it wrong" list fired. That's a reading aid, not a verdict.
- Allocation, position size and whether to put real money in are Derek's calls, idea by idea.
- A formal trial (F4) was drafted with the testing lead and never started. Nothing here is tested,
  and a look-back never says an idea "beat" anything in a way that counts as evidence. If Derek
  later wants the reading tested, a trial is registered first and only ideas written after that count.

## Theme-led batches (Derek, 2026-12-04)

Derek found the value screen's names boring and still risky. From theme batch 1 on, batches can
also start from a theme (robotics, AI monetizers, AI power and the grid, defense tech...), at any
company size, including large established companies. Same write-up, same bull, base and bear
values, same 30% and 3-to-1 bars. Theme picks are cohort 2 in the logs.

## Changelog

- 2026-12-04 (evening): recent-news check made a required step (Derek), after a same-day NOW
  news item was missed.

- 2026-12-04: process proposed; judging rules from the testing lead added. Batch 0 is practice
  and never counts. Later the same day Derek chose ideas only: the formal F4 trial rules were
  removed (they are in git history at commit 35c930d if ever wanted).

## Files

| File | What |
|---|---|
| `TEMPLATE.md` | The write-up template |
| `notes/YYYY-MM-DD-TICKER.md` | One write-up per researched company |
| `picks.csv` | Append-only pick log |
| `passes.csv` | Append-only log of triaged names not picked (the control group) |
| `closes.csv` | Append-only log of thesis exits and horizon closes |
| `purchases.csv` | Append-only record of what Derek actually buys, paper or real: date, price, size, link to the idea |
| `batches/YYYY-MM-DD.md` | Each batch: how names were screened, which were triaged, what was picked |
