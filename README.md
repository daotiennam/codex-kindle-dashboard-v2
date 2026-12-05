# Codex KingCarAuto Kindle Dashboard

This project targets the jailbroken Kindle Paperwhite (10th generation, 1072×1448). The NRF_EPD_BB57 BLE sender is not part of the Kindle display path.

## How the screen stays current

The Kindle cannot run a live web widget on its e-ink screen. Codex usage is collected from the signed-in Codex account every 5 minutes, GitHub Actions builds a fresh Kindle-sized screen every 5 minutes all day, and the Kindle checks the private Pages URL every 5 minutes. The dashboard begins below the native Kindle status bar, so the device clock, Wi-Fi, and battery remain visible. The loop skips e-ink refreshes when the downloaded image is unchanged; scheduled runs can be delayed by GitHub.

Data flow:

1. The Windows **Codex Dashboard Usage Collector** reads Codex rate limits and the signed-in account credit balance, then sends them to the private Apps Script bridge every 5 minutes. It does not send prompts or conversation text.
2. Apps Script keeps the raw usage response and returns current Codex limits plus a sanitized snapshot of recent POS orders. Reads and writes require `?token=`. POS credentials stay in Apps Script Script Properties.
3. GitHub Actions runs `render.py` to fetch the latest bridge JSON and render a `1072×1448` Kindle dashboard with Codex quota, account credit, and the POS order table, then deploys it to the unlisted Pages path.
4. KindleCron fetches and draws the dashboard image every 5 minutes. A separate local `kindle/dash-clock.sh` job draws the current device time in the blank strip below the native status bar every minute; it does not need Wi-Fi. Dashboard mode keeps the screen awake and touch disabled. Because the clock job is due every minute, KindleCron's documented keep-awake behavior prevents deep suspend while this mode runs. This is intended for a Kindle kept on its charger. A 15% battery warning is drawn on the dashboard, and a physical power-button event exits to Kindle Home and restores touch, screen saver, and Wi-Fi.

The image is only the pixel frame used to update the e-ink panel. The information is refreshed by the automatic collector, workflow, and Kindle loop; this is not a one-time exported image.

## GitHub Pages

The public repository is `daotiennam/codex-kindle-dashboard`. Configure these repository secrets:

- `GAS_WEBAPP_URL`
- `GAS_READ_TOKEN`
- `PAGES_SECRET_PATH` (one unguessable path segment)

Never commit secrets. The dashboard contains personal tasks and calendar data, so treat the unlisted Pages path as private.

GitHub Actions and the local image fetch both run every 5 minutes. The local clock advances every minute, but usage and task data only change after the collector, workflow, and Kindle fetch have completed. GitHub Actions supports a minimum five-minute interval and may delay scheduled runs.

## Kindle startup

The device needs the jailbreak and Jobman/scriptlet support. On current jailbroken firmware, launch homebrew from a `.sh` file in `documents`; KUAL is an older launcher path and is not required. Over USB, run `kindle/Install-KindleDashboard.ps1 -DriveLetter <Kindle drive letter>` from PowerShell. The installer preserves the private `/mnt/us/dash-autostart.env`, stages KindleCron and the dashboard scripts, clears stale dashboard cache/state, and creates **Codex Dashboard** in the Library. Open that item once to enable the scheduler and start an immediate refresh. The foreground launcher stays open while dashboard mode is active; a physical power-button event restores touch and Kindle Home. Status is recorded in `/mnt/us/codex-dashboard.log` and `/mnt/us/dash-autostart.log`.

KindleCron uses the Kindle `readyToSuspend` window to set the RTC wake alarm when dashboard mode is off. In minute-clock mode, it keeps the device awake so the time can redraw each minute. A single physical power-button event exits dashboard mode. This power-state and framebuffer behavior needs a live check on this specific Kindle firmware; the upstream scheduler is tested on Paperwhite 4 firmware 5.17.1.0.3, while this device reports 5.18.1.1.1. The included KindleCron v0.2.0 binary is ARM32 and its upstream AGPL license and README are under `kindle/kron/`.

## Pancake POS connection

The dashboard reads orders using Pancake's read-only `GET /shops/{SHOP_ID}/orders` Open API. Apps Script polls the newest 20 orders and returns only order ID, status, POS payable amount (`money_to_collect`, with `total_price` as a fallback), and carrier. Creation time is used only to sort the newest orders and is hidden from the Kindle table. It excludes customer names, phone numbers, addresses, notes, and the API key. The default shop ID is `1290034790`.

The shop ID and API key are already stored in the Apps Script project's server-side **Script properties**:

- `POS_SHOP_ID` = `1290034790`
- `POS_API_KEY` = the Pancake API key supplied for this setup

Never put the API key in GitHub Secrets, source code, the collector, or the Kindle. It remains in server-side Apps Script properties. As a security precaution, rotate the key in Pancake if it should no longer be trusted, then replace `POS_API_KEY` in Script Properties. The provided webhook URL is a webhook receiver, not the documented read API; a GET check returned 404, so this implementation uses Pancake's documented read endpoint. No order changes are sent to POS.

The Apps Script edit has been deployed as a new version of the existing Web App, preserving its URL. GitHub Actions receives the POS snapshot on each five-minute run. The checked-in screenshot/demo data is fictitious; live POS data is fetched at run time.

## Apps Script

The deployed project is **Codex KingCarAuto - Kindle Bridge**. To update it while keeping the Web App URL, use **Deploy → Manage deployments → Edit → Version: New version → Deploy**. Keep `INGEST_TOKEN` and `READ_TOKEN` in Script Properties, never in this repository.

The `epd/` directory contains an experimental NRF_EPD implementation and is not used by the Kindle workflow. Do not run its setup script for this Kindle dashboard.

