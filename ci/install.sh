#!/bin/sh
# Installs phd as a LaunchDaemon (Mac). From a repo checkout, after
# `cargo build --release` in phd/:  sudo sh ci/install.sh
# PH_FEEDS, if set, is passed to the service (CI uses PH_FEEDS=none).
# PH_SKILLS_DIR, if set, is where the skills are copied from (default: the console user's
# ~/.agents/skills).
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
data="/Library/Application Support/Powerhouse"
plist=/Library/LaunchDaemons/com.powerhouse.phd.plist
user=_powerhouse

launchctl bootout system/com.powerhouse.phd 2>/dev/null || true
mkdir -p "$data/bin" "$data/logs"

# The hidden user the core runs as: no shell, no home, and an ID that no user or group has,
# counted down from 499, since Apple adds its own system accounts upward through the 200s
# and 300s. phd stays root, only to reach the System keychain.
if ! dscl . -read "/Users/$user" >/dev/null 2>&1; then
  used=$( (dscl . -list /Users UniqueID; dscl . -list /Groups PrimaryGroupID) | awk '{print $2}')
  id=499
  while echo "$used" | grep -qx "$id"; do id=$((id - 1)); done
  [ "$id" -ge 400 ] || { echo "no free ID in 400-499 for $user"; exit 1; }
  dscl . -create "/Groups/$user" PrimaryGroupID "$id"
  dscl . -create "/Users/$user" UniqueID "$id"
  dscl . -create "/Users/$user" PrimaryGroupID "$id"
  dscl . -create "/Users/$user" UserShell /usr/bin/false
  dscl . -create "/Users/$user" NFSHomeDirectory /var/empty
  dscl . -create "/Users/$user" Password '*'
  dscl . -create "/Users/$user" IsHidden 1
fi

# The core writes only these. What in them isn't the core's yet (from M2, when it ran as
# root, or from an old _powerhouse ID) becomes its own, except a file with a second hard
# link: the core could have linked it to a root file.
for d in tape parquet state cache work brain runs; do
  mkdir -p "$data/$d"
  find "$data/$d" ! -user "$user" \( -type d -o -links 1 \) -exec chown -h "$user:$user" {} +
done
# logs/ stays root's and sticky: the core creates and rotates its core.log*, but can't
# replace phd.log, which root opens. A phd.log the core could have swapped for a link is
# replaced.
chown root:"$user" "$data/logs"
chmod 1775 "$data/logs"
chmod -a "$user allow search,add_file,delete_child" "$data/logs" 2>/dev/null || true
chmod +a "$user allow search,add_file,delete_child" "$data/logs"
find "$data/logs" -maxdepth 1 -type f -name 'core.log*' ! -user "$user" -links 1 \
  -exec chown "$user:$user" {} +
find "$data/logs" -maxdepth 1 -name phd.log \( -type l -o -links +1 -o ! -user 0 \) -exec rm -f {} +
# MODE and phd.log are group admin, so admins run ph mode without sudo. ph and the core
# write MODE in place: the data dir stays root's.
[ -e "$data/MODE" ] || printf RUN >"$data/MODE"
touch "$data/logs/phd.log"
chown "$user:admin" "$data/MODE"
chown root:admin "$data/logs/phd.log"
chmod 664 "$data/MODE" "$data/logs/phd.log"
# The app's API token: the core makes a new state/app.token (0640) at each start, and a new
# file takes its folder's group, so admins' apps can read it. Root sets only the folder's
# group (state/ sits in root's $data, so the core can't swap it) and never touches the file:
# chown, chmod and even install -S follow a link the core could plant there.
chgrp admin "$data/state"

# Python and the venv live under the data dir, never in a user's home, and the core
# is copied in (no editable link), so the service runs without the repo. No uv cache:
# under sudo it would land in the invoking user's home, owned by root.
(cd "$repo/core" &&
  UV_PYTHON_INSTALL_DIR="$data/python" UV_PROJECT_ENVIRONMENT="$data/venv" \
  UV_PYTHON_PREFERENCE=only-managed uv sync --frozen --no-editable --no-dev --no-cache --compile-bytecode)

# The skills the gates and posture run, re-copied on every install. The core reads them only
# from $data/skills, root's and read-only to it. Not root's ~: this runs under sudo.
src=${PH_SKILLS_DIR:-}
if [ -z "$src" ]; then
  home=$(dscl . -read "/Users/$(stat -f %Su /dev/console)" NFSHomeDirectory 2>/dev/null |
    sed 's/^NFSHomeDirectory: //')
  src=${home:+$home/.agents/skills}
fi
if [ -n "$src" ] && [ -d "$src" ]; then
  mkdir -p "$data/skills"
  names=$("$data/venv/bin/python" -c 'from powerhouse.skills import SCRIPTS; print(*SCRIPTS)')
  for s in $names; do
    rm -rf "$data/skills/$s"
    if [ -d "$src/$s" ]; then cp -R "$src/$s" "$data/skills/$s"
    else echo "warning: no $s in $src"; fi
  done
  chown -R root:wheel "$data/skills"
  chmod -R a+rX,go-w "$data/skills"
else
  echo "warning: no skills folder (set PH_SKILLS_DIR): gates and posture read 'skill not installed'"
fi

install -m 755 "$repo/phd/target/release/phd" "$repo/phd/target/release/ph" "$data/bin/"
install -m 644 "$repo/ci/com.powerhouse.phd.plist" "$plist"
if [ -n "${PH_FEEDS:-}" ]; then
  plutil -insert EnvironmentVariables -json "{\"PH_FEEDS\":\"$PH_FEEDS\"}" "$plist"
fi
launchctl bootstrap system "$plist"
echo "phd installed and started, logs in $data/logs"
