#!/bin/bash
# Restores a backup of the hosted database (docs/hosting.md). From the repo root, with the
# local database running (docker compose up -d --wait):
#   ./scripts/restore-backup.sh FILE                # into a separate local database, to look at
#   ./scripts/restore-backup.sh FILE --to-hosted    # over the hosted database
#
# FILE is the .sql.gz.gpg from the zip that GitHub downloads. It asks for the passphrase.
# The first form only touches the local database fxlens_restored, never your own data. The
# second reads HOSTED_DATABASE_URL from .env, replaces everything there and asks first.
#
# Written for the /bin/bash 3.2 that ships with macOS.

set -euo pipefail

usage="Usage: ./scripts/restore-backup.sh FILE [--to-hosted]"
file="${1:?$usage}"
target="${2:-local}"
if [ ! -f "$file" ]; then
    echo "There is no file $file."
    exit 2
fi
file="$(cd "$(dirname "$file")" && pwd)/$(basename "$file")"
cd "$(dirname "$0")/.."

export TARGET_URL=""
case "$target" in
local) ;;
--to-hosted)
    url="$(sed -n 's/^HOSTED_DATABASE_URL=//p' .env | tail -n 1 | tr -d "\"'\r")"
    if [ -z "$url" ]; then
        echo "HOSTED_DATABASE_URL is not set in .env. See docs/hosting.md."
        exit 2
    fi
    # A restore needs one steady session, so it uses the pooler's session mode (port 5432).
    url="${url/:6543\//:5432/}"
    TARGET_URL="${url/postgresql+psycopg:/postgresql:}"
    printf "Replace everything in the hosted database with this backup? Type yes: "
    read -r answer
    if [ "$answer" != "yes" ]; then
        echo "Nothing changed."
        exit 1
    fi
    ;;
*)
    echo "$usage"
    exit 2
    ;;
esac

printf "Passphrase: "
read -rs BACKUP_PASSPHRASE
echo
export BACKUP_PASSPHRASE

# All of it runs inside the db container, which has gpg and the PostgreSQL tools. The secrets
# go in through the environment, so they are not in the process list.
docker compose exec -T -e BACKUP_PASSPHRASE -e TARGET_URL db bash -c '
    set -euo pipefail
    tmp="$(mktemp -d)"
    trap "rm -rf $tmp" EXIT
    cat >"$tmp/backup.gpg"
    printf %s "$BACKUP_PASSPHRASE" | gpg --batch --quiet --pinentry-mode loopback \
        --passphrase-fd 0 --decrypt "$tmp/backup.gpg" | gunzip >"$tmp/dump.sql" || {
        echo "Could not open the backup: wrong passphrase or damaged file. Nothing changed."
        exit 1
    }
    if [ -z "$TARGET_URL" ]; then
        PGOPTIONS="-c client_min_messages=warning" dropdb -U "$POSTGRES_USER" --if-exists --force fxlens_restored
        createdb -U "$POSTGRES_USER" fxlens_restored
        db() { psql -U "$POSTGRES_USER" -d fxlens_restored -X -q -v ON_ERROR_STOP=1 "$@"; }
    else
        db() { psql "$TARGET_URL" -X -q -v ON_ERROR_STOP=1 "$@"; }
    fi
    # One transaction: if anything fails, the database stays as it was.
    {
        echo "set client_min_messages = warning;"
        echo "do \$\$ declare t text; begin
            for t in select tablename from pg_tables where schemaname = '\''public'\'' loop
                execute format('\''drop table public.%I cascade'\'', t);
            end loop; end \$\$;"
        cat "$tmp/dump.sql"
    } | db --single-transaction >/dev/null
    db -At -c "select '\''Restored: '\'' || (select count(*) from public.event_occurrences)
        || '\'' releases, '\'' || (select count(*) from public.candles) || '\'' candles, '\''
        || (select count(*) from public.paper_rules) || '\'' paper rules, last update '\''
        || coalesce((select max(finished_at)::text from public.ingest_runs), '\''unknown'\'')"
' <"$file"
if [ "$target" = "local" ]; then
    echo "It is in the local database fxlens_restored. Your own data was not touched."
fi
