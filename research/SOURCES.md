# Where to look

Ordered roughly by how much to trust each source. All are free unless marked.

## Replication databases (check these first)

| Source | Why |
|---|---|
| [Open Source Asset Pricing](https://www.openassetpricing.com/) (Chen & Zimmermann) | 200+ published predictors rebuilt with code; monthly long-short returns you can download. Tells you in minutes whether a "new" idea is an old one with a new name, and how it did after publication |
| [Jensen, Kelly & Pedersen global factor data](https://jkpfactors.com/) | 150+ factors across 90+ countries, updated; good for "did it hold outside the US?" |
| [Kenneth French data library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) | Standard factor and portfolio returns, including short-term reversal and momentum |

## Working papers (newest research, not yet peer reviewed)

| Source | Search tips |
|---|---|
| [SSRN](https://www.ssrn.com/) Financial Economics Network | Sort by date or downloads; search "short-term reversal", "cross-section of returns", "anomaly", "after transaction costs" |
| [NBER Asset Pricing working papers](https://www.nber.org/programs-projects/programs-working-groups/asset-pricing) | High quality, often the version later published |
| [arXiv q-fin](https://arxiv.org/list/q-fin/recent) (q-fin.TR, q-fin.PM, q-fin.ST) | Machine-learning and microstructure work; quality varies a lot, so the skeptic role matters more |
| [Federal Reserve FEDS papers](https://www.federalreserve.gov/econres/feds/index.htm) | Where Chen, Velikov and Zimmermann publish their replication work first |

## Journals (peer reviewed, 1–3 years behind)

Journal of Finance, Journal of Financial Economics, Review of Financial Studies (the top three); Journal of Financial and Quantitative Analysis, Review of Asset Pricing Studies, Critical Finance Review (publishes replications and failed replications); Journal of Financial Data Science and Journal of Portfolio Management (practitioner-oriented, more tolerant of weak tests).

## Practitioner summaries (good for finding papers, not for numbers)

[Alpha Architect](https://alphaarchitect.com/blog/), [Quantpedia](https://quantpedia.com/) (strategy summaries; some content paid), [AQR research](https://www.aqr.com/Insights/Research), [Robeco research](https://www.robeco.com/en-int/insights). Always go back to the paper for the numbers.

## Free data sources that research keeps pointing to

| Data | Where | Used by |
|---|---|---|
| Insider trades (Form 4) | [SEC EDGAR](https://www.sec.gov/edgar/search/) full-index + XML, 2003 on | R2-2 |
| Daily short-sale volume | [FINRA Reg SHO daily files](https://www.finra.org/finra-data/browse-catalog/short-sale-volume-data), 2009 on | R2-4 |
| Bi-monthly short interest | FINRA / exchanges | Round 3 candidate |
| 8-K filings (unscheduled news) | SEC EDGAR | Round 3 candidate |
| Macro | FRED (already in the project) | Round 1 regimes |

The SEC asks for a user agent with your name and email and allows 10 requests a second. That's already set in `config/settings.yaml` under `sec:`.

## Red flags when reading a paper

- Results only equal-weighted, or the sample includes stocks under $5 or the smallest 20% by size.
- No out-of-sample period, or the out-of-sample period is short and calm.
- Returns reported before costs on a strategy that turns over daily or weekly.
- Many variants tried and the best one reported (look for how many specifications they ran).
- Sample ends before 2005.
- Long-short return reported with no breakdown of the long side.
