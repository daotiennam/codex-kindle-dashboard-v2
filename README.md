# Codex KingCarAuto Kindle Dashboard

This project targets the jailbroken Kindle Paperwhite (10th generation, 1072×1448). The NRF_EPD_BB57 BLE sender is not part of the Kindle display path.

## How the screen stays current

The Kindle cannot run a live web widget on its e-ink screen. Codex usage is collected from the signed-in Codex account every 5 minutes, GitHub Actions builds a fresh Kindle-sized screen every 5 minutes all day, and the Kindle checks the private Pages URL every 5 minutes. The dashboard begins below the native Kindle status bar, so the device clock, Wi-Fi, and battery remain visible. The loop skips e-ink refreshes when the downloaded image is unchanged; scheduled runs can be delayed by GitHub.

Data flow:

1. The Windows **Codex Dashboard Usage Collector** reads Codex rate limits and the signed-in account credit balance, then sends them to the private Apps Script bridge every 5 minutes. It does not send prompts or conversation text.
2. Apps Script keeps the raw usage response and returns current Codex limits, today's and tomorrow's calendar, and unfinished Google Tasks. Reads and writes require `?token=`.
3. GitHub Actions runs `render.py` to fetch the latest bridge JSON and render `1072×1448` for the Kindle, then deploys it to the unlisted Pages path.
4. KindleCron schedules a single `kindle/dash-loop.sh` run every 5 minutes and programs an RTC wake-up for the next run. Each run enables Wi-Fi only long enough to fetch the image, draws below the native status bar, then turns Wi-Fi off. Touch remains disabled in dashboard mode. A 15% battery warning is drawn on the dashboard, and a physical power-button event exits to Kindle Home and restores touch and Wi-Fi.

The image is only the pixel frame used to update the e-ink panel. The information is refreshed by the automatic collector, workflow, and Kindle loop; this is not a one-time exported image.

## GitHub Pages

The public repository is `daotiennam/codex-kindle-dashboard`. Configure these repository secrets:

- `GAS_WEBAPP_URL`
- `GAS_READ_TOKEN`
- `PAGES_SECRET_PATH` (one unguessable path segment)

Never commit secrets. The dashboard contains personal tasks and calendar data, so treat the unlisted Pages path as private.

The schedule uses UTC: `3-58/5 * * * *` means every 5 minutes all day in Vietnam time, offset from :00 to reduce queue delays. GitHub Actions supports a minimum five-minute interval and may delay scheduled runs, so the newest data appears after the corresponding Pages deployment completes.

## Kindle startup

The device needs the jailbreak and Jobman/scriptlet support. On current jailbroken firmware, launch homebrew from a `.sh` file in `documents`; KUAL is an older launcher path and is not required. Over USB, run `kindle/Install-KindleDashboard.ps1 -DriveLetter <Kindle drive letter>` from PowerShell. The installer preserves the private `/mnt/us/dash-autostart.env`, stages KindleCron and the dashboard scripts, clears stale dashboard cache/state, and creates **Codex Dashboard** in the Library. Open that item once to enable the scheduler and start an immediate refresh. The foreground launcher stays open while dashboard mode is active; a physical power-button event restores touch and Kindle Home. Status is recorded in `/mnt/us/codex-dashboard.log` and `/mnt/us/dash-autostart.log`.

KindleCron uses the Kindle `readyToSuspend` window to set the RTC wake alarm, allowing CPU suspend between refreshes. During the idle screensaver transition the watcher redraws the cached dashboard frame; the scheduled job redraws it again after each wake. A single physical power-button event exits dashboard mode. This power-state and framebuffer behavior needs a live check on this specific Kindle firmware; the upstream scheduler is tested on Paperwhite 4 firmware 5.17.1.0.3, while this device reports 5.18.1.1.1. The included KindleCron v0.2.0 binary is ARM32 and its upstream AGPL license and README are under `kindle/kron/`.

## Apps Script

The deployed project is **Codex KingCarAuto - Kindle Bridge**. To update it while keeping the Web App URL, use **Deploy → Manage deployments → Edit → Version: New version → Deploy**. Keep `INGEST_TOKEN` and `READ_TOKEN` in Script Properties, never in this repository.

The `epd/` directory contains an experimental NRF_EPD implementation and is not used by the Kindle workflow. Do not run its setup script for this Kindle dashboard.

