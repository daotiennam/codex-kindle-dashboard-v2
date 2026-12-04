param(
  [Parameter(Mandatory = $true)]
  [ValidatePattern('^[A-Za-z]$')]
  [string]$DriveLetter
)

$ErrorActionPreference = 'Stop'
$deviceRoot = "${DriveLetter}:\"
$sourceRoot = $PSScriptRoot
if (-not (Test-Path -LiteralPath $deviceRoot -PathType Container)) {
  throw "Kindle drive $deviceRoot is not available."
}
if (-not (Test-Path -LiteralPath (Join-Path $deviceRoot 'documents') -PathType Container)) {
  throw "Drive $deviceRoot does not look like the Kindle USB storage."
}

foreach ($name in @('dash-loop.sh', 'dash-autostart.sh', 'dash-button-watcher.sh', 'kindle-dashboard.conf')) {
  Copy-Item -LiteralPath (Join-Path $sourceRoot $name) -Destination $deviceRoot -Force
}
$privateConfig = Join-Path $sourceRoot 'dash-autostart.env'
if (Test-Path -LiteralPath $privateConfig -PathType Leaf) {
  $configText = Get-Content -LiteralPath $privateConfig -Raw
  if ($configText -notmatch '(?m)^PC=https://[^\r\n]+/dash\.png\s*$') {
    throw 'kindle/dash-autostart.env is present but PC is not a valid private Pages image URL ending in /dash.png.'
  }
  Copy-Item -LiteralPath $privateConfig -Destination (Join-Path $deviceRoot 'dash-autostart.env') -Force
} else {
  Write-Warning 'Private dashboard URL is not configured. KUAL can open, but its dashboard action will fail until kindle/dash-autostart.env is copied to the Kindle root.'
}
$kronTarget = Join-Path $deviceRoot 'kron'
$extensionsTarget = Join-Path $deviceRoot 'extensions'
New-Item -ItemType Directory -Force -Path $kronTarget, $extensionsTarget | Out-Null
Copy-Item -Path (Join-Path $sourceRoot 'kron-runtime\*') -Destination $kronTarget -Recurse -Force
Copy-Item -Path (Join-Path $sourceRoot 'extensions\*') -Destination $extensionsTarget -Recurse -Force
New-Item -ItemType File -Path (Join-Path $deviceRoot 'dash-autostart.disabled') -Force | Out-Null

Write-Output "Dashboard files copied to $deviceRoot. Open KUAL -> Extensions -> Codex Dashboard -> Bật Codex Dashboard."
