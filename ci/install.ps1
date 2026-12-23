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
$env:UV_HTTP_TIMEOUT = '300'  # uv's 30 s gives up on a slow line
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

# plans.yaml, watchlist.yaml and rules.yaml are the owner's: the user who ran this edits them without an
# elevated editor, and the service only reads them. As ph install does: a link or a folder
# is left as it is.
$headers = @{
    'plans.yaml'     = "# Your plans. The app changes this file only when you save a plan there. A YAML list, one plan a line:`n# - {id: P-1, symbol: TICKER, entry: [LOW, HIGH], stop: STOP}`n# Optional: side, target, invalidation, expiry_day, thesis, setup, skill."
    'watchlist.yaml' = "# Your watchlist. Powerhouse reads this file and never writes it. A YAML list of tickers:`n# - TICKER"
    'rules.yaml'     = "# Your rules. The app changes this file only when you save Settings. One name and value a line:`n# account_size: DOLLARS`n# risk_pct: PERCENT"
}
foreach ($f in $headers.Keys) {
    $p = "$data\$f"
    $item = Get-Item -LiteralPath $p -Force -ErrorAction SilentlyContinue
    if (-not $item) {
        Set-Content -LiteralPath $p $headers[$f] -Encoding ascii -ErrorAction Continue
        if (-not $?) { "warning: cannot create $p"; continue }
    }
    elseif ($item.LinkType -or $item.PSIsContainer) { "warning: $p is not a plain file, left as it is"; continue }
    if (-not $env:USERNAME -or $env:USERNAME.EndsWith('$')) { "warning: the installing user is unknown, $f stays admin-only"; continue }
    icacls $p /setowner '*S-1-5-32-544' /L | Out-Null
    icacls $p /inheritance:r /grant:r '*S-1-5-32-544:F' '*S-1-5-18:F' 'NT SERVICE\Powerhouse:RX' '*S-1-5-32-545:RX' "$env:USERDOMAIN\${env:USERNAME}:M" /L | Out-Null
    if ($LASTEXITCODE) { "warning: cannot hand $f to $env:USERNAME (icacls exit code $LASTEXITCODE)" }
}
"Powerhouse service installed and started, logs in $data\logs"
