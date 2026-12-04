#!/usr/bin/env bash
# Morning run: update the code, then the cleared free diagnostics. Stops at the first error.
# Keys come from ~/.bashrc (EODHD_API_KEY); nothing here reads or stores them.
set -euo pipefail
cd "$(dirname "$0")"
git pull --ff-only
python -m analyst morning
