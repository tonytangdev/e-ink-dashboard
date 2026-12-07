# À lancer UNE fois dans PowerShell en administrateur :
#   powershell -ExecutionPolicy Bypass -File installer.ps1 -Distro Ubuntu
param(
  [string]$Distro = "Ubuntu",
  [string]$Dossier = "~/e-ink-dashboard",
  [int]$Port = 8080
)

# Pare-feu Windows : autoriser la Kindle (réseau local) à joindre le port
New-NetFirewallRule -DisplayName "Kindle dashboard" -Direction Inbound -Protocol TCP `
  -LocalPort $Port -Action Allow -Profile Private -ErrorAction SilentlyContinue | Out-Null
# Appareils Tailscale (adresses 100.64.0.0/10), quel que soit le profil réseau
New-NetFirewallRule -DisplayName "Kindle dashboard (Tailscale)" -Direction Inbound -Protocol TCP `
  -LocalPort $Port -RemoteAddress 100.64.0.0/10 -Action Allow -Profile Any -ErrorAction SilentlyContinue | Out-Null

# Mode réseau "mirrored" : il faut aussi ouvrir le pare-feu Hyper-V de WSL
if (Get-Command New-NetFirewallHyperVRule -ErrorAction SilentlyContinue) {
  New-NetFirewallHyperVRule -Name "KindleDashboard" -DisplayName "Kindle dashboard" `
    -Direction Inbound -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' `
    -Protocol TCP -LocalPorts $Port -ErrorAction SilentlyContinue | Out-Null
}

# Tâche planifiée : démarre le dashboard à l'ouverture de session, sans fenêtre
$script = Join-Path $PSScriptRoot "demarrer.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
  -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`" -Distro $Distro -Dossier $Dossier -Port $Port"
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit 0 -RestartCount 3 `
  -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "Kindle dashboard" -Action $action -Trigger $trigger `
  -Settings $settings -RunLevel Highest -Force | Out-Null

Start-ScheduledTask -TaskName "Kindle dashboard"
$ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.PrefixOrigin -eq "Dhcp" } | Select-Object -First 1).IPAddress
Write-Host "OK. Dans KOReader, Base URL : http://$($ip):$Port"
Write-Host "Page d'édition (téléphone) : http://$($ip):$Port/"
