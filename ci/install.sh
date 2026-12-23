#!/bin/sh
# Installs phd as a LaunchDaemon (Mac). From a repo checkout, after
# `cargo build --release` in phd/:  sudo sh ci/install.sh
# It also runs from the app's bundle, which is laid out like the repo: ph install runs it
# for a first install, with PH_BIN_DIR (the folder with phd and ph) and PH_UV (the bundled uv).
# PH_FEEDS, if set, is passed to the service (CI uses PH_FEEDS=none).
# PH_SKILLS_DIR, if set, is where the skills are copied from (default: the console user's
# ~/.agents/skills).
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
bins=${PH_BIN_DIR:-$repo/phd/target/release}
uv=${PH_UV:-uv}
data="/Library/Application Support/Powerhouse"
plist=/Library/LaunchDaemons/com.powerhouse.phd.plist
user=_powerhouse

launchctl bootout system/com.powerhouse.phd 2>/dev/null || true
# bootout can return before launchd has let go of the job (phd gives the core up to 10 s),
# and a bootstrap before then fails with "5: Input/output error". Wait for it, as ph install does.
for _ in $(seq 30); do
  launchctl print system/com.powerhouse.phd >/dev/null 2>&1 || break
  sleep 1
done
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
# under sudo it would land in the invoking user's home, owned by root. ph install skips its
# sync while core.hash matches the bundled core; this sync may put in another core.
rm -f "$data/core.hash"
(cd "$repo/core" &&
  UV_PYTHON_INSTALL_DIR="$data/python" UV_PROJECT_ENVIRONMENT="$data/venv" \
  UV_PYTHON_PREFERENCE=only-managed UV_HTTP_TIMEOUT=300 "$uv" sync --frozen --no-editable --no-dev --no-cache --compile-bytecode)

# The skills the gates and posture run, re-copied on every install.
sh "$repo/ci/skills.sh"

install -m 755 "$bins/phd" "$bins/ph" "$data/bin/"
install -m 644 "$repo/ci/com.powerhouse.phd.plist" "$plist"
if [ -n "${PH_FEEDS:-}" ]; then
  plutil -insert EnvironmentVariables -json "{\"PH_FEEDS\":\"$PH_FEEDS\"}" "$plist"
fi
launchctl bootstrap system "$plist"

# plans.yaml, watchlist.yaml and rules.yaml are the owner's: 0664, group admin, owned by the console
# user (root when no one is logged in, as in CI), who edits them without sudo. The core only
# reads them.
# As ph install does: a link, a folder or a file with a second hard link is left as it is.
owner=$(stat -f %Su /dev/console 2>/dev/null || echo root)
for f in plans.yaml watchlist.yaml rules.yaml; do
  p="$data/$f"
  if [ -n "$(find "$data" -maxdepth 1 -name "$f" \( ! -type f -o -links +1 \))" ]; then
    echo "warning: $p is not a plain file, left as it is"
    continue
  fi
  if [ ! -e "$p" ] && ! case $f in
    plans.yaml) printf '%s\n' \
      '# Your plans. The app changes this file only when you save a plan there. A YAML list, one plan a line:' \
      '# - {id: P-1, symbol: TICKER, entry: [LOW, HIGH], stop: STOP}' \
      '# Optional: side, target, invalidation, expiry_day, thesis, setup, skill.' ;;
    rules.yaml) printf '%s\n' \
      '# Your rules. The app changes this file only when you save Settings. One name and value a line:' \
      '# account_size: DOLLARS' \
      '# risk_pct: PERCENT' ;;
    *) printf '%s\n' \
      '# Your watchlist. Powerhouse reads this file and never writes it. A YAML list of tickers:' \
      '# - TICKER' ;;
    esac >"$p" 2>/dev/null; then
    echo "warning: cannot create $p"
    continue
  fi
  chown -h "$owner:admin" "$p" && chmod 664 "$p" || echo "warning: cannot hand $p to $owner"
done
echo "phd installed and started, logs in $data/logs"
