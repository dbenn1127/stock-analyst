# Spec: R8-2, company financials from SEC XBRL (free)

Status: spec for development. Not a standalone test (expected t ≈ 1.1); it's a feature family for R9-1. Written 2026-12-04.

## Why

Fundamentals are the main information our price data lacks. Each signal alone is too weak to detect in liquid stocks after 2005 (round 2), but in a model with interactions they're the "what kind of company is this" context that insider and news signals need. As a by-product, XBRL also gives **shares outstanding**, so we finally get market cap and true turnover (volume ÷ shares). Round 1's turnover-based ideas had to use a proxy without it.

## Data

- SEC "companyfacts" bulk file: `https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip` (about 1 GB zipped). It has every XBRL fact for every filer, and each fact carries its **filed** date and form type.
- Alternatively, the quarterly Financial Statement Data Sets on sec.gov, which come as tables.
- Use the SEC user agent from settings, and stay under 10 requests a second.
- Coverage: large companies from 2009, all listed companies from 2011. Before that, features are missing, not filled.

## Point-in-time rule (the main trap)

Use each value **as first filed**: take the earliest `filed` date for that fiscal period and form. A value counts as knowable from the trading day after its filing date. Restatements in later 10-K/As don't replace history; the original stays. Never use the fiscal period end date as the knowable date.

## Features (each ranked within the day and the R6-0 bucket)

| Feature | Formula | Paper |
|---|---|---|
| Gross profitability | (Revenues − CostOfRevenue) ÷ Assets, trailing 4 quarters | Novy-Marx 2013 |
| Accruals | (Net income − Operating cash flow) ÷ average Assets, trailing 4 quarters | Sloan 1996 |
| Asset growth | Assets ÷ Assets 4 quarters earlier − 1 | Cooper, Gulen & Schill 2008 |
| Net share issuance | log(shares now ÷ shares 4 quarters earlier) | Pontiff & Woodgate 2008 |
| Market cap | shares outstanding (dei:EntityCommonStockSharesOutstanding) × price | (size control) |
| Turnover | 21-day share volume ÷ shares outstanding | Medhat & Schmeling 2022 |

## XBRL tag fallbacks

Companies use different tags. Try them in order:
- Revenues: `Revenues`, `RevenueFromContractWithCustomerExcludingAssessedTax`, `SalesRevenueNet`
- Cost of revenue: `CostOfRevenue`, `CostOfGoodsAndServicesSold`
- Operating cash flow: `NetCashProvidedByUsedInOperatingActivities`
- Assets: `Assets`
- Net income: `NetIncomeLoss`

Report coverage by year: the share of liquid-half names with each feature.

## Mapping

Map the SEC CIK to the ticker using the project's existing SEC sector mapping. For delisted names, use the CIK recorded at download time, never today's ticker list, which would reintroduce survivorship bias.

## Memory

Keep one long table (cik, feature, period, filed date, value), about 50 MB as parquet. Expand it to date × ticker only for the features in use, as float32.
