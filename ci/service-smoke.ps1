# CI (Windows): install the service for real, taskkill /F the core, check that phd starts a
# new one, stop the service, check the core stopped cleanly and the SCM recovery actions,
# then uninstall. From an elevated PowerShell:  .\ci\service-smoke.ps1
$ErrorActionPreference = 'Stop'
$data = Join-Path $env:ProgramData 'Powerhouse'
$hb = Join-Path $data 'state\core.heartbeat'

function Fail($msg) {
    Get-Content "$data\logs\phd.log", "$data\logs\core.log" -Tail 50 -ErrorAction SilentlyContinue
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

$env:PH_FEEDS = 'none'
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

    Stop-Service Powerhouse
    if (-not (Select-String -Path "$data\logs\core.log" -Pattern 'clean stop' -Quiet)) { Fail 'no clean stop in core.log' }

    $q = sc.exe qfailure Powerhouse | Out-String
    if ($q -notmatch '(?s)RESET_PERIOD[^\n]*86400.*Delay = 5000 .*Delay = 5000 .*Delay = 60000 ') { Fail "recovery actions: $q" }
    'service smoke passed'
} finally {
    & "$PSScriptRoot\uninstall.ps1"
}
