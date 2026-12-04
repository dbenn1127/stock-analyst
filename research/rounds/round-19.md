# Round 19: Where big money can't go, and asymmetric upside (plan)

Date: 2026-12-04. Started by Derek: "how do the best quants find their strategies and why aren't we doing that", "I want to find things the big guys can't trade as well as anything with asymmetric upside based on opportunity. I imagine that would take an LLM or something similar to understand a business' value proposition", and "I have a PC with a GPU if that would improve things".

This is a plan, not results. Nothing here has been run. Sources for the background claims are gathered in the next batch; where a claim below is from my general knowledge and not yet sourced in `papers.csv`, it says so.

## Where we stand

Forty tests failed and the forty-first passed today. The forty failures were mostly ideas built from prices and volume, which is the data everyone has. The pass (R9-1) was the first model built on other information: insider buying, SEC filings and accounting data. That is the pattern to follow: different information, not cleverer maths on the same prices.

## How the big quant firms find edges, and what that means for us

What they have that we can't copy:
- **Speed and plumbing.** Many edges last milliseconds to hours and need direct market access.
- **Bought data.** Card spending, satellite, web traffic, order flow. Millions of dollars a year.
- **Scale and leverage.** Their single signals are small, about the size of what we just found. They combine hundreds, trade thousands of instruments in many countries, hedge out the market by shorting, and borrow to make a small steady edge large.
- **People.** Hundreds of researchers running thousands of careful tests a year.

What they do that we already do: start from a reason someone is on the losing side, write the expectation down first, measure the noise before spending a test, count every test, combine many weak inputs in one model, and spread money over several strategies.

What they **can't** do, and a $385k account can:
- **Buy small and thinly traded stocks.** A fund that needs to put $50 million into an idea can't use a stock that trades $2 million a day. We need about $19,000 a position.
- **Be patient with odd situations.** Small spin-offs, tiny tender offers, neglected companies with no analyst coverage. Too small to matter to them.
- **Hold concentrated, long positions** without a risk committee or monthly redemptions.

So Derek's direction is the right one. The published research (to be sourced next batch) says most stock-picking patterns are several times stronger in small, thinly traded stocks, and many exist only there. The catch is cost: wider gaps between buy and sell prices, and dirtier data, as this week's data fixes showed.

## What the GPU is good for

- **Not for fancier models on our numbers.** The passed model trains in seconds on a laptop. Our limit is information, not computing: 154 independent months of history. A neural network on the same 38 inputs would be another test against the same months, with no reason to expect more, and published comparisons on tables of numbers like ours usually find boosted trees as good or better (to be sourced).
- **Yes for reading at scale.** Reading every annual and quarterly report of a few thousand companies over fifteen years is billions of words. Through a paid API that is thousands of dollars. A model running on Derek's GPU does it for the cost of electricity, over days or weeks.
- **Yes for honest backtests of an AI reader.** A model we run ourselves has a known, fixed date after which it has read nothing. Tested only on filings from after that date, it cannot know what happened next. A hosted model keeps getting updated, so it can't give that guarantee for old filings.

What matters is the graphics card's memory: about 8 GB runs small reading models, 24 GB runs much better ones. I've asked Derek which card it is.

## Candidates, in the order I would do them

### 1. R19-1: the same kind of model, in the less-traded half (first)

- **What:** today's test only looked at the more heavily traded half of our stocks. Build the same kind of model, with the same inputs and settings, trained and judged on the other half: stocks trading between our $5 million a day floor and the day's median. Costs are taken from measured spreads, not the flat 0.25%.
- **Why first:** it uses the only information set that has passed; insider and accounting signals are reported to be stronger in less-followed stocks; it needs no new data and almost no new code; and it is the simplest version of "what big funds can't trade".
- **What could sink it:** costs. If spreads there are 0.5 to 1% a round trip and holds last 30 to 40 days, costs could take most of the gain.
- **First step (free, no result seen):** a noise-only run and a spread measurement on that half. From those two numbers I write the expected gain after costs. It gets a test only if the expected t is 2.5 or more after costs.
- **Rules:** this is a new idea with its own test and its own place in the count. The passed model is not touched. It runs only after R9-1's delay check and book test are finished.
- **Before any noise run is read (testing lead, 2026-12-04):** the method for estimating spreads from end-of-day prices is fixed in writing, development reruns the data checks (rules A to F) on the less-traded half, because the vendor's faults concentrate there, and the expected gain after costs is written down. Test only at an expected t of 2.5 or more.

### 2. R19-2: go smaller still (only if 1 works)

Lower the trading floor from $5 million to about $0.5 million a day, where funds truly cannot go and $19,000 is still a small part of a day's trading. This needs a rebuilt data set (more companies, more memory) and much more cleaning, so it waits for evidence from step 1.

### 3. R19-3: the AI as a reader, the model as the judge

- **What:** have an AI model read each small company's filings and pull out plain facts: months of cash left, a "going concern" warning, how much revenue comes from the biggest customers, order backlog, new share sales, what management says changed. Those facts become inputs to a model like R9-1.
- **Why this form:** pulling facts out of a document does not depend on knowing the future, so this can be backtested honestly. Asking an AI "will this stock go up?" about a 2015 filing cannot, because the AI already knows what happened.
- **First step:** a probe on about 200 filings to check how accurate the reading is and how long it takes on Derek's GPU or what it costs by API.

### 4. R19-4: asymmetric upside, as a small live paper sleeve with a control group

**Update, same day:** Derek opened a separate thread for this ("Research companies for asymmetric upside", ideas R20-x). It owns the company reading and the pick log. This round keeps the systematic, backtestable side and feeds it evidence on which kinds of situation pay. The design notes below are passed to that thread as suggestions.

- **What Derek asked for:** small companies where the opportunity is large against today's value, judged by an AI that reads the business.
- **A warning first (to be sourced):** stocks that obviously look like lottery tickets (tiny, volatile, story-driven) have been among the worst investments on record, because everyone overpays for them. Small unprofitable growth companies are the worst corner of the market on average. So the screen must look for asymmetry the market is *not* paying up for.
- **Design:**
  - Hard gates first, from numbers: no going-concern warning, at least 18 months of cash, real gross profit, no heavy share sales. Then the AI reads only the filings available on that day and writes a thesis, the case against, and what would have to be true for the stock to triple, scored on a fixed checklist.
  - Ten to twenty names a quarter, small positions, held a year, the whole sleeve capped at about 10% of the account.
  - **Control group:** each pick is paired on the same day with a randomly chosen stock of similar size, sector and volatility. The picks are judged against their pairs. That is the only honest way to tell skill from a good year for small stocks.
- **Honesty about speed:** a few big winners and many duds means very noisy results. This takes two to three years to judge. It is a live paper trial by Derek's own rule, and it would be a fourth forward trial, which raises the bar for the other three unless the testing lead rules it sits outside.
- **Optional backtest:** a local model with a known cut-off date, run on filings from after that date with company names removed. Only two or three years of history, but free of hindsight.

### 5. R19-5: special situations big funds skip (to screen next batch)

Small spin-offs (the parent's shareholders dump them), tender offers that give priority to holders of fewer than 100 shares, small takeovers, closed-end funds at large discounts. Each needs its evidence and data checked before it earns a place.

### 6. R19-6: neural networks on the same inputs (recorded, parked)

For the reasons under "What the GPU is good for". Revisit only if there is much more data (the smaller stocks add rows) or text inputs that trees can't use.

## Paper Derek sent: arXiv 2507.07107

"Machine Learning Enhanced Multi-Factor Quantitative Trading: A Cross-Sectional Portfolio Optimization Approach with Bias Correction". I could not open the page from here today (the reader was unavailable), so this is from the title and my recollection of the abstract, **to be confirmed by a full read in the next batch**: it builds 500 to 1,000 price-and-volume formulas on Chinese A-shares, computes them fast on a GPU, and reports about 20% a year with a Sharpe above 2 over 2010-2024.

Provisional verdict: not something to test. It is the price-and-volume family that failed here forty times, in a market dominated by small private traders with different rules, and a study read in round 17 found only 3 of 168 such formulas survive in S&P 500 stocks. Its use of the GPU is speed for computing formulas, which is not our bottleneck.

## Paper Derek sent: SSRN 7561158

"A Multi-Strategy Quantitative Portfolio" (Oliver Navarro). SSRN blocks automated readers. Waiting for Derek to upload the PDF.

## Next batch

Read arXiv 2507.07107 in full; source the background claims above (small-stock strength of anomalies, lottery-stock returns, trees versus neural networks, AI reading of filings with hindsight controls); screen the special situations in item 5; write the frozen plan for R19-1 once the noise and spread numbers exist.

## Portfolio shape (Derek, same day)

Derek wants three parts: systematic strategies, option strategies for income and protection, and researched companies. The proposal for ceilings and how each part earns its money is in `research/plans/r21-three-bucket-portfolio.md`.
