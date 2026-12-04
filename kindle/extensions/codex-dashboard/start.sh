#!/bin/sh
# KUAL action: install/enable the 15-minute refresh and start it immediately.
BASE=/mnt/us
KRON=$BASE/kron/kron
KRON_DATA=$BASE/kron/data
LOG=$BASE/dash-autostart.log
JOB_SOURCE=$BASE/kindle-dashboard.conf

echo "[kual] $(date) enabling Codex dashboard" >> "$LOG"
if [ ! -x "$KRON" ]; then
  echo "[kual] ERROR: KindleCron runtime missing" >> "$LOG"
  exit 1
fi
if [ ! -s "$BASE/dash-autostart.env" ]; then
  echo "[kual] ERROR: dashboard configuration missing" >> "$LOG"
  exit 1
fi

mkdir -p "$KRON_DATA"
chmod +x "$KRON" "$BASE/dash-loop.sh" "$BASE/dash-autostart.sh" "$BASE/dash-button-watcher.sh" 2>/dev/null || true
if [ -f "$JOB_SOURCE" ]; then
  cp "$JOB_SOURCE" /etc/upstart/codex-dashboard.conf 2>>"$LOG" || true
  initctl reload-configuration >> "$LOG" 2>&1 || true
fi
initctl stop codex-dashboard >> "$LOG" 2>&1 || true
"$KRON" -dir "$KRON_DATA" add -timeout 4m codex-dashboard "every 15m" \
  /bin/sh "$BASE/dash-loop.sh" --once >> "$LOG" 2>&1 || exit 1
"$KRON" -dir "$KRON_DATA" enable codex-dashboard >> "$LOG" 2>&1 || true
rm -f "$BASE/dash-autostart.disabled" "$BASE/dash-loop.stop"
lipc-set-prop com.lab126.deviced enable_touch 0 >/dev/null 2>&1 || true
lipc-set-prop com.lab126.powerd preventScreenSaver 1 >/dev/null 2>&1 || true

# Start the Upstart daemon, then refresh immediately. The job clears
# preventScreenSaver when it finishes so Kindle can suspend normally.
if ! initctl start codex-dashboard >> "$LOG" 2>&1; then
  nohup "$KRON" -dir "$KRON_DATA" daemon >> "$LOG" 2>&1 &
fi
/bin/sh "$BASE/dash-loop.sh" --once >> "$BASE/codex-dashboard.log" 2>&1 &
echo "[kual] dashboard active; KindleCron interval=15m; touch disabled" >> "$LOG"
