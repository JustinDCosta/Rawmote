# Removes Rawmote from this computer, including the stored password.
param([switch]$OwnWindow)

$folder = Join-Path $env:ProgramFiles 'Rawmote'
$data = Join-Path $env:ProgramData 'Rawmote'

$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    try { Start-Process powershell.exe -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -OwnWindow" }
    catch { exit 1 }
    exit 0
}

Stop-Service Rawmote -ErrorAction SilentlyContinue
& "$folder\RawmoteAgent.exe" unlock off
sc.exe delete Rawmote | Out-Null
Remove-Item 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Rawmote' -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item $data -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item $folder -Recurse -Force -ErrorAction SilentlyContinue

Write-Host 'Rawmote is gone from this computer. Remove the computer in the app as well.'
Write-Host 'The network card may still wake it. You can change that in the Device Manager.'
if (Test-Path $folder) { Write-Host "Some files are still in use. Delete $folder after a restart." }
if ($OwnWindow) {
    Write-Host "`nPress Enter to close this window."
    [Console]::In.ReadLine() | Out-Null
}
