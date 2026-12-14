# Installs phd as the Powerhouse Windows Service. From an elevated PowerShell in a repo
# checkout, after `cargo build --release` in phd\:  .\ci\install.ps1
# It also runs from the app's bundle, which is laid out like the repo: ph install runs it
# for a first install, with PH_BIN_DIR (the folder with phd.exe and ph.exe) and PH_UV (the
# bundled uv.exe).
# PH_FEEDS, if set, is passed to the service (CI uses PH_FEEDS=none).
# PH_SKILLS_DIR, if set, is where the skills are copied from (default: the console user's
# ~\.agents\skills).
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot
$bins = if ($env:PH_BIN_DIR) { $env:PH_BIN_DIR } else { "$repo\phd\target\release" }
$uv = if ($env:PH_UV) { $env:PH_UV } else { 'uv' }
$data = Join-Path $env:ProgramData 'Powerhouse'
function Check($what) { if ($LASTEXITCODE) { throw "$what failed with exit code $LASTEXITCODE" } }

New-Item -ItemType Directory -Force "$data\bin", "$data\logs", "$data\work", "$data\brain", "$data\state" | Out-Null

# Python and the venv live under the data dir, where NT SERVICE\Powerhouse can read them,
# and the core is copied in (no editable link), so the service runs without the repo.
$env:UV_PYTHON_INSTALL_DIR = "$data\python"
$env:UV_PROJECT_ENVIRONMENT = "$data\venv"
$env:UV_PYTHON_PREFERENCE = 'only-managed'
# Copy wheels into the service venv so the files inherit permissions there instead of
# sharing NTFS permissions with hardlinks to the installing user's temporary cache.
# ph install skips its sync while core.hash matches the bundled core; this sync may put in
# another core.
Remove-Item "$data\core.hash" -ErrorAction SilentlyContinue
& $uv sync --frozen --no-editable --no-dev --no-cache --link-mode copy --reinstall --compile-bytecode --directory "$repo\core"; Check 'uv sync'

# The skills the gates and posture run, re-copied on every install.
& "$PSScriptRoot\skills.ps1"

Copy-Item "$bins\phd.exe", "$bins\ph.exe" "$data\bin" -Force
sc.exe create Powerhouse binPath= "$data\bin\phd.exe service" obj= 'NT SERVICE\Powerhouse' start= delayed-auto; Check 'sc.exe create'
sc.exe failure Powerhouse reset= 86400 actions= restart/5000/restart/5000/restart/60000; Check 'sc.exe failure'
if ($env:PH_FEEDS) {
    Set-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Services\Powerhouse' Environment ([string[]]"PH_FEEDS=$env:PH_FEEDS") -Type MultiString
}

# Only the service, SYSTEM and Administrators may change the data dir; users may read it.
icacls $data /inheritance:r /grant:r '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-18:(OI)(CI)F' 'NT SERVICE\Powerhouse:(OI)(CI)M' '*S-1-5-32-545:(OI)(CI)RX' | Out-Null; Check 'icacls'
# These trees were created before the data ACL was set, so grant the service account access
# to the existing files as well as future children.
foreach ($dir in 'bin', 'python', 'venv') {
    icacls "$data\$dir" /grant 'NT SERVICE\Powerhouse:(OI)(CI)RX' /T /C | Out-Null; Check "icacls $dir"
}
foreach ($dir in 'work', 'brain', 'state') {
    icacls "$data\$dir" /grant 'NT SERVICE\Powerhouse:(OI)(CI)M' /T /C | Out-Null; Check "icacls $dir"
}
icacls "$data\logs" /inheritance:r /grant:r '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-18:(OI)(CI)F' 'NT SERVICE\Powerhouse:(OI)(CI)M' '*S-1-5-32-545:(OI)(CI)RX' /T /C | Out-Null; Check 'icacls logs'
sc.exe start Powerhouse | Out-Null; Check 'sc.exe start'
"Powerhouse service installed and started, logs in $data\logs"
