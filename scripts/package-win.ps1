# Builds the Windows installer (NSIS, per machine). phd.exe and ph.exe go in as sidecars;
# the tracked core, the Windows setup scripts and a pinned uv.exe go in as the app's
# bundle, which ph install reads. Needs app\node_modules (npm ci in app\).
#   .\scripts\package-win.ps1
# The installer lands in app\src-tauri\target\x86_64-pc-windows-msvc\release\bundle\nsis\.
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot
$tauri = "$repo\app\src-tauri"
$triple = 'x86_64-pc-windows-msvc'
function Check($what) { if ($LASTEXITCODE) { throw "$what failed with exit code $LASTEXITCODE" } }

# No local paths in the binaries: remap the build machine's paths. CARGO_ENCODED_RUSTFLAGS
# (flags split by 0x1f), since a path may hold a space; an existing value is kept.
$us = [char]0x1f
$remap = @(
    "--remap-path-prefix=$env:USERPROFILE\.cargo\registry\src=/cargo/registry/src",
    "--remap-path-prefix=$env:USERPROFILE\.cargo\git\checkouts=/cargo/git",
    "--remap-path-prefix=$env:USERPROFILE\.rustup=/rustup",
    "--remap-path-prefix=$repo=/build"
) -join $us
$env:CARGO_ENCODED_RUSTFLAGS = if ($env:CARGO_ENCODED_RUSTFLAGS) { "$env:CARGO_ENCODED_RUSTFLAGS$us$remap" } else { $remap }

# uv, pinned to a release and to the sha256 GitHub publishes for the asset.
$uvVersion = '0.13.15'
$uvSha256 = 'acd56d3aa1f34368c52f7f5d3230abdf3e17f43247c396c0096821f5219b5c6c'

cargo build --release --locked --target $triple --manifest-path "$repo\phd\Cargo.toml"; Check 'cargo build'
New-Item -ItemType Directory -Force "$tauri\binaries" | Out-Null
foreach ($b in 'phd', 'ph') {
    Copy-Item "$repo\phd\target\$triple\release\$b.exe" "$tauri\binaries\$b-$triple.exe" -Force
}

$cache = "$repo\build\uv"
$archive = "$cache\uv-$uvVersion-$triple.zip"
if (-not (Test-Path $archive)) {
    New-Item -ItemType Directory -Force $cache | Out-Null
    Invoke-WebRequest "https://github.com/astral-sh/uv/releases/download/$uvVersion/uv-$triple.zip" -OutFile "$archive.part"
    Move-Item "$archive.part" $archive
}
if ((Get-FileHash $archive -Algorithm SHA256).Hash -ne $uvSha256) {
    Remove-Item $archive
    throw "uv checksum mismatch: the download was removed, nothing built"
}

# Laid out like the repo, so install.ps1 finds the core beside it. Tracked files only: no
# caches, no venv.
$bundle = "$tauri\bundle"
Remove-Item -Recurse -Force $bundle -ErrorAction SilentlyContinue
$files = git -C $repo ls-files core/src core/pyproject.toml core/uv.lock core/.python-version ci/install.ps1 ci/uninstall.ps1 ci/skills.ps1; Check 'git ls-files'
foreach ($f in $files) {
    $to = Join-Path $bundle $f
    New-Item -ItemType Directory -Force (Split-Path $to) | Out-Null
    Copy-Item (Join-Path $repo $f) $to
}
$unpacked = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid())
Expand-Archive $archive $unpacked
$uv = Get-ChildItem $unpacked -Recurse -Filter uv.exe | Select-Object -First 1
if (-not $uv) { throw "no uv.exe in $archive" }
Copy-Item $uv.FullName "$bundle\uv.exe"
Remove-Item -Recurse -Force $unpacked

# '--' quoted, so PowerShell passes it on to npm.
Push-Location "$repo\app"
try {
    npm run tauri build '--' --target $triple --config src-tauri/installer.conf.json; Check 'tauri build'
} finally {
    Pop-Location
}
"Installer in $tauri\target\$triple\release\bundle\nsis\"
