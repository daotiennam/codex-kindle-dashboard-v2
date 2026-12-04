#!/bin/sh
# Stop dashboard and restore Kindle's system UI.
touch /mnt/us/dash-autostart.disabled
touch /mnt/us/dash-loop.stop
/sbin/stop codex-dashboard >/dev/null 2>&1 || /sbin/initctl stop codex-dashboard >/dev/null 2>&1 || true
lipc-set-prop com.lab126.powerd preventScreenSaver 0 >/dev/null 2>&1 || true
lipc-set-prop com.lab126.pillow disableEnablePillow enable >/dev/null 2>&1 || true
/sbin/start statusbar >/dev/null 2>&1 || true
sync