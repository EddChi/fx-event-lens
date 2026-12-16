#!/bin/bash
# macOS version of run-update.ps1. Runs `fxlens update` once and appends the output to
# data/logs/update-YYYY-MM.log. launchd runs this (see schedule-update-mac.sh). By hand:
#   ./scripts/run-update.sh   # from the repo root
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
log="$log_dir/update-$(date +%Y-%m).log"

# A subshell, so its exit codes come back here and the summary line below still prints.
(
    echo
    echo "==== $(date '+%Y-%m-%d %H:%M:%S') ===="

    fxlens="$repo/backend/.venv/bin/fxlens"
    if [ ! -x "$fxlens" ]; then
        echo "fxlens not found at $fxlens. Set up backend/.venv first (see README)."
        exit 2
    fi

    cd "$repo" || exit 2
    # After a wake from sleep Docker Desktop may still be starting. Open it if needed,
    # then try `docker compose up` for up to 5 minutes.
    if ! docker info >/dev/null 2>&1; then
        open -a Docker 2>/dev/null || echo "Could not open Docker Desktop."
    fi
    try=1
    until docker compose up -d --wait; do
        if [ "$try" -ge 10 ]; then
            echo "docker compose failed 10 times. Is Docker Desktop installed and running?"
            exit 3
        fi
        echo "docker compose failed, try $try of 10. Waiting 30s."
        sleep 30
        try=$((try + 1))
    done

    cd "$repo/backend" || exit 2
    "$fxlens" update
    code=$?
    echo "fxlens update finished with exit code $code"
    exit "$code"
) >>"$log" 2>&1
code=$?
echo "fxlens update finished with exit code $code. Log: $log"
exit "$code"
