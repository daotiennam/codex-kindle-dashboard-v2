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
"$KRON" -dir "$KRON_DATA" add -timeout 4m codex-dashboard "every 5m" \
  /bin/sh "$BASE/dash-loop.sh" --once >> "$LOG" 2>&1 || exit 2
"$KRON" -dir "$KRON_DATA" add -timeout 30s codex-clock "every 1m" \
  /bin/sh "$BASE/dash-clock.sh" >> "$LOG" 2>&1 || exit 2
rm -f "$BASE/dash-loop.stop" "$BASE/dash-exit-requested"
lipc-set-prop com.lab126.deviced enable_touch 0 >/dev/null 2>&1 || true
# The one-minute local clock job keeps dashboard mode visible between image
# downloads. Disable-CodexDashboard.sh restores normal Kindle power behavior.
lipc-set-prop com.lab126.powerd preventScreenSaver 1 >/dev/null 2>&1 || true

# Keep one event watcher alive. It exits dashboard mode on a physical
# power-button event; touchscreen input remains disabled while active.
if [ ! -f "$BASE/dash-button-watcher.pid" ] || ! kill -0 "$(cat "$BASE/dash-button-watcher.pid" 2>/dev/null)" 2>/dev/null; then
  /bin/sh "$BASE/dash-button-watcher.sh" &
fi

log "starting KindleCron daemon"
exec "$KRON" -dir "$KRON_DATA" daemon >> "$LOG" 2>&1
