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

# Attend que le Wi-Fi soit associé (wifid) et que le réseau réponde, $1 secondes max.
wait_wifi() {
  i=0
  while [ "$i" -lt "$1" ]; do
    if [ "$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)" = CONNECTED ] &&
      ping -c 1 -W 2 "$WIFI_TEST_IP" >/dev/null 2>&1; then
      return 0
    fi
    i=$((i + 1))
    sleep 1
  done
  return 1
}

# Interface arrêtée, personne ne relance le Wi-Fi au réveil de la veille
# sur Paperwhite : on le réactive, puis on redémarre wifid s'il ne revient pas.
wifi_up() {
  lipc-set-prop com.lab126.cmd wirelessEnable 1 2>/dev/null
  wait_wifi 30 && { echo "Wi-Fi connected"; return 0; }

  echo "Wi-Fi down ($(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)), restarting wifid"
  lipc-set-prop com.lab126.wifid enable 0 2>/dev/null
  sleep 3
  lipc-set-prop com.lab126.wifid enable 1 2>/dev/null
  wait_wifi 60 && { echo "Wi-Fi connected after restart"; return 0; }

  echo "Couldn't connect to Wi-Fi ($(lipc-get-prop com.lab126.wifid cmState 2>/dev/null))"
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

  if [ "$DEBUG" = true ]; then
    sleep "$duration"
    return
  fi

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
      echo "RTC $(cat "$rtc_dir/name"): wakealarm=$(cat "$alarm")"
    done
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
