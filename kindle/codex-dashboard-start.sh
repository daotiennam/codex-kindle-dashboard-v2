#!/bin/sh
# Kindle Library scriptlet target: install/enable refresh and start it.
BASE=/mnt/us
KRON=$BASE/kron/kron
KRON_DATA=$BASE/kron/data
LOG=$BASE/dash-autostart.log
JOB_SOURCE=$BASE/kindle-dashboard.conf

echo "[launcher] $(date) enabling Codex dashboard" >> "$LOG"
if [ ! -x "$KRON" ]; then
  echo "[launcher] ERROR: KindleCron runtime missing" >> "$LOG"
  exit 1
fi
if [ ! -s "$BASE/dash-autostart.env" ]; then
  echo "[launcher] ERROR: dashboard configuration missing" >> "$LOG"
  exit 1
fi

mkdir -p "$KRON_DATA"
chmod +x "$KRON" "$BASE/dash-loop.sh" "$BASE/dash-clock.sh" "$BASE/dash-autostart.sh" "$BASE/dash-button-watcher.sh" 2>/dev/null || true
if [ -f "$JOB_SOURCE" ]; then
  cp "$JOB_SOURCE" /etc/upstart/codex-dashboard.conf 2>>"$LOG" || true
  initctl reload-configuration >> "$LOG" 2>&1 || true
fi
initctl stop codex-dashboard >> "$LOG" 2>&1 || true
"$KRON" -dir "$KRON_DATA" add -timeout 4m codex-dashboard "every 5m" \
  /bin/sh "$BASE/dash-loop.sh" --once >> "$LOG" 2>&1 || exit 1
"$KRON" -dir "$KRON_DATA" add -timeout 30s codex-clock "every 1m" \
  /bin/sh "$BASE/dash-clock.sh" >> "$LOG" 2>&1 || exit 1
"$KRON" -dir "$KRON_DATA" enable codex-dashboard >> "$LOG" 2>&1 || true
rm -f "$BASE/dash-autostart.disabled" "$BASE/dash-loop.stop"
lipc-set-prop com.lab126.deviced enable_touch 0 >/dev/null 2>&1 || true
lipc-set-prop com.lab126.powerd preventScreenSaver 1 >/dev/null 2>&1 || true

# Start the Upstart daemon, then refresh immediately. The one-minute clock
# keeps the screen active; the power-button exit restores Kindle mode.
if ! initctl start codex-dashboard >> "$LOG" 2>&1; then
  nohup "$KRON" -dir "$KRON_DATA" daemon >> "$LOG" 2>&1 &
fi
/bin/sh "$BASE/dash-loop.sh" --once >> "$BASE/codex-dashboard.log" 2>&1 &
echo "[launcher] dashboard active; image interval=5m; clock interval=1m; touch disabled; screen saver prevented while plugged in" >> "$LOG"
