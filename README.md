# Codex KingCarAuto Kindle Dashboard

This project targets the jailbroken Kindle Paperwhite (10th generation, 1072×1448). The NRF_EPD_BB57 BLE sender is not part of the Kindle display path.

## How the screen stays current

The Kindle cannot run a live web widget on its e-ink screen. Its dashboard frame is refreshed once per minute from the local Windows relay. The screen shows the 5-hour and 7-day remaining Codex limits, account Credit, the POS COD sum for confirmed orders among the 15 newest visible rows, and rows with ID, carrier, creation time, and status. Per-order amounts, tasks, and calendar are omitted. The image begins below Kindle's native status bar, so the device clock, Wi-Fi, and battery remain visible. The Kindle skips an e-ink redraw when the downloaded frame is unchanged.

Data flow:

1. The Windows **Codex Dashboard Usage Collector** reads Codex rate limits and account Credit every minute, then sends them to the private Apps Script bridge. It does not send prompts or conversation text.
2. The local Windows relay fetches Apps Script every 60 seconds. Apps Script polls Pancake POS on each read and returns current Codex limits plus a sanitized snapshot of recent orders. Reads and writes require `?token=`. POS credentials stay in Apps Script Script Properties.
3. The relay runs `render.py` and serves the fresh `1072×1448` Kindle dashboard image on the local network.
4. KindleCron wakes and fetches the image every minute, then powers Wi-Fi off and returns to Kindle power management. Unchanged images are not redrawn. The custom dashboard clock is disabled; Kindle's native status bar remains visible. Dashboard mode keeps touch disabled, and a physical power-button event exits to Kindle Home and restores touch, screen saver, and Wi-Fi.

GitHub Actions publishes a backup image on its supported five-minute schedule; its schedule is not the one-minute Kindle update path. The local collector, relay, Windows PC, network, and Kindle must be running and reachable for the one-minute path.

## GitHub Pages

The public repository is `daotiennam/codex-kindle-dashboard`. Configure these repository secrets:

- `GAS_WEBAPP_URL`
- `GAS_READ_TOKEN`
- `PAGES_SECRET_PATH` (one unguessable path segment)

Never commit secrets. The dashboard contains personal tasks and calendar data, so treat the unlisted Pages path as private.

GitHub Actions can only refresh its hosted backup every 5 minutes. The Kindle's one-minute updates use the local relay directly and do not wait for the GitHub Actions workflow.

## Kindle startup

The device needs the jailbreak and Jobman/scriptlet support. On current jailbroken firmware, launch homebrew from a `.sh` file in `documents`; KUAL is an older launcher path and is not required. Over USB, run `kindle/Install-KindleDashboard.ps1 -DriveLetter <Kindle drive letter>` from PowerShell. The installer preserves the private `/mnt/us/dash-autostart.env`, stages KindleCron and the dashboard scripts, clears stale dashboard cache/state, and creates **Codex Dashboard** in the Library. Open that item once to enable the scheduler and start an immediate refresh. The foreground launcher stays open while dashboard mode is active; a physical power-button event restores touch and Kindle Home. Status is recorded in `/mnt/us/codex-dashboard.log` and `/mnt/us/dash-autostart.log`.

KindleCron uses the Kindle `readyToSuspend` window to set the RTC wake alarm when dashboard mode is off. A single physical power-button event exits dashboard mode. This power-state and framebuffer behavior needs a live check on this specific Kindle firmware; the upstream scheduler is tested on Paperwhite 4 firmware 5.17.1.0.3, while this device reports 5.18.1.1.1. The included KindleCron v0.2.0 binary is ARM32 and its upstream AGPL license and README are under `kindle/kron/`.

## Pancake POS connection

The dashboard reads orders using Pancake's read-only `GET /shops/{SHOP_ID}/orders` Open API. Apps Script polls the newest 20 orders, sums `money_to_collect` for confirmed (`status=1`) orders among the 15 rows shown on the Kindle, and returns that COD aggregate alongside order ID, status, creation time, and carrier. Individual order amounts are not returned to the dashboard. The table shows creation time instead of total amount, converted from Pancake UTC to Vietnam time. It excludes customer names, phone numbers, addresses, notes, and the API key. The default shop ID is `1290034790`.

The shop ID and API key are already stored in the Apps Script project's server-side **Script properties**:

- `POS_SHOP_ID` = `1290034790`
- `POS_API_KEY` = the Pancake API key supplied for this setup

Never put the API key in GitHub Secrets, source code, the collector, or the Kindle. It remains in server-side Apps Script properties. As a security precaution, rotate the key in Pancake if it should no longer be trusted, then replace `POS_API_KEY` in Script Properties. The provided webhook URL is a webhook receiver, not the documented read API; a GET check returned 404, so this implementation uses Pancake's documented read endpoint. No order changes are sent to POS.

The Apps Script edit has been deployed as a new version of the existing Web App, preserving its URL. Both the local relay and GitHub Actions fetch the live POS snapshot when they render. The checked-in screenshot/demo data is fictitious.

## Apps Script

The deployed project is **Codex KingCarAuto - Kindle Bridge**. To update it while keeping the Web App URL, use **Deploy → Manage deployments → Edit → Version: New version → Deploy**. Keep `INGEST_TOKEN` and `READ_TOKEN` in Script Properties, never in this repository.

The `epd/` directory contains an experimental NRF_EPD implementation and is not used by the Kindle workflow. Do not run its setup script for this Kindle dashboard.

