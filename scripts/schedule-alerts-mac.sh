#!/bin/bash
# macOS version of schedule-alerts.ps1. Installs a launchd agent that runs
# scripts/run-alerts.sh when you log in, restarts it if it stops, and starts it now.
#
#   ./scripts/schedule-alerts-mac.sh            # from the repo root
#   ./scripts/schedule-alerts-mac.sh --remove   # stop it and remove the agent
#
# Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env first, and check them with
# `fxlens alerts test`. Alerts only go out while the Mac is on, awake and logged in.
# Keep the repo outside iCloud folders such as Documents (see README).

set -eu

label="io.github.eddchi.fx-event-lens.alerts"
plist="$HOME/Library/LaunchAgents/$label.plist"
domain="gui/$(id -u)"
repo="$(cd "$(dirname "$0")/.." && pwd)"

stop_agent() {
    if launchctl print "$domain/$label" >/dev/null 2>&1; then
        launchctl bootout "$domain/$label"
        sleep 1  # bootout finishes in the background; bootstrap straight after can fail
    fi
}

if [ "${1:-}" = "--remove" ]; then
    stop_agent
    rm -f "$plist"
    echo "Stopped and removed $label."
    exit 0
fi
if [ $# -ne 0 ]; then
    echo "Usage: $0 [--remove]"
    exit 2
fi

case "$repo" in
    *"&"* | *"<"* | *">"*)
        echo "The repo path contains & < or >, which the plist cannot hold: $repo"
        exit 2
        ;;
esac

mkdir -p "$HOME/Library/LaunchAgents"
# KeepAlive restarts it if it stops; ThrottleInterval waits 60 s between restarts, so
# a setup problem (for example a missing key) does not restart it every few seconds.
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
        <string>$repo/scripts/run-alerts.sh</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>ThrottleInterval</key>
    <integer>60</integer>
</dict>
</plist>
PLIST
plutil -lint "$plist" >/dev/null

stop_agent  # replaces an older copy, if there is one
launchctl bootstrap "$domain" "$plist"

echo "Installed $label to start at log in, and started it now."
echo "Log: $repo/data/logs"
