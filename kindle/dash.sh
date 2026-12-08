#!/usr/bin/env sh
# Boucle kindle-dash (https://github.com/pascalw/kindle-dash, v1.0.0-beta.4)
# adaptée à la Paperwhite 4 :
# - l'interface tourne sous upstart (pas de /etc/init.d/framework) ;
# - le réveil passe par /sys/class/rtc/rtcN/wakealarm (pas de mxc_rtc.0/wakeup_enable) ;
# - détaché de KUAL, sinon l'arrêt de l'interface tue le script ;
# - éclairage éteint, et l'heure de réveil est calculée juste avant la mise en veille.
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
SLEEP_SCREEN_INTERVAL=${SLEEP_SCREEN_INTERVAL:-999999}
OLD_RTC=/sys/devices/platform/mxc_rtc.0/wakeup_enable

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

  if [ -x /etc/init.d/framework ]; then
    /etc/init.d/framework stop
  else
    stop lab126_gui >/dev/null 2>&1
    stop framework >/dev/null 2>&1
    echo "Stopped UI: $(status framework 2>&1)"
  fi
  initctl stop webreader >/dev/null 2>&1
  echo powersave >/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null
  lipc-set-prop com.lab126.powerd preventScreenSaver 1

  # Éclairage à zéro : c'est ce qui consomme le plus quand l'écran est allumé.
  for bl in /sys/class/backlight/*/brightness; do
    [ -e "$bl" ] && echo 0 >"$bl"
  done
}

prepare_sleep() {
  echo "Preparing sleep"
  /usr/sbin/eips -f -g "$DIR/sleeping.png"
  sleep 2
  num_refresh=$FULL_DISPLAY_REFRESH_RATE
}

# Lance une commande avec une limite de $1 secondes : sur Paperwhite, les
# appels lipc vers un wifid en vrac peuvent bloquer très longtemps.
with_timeout() {
  limit=$1
  shift
  out_file=/tmp/dash-timeout.$$
  "$@" >"$out_file" 2>/dev/null &
  cmd_pid=$!
  (sleep "$limit" && kill "$cmd_pid") >/dev/null 2>&1 &
  killer_pid=$!
  wait "$cmd_pid" 2>/dev/null
  status=$?
  kill "$killer_pid" 2>/dev/null
  wait "$killer_pid" 2>/dev/null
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

# Interface arrêtée, personne ne relance le Wi-Fi au réveil de la veille
# sur Paperwhite. On ne touche pas à wifid (« enable 0 » le laisse en NA) :
# on active le sans-fil, puis on le coupe/rallume s'il ne revient pas.
wifi_up() {
  wireless_enable 1
  wait_wifi 45 && { echo "Wi-Fi connected"; return 0; }

  echo "No network yet ($(wifi_state)), asking for a connection"
  wifi_connect
  wait_wifi 45 && { echo "Wi-Fi connected after ensureConnection"; return 0; }

  echo "Wi-Fi still down ($(wifi_state)), toggling wireless"
  wireless_enable 0
  sleep 3
  wireless_enable 1
  sleep 5
  wifi_connect
  wait_wifi 45 && { echo "Wi-Fi connected after toggle"; return 0; }

  echo "Couldn't connect to Wi-Fi ($(wifi_state))"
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

rtc_sleep() {
  duration=$1

  # Réveil trop proche (ou déjà passé) : une alarme dans le passé n'est pas
  # prise, et la Kindle dormirait pour toujours. On attend sans veille.
  if [ -z "$duration" ] || [ "$duration" -lt 60 ]; then
    echo "Next wakeup too close (${duration:-?}s), waiting without suspend"
    sleep "${duration:-60}"
    return
  fi

  if [ "$DEBUG" = true ]; then
    sleep "$duration"
    return
  fi

  alarm_set=false
  if [ -e "$OLD_RTC" ]; then
    # Kindle 4 NT
    # shellcheck disable=SC2039
    [ "$(cat "$OLD_RTC")" -eq 0 ] && echo -n "$duration" >"$OLD_RTC"
  else
    # Paperwhite : interface standard. On règle toutes les RTC, celle qui
    # ne réveille pas l'appareil ignore simplement l'alarme.
    for alarm in /sys/class/rtc/rtc*/wakealarm; do
      [ -e "$alarm" ] || continue
      rtc_dir=$(dirname "$alarm")
      wake_at=$(($(cat "$rtc_dir/since_epoch") + duration))
      echo 0 >"$alarm"
      echo "$wake_at" >"$alarm"
      set_to=$(cat "$alarm")
      echo "RTC $(cat "$rtc_dir/name"): wakealarm=$set_to"
      [ -n "$set_to" ] && alarm_set=true
    done
    if [ "$alarm_set" != true ]; then
      echo "No RTC alarm set, sleeping ${duration}s without suspend"
      sleep "$duration"
      return
    fi
  fi

  if ! echo "mem" >/sys/power/state; then
    echo "Suspend failed; sleeping ${duration}s without suspend"
    sleep "$duration"
  fi
}

main_loop() {
  while true; do
    log_battery_stats

    if [ "$(next_wakeup)" -gt "$SLEEP_SCREEN_INTERVAL" ]; then
      action="sleep"
      prepare_sleep
    else
      action="suspend"
      refresh_dashboard
    fi

    # Laisse le temps d'arrêter le script (ssh + stop.sh) avant la veille.
    sleep 10

    next_wakeup_secs=$(next_wakeup)
    echo "Going to $action, next wakeup in ${next_wakeup_secs}s"
    rtc_sleep "$next_wakeup_secs"
  done
}

init
main_loop
