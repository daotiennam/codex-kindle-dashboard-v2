#!/bin/sh
# Restore normal Kindle operation after one physical power-button press.
BASE=/mnt/us
PIDFILE=$BASE/dash-button-watcher.pid
STOP=$BASE/dash-autostart.disabled
EXIT_MARKER=$BASE/dash-exit-requested
LOG=$BASE/dash-autostart.log
KRON=$BASE/kron/kron
KRON_DATA=$BASE/kron/data

echo $$ > "$PIDFILE"
log() { echo "[dash-button] $(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; }
cleanup() { rm -f "$PIDFILE"; }
trap cleanup EXIT
trap 'exit 0' INT TERM

request_exit() {
  log "physical power-button event; exiting dashboard mode"
  touch "$STOP" "$EXIT_MARKER"
  "$KRON" -dir "$KRON_DATA" disable codex-dashboard >/dev/null 2>&1 || true
  "$KRON" -dir "$KRON_DATA" stop >/dev/null 2>&1 || true
  lipc-set-prop com.lab126.powerd preventScreenSaver 0 >/dev/null 2>&1 || true
  lipc-set-prop com.lab126.deviced enable_touch 1 >/dev/null 2>&1 || true
  lipc-set-prop com.lab126.wifid enable 1 >/dev/null 2>&1 || true
  sleep 1
  lipc-set-prop com.lab126.powerd powerButton 1 >/dev/null 2>&1 || true
  sleep 1
  lipc-set-prop com.lab126.appmgrd start app://com.lab126.booklet.home >/dev/null 2>&1 || true
  rm -f "$EXIT_MARKER"
  exit 0
}

render_cached_frame() {
  sleep 2
  [ -f "$STOP" ] && return
  if [ -s "$BASE/dash.png" ]; then
    if [ -x "$BASE/libkh/bin/fbink" ]; then
      "$BASE/libkh/bin/fbink" -g "file=$BASE/dash.png,x=0,y=64" -W GC16 >> "$LOG" 2>&1 || true
    elif [ -x /usr/bin/fbink ]; then
      /usr/bin/fbink -g "file=$BASE/dash.png,x=0,y=64" -W GC16 >> "$LOG" 2>&1 || true
    fi
  fi
}

while [ ! -f "$STOP" ]; do
  EVENT=$(lipc-wait-event -s 600 com.lab126.powerd goingToScreenSaver outOfScreenSaver 2>/dev/null)
  [ -f "$STOP" ] && break
  case "$EVENT" in
    *"goingToScreenSaver 2"*|*"outOfScreenSaver 1"*) request_exit ;;
    *"goingToScreenSaver 1"*) render_cached_frame ;;
  esac
done
