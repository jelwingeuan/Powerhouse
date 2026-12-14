#!/bin/sh
# Copies the skills the gates and posture run into the data dir (Mac). install.sh and
# ph install run it on every install, after the venv is in place.
# PH_SKILLS_DIR, if set, is where the skills are copied from (default: the console user's
# ~/.agents/skills).
set -eu
data="/Library/Application Support/Powerhouse"

# The core reads them only from $data/skills, root's and read-only to it. Not root's ~:
# this runs under sudo.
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
