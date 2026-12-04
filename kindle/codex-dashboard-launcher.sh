#!/bin/sh
# Library scriptlet for newly jailbroken Kindle firmware.
# Keep this foreground scriptlet alive while dashboard mode is active so the
# Kindle UI does not redraw Home over the framebuffer image after launch.
BASE=/mnt/us
START=$BASE/codex-dashboard-start.sh
STOP=$BASE/dash-autostart.disabled

if [ ! -x "$START" ]; then
  chmod +x "$START" 2>/dev/null || true
fi
/bin/sh "$START"
RESULT=$?
[ "$RESULT" -eq 0 ] || exit "$RESULT"

while [ ! -f "$STOP" ]; do
  sleep 5
done
exit 0
