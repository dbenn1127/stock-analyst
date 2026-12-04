#!/usr/bin/env bash
# Nightly, after the close: prices, live news (R7-4) and the fast-event log (R10-1).
# Shadow only: nothing here trades or spends a test.
#
#   ./nightly.sh                  # news scoring shows its cost estimate only
#   NEWS_MAX_USD=1.00 ./nightly.sh   # also sends the scoring batch if it costs under $1.00 (your approval)
#
# Keys come from ~/.bashrc (EODHD_API_KEY, ANTHROPIC_API_KEY) or `ant auth login`; never from a file here.
# EDGAR's daily index appears late evening, so run after about 10 pm New York time.
# Example cron line (weekdays 10:30 pm): 30 22 * * 1-5 cd ~/Projects/stock-analyst && ./nightly.sh >> runs/nightly.log 2>&1
set -euo pipefail
cd "$(dirname "$0")"
python -m analyst fetch                         # today's prices
python -m analyst edgar-daily                   # tonight's Form 4s, 8-Ks, first 13Ds and late-filing notices
python -m analyst news collect || true          # last night's scores, if the batch has finished
python -m analyst news fetch
if [[ -n "${NEWS_MAX_USD:-}" ]]; then
  python -m analyst news score --submit --max-usd "$NEWS_MAX_USD"
else
  python -m analyst news score
fi
python -m analyst events update
python -m analyst cache-prune                   # drop cache files not used in 5 days (old data versions)
