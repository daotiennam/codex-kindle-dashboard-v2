#!/bin/sh
# Upstart service: run KindleCron and a separate power-button watcher only
# while dashboard mode is enabled from KUAL.

BASE=/mnt/us
LOG=$BASE/dash-autostart.log
ENV_FILE=$BASE/dash-autostart.env
DISABLED=$BASE/dash-autostart.disabled
KRON=$BASE/kron/kron
KRON_DATA=$BASE/kron/data

log() { echo "[dash-autostart] $(date) $*" >> "$LOG"; }

if [ -f "$DISABLED" ]; then
  log "disabled; not starting"
  exit 0
fi

[ -f "$ENV_FILE" ] && . "$ENV_FILE"
if [ -z "${PC:-}" ]; then
  log "missing dashboard URL"
  exit 2
fi
if [ ! -x "$KRON" ]; then
  log "KindleCron is missing at $KRON"
  exit 2
fi

export PC
mkdir -p "$KRON_DATA"
rm -f "$BASE/dash-loop.stop" "$BASE/dash-exit-requested"
lipc-set-prop com.lab126.deviced enable_touch 0 >/dev/null 2>&1 || true
lipc-set-prop com.lab126.powerd preventScreenSaver 0 >/dev/null 2>&1 || true

# Keep one event watcher alive while the scheduler sleeps. Idle screensaver
# transitions redraw the cached PNG; a physical power-button event exits mode.
if [ ! -f "$BASE/dash-button-watcher.pid" ] || ! kill -0 "$(cat "$BASE/dash-button-watcher.pid" 2>/dev/null)" 2>/dev/null; then
  /bin/sh "$BASE/dash-button-watcher.sh" &
fi

log "starting KindleCron daemon"
exec "$KRON" -dir "$KRON_DATA" daemon >> "$LOG" 2>&1
