#!/usr/bin/env sh
# Boucle kindle-dash (https://github.com/pascalw/kindle-dash, v1.0.0-beta.4)
# adaptée à la Paperwhite 4 :
# - l'interface tourne sous upstart (pas de /etc/init.d/framework) ;
# - détaché de KUAL, sinon l'arrêt de l'interface tue le script ;
# - pas de veille profonde : écrire dans /sys/power/state (sans passer par
#   powerd) laissait wifid en vrac au réveil (NA, réseau enregistré perdu).
#   La Kindle reste allumée, éclairage éteint, CPU en économie, et attend
#   le prochain créneau. Plus gourmand, mais le Wi-Fi reste connecté ;
# - fichier dashboard/STOP (via USB) = retour à la Kindle normale.
DEBUG=${DEBUG:-false}
[ "$DEBUG" = true ] && set -x

if [ -z "$DASH_DETACHED" ] && command -v setsid >/dev/null 2>&1; then
  DASH_DETACHED=1 exec setsid "$0" "$@"
fi
trap '' HUP TERM

DIR="$(dirname "$0")"
DASH_PNG="$DIR/dash.png"
FETCH_DASHBOARD_CMD="$DIR/local/fetch-dashboard.sh"
LOW_BATTERY_CMD="$DIR/local/low-battery.sh"

REFRESH_SCHEDULE=${REFRESH_SCHEDULE:-"0 6-22 * * *"}
FULL_DISPLAY_REFRESH_RATE=${FULL_DISPLAY_REFRESH_RATE:-0}
STOP_FILE="$DIR/STOP"

LOW_BATTERY_REPORTING=${LOW_BATTERY_REPORTING:-false}
LOW_BATTERY_THRESHOLD_PERCENT=${LOW_BATTERY_THRESHOLD_PERCENT:-10}

num_refresh=0

init() {
  if [ -z "$TIMEZONE" ] || [ -z "$REFRESH_SCHEDULE" ]; then
    echo "Missing required configuration."
    echo "Timezone: ${TIMEZONE:-(not set)}."
    echo "Schedule: ${REFRESH_SCHEDULE:-(not set)}."
    exit 1
  fi

  echo "Starting dashboard with $REFRESH_SCHEDULE refresh..."
  [ -n "$WIFI_ESSID" ] || WIFI_ESSID=$(current_essid)
  echo "Wi-Fi network: ${WIFI_ESSID:-(unknown, set WIFI_ESSID in local/env.sh)}"

  stop lab126_gui >/dev/null 2>&1
  stop framework >/dev/null 2>&1
  echo "Stopped UI: $(status framework 2>&1)"
  initctl stop webreader >/dev/null 2>&1
  echo powersave >/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null
  lipc-set-prop -i com.lab126.powerd preventScreenSaver 1

  # Éclairage à zéro : c'est ce qui consomme le plus quand l'écran est allumé.
  for bl in /sys/class/backlight/*/brightness; do
    [ -e "$bl" ] && echo 0 >"$bl"
  done

  # Dernière image tout de suite, plutôt qu'un écran blanc en attendant le Wi-Fi.
  [ -f "$DASH_PNG" ] && /usr/sbin/eips -f -g "$DASH_PNG" >/dev/null 2>&1
  rm -f "$STOP_FILE"
}

# Retour à la Kindle normale (fichier STOP).
restore_ui() {
  echo "STOP file found, back to the Kindle UI"
  rm -f "$STOP_FILE"
  sync
  lipc-set-prop -i com.lab126.powerd preventScreenSaver 0
  start framework >/dev/null 2>&1
  start lab126_gui >/dev/null 2>&1
  exit 0
}

# Lance une commande avec une limite de $1 secondes : sur Paperwhite, les
# appels lipc vers un wifid en vrac peuvent bloquer très longtemps, et un
# simple kill ne suffit pas. On surveille, kill -9 au bout du délai, et on
# n'attend jamais la commande (si elle reste bloquée, on l'abandonne).
timeout_seq=0
with_timeout() {
  limit=$1
  shift
  timeout_seq=$((timeout_seq + 1))
  out_file=/tmp/dash-timeout.$$.$timeout_seq
  "$@" >"$out_file" 2>/dev/null </dev/null &
  cmd_pid=$!
  ticks=0
  while kill -0 "$cmd_pid" 2>/dev/null; do
    if [ "$ticks" -ge "$limit" ]; then
      kill -9 "$cmd_pid" 2>/dev/null
      echo "  timeout (${limit}s): $*" >&2
      rm -f "$out_file"
      return 124
    fi
    sleep 1
    ticks=$((ticks + 1))
  done
  wait "$cmd_pid" 2>/dev/null
  status=$?
  cat "$out_file" 2>/dev/null
  rm -f "$out_file"
  return $status
}

wifi_state() {
  with_timeout 5 lipc-get-prop -s com.lab126.wifid cmState
}

# Réseau Wi-Fi courant (au lancement, la Kindle est encore connectée).
current_essid() {
  essid=$(with_timeout 5 wpa_cli -i wlan0 status | sed -n 's/^ssid=//p')
  [ -n "$essid" ] || essid=$(with_timeout 5 iwgetid -r)
  echo "$essid"
}

wireless_enable() {
  with_timeout 5 lipc-set-prop -i com.lab126.cmd wirelessEnable "$1"
  with_timeout 5 lipc-set-prop -i com.lab126.wifid enable "$1"
}

# Demande la connexion au réseau connu, comme KOReader (état READY = Wi-Fi
# allumé mais connecté à rien, personne ne le relance quand l'interface est arrêtée).
wifi_connect() {
  with_timeout 5 lipc-set-prop -s com.lab126.wifid scan ""
  sleep 3
  if [ -n "$WIFI_ESSID" ]; then
    echo "  ensureConnection wifi:$WIFI_ESSID"
    with_timeout 5 lipc-set-prop -s com.lab126.cmd ensureConnection "wifi:$WIFI_ESSID"
  fi
}

# Attend que le Wi-Fi soit associé et que le réseau réponde, $1 secondes max
# (temps réel, pas un nombre d'essais : chaque essai peut être lent).
wait_wifi() {
  deadline=$(($(date +%s) + $1))
  last=""
  while [ "$(date +%s)" -lt "$deadline" ]; do
    state=$(wifi_state)
    [ "$state" != "$last" ] && echo "  wifid: ${state:-(vide)} (+$(($1 - deadline + $(date +%s)))s)" && last=$state
    if [ "$state" = CONNECTED ] && with_timeout 4 ping -c 1 -W 2 "$WIFI_TEST_IP" >/dev/null 2>&1; then
      return 0
    fi
    sleep 2
  done
  return 1
}

# État du Wi-Fi pour le journal, quand ça ne marche pas.
wifi_debug() {
  echo "  wifid enable=$(with_timeout 5 lipc-get-prop -i com.lab126.wifid enable)" \
    "cmd wirelessEnable=$(with_timeout 5 lipc-get-prop -i com.lab126.cmd wirelessEnable)" \
    "job: $(with_timeout 5 initctl status wifid)"
}

# Au sortir de la veille, l'interface reconnecte le Wi-Fi d'elle-même ;
# on attend, et on demande la connexion au réseau connu si elle tarde.
# Ne jamais couper le Wi-Fi (wifid enable 0, wirelessEnable 0) : il reste en NA.
wifi_up() {
  wireless_enable 1
  wait_wifi 60 && { echo "Wi-Fi connected"; return 0; }

  echo "No network yet ($(wifi_state)), asking for a connection"
  wifi_debug
  wifi_connect
  wait_wifi 60 && { echo "Wi-Fi connected after ensureConnection"; return 0; }

  echo "Couldn't connect to Wi-Fi ($(wifi_state))"
  wifi_debug
  return 1
}

refresh_dashboard() {
  echo "Refreshing dashboard"
  wifi_up

  "$FETCH_DASHBOARD_CMD" "$DASH_PNG"
  fetch_status=$?

  if [ "$fetch_status" -ne 0 ]; then
    echo "Not updating screen, fetch-dashboard returned $fetch_status"
    return 1
  fi

  if [ "$num_refresh" -eq "$FULL_DISPLAY_REFRESH_RATE" ]; then
    num_refresh=0
    echo "Full screen refresh"
    /usr/sbin/eips -f -g "$DASH_PNG"
  else
    echo "Partial screen refresh"
    /usr/sbin/eips -g "$DASH_PNG"
  fi

  num_refresh=$((num_refresh + 1))
}

log_battery_stats() {
  battery_level=$(gasgauge-info -c)
  echo "$(date) Battery level: $battery_level."

  if [ "$LOW_BATTERY_REPORTING" = true ]; then
    battery_level_numeric=${battery_level%?}
    if [ "$battery_level_numeric" -le "$LOW_BATTERY_THRESHOLD_PERCENT" ]; then
      "$LOW_BATTERY_CMD" "$battery_level_numeric"
    fi
  fi
}

next_wakeup() {
  "$DIR/next-wakeup" --schedule="$REFRESH_SCHEDULE" --timezone="$TIMEZONE"
}

# Attend le prochain créneau, en regardant toutes les 30 s si on doit s'arrêter.
wait_until_next() {
  slot_at=$(($(date +%s) + $1))
  while [ "$(date +%s)" -lt "$slot_at" ]; do
    [ -f "$STOP_FILE" ] && restore_ui
    left=$((slot_at - $(date +%s)))
    [ "$left" -gt 30 ] && left=30
    [ "$left" -gt 0 ] && sleep "$left"
  done
}

main_loop() {
  while true; do
    [ -f "$STOP_FILE" ] && restore_ui
    log_battery_stats
    refresh_dashboard

    secs=$(next_wakeup)
    [ -n "$secs" ] && [ "$secs" -ge 30 ] || secs=30
    echo "Waiting ${secs}s for the next refresh"
    sync
    wait_until_next "$secs"
  done
}

init
main_loop
