#!/bin/sh
# Foreground launcher for the Kindle Upstart job.
# Upstart owns this process and respawns it if the dashboard loop exits.

LOOP=/mnt/us/dash-loop.sh
LOG=/mnt/us/dash-autostart.log
LOOP_LOG=/mnt/us/codex-dashboard.log
ENV_FILE=/mnt/us/dash-autostart.env
DISABLED=/mnt/us/dash-autostart.disabled

log() { echo "[dash-autostart] $(date) $*" >> "$LOG"; }

if [ -f "$DISABLED" ]; then
  log "disabled; not starting"
  exit 0
fi

if [ -f "$ENV_FILE" ]; then
  . "$ENV_FILE"
fi

PC="${PC:-}"
if [ -z "$PC" ]; then
  log "missing dashboard URL"
  exit 2
fi
export PC

if [ ! -f "$LOOP" ]; then
  log "missing $LOOP"
  exit 1
fi

STATE=$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)
rm -f /mnt/us/dash-loop.stop
log "starting dashboard immediately with cached image first (wifi=${STATE:-unknown})"
exec /bin/sh "$LOOP" >> "$LOOP_LOG" 2>&1
