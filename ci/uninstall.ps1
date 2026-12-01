# Removes the Powerhouse Windows Service, its binaries and the Python env. Keeps the data:
# tape, state, logs, skills, MODE and secrets. From an elevated PowerShell:  .\ci\uninstall.ps1
$ErrorActionPreference = 'Stop'
$data = Join-Path $env:ProgramData 'Powerhouse'

if (Get-Service Powerhouse -ErrorAction SilentlyContinue) {
    Stop-Service Powerhouse
    sc.exe delete Powerhouse | Out-Null
}
Wait-Process -Name phd -Timeout 15 -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force "$data\bin", "$data\venv", "$data\python" -ErrorAction SilentlyContinue
"Powerhouse service removed, data kept in $data"
