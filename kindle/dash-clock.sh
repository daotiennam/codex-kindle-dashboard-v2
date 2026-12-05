#!/bin/sh
# Paint a local clock in the blank strip below Kindle's native status bar.
# The PNG and account/task data still refresh independently every five minutes.
BASE=/mnt/us
LOG=$BASE/codex-dashboard.log
DISABLED=$BASE/dash-autostart.disabled
FBINK=$BASE/libkh/bin/fbink
FBINK_FALLBACK=/usr/bin/fbink

[ -f "$DISABLED" ] && exit 0
if [ ! -x "$FBINK" ] && [ ! -x "$FBINK_FALLBACK" ]; then
  echo "[codex-clock] $(date '+%Y-%m-%d %H:%M:%S') FBInk not found" >> "$LOG"
  exit 1
fi

CLOCK=$(date '+%H:%M')
lipc-set-prop com.lab126.powerd preventScreenSaver 1 >/dev/null 2>&1 || true

# Only clear the reserved clock strip (below the native Kindle status bar).
if [ -x "$FBINK" ]; then
  "$FBINK" -k top=64,left=20,width=300,height=68 -W DU >> "$LOG" 2>&1 || true
  "$FBINK" -x 1 -y 0 -S 4 -Y 70 -W DU "$CLOCK" >> "$LOG" 2>&1
  RESULT=$?
else
  "$FBINK_FALLBACK" -k top=64,left=20,width=300,height=68 -W DU >> "$LOG" 2>&1 || true
  "$FBINK_FALLBACK" -x 1 -y 0 -S 4 -Y 70 -W DU "$CLOCK" >> "$LOG" 2>&1
  RESULT=$?
fi

echo "[codex-clock] $(date '+%Y-%m-%d %H:%M:%S') drew $CLOCK; status=$RESULT" >> "$LOG"
exit "$RESULT"
