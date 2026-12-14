#!/bin/sh
# Builds the Mac DMGs, one per architecture, ad hoc signed. phd and ph go in as sidecars;
# the tracked core, the Mac setup scripts and a pinned uv go in as the app's bundle, which
# ph install reads. Needs the Rust targets below and app/node_modules (npm ci in app/).
#   sh scripts/package-mac.sh
# The DMGs land in app/src-tauri/target/<triple>/release/bundle/dmg/.
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
tauri="$repo/app/src-tauri"
cache="$repo/build/uv"

# No local paths in the binaries: remap the build machine's paths. CARGO_ENCODED_RUSTFLAGS
# (flags split by 0x1f), since the repo path may hold a space; an existing value is kept.
us=$(printf '\037')
remap="--remap-path-prefix=$HOME/.cargo/registry/src=/cargo/registry/src$us--remap-path-prefix=$HOME/.cargo/git/checkouts=/cargo/git$us--remap-path-prefix=$HOME/.rustup=/rustup$us--remap-path-prefix=$repo=/build"
CARGO_ENCODED_RUSTFLAGS="${CARGO_ENCODED_RUSTFLAGS:+$CARGO_ENCODED_RUSTFLAGS$us}$remap"
export CARGO_ENCODED_RUSTFLAGS

# uv, pinned to a release and to the sha256 GitHub publishes for each asset.
uv_version=0.13.15
uv_sha256() {
  case $1 in
    aarch64-apple-darwin) echo fd5de59c5e2bb987ee79ecfc4176973a0ad0befa8a8833e2dbf09a17678a6c21 ;;
    x86_64-apple-darwin) echo 75e3ab5a3697d6dcc63c1a164d22e1737b7f3d14f81ee0a139eae6727f95def5 ;;
  esac
}

for triple in aarch64-apple-darwin x86_64-apple-darwin; do
  (cd "$repo/phd" && cargo build --release --locked --target "$triple")
  mkdir -p "$tauri/binaries"
  for b in phd ph; do
    cp "$repo/phd/target/$triple/release/$b" "$tauri/binaries/$b-$triple"
  done

  archive="$cache/uv-$uv_version-$triple.tar.gz"
  if [ ! -f "$archive" ]; then
    mkdir -p "$cache"
    curl --fail --location --silent --show-error -o "$archive.part" \
      "https://github.com/astral-sh/uv/releases/download/$uv_version/uv-$triple.tar.gz"
    mv "$archive.part" "$archive"
  fi
  if ! echo "$(uv_sha256 "$triple")  $archive" | shasum -a 256 -c - >/dev/null; then
    rm -f "$archive"
    echo "uv checksum mismatch for $triple: the download was removed, nothing built" >&2
    exit 1
  fi

  # Laid out like the repo, so install.sh finds the core and the plist beside it. Tracked
  # files only: no caches, no venv.
  bundle="$tauri/bundle"
  rm -rf "$bundle"
  mkdir -p "$bundle"
  (cd "$repo" && git ls-files -z core/src core/pyproject.toml core/uv.lock core/.python-version \
    ci/install.sh ci/uninstall.sh ci/skills.sh ci/com.powerhouse.phd.plist |
    tar -cf - --null -T -) | tar -xf - -C "$bundle"
  unpacked=$(mktemp -d)
  tar -xzf "$archive" -C "$unpacked"
  uv=$(find "$unpacked" -type f -name uv | head -n 1)
  [ -n "$uv" ] || { echo "no uv in $archive" >&2; exit 1; }
  install -m 755 "$uv" "$bundle/uv"
  rm -rf "$unpacked"

  (cd "$repo/app" && npm run tauri build -- --target "$triple" --config src-tauri/installer.conf.json)
done
echo "DMGs in $tauri/target/<triple>/release/bundle/dmg/"
