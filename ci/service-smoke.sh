#!/bin/sh
# CI (Mac): install the LaunchDaemon for real, kill -9 the core, check that phd starts a new
# one, stop the service, check the core stopped cleanly, then uninstall.  sudo sh ci/service-smoke.sh
set -eu
ci=$(cd "$(dirname "$0")" && pwd)
data="/Library/Application Support/Powerhouse"
hb="$data/state/core.heartbeat"

fail() {
  echo "FAIL: $*"
  tail -n 50 "$data/logs/phd.log" "$data/logs/core.log" || true
  exit 1
}

# Prints the heartbeat's PID once it is a live process other than $2. Waits up to $1 s.
new_core() {
  for _ in $(seq "$1"); do
    pid=$(sed -n 's/.*"pid": *\([0-9]*\).*/\1/p' "$hb" 2>/dev/null || true)
    if [ -n "$pid" ] && [ "$pid" != "$2" ] && kill -0 "$pid" 2>/dev/null; then
      echo "$pid"
      return 0
    fi
    sleep 1
  done
  return 1
}

trap 'sh "$ci/uninstall.sh"' EXIT
PH_FEEDS=none sh "$ci/install.sh"

first=$(new_core 120 none) || fail "no core heartbeat within 120 s"
echo "core $first heartbeats, kill -9"
kill -9 "$first"
second=$(new_core 15 "$first") || fail "no new core heartbeat within 15 s"
echo "phd started core $second"
count=$(pgrep -f -- '-m powerhouse run' | wc -l | tr -d ' ')
[ "$count" -eq 1 ] || fail "expected 1 core process, found $count"

launchctl bootout system/com.powerhouse.phd
for _ in $(seq 15); do
  pgrep -f -- '-m powerhouse run' >/dev/null || break
  sleep 1
done
grep -q "clean stop" "$data/logs/core.log" || fail "no clean stop in core.log"
echo "service smoke passed"
