#!/bin/bash
# Checks the hosted copy (docs/hosting.md) from the outside: the API works with the key, and
# neither address shows anything without a sign-in or key. The deploy job runs it. By hand:
#   API_ORIGIN=https://... SITE_URL=https://... FXLENS_API_KEY=... ./scripts/check-hosted.sh
#
# SITE_URL may be empty on the very first deploy, before the address is known.

set -uo pipefail

: "${API_ORIGIN:?is not set}" "${FXLENS_API_KEY:?is not set}"
failed=0

status() { curl -s -o /dev/null -m 60 -w '%{http_code}' "$@"; }

# check NAME ACTUAL ALLOWED...
check() {
    name="$1" actual="$2"
    shift 2
    for allowed in "$@"; do
        if [ "$actual" = "$allowed" ]; then
            echo "ok      $name ($actual)"
            return
        fi
    done
    echo "FAILED  $name: got $actual, expected $*"
    failed=1
}

# /api/health answers 503 when the API runs but cannot reach the database. The key is read
# from stdin so that it is not in the process list.
check "API with the key" \
    "$(printf 'header = "x-fxlens-key: %s"\n' "$FXLENS_API_KEY" | status -K - "$API_ORIGIN/api/health")" 200
check "API without the key is refused" "$(status "$API_ORIGIN/api/health")" 401

if [ -n "${SITE_URL:-}" ]; then
    # 302 is Cloudflare Access sending a visitor to sign in, 403 is the Worker refusing.
    check "site without a sign-in" "$(status "$SITE_URL/")" 302 403
    check "site API without a sign-in" "$(status "$SITE_URL/api/health")" 302 403
else
    echo "skipped the site: SITE_URL is not set"
fi
exit "$failed"
