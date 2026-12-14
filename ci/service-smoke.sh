#!/bin/sh
# CI (Mac): install the LaunchDaemon for real, kill -9 the core, check that phd starts a new
# one as _powerhouse and that only root reaches phd's socket, set a secret and check the core
# gets it, no file holds it and only root can read the keychain item, rebuild phd and check
# the item still loads, upgrade with ph install and check the core comes back, remove the
# secret, stop the service, check the core stopped cleanly, then uninstall.
#   sudo sh ci/service-smoke.sh
set -eu
ci=$(cd "$(dirname "$0")" && pwd)
repo=$(dirname "$ci")
data="/Library/Application Support/Powerhouse"
hb="$data/state/core.heartbeat"
ph="$data/bin/ph"
keychain=/Library/Keychains/System.keychain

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

# How many lines of $1 core.log holds.
count() {
  n=$(grep -c -- "$1" "$data/logs/core.log" 2>/dev/null || true)
  echo "${n:-0}"
}

# Waits up to $1 s for core.log to hold more than $2 lines saying the core got PH_TEST_KEY.
loaded() {
  for _ in $(seq "$1"); do
    [ "$(count "secret PH_TEST_KEY present")" -gt "$2" ] && return 0
    sleep 1
  done
  return 1
}

# Prints PH_TEST_KEY's value as /usr/bin/security reads it, run through "$@" (none: as root).
item() {
  "$@" /usr/bin/security find-generic-password -s Powerhouse -a PH_TEST_KEY -w "$keychain"
}

# The user who ran sudo builds, so cargo keeps their toolchain and the target dir stays theirs.
as_user() {
  if [ -n "${SUDO_USER:-}" ]; then sudo -H -u "$SUDO_USER" env "PATH=$PATH" "$@"; else "$@"; fi
}

# A failed run leaves no PH_TEST_KEY in the System keychain (ph never prompts, so no hang).
trap '"$ph" secrets rm PH_TEST_KEY >/dev/null 2>&1 || true; sh "$ci/uninstall.sh"' EXIT
PH_FEEDS=none sh "$ci/install.sh"

first=$(new_core 120 none) || fail "no core heartbeat within 120 s"
echo "core $first heartbeats, kill -9"
kill -9 "$first"
second=$(new_core 15 "$first") || fail "no new core heartbeat within 15 s"
echo "phd started core $second"
cores=$(pgrep -f -- '-m powerhouse run' | wc -l | tr -d ' ')
[ "$cores" -eq 1 ] || fail "expected 1 core process, found $cores"
[ "$(ps -o uid= -p "$second" | tr -d ' ')" = "$(id -u _powerhouse)" ] ||
  fail "core $second does not run as _powerhouse"
if sudo -u nobody "$ph" secrets list 2>/dev/null; then fail "a non-admin reached phd"; fi
if [ -n "${SUDO_USER:-}" ] && sudo -u "$SUDO_USER" "$ph" secrets list 2>/dev/null; then
  fail "an admin without sudo reached phd"
fi

value="ph-smoke-$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
printf '%s\n' "$value" | "$ph" secrets set PH_TEST_KEY || fail "ph secrets set failed"
third=$(new_core 30 "$second") || fail "the core did not restart after ph secrets set"
loaded 30 0 || fail "core.log has no 'secret PH_TEST_KEY present'"
"$ph" secrets list | grep -qx PH_TEST_KEY || fail "ph secrets list has no PH_TEST_KEY"
set +e
grep -rqF -D skip -- "$value" "$data" /Library/LaunchDaemons/com.powerhouse.phd.plist
found=$?
set -e
[ "$found" -eq 1 ] || fail "the secret value is in a file under the data dir (grep exit $found)"
echo "core $third has PH_TEST_KEY, and no file holds its value"
# Any root process may read the item, whatever its signature; any other user may not.
[ "$(item 2>/dev/null)" = "$value" ] ||
  fail "root's /usr/bin/security cannot read PH_TEST_KEY: its ACL or partition list pins one app"
if item sudo -u nobody >/dev/null 2>&1; then
  fail "KEYCHAIN READABLE BY NON-ROOT: user nobody read PH_TEST_KEY"
fi
echo "root reads PH_TEST_KEY with another app, user nobody cannot"

# An upgrade: a rebuilt phd is a different binary with a different ad hoc signature.
before=$(count "secret PH_TEST_KEY present")
(cd "$repo/phd" && as_user cargo rustc --release --locked --bin phd -- -C metadata=smoke-rebuild)
if cmp -s "$data/bin/phd" "$repo/phd/target/release/phd"; then
  fail "the rebuild gave an identical phd"
fi
PH_FEEDS=none sh "$ci/install.sh"
fourth=$(new_core 120 "$third") || fail "no core heartbeat after the reinstall"
loaded 30 "$before" || fail "KEYCHAIN ACL LOST AFTER REBUILD: the rebuilt phd cannot read PH_TEST_KEY"
echo "the rebuilt phd still reads PH_TEST_KEY (core $fourth)"

# An upgrade through ph install, from a bundle made from this checkout the way the package
# script makes it. install.sh left no core.hash, so the first run syncs a new venv; the
# second keeps it.
bundle=$(mktemp -d)
mkdir "$bundle/core"
cp -R "$repo/core/src" "$repo/core/pyproject.toml" "$repo/core/uv.lock" \
  "$repo/core/.python-version" "$bundle/core/"
cp -R "$ci" "$bundle/ci"
cp "$(command -v uv)" "$bundle/uv"
before=$(count "secret PH_TEST_KEY present")
"$repo/phd/target/release/ph" install --bundle "$bundle" || fail "ph install failed"
fifth=$(new_core 30 "$fourth") || fail "no new core heartbeat after ph install"
loaded 30 "$before" || fail "the core lost PH_TEST_KEY after ph install"
out=$("$repo/phd/target/release/ph" install --bundle "$bundle") || fail "the second ph install failed"
echo "$out"
echo "$out" | grep -q "core is unchanged" || fail "the second ph install synced the venv again"
sixth=$(new_core 30 "$fifth") || fail "no new core heartbeat after the second ph install"
[ ! -e "$data/rollback" ] || fail "ph install left its rollback folder"
rm -rf "$bundle"
echo "ph install upgraded the service in place (core $sixth)"

"$ph" secrets rm PH_TEST_KEY || fail "ph secrets rm failed"
seventh=$(new_core 30 "$sixth") || fail "the core did not restart after ph secrets rm"
if "$ph" secrets list | grep -qx PH_TEST_KEY; then fail "PH_TEST_KEY is still listed"; fi
echo "PH_TEST_KEY removed, core $seventh runs without it"

stops=$(count "clean stop")
launchctl bootout system/com.powerhouse.phd
for _ in $(seq 15); do
  pgrep -f -- '-m powerhouse run' >/dev/null || break
  sleep 1
done
[ "$(count "clean stop")" -gt "$stops" ] || fail "no clean stop in core.log"
echo "service smoke passed"
