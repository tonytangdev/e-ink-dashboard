#!/usr/bin/env sh
# Télécharge l'image du dashboard dans "$1". Échec (serveur éteint, erreur 503…)
# = code de retour non nul, et la Kindle garde l'image précédente.
"$(dirname "$0")/../xh" -d -q --check-status --timeout 60 -o "$1" get "$DASH_URL"
