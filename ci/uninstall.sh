#!/bin/sh
# Removes the phd LaunchDaemon, its binaries and the Python env (Mac). Keeps the data:
# tape, state, logs and MODE.  sudo sh ci/uninstall.sh
set -u
data="/Library/Application Support/Powerhouse"
plist=/Library/LaunchDaemons/com.powerhouse.phd.plist

launchctl bootout system/com.powerhouse.phd 2>/dev/null || true
rm -f "$plist"
rm -rf "$data/bin" "$data/venv" "$data/python"
echo "phd removed, data kept in $data"
