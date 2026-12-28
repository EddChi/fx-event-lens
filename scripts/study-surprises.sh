#!/bin/bash
# Collects 10 years of US releases, prices and forecasts, and runs `fxlens study surprises`
# on them (spec section 32). Run it by hand on the Mac, from the repo root:
#   ./scripts/study-surprises.sh
#
# It uses its own file, data/surprise-study.db, so the app's database and the online copy
# keep their figures. Running it again starts from what the file already holds. Needs
# FRED_API_KEY, OANDA_API_TOKEN and FINANCE_CALENDAR_API_KEY in .env.
#
# Written for the /bin/bash 3.2 that ships with macOS.

set -euo pipefail

cd "$(dirname "$0")/.."
repo="$PWD"
bin="$repo/backend/.venv/bin"
if [ ! -x "$bin/fxlens" ]; then
    echo "fxlens not found in backend/.venv. Set it up first (see README)."
    exit 2
fi

log_dir="$repo/data/logs"
mkdir -p "$log_dir"
result="$repo/data/surprise-study.txt"
export DATABASE_URL="sqlite:///$repo/data/surprise-study.db"  # wins over the one in .env
export PYTHONUNBUFFERED=1
events="US_CPI US_NFP US_PCE US_GDP US_RETAIL"

cd backend
"$bin/alembic" upgrade head 2>>"$log_dir/surprise-study.log"
"$bin/fxlens" seed >/dev/null

# The forecasts are the paid part, so check the key before the long downloads.
"$bin/fxlens" ingest consensus --event US_CPI >/dev/null || {
    echo "The forecasts could not be read. Is FINANCE_CALENDAR_API_KEY in .env, on a paid plan?"
    "$bin/fxlens" ingest consensus --event US_CPI || true
    exit 1
}
for event in $events; do
    echo "$event: releases from FRED, then prices from OANDA. This takes a few minutes."
    "$bin/fxlens" ingest history --event "$event" --since 2017-01-01
    "$bin/fxlens" ingest prices --event "$event" >>"$log_dir/surprise-study.log"
done
{
    for event in $events; do "$bin/fxlens" ingest consensus --event "$event"; done
    echo
    "$bin/fxlens" study surprises
} | tee "$result"
echo "Saved in data/surprise-study.txt"
