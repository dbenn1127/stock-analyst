# The portfolio in three buckets (R21-0)

**Status: ceilings chosen by Derek on 2026-12-04: systematic 50%, options 25%, researched companies 25% ("let's start with C and we can adjust later if we choose"). Chosen before the 20-stock book test or any sleeve verdict. Nothing here replaces a frozen rule.** Written 2026-12-04 by the research lead. The sleeve rules in `r14-multi-strategy.md` are unchanged and keep applying inside bucket 1. The testing lead rules on whether anything below counts as changing the combination rule.

## What Derek asked for (2026-12-04)

"I want part of my capital to go toward systematic strategies that we are looking for, some to go to option strategies to both generate a return and risk management, and some to go to companies we research that still have high upside and a promising future."

## The three buckets

| Bucket | What goes in it | How it is judged | Who runs it |
|---|---|---|---|
| **1. Systematic** | Rule-based strategies that pass their tests: the stock-picking model (R9-1) once its two remaining checks are done, then whatever else passes. The sleeve plan (index core, ETF trend, stock picker) lives inside this bucket | Each strategy by its own pre-written test, then a live paper record | Research, development, testing |
| **2. Options** | Two different jobs. **Income:** selling options against the index (cash-secured puts or covered calls), which has historically earned about the index's return with roughly two thirds of the swings. **Protection:** buying puts or put spreads on the index, which costs money in most years and pays in crashes | As a risk reducer against SPY, by the rule already frozen for sleeve A2. Protection is judged as insurance: what it costs a year and what it saved in the worst months | Research proposes, testing judges. Needs option price history we do not have yet |
| **3. Researched companies** | Small companies with large upside against today's price, found by reading the business. The company-research thread brings ideas; Derek digs in and decides what to buy and how much | Not a formal trial (Derek, 2026-12-04). A plain record of what was bought, when and why is kept so the bucket can be compared with SPY later | Derek decides; the company-research thread supplies ideas |

## The principle: every dollar starts in the index and has to earn its way out

Buying the S&P 500 is the thing we have to beat, so it is where unearned money sits. A bucket has a **ceiling** (the most it can ever get) and a **ladder** (how much it has earned so far). The part of a ceiling not yet earned stays in SPY.

Money moves only at scheduled looks, one rung at a time. It never moves toward whichever bucket had the best recent run, because that is chasing performance.

## Ceilings (Derek's choice, 2026-12-04; his preference, not a test result)

**Systematic 50%, Options 25%, Researched companies 25%.**

The research lead had recommended 60/25/15, on the grounds that the systematic part is the only one that can be tested before money goes in and company picks are the slowest to prove. Derek chose a larger ceiling for researched companies. A ceiling is the most a bucket can ever hold, not what it holds now: the ladders below still decide how fast paper money moves, and unearned money stays in SPY.

**On adjusting later.** The ceilings are Derek's to change. The one thing to avoid is raising a bucket's ceiling because it has just done well, which is chasing performance and would also count as a change after results in the testing ledger. A change should be made for a reason that has nothing to do with recent results, and written here with its date and reason.

## Ladders (paper account)

**Bucket 1, systematic (ceiling 50%)**
- Now: 0% in active strategies. All in SPY. **Update 2026-12-04:** the R9-1 book was tested (test 43). It beat its like-for-like blend by 2.5% a year after costs but trailed SPY by 0.4% a year, so by the next line it earns no stand-alone rung. The bucket stays at 0%, all in SPY. Its paper record can run.
- R9-1 passes the delay check and the 20-stock book test is read without tripping a drop rule, **and the book does not trail SPY after costs** (the ledger's rule 6): the book gets **10%**. If the book trails SPY after costs it gets no stand-alone rung; it can enter only as a sleeve under the frozen rules in `r14-multi-strategy.md`.
- Not flagged at its 12-period look: **20%**. Not flagged at 24 periods: **30%**.
- Each further strategy that passes its test enters at 10% and climbs the same way.
- Inside this bucket the existing rule still holds: strategies that pick or time are capped at 40% of the account in total, and the vol-managed index core takes the rest if and when it passes as a risk reducer.
- A flag at any look moves that strategy down one rung. A second flag takes it to zero.

**Bucket 2, options (ceiling 25%)**
- Now: 0%, and it stays there. **Update 2026-12-04:** option-selling (sleeve A2, covered calls judged on the Cboe BuyWrite index) was tested once and did not meet the risk rule: about half of SPY's return (5.3% a year against 10.7%) for a fall about three quarters as deep. Details in r14-multi-strategy.md. The bucket's money stays in SPY. The rungs below now wait for a different option strategy, which would be a new idea with its own written expectation and its own test; they do not apply to A2 any more.
- Passes: **10%** on paper for 12 months, done the simple way (one monthly index position, decided after the close).
- After 12 months tracking the index version within a stated tolerance: **25%**.
- Protection: a fixed yearly budget, proposed at no more than **1% of the account a year**, spent on index put spreads on a fixed calendar. It is insurance. It is expected to lose money in most years, and it is only bought if Derek wants it.

**Bucket 3, researched companies (ceiling 25%)**

Changed the same day at Derek's direction: "idk that we can make the single picks systematic or backtestable. I just want good ideas that we can dig into further and decide where we want to allocate."

- There is **no ladder and no formal trial** for this bucket. The company-research thread produces ideas; Derek decides which to buy and how much, up to the 25% ceiling.
- Money not placed in a company stays in SPY, like every other unearned dollar.
- Because this bucket does not step up on evidence, the ceiling is the only limit the plan sets. Two suggestions, Derek's to take or leave: keep any one company to a few percent of the account at cost, so one dud can't do much damage, and add to the bucket gradually over a year or more, not all at once.
- A plain record is kept of each purchase (date, price, size, the reason in a sentence), so that after a couple of years the bucket can be compared with simply holding SPY. That is a record for Derek, not a test, and it makes no claim of proof either way. The company-research thread keeps it: ideas in `research/companies/picks.csv` (with `passes.csv` and `closes.csv`), and actual paper or real buys in `research/companies/purchases.csv`.

## Real money

Nothing in this plan authorises real money. For the systematic and options buckets, a bucket becomes eligible for real money only when all of these are true: its strategy passed its test, or for the forward-only parts it has a 12-month paper record ahead of its benchmark or controls; a written rule says when to cut or stop it after losses (R11-4, not written yet); and Derek says go. Real money then starts at a fraction of the paper weight. For the researched-companies bucket, real money is Derek's own decision, company by company, inside the 25% ceiling.

## Conditions from the testing lead (2026-12-04, accepted)

- **This is a deployment schedule, not a change to the combination rule.** It says how fast paper money moves. Every rung is at or below what the frozen sleeve plan allows.
- **Ceilings are set once, now,** before the 20-stock book test or any sleeve verdict, and are never revisited because a bucket did well.
- **A rung is time served without a red flag. It is not evidence.** A strategy with no edge at all would still be "not flagged" at its 12-period look about 78% of the time, and company picks would look fine after a year about half the time by luck. Real money never follows from a rung.
- **The holdout look is unchanged:** one look at the sleeve combination exactly as frozen in `r14-multi-strategy.md`, at full weights, whatever rung the paper account is on. Scoring the holdout on these three-bucket weights would be a change after a sleeve result and would need Derek's approval first.
- **Company picks are not a trial.** Derek dropped the formal trial on 2026-12-04; that bucket is his own judgement, inside its ceiling.

## What this does not change

- The pass rules for the risk sleeves and the judging data Derek chose for A2.
- The tested R9-1 model.
- The one holdout look at the whole portfolio.
