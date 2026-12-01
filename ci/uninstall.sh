#!/bin/sh
# Removes the phd LaunchDaemon, its binaries, the Python env and the _powerhouse user (Mac).
# Keeps the data: tape, state, logs, skills, MODE and the secrets in the System keychain.
#   sudo sh ci/uninstall.sh
set -u
data="/Library/Application Support/Powerhouse"
plist=/Library/LaunchDaemons/com.powerhouse.phd.plist

launchctl bootout system/com.powerhouse.phd 2>/dev/null || true
rm -f "$plist"
rm -rf "$data/bin" "$data/venv" "$data/python" "$data/run"
dscl . -delete /Users/_powerhouse 2>/dev/null || true
dscl . -delete /Groups/_powerhouse 2>/dev/null || true
echo "phd removed, data kept in $data"
