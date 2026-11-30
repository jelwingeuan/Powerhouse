# Installs phd as the Powerhouse Windows Service. From an elevated PowerShell in a repo
# checkout, after `cargo build --release` in phd\:  .\ci\install.ps1
# PH_FEEDS, if set, is passed to the service (CI uses PH_FEEDS=none).
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot
$data = Join-Path $env:ProgramData 'Powerhouse'
function Check($what) { if ($LASTEXITCODE) { throw "$what failed with exit code $LASTEXITCODE" } }

New-Item -ItemType Directory -Force "$data\bin", "$data\logs", "$data\work", "$data\brain" | Out-Null

# Python and the venv live under the data dir, where NT SERVICE\Powerhouse can read them,
# and the core is copied in (no editable link), so the service runs without the repo.
$env:UV_PYTHON_INSTALL_DIR = "$data\python"
$env:UV_PROJECT_ENVIRONMENT = "$data\venv"
$env:UV_PYTHON_PREFERENCE = 'only-managed'
uv sync --frozen --no-editable --no-dev --no-cache --compile-bytecode --directory "$repo\core"; Check 'uv sync'

Copy-Item "$repo\phd\target\release\phd.exe", "$repo\phd\target\release\ph.exe" "$data\bin" -Force
sc.exe create Powerhouse binPath= "$data\bin\phd.exe service" obj= 'NT SERVICE\Powerhouse' start= delayed-auto; Check 'sc.exe create'
sc.exe failure Powerhouse reset= 86400 actions= restart/5000/restart/5000/restart/60000; Check 'sc.exe failure'
if ($env:PH_FEEDS) {
    Set-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Services\Powerhouse' Environment ([string[]]"PH_FEEDS=$env:PH_FEEDS") -Type MultiString
}

# Only the service, SYSTEM and Administrators may change the data dir; users may read it.
icacls $data /inheritance:r /grant:r '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-18:(OI)(CI)F' 'NT SERVICE\Powerhouse:(OI)(CI)M' '*S-1-5-32-545:(OI)(CI)RX' | Out-Null; Check 'icacls'
sc.exe start Powerhouse | Out-Null; Check 'sc.exe start'
"Powerhouse service installed and started, logs in $data\logs"
