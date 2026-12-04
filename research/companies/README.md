# Company research (R20): reading businesses the way an analyst would

Status: **proposed 2026-12-04, not yet approved by Derek.** Nothing in `picks.csv` counts until
the scoring rules below are frozen (see "Judging").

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

### 4. Decide

A name becomes a **pick** only if:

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

## Judging (F4 forward paper trial; rules from the testing lead, 2026-12-04)

Nothing picked before Derek approves this workstream and the testing lead writes the F4 entry in
`testing/LEDGER.md` counts, in either direction.

1. **Family.** Its own forward paper-trial family, F4, one test. It never touches the backtest
   count in `runs/log.csv`.
2. **Primary measure: picks minus passes.** Same screen, same dates, so shared small-cap swings
   cancel, and it asks the real question: does the reading add anything beyond the screen? Picks
   minus IWM (Russell 2000 ETF) and picks minus buy-and-hold SPY are the economics gates.
3. **Scored in calendar time, not per pick.** 12-month windows opened every week or two overlap
   almost completely, so averaging per-pick returns would overstate the evidence. Each month: the
   equal-weight return of all open picks, minus the equal-weight return of all open passes (and
   minus IWM, minus SPY). The verdict is the t-statistic of that monthly series with Newey-West
   errors (which allow for months that look alike). A pick or pass leaves the portfolio at its
   horizon (12 months), at a thesis exit, or at a takeover.
4. **Power, plainly.** Plan on single special-situation small stocks moving about ±50% a year
   against the index. With about 40 picks and 120 passes open, the monthly gap has an SD near 2.6%,
   so after 36 months the standard error is about 5.5-6% a year. **At the edge written down below
   (+6% a year) the expected t is about 1.0: roughly an 18% (1 in 5) chance of passing.** At +8% a
   year it is about 30%, at +10% about 40%. The likeliest outcome, even if the reading
   is genuinely good, is "not shown". Running it anyway is Derek's call.
5. **Expected edge, written before the first pick:** picks beat passes by **+6% a year** after
   costs (a guess, not a measured number; the published spin-off, insider-cluster and thrift
   effects run 5-15% a year before costs and decay, and the reading has to add to that).
6. **Looks.** 12 months: description only. 24 months: futility only (it can kill, not pass).
   Final at 36 months or 100 closed picks, whichever comes first: the only look that can pass, at
   p < 0.05 two-sided on picks minus passes, **and** only if picks also beat IWM and SPY after
   costs. Otherwise "not shown": it stays paper.
7. **Kill.** At 24 months, at or below zero against both passes and IWM. At the final look, at or
   below zero against passes kills the reading step even if picks beat IWM; then the *screen* is
   the candidate, and a mechanical screen is a new, backtestable idea for research.
8. **Frozen degrees of freedom.** Equal weight per pick, no conviction sizes. One open pick per
   ticker; a "thesis changed" row never starts a second return stream. Every triaged name is logged
   in the same commit as its batch, with its stage (`triage` = dropped after a quick read,
   `writeup` = written up and rejected). At most 3 picks per batch. The model version is recorded
   per pick. Wording and process tweaks go in the changelog below; a change to the screen limits or
   the decision thresholds starts a new cohort that counts as a second test in F4.
9. **Costs, by 63-day dollar volume, round trip:** 0.5% at $2M a day and above, 1% from $500k to
   $2M, 2% below $500k. Passes pay the same tiers.
10. **Returns.** Entry at the next day's raw open. Total return including dividends and spin-off
    shares. A takeover closes at the last traded price; a bankruptcy delisting is -100% unless a
    price exists. Vendor data is at its worst in exactly these names, so each closed return is
    checked against a second source, and the scorer is written and run by the testing thread,
    not this one.
11. **No real money on F4 before the final look**; that stays Derek's decision.

## Changelog

- 2026-12-04: process proposed; judging rules from the testing lead added. Batch 0 is practice
  and never counts.

## Files

| File | What |
|---|---|
| `TEMPLATE.md` | The write-up template |
| `notes/YYYY-MM-DD-TICKER.md` | One write-up per researched company |
| `picks.csv` | Append-only pick log |
| `passes.csv` | Append-only log of triaged names not picked (the control group) |
| `closes.csv` | Append-only log of thesis exits and horizon closes |
| `batches/YYYY-MM-DD.md` | Each batch: how names were screened, which were triaged, what was picked |
