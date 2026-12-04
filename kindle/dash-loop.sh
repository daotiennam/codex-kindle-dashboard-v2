#!/bin/sh
# Low-churn Kindle dashboard loop. The native Kindle status bar stays enabled.

PC="${PC:-}"
IMG=/mnt/us/dash.png
TMP=/mnt/us/dash.png.tmp
LOG=/mnt/us/codex-dashboard.log
STOP=/mnt/us/dash-loop.stop
PIDFILE=/mnt/us/dash-loop.pid
LOCKDIR=/mnt/us/dash-loop.lock
FBINK=/mnt/us/libkh/bin/fbink
FBINK_FALLBACK=/usr/bin/fbink
STATUSBAR_HEIGHT=64
LOW_BATTERY=15
CRITICAL_BATTERY=5
FETCH_INTERVAL=300

log() { echo "[codex-dashboard] $(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; }

if [ -z "$PC" ]; then
  log "missing dashboard URL (PC)"
  exit 2
fi

if ! mkdir "$LOCKDIR" 2>/dev/null; then
  LOCK_PID=$(cat "$LOCKDIR/pid" 2>/dev/null)
  LOCK_CMD=""
  if [ -n "$LOCK_PID" ] && kill -0 "$LOCK_PID" 2>/dev/null; then
    LOCK_CMD=$(tr '\000' ' ' < "/proc/$LOCK_PID/cmdline" 2>/dev/null)
  fi
  case "$LOCK_CMD" in
    *"/mnt/us/dash-loop.sh"*) log "another loop is active (pid $LOCK_PID)"; exit 0 ;;
  esac
  rm -f "$LOCKDIR/pid"
  rmdir "$LOCKDIR" 2>/dev/null || true
  if ! mkdir "$LOCKDIR" 2>/dev/null; then log "another instance acquired the lock"; exit 0; fi
fi
echo $$ > "$LOCKDIR/pid"

if [ -f "$PIDFILE" ]; then
  OLD_PID=$(cat "$PIDFILE" 2>/dev/null)
  OLD_CMD=""
  if [ -n "$OLD_PID" ] && kill -0 "$OLD_PID" 2>/dev/null; then
    OLD_CMD=$(tr '\000' ' ' < "/proc/$OLD_PID/cmdline" 2>/dev/null)
  fi
  case "$OLD_CMD" in *"/mnt/us/dash-loop.sh"*) kill "$OLD_PID" 2>/dev/null || true; sleep 1 ;; esac
fi
echo $$ > "$PIDFILE"

cleanup() {
  lipc-set-prop com.lab126.powerd preventScreenSaver 0 >/dev/null 2>&1 || true
  rm -f "$PIDFILE" "$TMP"
  if [ "$(cat "$LOCKDIR/pid" 2>/dev/null)" = "$$" ]; then
    rm -f "$LOCKDIR/pid"
    rmdir "$LOCKDIR" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

battery_level() {
  VALUE=$(lipc-get-prop com.lab126.powerd battLevel 2>/dev/null | tr -cd '0-9')
  case "$VALUE" in ''|*[!0-9]*) VALUE=100;; esac
  echo "$VALUE"
}

wifi_on() {
  STATE=$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)
  [ "$STATE" = CONNECTED ] && return 0
  lipc-set-prop com.lab126.wifid enable 1 >/dev/null 2>&1 || true
  wpa_cli -i wlan0 reassociate >/dev/null 2>&1 || true
  tries=0
  while [ "$tries" -lt 30 ]; do
    STATE=$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)
    [ "$STATE" = CONNECTED ] && return 0
    sleep 2
    tries=$((tries + 1))
  done
  return 1
}

display_image() {
  # Dashboard PNG is cropped to begin below the native 64 px system bar.
  if [ -x "$FBINK" ] && "$FBINK" -g "file=$IMG,x=0,y=$STATUSBAR_HEIGHT" -W GC16 >> "$LOG" 2>&1; then return 0; fi
  if [ -x "$FBINK_FALLBACK" ] && "$FBINK_FALLBACK" -g "file=$IMG,x=0,y=$STATUSBAR_HEIGHT" -W GC16 >> "$LOG" 2>&1; then return 0; fi
  return 1
}

lipc-set-prop com.lab126.powerd preventScreenSaver 1 >/dev/null 2>&1 || true
log "starting; native Kindle status bar preserved; fetch/display interval=${FETCH_INTERVAL}s"
rm -f "$STOP"

# Draw the cached image first, so network latency never blanks the screen.
if [ -s "$IMG" ]; then
  if display_image; then log "displayed cached dashboard below native status bar";
  else log "cached image display failed"; fi
fi

while [ ! -f "$STOP" ]; do
  BATTERY=$(battery_level)
  # Restore the last known dashboard before any Wi-Fi wait or HTTP request.
  # If Home/Library covered the framebuffer, this brings the board back even
  # when the network is down or the server returns identical image bytes.
  if [ -s "$IMG" ]; then
    if display_image; then
      log "cached dashboard frame restored below native status bar; battery=${BATTERY}%"
    else
      log "cached dashboard is available but FBInk display failed"
    fi
  fi

  if [ "$BATTERY" -le "$CRITICAL_BATTERY" ]; then
    log "CRITICAL BATTERY ${BATTERY}%; pausing network and dashboard refresh"
  elif wifi_on; then
    SEP='?'
    case "$PC" in *\?*) SEP='&';; esac
    REQUEST_URL="${PC}${SEP}refresh=$(date +%s)"
    if curl -fLsS -H 'Cache-Control: no-cache' --connect-timeout 20 --max-time 90 "$REQUEST_URL" -o "$TMP" 2>/dev/null && [ -s "$TMP" ]; then
      if cmp -s "$TMP" "$IMG"; then
        rm -f "$TMP"
        log "dashboard data unchanged; kept cached frame (battery=${BATTERY}%)"
      else
        mv "$TMP" "$IMG"
        if display_image; then log "new dashboard image displayed; battery=${BATTERY}%";
        else log "new dashboard image downloaded but FBInk display failed"; fi
      fi
    else
      rm -f "$TMP"
      log "image download failed; kept cached frame, retrying in ${FETCH_INTERVAL}s"
    fi
  else
    log "Wi-Fi did not connect; kept cached frame, retrying in ${FETCH_INTERVAL}s"
  fi

  REMAINING="$FETCH_INTERVAL"
  while [ "$REMAINING" -gt 0 ] && [ ! -f "$STOP" ]; do
    # Low-frequency veto keeps the Kindle awake without a busy 2-second loop.
    lipc-set-prop com.lab126.powerd preventScreenSaver 1 >/dev/null 2>&1 || true
    STEP=60
    [ "$REMAINING" -lt "$STEP" ] && STEP="$REMAINING"
    sleep "$STEP"
    REMAINING=$((REMAINING - STEP))
  done
done

log "stop requested"

