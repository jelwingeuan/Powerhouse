#!/bin/sh
# Installs phd as a LaunchDaemon (Mac). From a repo checkout, after
# `cargo build --release` in phd/:  sudo sh ci/install.sh
# PH_FEEDS, if set, is passed to the service (CI uses PH_FEEDS=none).
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
data="/Library/Application Support/Powerhouse"
plist=/Library/LaunchDaemons/com.powerhouse.phd.plist

launchctl bootout system/com.powerhouse.phd 2>/dev/null || true
mkdir -p "$data/bin" "$data/logs"

# Python and the venv live under the data dir, never in a user's home, and the core
# is copied in (no editable link), so the service runs without the repo. No uv cache:
# under sudo it would land in the invoking user's home, owned by root.
(cd "$repo/core" &&
  UV_PYTHON_INSTALL_DIR="$data/python" UV_PROJECT_ENVIRONMENT="$data/venv" \
  UV_PYTHON_PREFERENCE=only-managed uv sync --frozen --no-editable --no-dev --no-cache)

install -m 755 "$repo/phd/target/release/phd" "$repo/phd/target/release/ph" "$data/bin/"
install -m 644 "$repo/ci/com.powerhouse.phd.plist" "$plist"
if [ -n "${PH_FEEDS:-}" ]; then
  plutil -insert EnvironmentVariables -json "{\"PH_FEEDS\":\"$PH_FEEDS\"}" "$plist"
fi
launchctl bootstrap system "$plist"
echo "phd installed and started, logs in $data/logs"
