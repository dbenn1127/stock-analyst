# Round 9: Sophisticated methods: which ones fit, and why most fail out of sample

Date: 2026-12-04. Triggered by Derek: "none of these are very sophisticated strategies. I've seen a lot more in some papers." This round reviews the advanced families against this system's data, compute and costs. Most of the evidence was gathered in rounds 1–8 and is re-read here; papers Derek has seen will be added when he shares them.

## Why complex methods so often fail out of sample

Sophistication changes *how* information is extracted, not *how much* information exists. Three patterns recur in the papers:

1. **The headline numbers come from stocks we can't trade.** In the best-known machine-learning study, a neural network's long-short Sharpe was 2.45 equal-weighted but 1.35 value-weighted ([Gu, Kelly & Xiu 2020](https://www.nber.org/papers/w25398.pdf)). A chart-image deep-learning model's weekly Sharpe of 7.15 fell to about 1.0–1.3 among the 500 largest stocks ([Jiang, Kelly & Xiu 2023](https://economics.yale.edu/sites/default/files/2023-11/The%20Journal%20of%20Finance%20-%202023%20-%20JIANG%20-%20Re%25E2%2580%2590%20Imag%20in%20ing%20Price%20Trends_0.pdf)). Deep-learning profits concentrate in hard-to-trade stocks and erode with realistic costs ([Avramov, Cheng & Metzker 2023](https://papers.ssrn.com/abstract=3450322)).
2. **They're long-short, and the short side does much of the work.** A long-only book gets roughly the long leg (round 1).
3. **Flexible models fit noise when the signal is weak.** A daily ML ensemble on S&P 500 stocks went from very profitable in the 1990s to losing money after costs in 2010–2015 ([Krauss, Do & Huck 2017](https://www.iwf.rw.fau.de/files/2016/03/03-2016.pdf)). Every extra setting tried is another trial against the multiple-testing bar.

So the useful question is not "which method is most advanced" but "which advanced method adds information or interactions our tests couldn't see, in liquid stocks, net of costs".

## The families, assessed

| Family | Key evidence | Fits our data? | Long-only, liquid, net of costs? | Verdict |
|---|---|---|---|---|
| **ML on a wide feature set** (gradient-boosted trees / neural nets on 50–100+ characteristics) | Gains come only from interactions; trees and shallow nets roughly doubled R² vs linear ([Gu, Kelly & Xiu 2020](https://www.nber.org/papers/w25398.pdf)) | Partly: our features are price/volume only. Needs fundamentals (XBRL), insider and news features to be "wide" | Value-weighted Sharpe about half the headline; long side stays positive after costs ([Avramov et al.](https://papers.ssrn.com/abstract=3450322)) | **Yes, as the final model** once non-price features exist (R9-1) |
| **ML with costs in the objective** (learn portfolio weights directly, not forecasts) | Beat forecast-then-sort approaches once costs are included ([Jensen, Kelly, Malamud & Pedersen](https://papers.ssrn.com/abstract=4187217)) | Yes | Designed for exactly that | **Yes, with R9-1**: the portfolio layer |
| **Text and language models** | Monthly "pure news" embeddings: large-stock Sharpe 1.4, lasting months ([Didisheim, Kelly et al. 2026](https://fbe.unimelb.edu.au/__data/assets/pdf_file/0005/5620136/The-Inefficient-Pricing-of-News.pdf)) | If the EODHD archive is deep (R7-1) | Monthly, about 75% turnover; authors say net beats all known anomalies | **Yes, already queued (R7-3)** |
| **Deep learning on price charts** (CNN on images) | Weekly Sharpe 7.15 overall, about 1.0–1.3 in the largest 500 ([Jiang, Kelly & Xiu 2023](https://economics.yale.edu/sites/default/files/2023-11/The%20Journal%20of%20Finance%20-%202023%20-%20JIANG%20-%20Re%25E2%2580%2590%20Imag%20in%20ing%20Price%20Trends_0.pdf)) | Yes, prices only | Weekly turnover at 0.25% per trip eats most of a Sharpe-1 long-short edge; price info already looks exhausted here (tests 36–40) | **Maybe later**, as one feature at a monthly horizon |
| **Options-implied signals** (volatility skew, call-put implied-vol spread) | Steep put skew predicted underperformance and call-put spreads predicted next-week returns in the 2000s (Xing, Zhang & Zhao 2010; Cremers & Weinbaum 2010, both *JFQA*); reported to weaken over time | Needs options history; EODHD sells US options end-of-day data, depth unknown | Weekly; mainly short side | **Probe data (R9-2)**, then decide |
| **Pairs trading / statistical arbitrage** | Profits declined sharply after the 1990s (Gatev, Goetzmann & Rouwenhorst 2006; Do & Faff 2010) | Yes | Needs shorting; a long-only book can't run it | **No** |
| **Regime switching (HMMs, jump models)** | Cuts volatility and drawdown, adds little return ([Bulla et al. 2011](https://mpra.ub.uni-muenchen.de/21154/1/MPRA_paper_21154.pdf); [Shu, Yu & Mulvey 2024](https://www.arxiv.org/pdf/2402.05272)) | Yes | Risk tool, not a picker | **Risk layer only**, after a signal passes |
| **Factor timing** | Little reliable timing ability after lags and costs ([Ilmanen et al. 2021](https://www.aqr.com/insights/research/journal-article/how-do-factor-premia-vary-over-time-a-century-of-evidence)) | Yes | Weak | **No** |
| **Reinforcement learning / end-to-end deep trading** | Mostly simulated or single-asset results; little peer-reviewed out-of-sample evidence in liquid cross-sections | Yes | Unknown | **No**, until there's evidence |

## What changes

- **R9-1. The sophisticated end-state is one model, not many strategies.** It's a gradient-boosted model on a wide, mostly non-price feature set: insider (R8-1), news (R7-2/R7-3), XBRL fundamentals (R8-2), 8-K events, plus the price/volume features as context. It's trained walk-forward on the 21-day neutral return, and a cost-aware portfolio layer turns its forecasts into trades. It gets one pre-registered test once at least two non-price feature families exist, so it isn't price-only again.
  - **Written down:** a neutral top-quintile spread of +0.30% per 21 days, SE 0.08%, expected t ≈ 3.7. This is the Gu-Kelly-Xiu interaction gain applied to features that individually carry about 0.1% each.
  - **Kill if:** ≤ 0, or ≤ 0 after 2015.
- **R9-2. Options data probe** (diagnostic): check how far back EODHD's US options end-of-day history goes and whether it includes delisted names. If it reaches back to about 2012, implied-volatility skew becomes a feature for R9-1.
- Price-chart CNNs stay parked: same information as tests 36–40, at a turnover we can't afford.

## Ask

Derek has seen more sophisticated approaches in specific papers. Each one he names gets a `papers.csv` row and the same assessment: which stocks the results come from, long-only and net of costs, whether we have the data, and its expected t here.
