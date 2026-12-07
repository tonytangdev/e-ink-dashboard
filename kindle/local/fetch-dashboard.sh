#!/usr/bin/env sh
# Télécharge l'image du dashboard dans "$1". Échec (serveur éteint, erreur 503…)
# = code de retour non nul, et la Kindle garde l'image précédente.
# Le niveau de batterie est envoyé au serveur (?batterie=54), qui l'affiche en bas.
BATT=$(gasgauge-info -c 2>/dev/null | tr -dc '0-9')
case "$DASH_URL" in *\?*) SEP="&" ;; *) SEP="?" ;; esac
URL="$DASH_URL"
[ -n "$BATT" ] && URL="$DASH_URL${SEP}batterie=$BATT"
"$(dirname "$0")/../xh" -d -q --check-status --timeout 60 -o "$1" get "$URL"
