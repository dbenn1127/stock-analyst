# Batch 0 (practice, 2026-12-04): never counts, not logged in picks.csv or passes.csv

Purpose: try the triage step on real names before the rules are frozen. Prices and dollar volume
here come from web pages, not the project's EODHD data, so they are approximate. Sources were read
on 2026-12-04; Claude's training knowledge ends mid-2026, so everything after that comes from the
sources below.

Screen used: this week's insider-purchase clusters, the November spin-off calendars, and recent
savings-bank conversions. No US spin-off under $2B completed in the last few months turned up
(MSG Rangers is too large; KBR's Trinzic and Flex's Axiom are January 2027 or later: watch list).

## Triage

| Ticker | Situation | What it is | Verdict (triage) |
|---|---|---|---|
| RMIX (Suncrete) | Insider cluster: 6 insiders, about $1.8M, mid-Nov to early Dec | Ready-mix concrete roll-up in Texas, Oklahoma, Louisiana, Arkansas; went public through a SPAC (Haymaker 4). Market cap about $440M, debt about $275M, leverage 3.4x (above its own 2.5-3.2x target). Q3: missed, cut 2026 EBITDA guidance to $60-64M from $68-93M; stock fell from about $17 to about $6. Data-center work in Oklahoma and Texas is the bull story. | **Pass.** Bull case (integration works, about $95M EBITDA in 2027, re-rated toward aggregates peers) is roughly +60%, but with debt that high a residential slump takes most of the equity: bear about -65%. Bull ÷ bear about 1, far short of 3. Insider buying is real, but the asymmetry isn't there. Revisit if leverage falls below 3x. |
| NARA (Narragansett Bancorp / BayCoast Bank) | Savings-bank minority IPO, Nov 2, 2026, at $10; first day $10.80 | $2.9B-asset Massachusetts/Rhode Island savings bank. Priced at about 0.5-0.6x book on a fully converted basis vs peers near 1.0x. | **Pass.** Cheap on book, but the mutual parent keeps 55%, so no takeover is possible; earnings are thin (about $6M in 2025, P/E above 20x), no dividend planned, and the board says no plan for a second step. Cheap with no catalyst inside 12 months. Watch for a second-step announcement. |
| RBKB (Rhinebeck Bancorp) | Second-step conversion completed July 21, 2026 at $10 | $1.5B-asset Hudson Valley bank. Tangible book about $14.00 a share after the offering (my calculation from the Q3 10-Q: $218.5M ÷ 15.64M shares). ESOP bought at about $12.28. Q3 profit $3.2M (EPS $0.21), cost ratio about 68%. | **Write-up candidate for batch 1.** Fully converted banks can buy back stock after the first year (July 2027) and become takeover candidates after that; the classic pattern is a price below tangible book drifting toward it. Needs the current price from EODHD and a loan-quality check before deciding. |
| PRE (Prenetics / IM8) | Insider cluster: CEO and two CFOs bought about $1.26M at about $9.92 (Nov 20-24); about $5M by leaders since Nov 2025, no sales | Hong Kong-based owner of IM8, a David Beckham-backed supplement subscription brand. Q3 revenue $64M (+228%); FY2026 guide $220-230M, FY2027 IM8 goal $400M+. First positive free-cash-flow month was July 2026. | **Pass at triage.** Fast growth bought with heavy marketing, a recent abandoned bitcoin-treasury strategy, a foreign filer, and a "loss plan" this year: this is the lottery-like profile the research lead warned about. The insider buying is notable; revisit only if free cash flow stays positive for two more quarters. |

## Sources
- Spin-off calendars: https://spinoffanalysis.substack.com/p/spin-off-weekly-week-of-november , https://specialsitsdigest.com/spinoffs/
- Insider clusters: https://amberallocates.substack.com/p/insider-flow-week-of-november-2128
- RMIX: https://stockanalysis.com/stocks/rmix/statistics/ , https://finviz.com/news/422685/suncrete-misses-and-cuts-full-year-guidance-below-prior-floors-as-acquisition-growth-outruns-execution , https://nasdaq.com/articles/suncrete-q3-earnings-call-highlights
- NARA: https://finviz.com/news/413191/narragansett-bancorp-inc-announces-closing-of-initial-public-offering , https://dealroom.co/news/172005-baycoasts-parent-raises-91m-in-quiet-nasdaq-debut/ , prospectus https://www.sec.gov/Archives/edgar/data/0002138186/000119312526358277/d122170d424b3.htm
- RBKB: Q3 10-Q https://www.sec.gov/Archives/edgar/data/0001751783/000175178326000046/rbkb-20260930x10q.htm
- PRE: https://finviz.com/news/427316/prenetics-im8-leadership-purchases-126-million-of-shares-following-third-quarter-results

## What this practice showed
- Web prices are unreliable; the decision close and 63-day dollar volume must come from EODHD on
  Derek's machine (a small `screen` command is the next build step).
- The SEC website is blocked from the cloud shell (web fetch of single filings works), so bulk
  screens (Form 4 clusters, Form 10s, NT filings, going-concern text) run on Derek's machine.
