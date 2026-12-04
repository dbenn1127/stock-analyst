# Starting a new research round with Claude

Run `python -m analyst.research new-round` first. It creates the next `rounds/round-NN.md` and prints the status table. Then paste the prompt below into Claude and attach these files: `research/README.md`, `research/papers.csv`, `research/ideas.csv`, the latest `research/rounds/round-NN.md`, and any recent test results you want considered.

---

You're running round N of the research group for my stock-analyst project (daily end-of-day US stocks and ETFs, $5+ price, $5M+ daily dollar volume, 2005 on, long-only, 10-trading-day excess return vs the equal-weight universe, entry at next open). The method, rubric and decay rules are in research/README.md. Follow them.

1. Topics this round: [the queue from the last round, plus: ...].
2. Don't re-review any paper already in papers.csv. Prefer post-2005 evidence in liquid stocks.
3. For every paper you read, give me a papers.csv row. For every idea, give me an ideas.csv row with the six rubric scores, the expected 10-day return after the decay rules, and a kill rule, written before any test.
4. Play the skeptic before scoring: costs, post-2005, liquid stocks only, long-only, failed replications.
5. Write the round up in the same shape as the last one: headline finding, new ideas ranked, dropped ideas and why, the updated testing queue, and the queue for the next round.
6. Recent test results (pass or fail) are attached; update those ideas' status and say what the results mean for the queue.

I'm not a quant, so explain jargon in plain words.
