#!/bin/sh
# One refresh job for KindleCron. The dashboard frame remains on the e-ink
# panel while KindleCron lets the Kindle enter its normal deep-suspend state.

ENV_FILE=/mnt/us/dash-autostart.env
[ -f "$ENV_FILE" ] && . "$ENV_FILE"
PC="${PC:-}"
IMG=/mnt/us/dash.png
TMP=/mnt/us/dash.png.tmp
LOG=/mnt/us/codex-dashboard.log
FBINK=/mnt/us/libkh/bin/fbink
FBINK_FALLBACK=/usr/bin/fbink
CLOCK_SCRIPT=/mnt/us/dash-clock.sh
LOW_BATTERY=15
CRITICAL_BATTERY=5
STATUSBAR_HEIGHT=64
LOW_BATTERY_MARKER=/mnt/us/dash-low-battery.warned

log() { echo "[codex-dashboard] $(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; }

if [ -z "$PC" ]; then
  log "missing dashboard URL in $ENV_FILE"
  exit 2
fi

battery_level() {
  VALUE=$(lipc-get-prop com.lab126.powerd battLevel 2>/dev/null | tr -cd '0-9')
  case "$VALUE" in ''|*[!0-9]*) VALUE=100;; esac
  echo "$VALUE"
}

restore_default_route() {
  # Some Kindle Wi-Fi wake cycles report CONNECTED and install host routes for
  # DNS, but omit the default gateway. Derive the gateway from those observed
  # DNS routes instead of assuming a fixed router address.
  ip route show default 2>/dev/null | grep -q '^default ' && return 0

  GW=$(ip route show 8.8.8.8 2>/dev/null | awk '{for (i=1; i<=NF; i++) if ($i=="via") {print $(i+1); exit}}')
  [ -n "$GW" ] || GW=$(ip route show 8.8.4.4 2>/dev/null | awk '{for (i=1; i<=NF; i++) if ($i=="via") {print $(i+1); exit}}')
  [ -n "$GW" ] || GW=$(route -n 2>/dev/null | awk '($1=="8.8.8.8" || $1=="8.8.4.4") && $2!="0.0.0.0" {print $2; exit}')
  if [ -z "$GW" ]; then
    log "Wi-Fi connected but no default route or DNS gateway route found"
    return 1
  fi

  ip route add default via "$GW" dev wlan0 >> "$LOG" 2>&1 || true
  if ip route show default 2>/dev/null | grep -q '^default '; then
    log "restored missing default route via $GW"
    return 0
  fi
  log "failed to restore default route via $GW"
  return 1
}

wifi_on() {
  STATE=$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)
  if [ "$STATE" = CONNECTED ]; then restore_default_route; return $?; fi
  lipc-set-prop com.lab126.wifid enable 1 >/dev/null 2>&1 || true
  wpa_cli -i wlan0 reassociate >/dev/null 2>&1 || true
  tries=0
  while [ "$tries" -lt 30 ]; do
    STATE=$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)
    if [ "$STATE" = CONNECTED ]; then restore_default_route; return $?; fi
    sleep 2
    tries=$((tries + 1))
  done
  return 1
}

wifi_off() {
  lipc-set-prop com.lab126.cmd wirelessEnable 0 >/dev/null 2>&1 || true
}

display_image() {
  # Keep the native Kindle status bar at the top of the screen.
  if [ -x "$FBINK" ] && "$FBINK" -g "file=$IMG,x=0,y=$STATUSBAR_HEIGHT" -W GC16 >> "$LOG" 2>&1; then return 0; fi
  if [ -x "$FBINK_FALLBACK" ] && "$FBINK_FALLBACK" -g "file=$IMG,x=0,y=$STATUSBAR_HEIGHT" -W GC16 >> "$LOG" 2>&1; then return 0; fi
  return 1
}

show_low_battery_warning() {
  BATTERY="$1"
  [ "$BATTERY" -le "$LOW_BATTERY" ] || return 0
  if [ ! -f "$LOW_BATTERY_MARKER" ]; then
    log "LOW BATTERY WARNING: ${BATTERY}% (threshold ${LOW_BATTERY}%)"
    touch "$LOW_BATTERY_MARKER"
  fi
  if [ -x "$FBINK" ]; then
    "$FBINK" -x 1 -y 57 -S 2 "LOW BATTERY ${BATTERY}% - PLEASE CHARGE" >> "$LOG" 2>&1 || true
  elif [ -x "$FBINK_FALLBACK" ]; then
    "$FBINK_FALLBACK" -x 1 -y 57 -S 2 "LOW BATTERY ${BATTERY}% - PLEASE CHARGE" >> "$LOG" 2>&1 || true
  fi
}

cleanup() {
  wifi_off
  rm -f "$TMP"
}
trap cleanup EXIT
trap 'exit 0' INT TERM

lipc-set-prop com.lab126.deviced enable_touch 0 >/dev/null 2>&1 || true
lipc-set-prop com.lab126.powerd preventScreenSaver 1 >/dev/null 2>&1 || true
BATTERY=$(battery_level)

# Draw cached content before network activity, so a failed fetch never blanks
# the dashboard. KindleCron's RTC wake runs this script at the next interval.
if [ -s "$IMG" ]; then
  if display_image; then log "restored cached dashboard; battery=${BATTERY}%";
  else log "cached dashboard display failed"; fi
fi

if [ "$BATTERY" -gt "$CRITICAL_BATTERY" ]; then
  if wifi_on; then
    SEP='?'
    case "$PC" in *\?*) SEP='&';; esac
    REQUEST_URL="${PC}${SEP}refresh=$(date +%s)"
    if curl -fLsS -H 'Cache-Control: no-cache' --connect-timeout 20 --max-time 90 \
      "$REQUEST_URL" -o "$TMP" 2>/dev/null && [ -s "$TMP" ]; then
      if cmp -s "$TMP" "$IMG"; then
        rm -f "$TMP"
        log "dashboard unchanged; kept current frame (battery=${BATTERY}%)"
      else
        mv "$TMP" "$IMG"
        if display_image; then log "fresh dashboard displayed; battery=${BATTERY}%";
        else log "fresh image downloaded but FBInk display failed"; fi
      fi
    else
      rm -f "$TMP"
      log "download failed; retained cached dashboard"
    fi
  else
    log "Wi-Fi did not connect; retained cached dashboard"
  fi
else
  log "critical battery ${BATTERY}%; skipped network fetch to conserve power"
fi

wifi_off
if [ -x "$CLOCK_SCRIPT" ]; then /bin/sh "$CLOCK_SCRIPT"; fi
if [ "$BATTERY" -gt "$LOW_BATTERY" ] && [ -f "$LOW_BATTERY_MARKER" ]; then
  rm -f "$LOW_BATTERY_MARKER"
  log "battery recovered above ${LOW_BATTERY}%"
fi
show_low_battery_warning "$BATTERY"
log "refresh job complete; touch disabled; Wi-Fi off; returning to Kindle power management"
