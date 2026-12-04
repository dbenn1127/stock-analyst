# Round 18: Signals from data we already collect (2026-12-04, after Derek's "keep researching")

This batch asked one question: what else can be read, for free, from the SEC filing index and the dividend records we already download? Each item was screened for how much of the move is left the morning after the filing, because that is when we can buy.

**Nothing here is a new test.** Four cheap inputs go on the list for a version 2 of the combined model, two event types are proposed for the live event log (description only), two existing ideas get updated facts, and two are dropped.

## Inputs for version 2 of the combined model

- **R18-1, late-filing notices.** When a company tells the SEC it can't file its quarterly or annual report on time (Form NT 10-Q or NT 10-K), the stock fell about 2 to 3% in the days around the notice in one study, and the same study says the price kept drifting down in the months after (Bartov and Konchitchki 2017: 2,115 first-time notices, 2000 to 2008, average company size about $1.1 billion). The drift figures I could get were roughly 4 to 5% per three-month window for the first nine months, but the sign was garbled in the copy I could read, so the size needs checking against the paper's table before it is relied on. The notice is a line in the SEC index we already read, so it costs nothing to add. Only useful as "don't buy", which is why it goes inside the model, not on its own.
- **R18-2, the type of 8-K, not only the count.** Every 8-K carries item numbers that say what happened: auditor change (4.01), "our past financial statements can't be relied on" (4.02), an executive leaving (5.02), write-downs (2.06), delisting notice (3.01). One study finds drift after some items, mostly the bad-news ones (Lerman and Livnat 2010); a later one finds most of the price move comes before the filing (Ben-Rephael, Da, Easton and Israelsen 2021, Russell 3000, 2010 to 2018). Version 1 only knows "an 8-K" and "an earnings 8-K". Modest evidence, zero data cost.
- **R18-3, dividend cut or stopped.** Stocks that omitted a dividend fell 7% in three days and a further 11% over the next year in the classic study (Michaely, Thaler and Womack 1995). Not rechecked on recent data by anyone I found. We can see cuts in the dividend records we already hold. Again an "avoid" input.
- **R7-5 re-sized (10-K wording changes, "Lazy Prices").** The published edge is mostly on the losing side: companies that rewrite their annual report a lot do badly later. The stocks to buy (those that changed little) earn only a little extra. My estimate for a long-only version is about +0.10% a month, which is a t of about 1 at our noise level, so it is not worth a test of its own. It also needs every annual and quarterly report downloaded in full. It moves from "next test" to "input for version 2".

## For the live event log (description only, no trial)

The live log (R10-1) already records each night's 8-Ks and insider filings to measure how much of the move happens before we could buy. Two more form types cost nothing to add from the same SEC daily index:
- **Activist stakes (Schedule 13D).** When an activist fund discloses a stake of 5% or more, the stock rises several percent, but the studies agree most of it comes in the ten days before the filing and on the day. I could not find solid evidence of what is left afterwards. That is exactly the question the live log answers.
- **Late-filing notices (R18-1)**, to see how much of the fall is left the next morning.

These are logged for description. They are not added to the three pre-registered live trials, so the bar for those doesn't move.

## Updated facts on existing ideas

- **Russell index reshuffle (R14-1) is now twice a year.** From 2026 the Russell indexes are rebuilt in June and in December. The first December one ranks companies on October 30, published its lists from November 13, and takes effect after the close on December 11, 2026. It is too late to position for this one, and the index provider itself says the old pattern "hasn't reliably" held recently: stocks being added get bid up too far beforehand and fall back on the day. Two events a year instead of one helps a little, but we have no free history of who was added, so this stays a watch-and-log idea, not a backtest.
- **Put-write / covered-call sleeve (R14-3, sleeve A2): data.** I could not confirm a free download of the Cboe PUT and BXM index histories from here (Cboe's site is blocked from the cloud machine). Two ways forward: development tries Cboe's public history files from Derek's machine, or the sleeve is judged on a real fund instead: the Invesco S&P 500 BuyWrite ETF (PBP) has tracked the covered-call index since December 2007 and is already in our price data. That shortens the first half of the test to 2008-2015 and is the testing lead's call. Honest expectation: covered calls lagged the index badly in the long bull market, so this sleeve may well fail the Sharpe part of its rule.
- **Earnings-month premium (R14-5): keep expectations low.** A 2020 study already on file from round 1 finds the extra return in earnings weeks was about 0.33% a week before 2004 and close to zero in 2005-2016, after the SEC sped up 8-K disclosure. It stays as an input, with low expectations.

## Dropped

| Idea | Source | Why not |
|---|---|---|
| Buy companies that start paying a dividend | Michaely, Thaler, Womack 1995; Boehme and Sorescu 2002 | The later study shows the drift vanishes when big companies are weighted properly and isn't stable across periods: likely chance |
| Buying activist targets after the 13D as a backtest | Brav et al.; Chabakauri, Fos, Jiang 2024 | Most of the move is before or on the filing day. By the speed rule it belongs in the live log, not a backtest |

## Decision recorded (Derek, 2026-12-04)

Sleeve A2 keeps its frozen rule: it is judged on the Cboe index history, not on the PBP fund. The sleeve waits until development can get that history from Derek's machine. Nothing about PBP against SPY is to be run or printed for a verdict.
