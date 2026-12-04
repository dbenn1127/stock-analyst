"""python -m analyst.research <command>

  status      ideas ranked by rubric score, with status (default)
  check       look for mistakes in research/papers.csv and research/ideas.csv
  new-round   create the next research/rounds/round-NN.md from a template
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path("research")
WEIGHTS = {"evidence": 25, "fit": 20, "cost": 20, "data": 15, "mechanism": 10, "novelty": 10}
STATUSES = {"backlog", "live", "building", "testing", "passed", "killed", "inconclusive", "parked", "dropped"}
SPEEDS = {"immediate", "mixed", "days", "weeks", "months", "none"}
ORDER = ["testing", "building", "live", "backlog", "parked", "passed", "inconclusive", "killed", "dropped"]


def score(df: pd.DataFrame) -> pd.Series:
    tot = sum(df[k].astype(float) * w for k, w in WEIGHTS.items())
    return (tot / 5).round(0)


T_SPEND = 2.5   # spend a test only when the expected t-stat is at least this


def expected_t(df: pd.DataFrame) -> pd.Series:
    """Expected t-stat of the planned test: expected net edge per period divided
    by the standard error of that period's mean over the test sample. Ideas
    without both numbers get NaN (not yet sized)."""
    if "expected_net_pct" not in df or "se_assumed_pct" not in df:
        return pd.Series(float("nan"), index=df.index)
    net = pd.to_numeric(df["expected_net_pct"], errors="coerce")
    se = pd.to_numeric(df["se_assumed_pct"], errors="coerce")
    return (net / se).round(2)


def band(s: float) -> str:
    return "test next" if s >= 75 else "queue" if s >= 60 else "feature idea" if s >= 45 else "drop"


def load(root=ROOT):
    return pd.read_csv(root / "ideas.csv", dtype=str).fillna(""), \
           pd.read_csv(root / "papers.csv", dtype=str).fillna("")


def status(root=ROOT, show_all=False) -> pd.DataFrame:
    ideas, papers = load(root)
    ideas["score"] = score(ideas)
    ideas["band"] = ideas["score"].map(band)
    ideas["exp_t"] = expected_t(ideas)
    ideas["detectable"] = ideas["exp_t"].map(lambda t: "" if pd.isna(t) else ("yes" if t >= T_SPEND else "no"))
    if not show_all:
        ideas = ideas[~ideas.status.isin(["dropped"])]
    ideas["_o"] = ideas.status.map({s: i for i, s in enumerate(ORDER)})
    ideas = ideas.sort_values(["_o", "score"], ascending=[True, False])
    return ideas[["id", "score", "band", "detectable", "exp_t", "status", "speed", "title", "expected_net_pct", "next_step"]]


def check(root=ROOT) -> list[str]:
    ideas, papers = load(root)
    errs = []
    for k in WEIGHTS:
        bad = ~ideas[k].str.fullmatch(r"[0-5]")
        for i in ideas.id[bad]:
            errs.append(f"ideas.csv {i}: {k} must be 0-5")
    for i, s in zip(ideas.id, ideas.status):
        if s not in STATUSES:
            errs.append(f"ideas.csv {i}: unknown status '{s}'")
    for i, v in zip(ideas.id, ideas.speed):
        if v not in SPEEDS:
            errs.append(f"ideas.csv {i}: speed must be one of {sorted(SPEEDS)}")
    for i in ideas.id[(ideas.speed == "immediate") & ideas.status.isin(["backlog", "building", "testing"])]:
        errs.append(f"ideas.csv {i}: immediate-move ideas go to live paper tests (status live), not backtests")
    for i in ideas.id[ideas.id.duplicated()]:
        errs.append(f"ideas.csv: duplicate id {i}")
    for i in ideas.id[(ideas.kill_rule == "") & ideas.status.isin(["building", "testing", "live"])]:
        errs.append(f"ideas.csv {i}: write a kill rule before building or testing")
    for col in ("key", "url"):
        for v in papers[col][papers[col].duplicated()]:
            errs.append(f"papers.csv: duplicate {col} {v}")
    known = set(ideas.id) | {"method", "dropped", "exits", "regimes"}
    for k, ids in zip(papers.key, papers.ideas):
        for i in filter(None, ids.split(";")):
            if i not in known:
                errs.append(f"papers.csv {k}: refers to unknown idea {i}")
    return errs


TEMPLATE = """# Round {n}: <headline finding as a sentence>

Date: {today}. Papers reviewed: <count> (see `research/papers.csv`, round {n}).
Builds on round {prev}; it does not repeat it.

## The finding that changes the plan

## New ideas, ranked

| ID | Idea | Score | New data | What the papers show | Biggest worry |
|---|---|---|---|---|---|

## Results since last round

## Dropped this round

| Idea | Why |
|---|---|

## How this changes the queue

## Queue for round {next}
"""


def new_round(root=ROOT) -> Path:
    rounds = root / "rounds"
    nums = [int(m.group(1)) for p in rounds.glob("round-*.md")
            if (m := re.match(r"round-(\d+)\.md", p.name))]
    n = max(nums, default=0) + 1
    path = rounds / f"round-{n:02d}.md"
    path.write_text(TEMPLATE.format(n=n, prev=n - 1, next=n + 1, today=date.today().isoformat()))
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m analyst.research", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="status", choices=["status", "check", "new-round"])
    ap.add_argument("--all", action="store_true", help="status: include dropped ideas")
    a = ap.parse_args(argv)
    pd.set_option("display.width", 200, "display.max_colwidth", 60)
    if a.command == "status":
        print(status(show_all=a.all).to_string(index=False))
        _, papers = load()
        print(f"\n{len(papers)} papers reviewed over {papers['round'].nunique()} rounds.")
    elif a.command == "check":
        errs = check()
        print("\n".join(errs) if errs else "research files look fine")
        return 1 if errs else 0
    else:
        p = new_round()
        print(f"Created {p}. Next: paste research/PROMPT.md into Claude with the files it lists.\n")
        print(status().to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
