#!/usr/bin/env bash
# Strategy factory, nightly: pull the code and any newly queued ideas, get today's prices, run
# the queued ideas through the 4 gates, update the dashboard and morning brief, and push the
# results so the cloud threads can read them. Spends factory trials only (never the holdout).
#
#   ./factory.sh              # the nightly run (keeps the laptop awake by itself while it runs)
#   ./factory.sh --no-push    # same, but leave the results on this machine
#   ./scripts/install-factory-timer.sh    # run it every weekday at 21:00
#
# Keys come from ~/.bashrc (EODHD_API_KEY, FRED_API_KEY); nothing here reads or stores them.
set -euo pipefail
cd "$(dirname "$0")"
if [[ -z "${FACTORY_INHIBITED:-}" ]] && command -v systemd-inhibit >/dev/null 2>&1; then
  FACTORY_INHIBITED=1 exec systemd-inhibit --what=sleep:handle-lid-switch --who="stock-analyst" \
    --why="strategy factory nightly run" "$0" "$@"
fi
PUSH=1; [[ "${1:-}" == "--no-push" ]] && PUSH=0
mkdir -p runs/factory
{
  echo "=== factory run $(date '+%Y-%m-%d %H:%M') ==="
  git pull --ff-only || echo "git pull failed; running with the code already here"
  python -m analyst fetch
  python -m analyst fetch-macro || echo "macro fetch failed; VIX-based ideas will use what is on disk"
  # once: honesty check of the shuffle test on this machine's real data (costs no trial, reported in the brief)
  [[ -f runs/factory/size_check.json ]] || python -m analyst factory sizecheck
  python -m analyst factory nightly
} 2>&1 | tee -a runs/factory/nightly.log
if [[ $PUSH == 1 ]]; then
  git add runs/factory runs/log.csv
  if ! git diff --cached --quiet; then
    git commit -q -m "Factory nightly results $(date '+%Y-%m-%d')"
    git pull --rebase --autostash -q && git push -q && echo "Results pushed." \
      || echo "Could not push the results; they are committed locally. Run: git pull --rebase && git push"
  fi
fi
echo "Brief: runs/factory/brief.md   Dashboard: runs/factory/dashboard.html"
