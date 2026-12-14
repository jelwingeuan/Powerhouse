# Copies the skills the gates and posture run into the data dir (Windows). install.ps1 and
# ph install run it on every install, after the venv is in place.
# PH_SKILLS_DIR, if set, is where the skills are copied from (default: the console user's
# ~\.agents\skills).
$ErrorActionPreference = 'Stop'
$data = Join-Path $env:ProgramData 'Powerhouse'
function Check($what) { if ($LASTEXITCODE) { throw "$what failed with exit code $LASTEXITCODE" } }

# The core reads them only from $data\skills. The console user's, not this elevated shell's,
# which may be another account.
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
