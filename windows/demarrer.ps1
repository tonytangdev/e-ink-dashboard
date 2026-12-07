# Lancé à l'ouverture de session par la tâche planifiée (voir installer.ps1).
# 1. Redirige le port de Windows vers WSL (l'IP de WSL change à chaque démarrage)
# 2. Lance le serveur dans WSL (ce processus garde WSL allumé)
param(
  [string]$Distro = "Ubuntu",
  [string]$Dossier = "~/e-ink-dashboard",
  [int]$Port = 8080
)

$mirrored = (Get-Content "$env:USERPROFILE\.wslconfig" -ErrorAction SilentlyContinue) -match 'networkingMode\s*=\s*mirrored'
if (-not $mirrored) {
  $ip = (wsl.exe -d $Distro -- hostname -I).Trim().Split(" ")[0]
  netsh interface portproxy delete v4tov4 listenport=$Port listenaddress=0.0.0.0 | Out-Null
  netsh interface portproxy add v4tov4 listenport=$Port listenaddress=0.0.0.0 connectport=$Port connectaddress=$ip
}

wsl.exe -d $Distro -- bash -lc "$Dossier/start.sh"
