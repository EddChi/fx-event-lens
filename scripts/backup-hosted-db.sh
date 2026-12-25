#!/bin/bash
# Makes one encrypted backup of the hosted database and proves that it can be restored
# (docs/hosting.md, spec section 30). The "Update hosted data" workflow runs it.
#   ./scripts/backup-hosted-db.sh OUT.sql.gz.gpg
#
# DATABASE_URL        the database to back up, only read
# CHECK_DATABASE_URL  an empty scratch database for the test restore
# BACKUP_PASSPHRASE   encrypts the file. The repo is public, so anyone can download it.
#
# Needs pg_dump and psql at least as new as the hosted server, plus gpg.

set -euo pipefail

out="${1:?Usage: backup-hosted-db.sh OUT.sql.gz.gpg}"
: "${DATABASE_URL:?is not set}" "${CHECK_DATABASE_URL:?is not set}"
: "${BACKUP_PASSPHRASE:?is not set. See Backups in docs/hosting.md}"
if [ "${#BACKUP_PASSPHRASE}" -lt 32 ]; then
    echo "BACKUP_PASSPHRASE is too short to protect a public file: use at least 32 characters."
    exit 2
fi

# A dump needs one steady session, so it uses the pooler's session mode (port 5432).
url="${DATABASE_URL/:6543\//:5432/}"
url="${url/postgresql+psycopg:/postgresql:}"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

# Every table's name and exact row count.
counts="select format('select %L, count(*) from public.%I', tablename, tablename)
  from pg_tables where schemaname = 'public' order by tablename \\gexec"

# Count and dump from the same snapshot, so that the numbers must match exactly even if the
# alerts write something in between.
export DUMP_URL="$url" DUMP_FILE="$tmp/dump.sql"
psql "$url" -X -q -At -v ON_ERROR_STOP=1 -v before="$tmp/before" <<SQL
begin isolation level repeatable read read only;
select pg_export_snapshot() as snapshot \\gset
\\setenv DUMP_SNAPSHOT :snapshot
\\o :before
$counts
\\o
\\! pg_dump "\$DUMP_URL" --snapshot="\$DUMP_SNAPSHOT" --schema=public --no-owner --no-acl --file="\$DUMP_FILE"
commit;
SQL
if [[ "$(tail -n 5 "$DUMP_FILE")" != *"PostgreSQL database dump complete"* ]]; then
    echo "The dump did not finish."
    exit 1
fi

# Leave out what only some servers accept: the public schema already exists everywhere, and
# PostgreSQL 16 (docker-compose.yml) does not know the last two.
grep -vE '^(CREATE SCHEMA public;|COMMENT ON SCHEMA public |SET transaction_timeout |\\(un)?restrict )' \
    "$DUMP_FILE" | gzip -9 >"$tmp/dump.sql.gz"

printf '%s' "$BACKUP_PASSPHRASE" | gpg --batch --yes --quiet --pinentry-mode loopback \
    --passphrase-fd 0 --symmetric --cipher-algo AES256 --output "$out" "$tmp/dump.sql.gz"

# Test the finished file, not the dump it came from.
printf '%s' "$BACKUP_PASSPHRASE" | gpg --batch --quiet --pinentry-mode loopback \
    --passphrase-fd 0 --decrypt "$out" | gunzip |
    psql "$CHECK_DATABASE_URL" -X -q -v ON_ERROR_STOP=1 --single-transaction >/dev/null
psql "$CHECK_DATABASE_URL" -X -q -At -v ON_ERROR_STOP=1 <<<"$counts" >"$tmp/after"
if ! diff "$tmp/before" "$tmp/after"; then
    echo "The restored copy differs from the hosted database (< hosted, > restored)."
    exit 1
fi
if ! grep -qE '^event_occurrences\|[1-9]' "$tmp/after"; then
    echo "The backup holds no releases, so something is wrong with the hosted database."
    exit 1
fi
echo "Backed up and restored $(wc -l <"$tmp/after" | tr -d ' ') tables," \
    "$(awk -F'|' '{n += $2} END {print n}' "$tmp/after") rows, $(du -h "$out" | cut -f1) encrypted."
