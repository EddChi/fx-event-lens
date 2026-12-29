#!/bin/bash
# Copies the local database (Docker) over the hosted one (docs/hosting.md). Run it on the
# computer that holds the data and the paper trading rules, once at set-up and again
# whenever the hosted copy should get newer rules:
#   ./scripts/copy-db-to-hosted.sh   # from the repo root
#
# Once the hosted copy sends the alerts, it holds the newest rules and trades, so this stops
# instead of replacing them. Add --replace-live to do it anyway.
#
# Reads HOSTED_DATABASE_URL from .env. Everything in the hosted fxlens tables is replaced,
# so it shows both row counts and asks first. The local database is only read.
#
# Written for the /bin/bash 3.2 that ships with macOS.

set -euo pipefail

cd "$(dirname "$0")/.."

url="$(sed -n 's/^HOSTED_DATABASE_URL=//p' .env | tail -n 1 | tr -d "\"'\r")"
if [ -z "$url" ]; then
    echo "HOSTED_DATABASE_URL is not set in .env. See docs/hosting.md."
    exit 2
fi
# A restore changes session settings, so it needs the pooler's session mode (port 5432).
url="${url/:6543\//:5432/}"
url="${url/postgresql+psycopg:/postgresql:}"

# </dev/null keeps them from swallowing the typed answer.
# Both run inside the db container, which has the matching PostgreSQL tools. The hosted
# address goes in through the environment, so the password is not in the process list.
export HOSTED_URL="$url"
hosted() { docker compose exec -T -e HOSTED_URL db sh -c 'psql "$HOSTED_URL" -v ON_ERROR_STOP=1 "$@"' sh "$@" </dev/null; }
local_db() { docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 "$@"' sh "$@" </dev/null; }

counts="select 'releases ' || (select count(*) from event_occurrences) || ', candles ' ||
  (select count(*) from candles) || ', paper rules ' || (select count(*) from paper_rules)"

echo "Local:  $(local_db -Atc "$counts"), $(local_db -Atc "select pg_size_pretty(pg_database_size(current_database()))")"
if [ "$(hosted -Atc "select to_regclass('public.paper_rules') is not null")" = "t" ]; then
    echo "Hosted: $(hosted -Atc "$counts")"
else
    echo "Hosted: empty"
fi
live="select count(*) from ingest_runs where command = 'timed alerts' and summary = 'live'"
if [ "$(hosted -Atc "select to_regclass('public.ingest_runs') is not null")" = "t" ] &&
    [ "$(hosted -Atc "$live")" != "0" ] && [ "${1:-}" != "--replace-live" ]; then
    echo "The hosted copy sends the alerts and holds the newest paper trading rules."
    echo "Copying would replace them. Nothing changed. To do it anyway, add --replace-live."
    exit 1
fi
# Imported Coinbase trades (spec section 37) are normally only on the hosted copy.
if [ "$(hosted -Atc "select to_regclass('public.coinbase_moves') is not null")" = "t" ] &&
    [ "$(hosted -Atc "select count(*) from coinbase_moves")" != "0" ] &&
    [ "${1:-}" != "--replace-live" ]; then
    echo "The hosted copy holds your imported Coinbase trades, which copying would replace."
    echo "Nothing changed. To do it anyway, add --replace-live."
    exit 1
fi
printf "Replace the hosted data with the local data? Type yes: "
read -r answer
if [ "$answer" != "yes" ]; then
    echo "Nothing changed."
    exit 1
fi

# One transaction: if anything fails, the hosted database stays as it was.
docker compose exec -T -e HOSTED_URL db sh -c '
    set -e
    pg_dump -U "$POSTGRES_USER" --schema=public --clean --if-exists --no-owner --no-acl \
        "$POSTGRES_DB" >/tmp/fxlens.sql
    # Keep the public schema itself: the hosting company sets its permissions.
    grep -vE "^(DROP|CREATE) SCHEMA |^COMMENT ON SCHEMA " /tmp/fxlens.sql |
        psql "$HOSTED_URL" -q -v ON_ERROR_STOP=1 --single-transaction >/dev/null
    rm /tmp/fxlens.sql'
echo "Copied. Hosted: $(hosted -Atc "$counts")"
