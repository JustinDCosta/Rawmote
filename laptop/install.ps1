# Installs Rawmote on this computer, or updates it.
# Everything comes from your own server, which fills in the values below.
param([switch]$OwnWindow)

$Server = '@SERVER@'
$Pin = '@PIN@'
$Fingerprint = '@FINGERPRINT@'
$Code = '@CODE@'
$Files = [ordered]@{
    'RawmoteAgent.exe'  = '@HASH:RawmoteAgent.exe@'
    'RawmoteUnlock.dll' = '@HASH:RawmoteUnlock.dll@'
    'uninstall.ps1'     = '@HASH:uninstall.ps1@'
}

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$folder = Join-Path $env:ProgramFiles 'Rawmote'
$data = Join-Path $env:ProgramData 'Rawmote'
$agent = Join-Path $folder 'RawmoteAgent.exe'

$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host 'Windows asks for permission now. Rawmote continues in a new window.'
    try {
        Start-Process powershell.exe -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -OwnWindow"
    } catch {
        Write-Host 'Nothing was installed: Rawmote needs that permission.' -ForegroundColor Yellow
        exit 1
    }
    exit 0
}

function Step($text) { Write-Host "`n$text" -ForegroundColor Cyan }

function Ask($question) {
    Write-Host "$question [Y/n] " -NoNewline
    return [Console]::In.ReadLine() -notmatch '^\s*n'
}

# For Windows' own tools, whose complaints do not matter here.
function Invoke-Quietly([scriptblock]$command) {
    $ErrorActionPreference = 'Continue'
    & $command 2>&1 | Out-Null
}

function Get-WiredCard {
    Get-NetAdapter -Physical | Where-Object { $_.MediaType -eq '802.3' -and $_.PnPDeviceID -match '^(PCI|USB)\\' }
}

function Install-Files {
    Step 'Getting Rawmote from your server'
    New-Item -ItemType Directory -Force $folder | Out-Null
    foreach ($name in $Files.Keys) {
        $target = Join-Path $folder $name
        # Windows lets a file that is in use be renamed, but not replaced.
        Get-ChildItem $folder -Filter "$name.old*" | Remove-Item -Force -ErrorAction SilentlyContinue
        if (Test-Path $target) { Rename-Item $target "$name.old$(Get-Random)" -Force }
        & "$env:SystemRoot\System32\curl.exe" -fsSk --pinnedpubkey "sha256//$Pin" "$Server/files/$name" -o $target
        if ($LASTEXITCODE) { throw "Could not get $name from $Server. Is this computer on your home network?" }
        if ((Get-FileHash $target -Algorithm SHA256).Hash -ne $Files[$name]) {
            Remove-Item $target
            throw "$name is not the file your server announced."
        }
    }
    Get-ChildItem $folder -Filter '*.old*' | Remove-Item -Force -ErrorAction SilentlyContinue
}

function Enable-Waking {
    Step 'Letting the network card wake this computer'
    $cards = @(Get-WiredCard)
    if (-not $cards) {
        Write-Host 'No wired network card found. Turning on from a distance needs one, with a cable.' -ForegroundColor Yellow
        return
    }
    foreach ($card in $cards) {
        Write-Host "  $($card.InterfaceDescription)"
        foreach ($setting in '*WakeOnMagicPacket', 'S5WakeOnLan') {
            Get-NetAdapterAdvancedProperty -Name $card.Name -RegistryKeyword $setting -ErrorAction SilentlyContinue |
                Where-Object { $_.RegistryValue -ne '1' } |
                ForEach-Object { Set-NetAdapterAdvancedProperty -Name $card.Name -RegistryKeyword $setting -RegistryValue 1 }
        }
        # Only the wake signal counts. Otherwise any stray network traffic wakes the computer.
        Set-NetAdapterPowerManagement -Name $card.Name -WakeOnMagicPacket Enabled -WakeOnPattern Disabled -ErrorAction SilentlyContinue
        Invoke-Quietly { powercfg.exe /deviceenablewake "$($card.InterfaceDescription)" }
    }

    $power = 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power'
    $hibernates = Test-Path (Join-Path $env:SystemDrive 'hiberfil.sys')
    if ($hibernates -and (Get-ItemProperty $power).HiberbootEnabled -eq 1) {
        Write-Host "`nFast Startup is on. After 'Shut down' in the Start menu the network card would not listen for the wake signal."
        if (Ask 'Turn Fast Startup off? Starting takes a few seconds longer then.') { Set-ItemProperty $power HiberbootEnabled 0 }
    }
}

function Install-Service {
    if (-not (Get-Service Rawmote -ErrorAction SilentlyContinue)) {
        New-Service -Name Rawmote -DisplayName 'Rawmote' -StartupType Automatic -BinaryPathName "`"$agent`"" `
            -Description 'Lets your phone turn this computer off, lock it and unlock it.' | Out-Null
    }
    Invoke-Quietly { sc.exe failure Rawmote reset= 86400 actions= restart/5000/restart/30000/restart/60000 }

    $entry = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Rawmote'
    New-Item $entry -Force | Out-Null
    $about = @{
        DisplayName     = 'Rawmote'
        DisplayVersion  = (Get-Item $agent).VersionInfo.ProductVersion
        DisplayIcon     = $agent
        Publisher       = "Justin D'COSTA"
        UninstallString = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$folder\uninstall.ps1`""
    }
    foreach ($name in $about.Keys) { Set-ItemProperty $entry $name $about[$name] }
    foreach ($name in 'NoModify', 'NoRepair') { Set-ItemProperty $entry $name 1 -Type DWord }
}

function Enable-Unlock {
    if (Test-Path "$data\unlock.json") { return }
    Step 'Fingerprint unlock'
    Write-Host 'After turning this computer on from your phone, you can unlock it with the fingerprint reader of the phone.'
    Write-Host 'Your PIN and your own fingerprint reader keep working as before.'
    if (Ask 'Set that up now?') { & $agent unlock }
}

function Start-Agent {
    Step 'Connecting'
    $log = "$data\agent.log"
    $before = if (Test-Path $log) { @(Get-Content $log).Count } else { 0 }
    Start-Service Rawmote
    foreach ($second in 1..20) {
        Start-Sleep 1
        if ((Test-Path $log) -and (Get-Content $log | Select-Object -Skip $before) -match ' Connected$') { return $true }
    }
    return $false
}

$failed = $false
try {
    # On new installations of Windows 11 this can be on. It cannot make exceptions for single programs.
    $policy = Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy' -ErrorAction SilentlyContinue
    if ($policy.VerifiedAndReputablePolicyState -eq 1) {
        throw "Smart App Control is on. It blocks every program without a paid signature, Rawmote included.`n" +
            'You find it in Windows Security, App & browser control. Rawmote only works with it off, and Windows cannot turn it on again later.'
    }

    Stop-Service Rawmote -ErrorAction SilentlyContinue
    Install-Files
    Step 'Joining this computer to your server'
    & $agent pair $Server $Fingerprint $Code
    if ($LASTEXITCODE) { throw 'This computer could not be paired.' }
    Enable-Waking
    Install-Service
    Enable-Unlock
    $connected = Start-Agent

    $wakes = @(Get-WiredCard | Where-Object { (powercfg.exe /devicequery wake_armed) -contains $_.InterfaceDescription }).Count -gt 0
    if ($connected) { Write-Host "`nDone. This computer is in Rawmote now." -ForegroundColor Green }
    else { Write-Host "`nInstalled, but not connected yet. The reason is in $data\agent.log." -ForegroundColor Yellow }
    Write-Host "  Wake from the network  $(if ($wakes) { 'allowed' } else { 'not offered by the network driver' })"
    Write-Host "  Fingerprint unlock     $(if (Test-Path "$data\unlock.json") { 'on' } else { 'off' })"
    Write-Host "`nOne thing only you can check: 'Wake on LAN' has to be on in the BIOS of this computer."
} catch {
    $failed = $true
    Write-Host "`n$($_.Exception.Message)" -ForegroundColor Red
    # An update that failed halfway leaves the old version running.
    if (Test-Path $agent) { Start-Service Rawmote -ErrorAction SilentlyContinue }
}

if ($OwnWindow) {
    Write-Host "`nPress Enter to close this window."
    [Console]::In.ReadLine() | Out-Null
}
if (-not $failed) { Remove-Item $PSCommandPath -ErrorAction SilentlyContinue }
exit [int]$failed
