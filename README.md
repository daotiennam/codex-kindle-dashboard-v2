# Codex KingCarAuto Kindle Dashboard

This project targets the jailbroken Kindle Paperwhite (10th generation, 1072×1448). The NRF_EPD_BB57 BLE sender is not part of the Kindle display path.

## How the screen stays current

The Kindle cannot run a live web widget on its e-ink screen. Codex usage is collected from the signed-in Codex account every 5 minutes, GitHub Actions builds a fresh Kindle-sized screen every 5 minutes all day, and the Kindle checks the private Pages URL every 5 minutes. The dashboard begins below the native Kindle status bar, so the device clock, Wi-Fi, and battery remain visible. The loop skips e-ink refreshes when the downloaded image is unchanged; scheduled runs can be delayed by GitHub.

Data flow:

1. The Windows **Codex Dashboard Usage Collector** reads Codex rate limits and the signed-in account credit balance, then sends them to the private Apps Script bridge every 5 minutes. It does not send prompts or conversation text.
2. Apps Script keeps the raw usage response and returns current Codex limits, today's and tomorrow's calendar, and unfinished Google Tasks. Reads and writes require `?token=`.
3. GitHub Actions runs `render.py` to fetch the latest bridge JSON and render `1072×1448` for the Kindle, then deploys it to the unlisted Pages path.
4. The Kindle Upstart job runs `kindle/dash-loop.sh`, fetches that URL with a cache-busting query every 5 minutes, and draws only below the native status bar. It keeps the Wi-Fi association available, reasserts the screen-awake setting once a minute, and avoids a display refresh when the downloaded PNG has not changed.

The image is only the pixel frame used to update the e-ink panel. The information is refreshed by the automatic collector, workflow, and Kindle loop; this is not a one-time exported image.

## GitHub Pages

The public repository is `daotiennam/codex-kindle-dashboard`. Configure these repository secrets:

- `GAS_WEBAPP_URL`
- `GAS_READ_TOKEN`
- `PAGES_SECRET_PATH` (one unguessable path segment)

Never commit secrets. The dashboard contains personal tasks and calendar data, so treat the unlisted Pages path as private.

The schedule uses UTC: `3-58/5 * * * *` means every 5 minutes all day in Vietnam time, offset from :00 to reduce queue delays. GitHub Actions supports a minimum five-minute interval and may delay scheduled runs, so the newest data appears after the corresponding Pages deployment completes.

## Kindle startup

The device needs the jailbreak and KUAL/Upstart support already installed. `kindle/kindle-dashboard.conf` starts `kindle/dash-autostart.sh`; that launcher reads `/mnt/us/dash-autostart.env`, which must set `PC` to the secret Pages URL ending in `/dash.png`. `kindle/dash-loop.sh` fetches the URL into `/mnt/us/dash.png`, redraws the screen, and records status in `/mnt/us/codex-dashboard.log`.

The loop is designed for a Kindle that stays awake with Wi-Fi enabled. The dashboard can be stopped by creating `/mnt/us/dash-loop.stop`; remove that file and restart the Upstart job to resume it.

## Apps Script

The deployed project is **Codex KingCarAuto - Kindle Bridge**. To update it while keeping the Web App URL, use **Deploy → Manage deployments → Edit → Version: New version → Deploy**. Keep `INGEST_TOKEN` and `READ_TOKEN` in Script Properties, never in this repository.

The `epd/` directory contains an experimental NRF_EPD implementation and is not used by the Kindle workflow. Do not run its setup script for this Kindle dashboard.

