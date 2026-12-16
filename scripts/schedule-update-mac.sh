#!/bin/bash
# macOS version of schedule-update.ps1. Installs a launchd agent that runs
# scripts/run-update.sh every day at 09:30, 16:00 and 21:30 (the Mac's local time).
#
#   ./scripts/schedule-update-mac.sh                     # from the repo root
#   ./scripts/schedule-update-mac.sh --times 08:00,18:00
#   ./scripts/schedule-update-mac.sh --remove
#
# If the Mac is asleep at a run time, launchd runs the job when it wakes, so the run
# is caught up rather than skipped. If the Mac is shut down, that run is skipped until
# the next time. Keep the repo outside iCloud folders such as Documents (see README).

set -eu

label="io.github.eddchi.fx-event-lens.update"
plist="$HOME/Library/LaunchAgents/$label.plist"
domain="gui/$(id -u)"
repo="$(cd "$(dirname "$0")/.." && pwd)"
times="09:30,16:00,21:30"

stop_agent() {
    if launchctl print "$domain/$label" >/dev/null 2>&1; then
        launchctl bootout "$domain/$label"
        sleep 1  # bootout finishes in the background; bootstrap straight after can fail
    fi
}

usage() {
    echo "Usage: $0 [--times HH:MM,HH:MM,...] [--remove]"
    exit 2
}

case "${1:-}" in
    --remove)
        [ $# -eq 1 ] || usage
        stop_agent
        rm -f "$plist"
        echo "Stopped and removed $label."
        exit 0
        ;;
    --times)
        [ $# -eq 2 ] || usage
        times="$2"
        ;;
    "") ;;
    *) usage ;;
esac

case "$repo" in
    *"&"* | *"<"* | *">"*)
        echo "The repo path contains & < or >, which the plist cannot hold: $repo"
        exit 2
        ;;
esac

# One <dict> per run time. Hours and minutes are checked so a typo fails here, not
# silently in launchd.
intervals=""
old_ifs="$IFS"
IFS=","
for t in $times; do
    case "$t" in
        [0-2][0-9]:[0-5][0-9]) ;;
        *) echo "Not a HH:MM time: $t"; exit 2 ;;
    esac
    hour=$((10#${t%%:*}))
    minute=$((10#${t##*:}))
    if [ "$hour" -gt 23 ]; then
        echo "Not a HH:MM time: $t"
        exit 2
    fi
    intervals="$intervals
        <dict>
            <key>Hour</key>
            <integer>$hour</integer>
            <key>Minute</key>
            <integer>$minute</integer>
        </dict>"
done
IFS="$old_ifs"

mkdir -p "$HOME/Library/LaunchAgents"
cat >"$plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$label</string>
    <key>ProgramArguments</key>
    <array>
        <string>/bin/bash</string>
        <string>$repo/scripts/run-update.sh</string>
    </array>
    <key>StartCalendarInterval</key>
    <array>$intervals
    </array>
</dict>
</plist>
PLIST
plutil -lint "$plist" >/dev/null

stop_agent  # replaces an older copy, if there is one
launchctl bootstrap "$domain" "$plist"

echo "Installed $label to run fxlens update daily at $times."
echo "Run it now with: launchctl kickstart $domain/$label"
echo "Log: $repo/data/logs"
