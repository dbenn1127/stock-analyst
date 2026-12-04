#!/usr/bin/env bash
# Schedules ./factory.sh every weekday evening with a systemd user timer (no sudo needed).
#
#   ./scripts/install-factory-timer.sh           # weekdays at 21:00, local time
#   ./scripts/install-factory-timer.sh 22:30     # another time
#   ./scripts/install-factory-timer.sh remove    # stop the schedule
#
# What to know:
# * factory.sh keeps the laptop awake, lid closed included, for as long as it runs.
# * A timer cannot wake a sleeping laptop. If it is asleep at the set time, the run starts as
#   soon as it wakes (Persistent=true). To be sure it runs on time, leave it plugged in and awake.
# * The job starts an interactive bash so ~/.bashrc (where the API keys live) is read.
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
UNITS="$HOME/.config/systemd/user"
if [[ "${1:-}" == "remove" ]]; then
  systemctl --user disable --now stock-factory.timer 2>/dev/null || true
  rm -f "$UNITS/stock-factory.service" "$UNITS/stock-factory.timer"
  systemctl --user daemon-reload
  echo "Factory schedule removed."
  exit 0
fi
AT="${1:-21:00}"
mkdir -p "$UNITS"
cat > "$UNITS/stock-factory.service" <<UNIT
[Unit]
Description=Stock analyst strategy factory (nightly)

[Service]
Type=oneshot
WorkingDirectory=$DIR
ExecStart=/bin/bash -ic './factory.sh'
UNIT
cat > "$UNITS/stock-factory.timer" <<UNIT
[Unit]
Description=Run the strategy factory on weekday evenings

[Timer]
OnCalendar=Mon..Fri $AT
Persistent=true

[Install]
WantedBy=timers.target
UNIT
systemctl --user daemon-reload
systemctl --user enable --now stock-factory.timer
echo "Scheduled: weekdays at $AT. Next run:"
systemctl --user list-timers stock-factory.timer --no-pager | sed -n 1,2p
echo "Log: $DIR/runs/factory/nightly.log    Run now: systemctl --user start stock-factory.service"
