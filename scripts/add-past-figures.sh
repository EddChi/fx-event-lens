#!/bin/bash
# Fills in the UK releases since 2017 from the ONS, and past forecasts of the US releases and
# the results of the surveys (ISM, Michigan, Conference Board) from Finance Calendar (paid
# plan, spec section 33). First in the local database, then, after you have read the checks and
# typed yes, in the hosted one. Run it by hand on the Mac, from the repo root:
#   ./scripts/add-past-figures.sh                    everything, about 35 minutes
#   ./scripts/add-past-figures.sh --forecasts-only   Finance Calendar only, a few minutes
#   ./scripts/add-past-figures.sh --claims-only      weekly jobless claims only, from FRED
#
# Forecasts and survey results are only filled in where empty, so running it again is safe.
# Needs FRED_API_KEY, FINANCE_CALENDAR_API_KEY and HOSTED_DATABASE_URL in .env.
#
# Written for the /bin/bash 3.2 that ships with macOS.

set -euo pipefail

only=""
case "${1:-}" in
    "") ;;
    --forecasts-only | --claims-only) only="$1" ;;
    *) echo "Unknown option: $1" && exit 2 ;;
esac

cd "$(dirname "$0")/.."
bin="$PWD/backend/.venv/bin"
if [ ! -x "$bin/fxlens" ]; then
    echo "fxlens not found in backend/.venv. Set it up first (see README)."
    exit 2
fi

# Fills in the database that DATABASE_URL points to. The US figures are read from FRED again
# first, so that corrections to how they are stored reach old releases as well.
fill() {
    "$bin/fxlens" seed
    [ -n "$only" ] || releases
    [ "$only" = --forecasts-only ] || claims
    [ "$only" = --claims-only ] || "$bin/fxlens" ingest consensus
}

# Every past release with its figure, from FRED and the ONS.
releases() {
    for event in US_NFP US_CPI US_PCE US_GDP US_RETAIL US_PPI US_JOLTS; do
        "$bin/fxlens" ingest history --event "$event" --since 2017-01-01
    done
    # ADP changed its method in August 2022, and FRED's series starts there.
    "$bin/fxlens" ingest history --event US_ADP --since 2022-10-01
    # The first monthly GDP figure came out in July 2018, so UK_GDP starts there.
    for event in UK_CPI UK_LABOUR UK_GDP UK_RETAIL; do
        "$bin/fxlens" ingest ons --event "$event" --since 2017-01-01
    done
}

# After the other US events, because a week that shares its time with one of them is left out.
claims() {
    "$bin/fxlens" ingest history --event US_CLAIMS --since 2017-01-01
}

echo "Local database:"
fill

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
echo "Online database (slower, every row crosses the internet):"
export DATABASE_URL="$url" # wins over the one in .env
fill
echo "Done. The next update fetches the prices of the releases that have none yet."
