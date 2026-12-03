# Installs phd as the Powerhouse Windows Service. From an elevated PowerShell in a repo
# checkout, after `cargo build --release` in phd\:  .\ci\install.ps1
# PH_FEEDS, if set, is passed to the service (CI uses PH_FEEDS=none).
# PH_SKILLS_DIR, if set, is where the skills are copied from (default: the console user's
# ~\.agents\skills).
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot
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
uv sync --frozen --no-editable --no-dev --no-cache --link-mode copy --reinstall --compile-bytecode --directory "$repo\core"; Check 'uv sync'

# The skills the gates and posture run, re-copied on every install; the core reads them only
# from $data\skills. The console user's, not this elevated shell's, which may be another account.
$skills = $env:PH_SKILLS_DIR
if (-not $skills) {
    try {
        $user = [Security.Principal.NTAccount](Get-CimInstance Win32_ComputerSystem).UserName
        $sid = $user.Translate([Security.Principal.SecurityIdentifier]).Value
        $skills = Join-Path (Get-CimInstance Win32_UserProfile -Filter "SID='$sid'").LocalPath '.agents\skills'
    } catch { $skills = $null }  # nobody signed in at the console
}
if ($skills -and (Test-Path $skills)) {
    $names = & "$data\venv\Scripts\python.exe" -c 'from powerhouse.skills import SCRIPTS; print(*SCRIPTS)'; Check 'skill list'
    New-Item -ItemType Directory -Force "$data\skills" | Out-Null
    foreach ($name in $names -split ' ') {
        Remove-Item -Recurse -Force "$data\skills\$name" -ErrorAction SilentlyContinue
        if (Test-Path "$skills\$name") { Copy-Item -Recurse "$skills\$name" "$data\skills\$name" }
        else { Write-Warning "no $name in $skills" }
    }
} else {
    Write-Warning "no skills folder (set PH_SKILLS_DIR): gates and posture read 'skill not installed'"
}

Copy-Item "$repo\phd\target\release\phd.exe", "$repo\phd\target\release\ph.exe" "$data\bin" -Force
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
