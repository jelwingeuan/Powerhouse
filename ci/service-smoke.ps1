# CI (Windows): install the service for real, taskkill /F the core, check that phd starts a
# new one and that only Administrators and SYSTEM may open its pipe, set a secret and check
# the core gets it, that no file holds it and that only the service SID and Administrators
# may open secrets\, remove it, upgrade with ph install and check the core comes back, stop
# the service, check the core stopped cleanly and the SCM recovery actions, then uninstall.
# From an elevated PowerShell:  .\ci\service-smoke.ps1
$ErrorActionPreference = 'Stop'
$data = Join-Path $env:ProgramData 'Powerhouse'
$hb = Join-Path $data 'state\core.heartbeat'
$ph = Join-Path $data 'bin\ph.exe'

function Fail($msg) {
    Write-Host 'Powerhouse service status:'
    sc.exe queryex Powerhouse 2>&1 | ForEach-Object { Write-Host $_ }
    Write-Host 'Recent Service Control Manager events:'
    $events = @(Get-WinEvent -FilterHashtable @{
        LogName = 'System'
        ProviderName = 'Service Control Manager'
        StartTime = $started
    } -MaxEvents 100 -ErrorAction SilentlyContinue |
        Where-Object { $_.Message -like '*Powerhouse*' } |
        Select-Object -First 10)
    if ($events) {
        $events | Format-List TimeCreated, Id, LevelDisplayName, Message | Out-String -Stream |
            ForEach-Object { Write-Host $_ }
    } else {
        Write-Host 'no matching Service Control Manager events'
    }
    Get-Content "$data\logs\phd.log", "$data\logs\core.log" -Tail 50 -ErrorAction SilentlyContinue |
        ForEach-Object { Write-Host $_ }
    throw "FAIL: $msg"
}

# The heartbeat's PID once it is a live process other than $old. Waits up to $seconds.
function New-Core($seconds, $old) {
    for ($i = 0; $i -lt $seconds; $i++) {
        $p = $null
        try { $p = (Get-Content $hb -Raw | ConvertFrom-Json).pid } catch {}
        if ($p -and $p -ne $old -and (Get-Process -Id $p -ErrorAction SilentlyContinue)) { return $p }
        Start-Sleep 1
    }
    Fail "no new core heartbeat within $seconds s"
}

# How many lines of core.log hold $text.
function Get-LogCount($text) {
    @(Select-String -Path "$data\logs\core.log" -SimpleMatch $text -ErrorAction SilentlyContinue).Count
}

# Only the service SID and Administrators hold an ACE on $path.
function Assert-SecretAcl($path) {
    $acl = icacls $path | Out-String
    $aces = [regex]::Matches($acl, ':\(').Count
    if ($aces -ne 2 -or $acl -notmatch 'NT SERVICE\\Powerhouse:' -or $acl -notmatch 'BUILTIN\\Administrators:') {
        Fail "unexpected ACL on ${path}: $acl"
    }
}

$env:PH_FEEDS = 'none'
$started = Get-Date
try {
    & "$PSScriptRoot\install.ps1"
    $first = New-Core 120 0
    "core $first heartbeats, taskkill /F"
    taskkill /F /PID $first | Out-Null
    $second = New-Core 15 $first
    "phd started core $second"

    # The venv python.exe is a launcher whose child is the real interpreter, so count
    # only cores whose parent is not itself a core.
    $cores = @(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*-m powerhouse run*' })
    $top = @($cores | Where-Object { $cores.ProcessId -notcontains $_.ParentProcessId })
    if ($top.Count -ne 1) { Fail "expected 1 core process, found $($top.Count)" }

    # Reading the DACL opens the pipe once; phd answers that empty request with an error.
    $pipe = [System.IO.DirectoryInfo]::new('\\.\pipe\powerhouse-phd')
    $rules = [System.IO.FileSystemAclExtensions]::GetAccessControl($pipe).GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier])
    $sids = @($rules | ForEach-Object { $_.IdentityReference.Value } | Sort-Object -Unique) -join ','
    if ($sids -ne 'S-1-5-18,S-1-5-32-544') { Fail "the pipe's DACL holds $sids, not just SYSTEM and Administrators" }

    $value = 'ph-smoke-' + [guid]::NewGuid().ToString('N')
    $value | & $ph secrets set PH_TEST_KEY
    if ($LASTEXITCODE) { Fail 'ph secrets set failed' }
    $third = New-Core 30 $second
    for ($i = 0; $i -lt 30 -and (Get-LogCount 'secret PH_TEST_KEY present') -eq 0; $i++) { Start-Sleep 1 }
    if ((Get-LogCount 'secret PH_TEST_KEY present') -eq 0) { Fail "core.log has no 'secret PH_TEST_KEY present'" }
    if (@(& $ph secrets list) -notcontains 'PH_TEST_KEY') { Fail 'ph secrets list has no PH_TEST_KEY' }
    Assert-SecretAcl "$data\secrets"
    Assert-SecretAcl "$data\secrets\PH_TEST_KEY.bin"
    # venv and python were installed before the secret existed, so they are not searched.
    $files = Get-ChildItem $data | Where-Object Name -notin 'venv', 'python' | Get-ChildItem -Recurse -File
    if ($files | Select-String -SimpleMatch $value -List) { Fail 'the secret value is in a file under the data dir' }
    "core $third has PH_TEST_KEY, and no file holds its value"

    & $ph secrets rm PH_TEST_KEY
    if ($LASTEXITCODE) { Fail 'ph secrets rm failed' }
    $fourth = New-Core 30 $third
    if (@(& $ph secrets list) -contains 'PH_TEST_KEY') { Fail 'PH_TEST_KEY is still listed' }
    "PH_TEST_KEY removed, core $fourth runs without it"

    # An upgrade through ph install, from a bundle made from this checkout the way the
    # package script makes it. install.ps1 left no core.hash, so the first run syncs a new
    # venv; the second keeps it.
    $repo = Split-Path $PSScriptRoot
    $bundle = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid())
    New-Item -ItemType Directory "$bundle\core" | Out-Null
    Copy-Item -Recurse "$repo\core\src", "$repo\core\pyproject.toml", "$repo\core\uv.lock", "$repo\core\.python-version" "$bundle\core"
    Copy-Item -Recurse $PSScriptRoot "$bundle\ci"
    Copy-Item (Get-Command uv).Source "$bundle\uv.exe"
    $newPh = "$repo\phd\target\release\ph.exe"
    & $newPh install --bundle $bundle
    if ($LASTEXITCODE) { Fail 'ph install failed' }
    $fifth = New-Core 30 $fourth
    $out = & $newPh install --bundle $bundle | Out-String
    $out
    if ($LASTEXITCODE) { Fail 'the second ph install failed' }
    if ($out -notmatch 'core is unchanged') { Fail 'the second ph install synced the venv again' }
    $sixth = New-Core 30 $fifth
    if (Test-Path "$data\rollback") { Fail 'ph install left its rollback folder' }
    Remove-Item -Recurse -Force $bundle
    "ph install upgraded the service in place (core $sixth)"

    $stops = Get-LogCount 'clean stop'
    Stop-Service Powerhouse
    if ((Get-LogCount 'clean stop') -le $stops) { Fail 'no clean stop in core.log' }

    $q = sc.exe qfailure Powerhouse | Out-String
    if ($q -notmatch '(?s)RESET_PERIOD[^\n]*86400.*Delay = 5000 .*Delay = 5000 .*Delay = 60000 ') { Fail "recovery actions: $q" }
    'service smoke passed'
} finally {
    & "$PSScriptRoot\uninstall.ps1"
}
