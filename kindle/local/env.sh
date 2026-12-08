#!/usr/bin/env sh
# Réglages de kindle-dash, lus par start.sh.
# Pour tes valeurs : copie ce fichier en env.perso.sh (non versionné),
# preparer.sh l'utilisera à la place.

# Adresse de l'image (server.py, route /dash.png)
export DASH_URL=${DASH_URL:-"http://IP-DU-PC:8080/dash.png"}

# IP pingée pour savoir si le Wi-Fi est revenu après la veille
export WIFI_TEST_IP=${WIFI_TEST_IP:-1.1.1.1}

# Réseau Wi-Fi à rejoindre au réveil. Vide = celui sur lequel la Kindle
# est connectée au lancement du dashboard.
export WIFI_ESSID=${WIFI_ESSID:-""}

# Quand rafraîchir (format cron, heure de TIMEZONE).
# Toutes les heures de 6 h à 22 h ; la nuit, la Kindle dort jusqu'à 6 h.
export REFRESH_SCHEDULE=${REFRESH_SCHEDULE:-"0 6-22 * * *"}
export TIMEZONE=${TIMEZONE:-"Europe/Paris"}

# Un rafraîchissement complet (flash noir, efface le « ghosting ») toutes les N mises à jour
export FULL_DISPLAY_REFRESH_RATE=${FULL_DISPLAY_REFRESH_RATE:-4}

# Si le prochain réveil est plus loin que ça (secondes), kindle-dash affiche
# l'écran « sleeping » au lieu du dashboard. Très grand = on garde toujours
# le dashboard (l'image d'origine est faite pour l'écran 600x800 de la Kindle 4).
export SLEEP_SCREEN_INTERVAL=${SLEEP_SCREEN_INTERVAL:-999999}

export LOW_BATTERY_REPORTING=${LOW_BATTERY_REPORTING:-false}
export LOW_BATTERY_THRESHOLD_PERCENT=10
