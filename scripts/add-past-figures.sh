#!/bin/bash
# Fills in past forecasts of the US releases, and the ISM results, from Finance Calendar
# (paid plan, spec section 33). First in the local database, then, after you have read the
# checks and typed yes, in the hosted one. Run it by hand on the Mac, from the repo root:
#   ./scripts/add-past-figures.sh
#
# Only empty figures are filled in, so running it again is safe. Run `fxlens seed` and
# `fxlens update` first. Needs FINANCE_CALENDAR_API_KEY and HOSTED_DATABASE_URL in .env.
#
# Written for the /bin/bash 3.2 that ships with macOS.

set -euo pipefail

cd "$(dirname "$0")/.."
bin="$PWD/backend/.venv/bin"
if [ ! -x "$bin/fxlens" ]; then
    echo "fxlens not found in backend/.venv. Set it up first (see README)."
    exit 2
fi

echo "Local database:"
"$bin/fxlens" ingest consensus

url="$(sed -n 's/^HOSTED_DATABASE_URL=//p' .env | tail -n 1 | tr -d "\"'\r")"
if [ -z "$url" ]; then
    echo "HOSTED_DATABASE_URL is not set in .env, so the online copy was left alone."
    exit 0
fi
echo
echo "Before the online copy: open the site on this Mac and compare a few figures with a public"
echo "calendar. Leave this waiting, or stop here and run it again later."
printf "Fill in the online copy too? Type yes: "
read -r answer
if [ "$answer" != "yes" ]; then
    echo "The online copy was left alone."
    exit 1
fi
case "$url" in postgresql://*) url="postgresql+psycopg://${url#postgresql://}" ;; esac
echo "Online database:"
DATABASE_URL="$url" "$bin/fxlens" ingest consensus
