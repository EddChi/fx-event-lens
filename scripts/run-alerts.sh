#!/bin/bash
# macOS version of run-alerts.ps1. Starts `fxlens alerts watch`, which checks every
# minute and sends a Telegram message about 15 minutes before each high-impact USD or
# GBP release. Output is appended to data/logs/alerts-YYYY-MM.log.
# launchd starts this at log in (see schedule-alerts-mac.sh). By hand:
#   ./scripts/run-alerts.sh   # from the repo root, Ctrl+C to stop
#
# Written for the /bin/bash 3.2 that ships with macOS.

set -u

repo="$(cd "$(dirname "$0")/.." && pwd)"

# launchd starts jobs with a minimal PATH. Add the places Docker Desktop and Homebrew
# put the docker command.
export PATH="$HOME/.docker/bin:/usr/local/bin:/opt/homebrew/bin:/Applications/Docker.app/Contents/Resources/bin:$PATH"
export PYTHONUNBUFFERED=1
export PYTHONIOENCODING=utf-8

log_dir="$repo/data/logs"
mkdir -p "$log_dir"
exec >>"$log_dir/alerts-$(date +%Y-%m).log" 2>&1

echo
echo "==== $(date '+%Y-%m-%d %H:%M:%S') ===="

fxlens="$repo/backend/.venv/bin/fxlens"
if [ ! -x "$fxlens" ]; then
    echo "fxlens not found at $fxlens. Set up backend/.venv first (see README)."
    exit 2
fi

cd "$repo" || exit 2
# At log in Docker Desktop may not be running yet. Open it once, then try
# `docker compose up` for up to 10 minutes.
if ! docker info >/dev/null 2>&1; then
    open -a Docker 2>/dev/null || echo "Could not open Docker Desktop."
fi
try=1
while [ "$try" -le 20 ]; do
    if docker compose up -d --wait; then
        break
    fi
    echo "docker compose failed, try $try of 20. Waiting 30s."
    sleep 30
    try=$((try + 1))
done

# Even if the database is not up yet, start watching: each check retries.
# caffeinate -i stops the Mac idle sleeping while this runs, on battery too. Closing
# the lid still puts it to sleep, and no alerts go out while it sleeps.
cd "$repo/backend" || exit 2
caffeinate -i "$fxlens" alerts watch
code=$?
echo "fxlens alerts watch stopped with exit code $code"
exit "$code"
