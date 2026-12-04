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
$kronTarget = Join-Path $deviceRoot 'kron'
$extensionsTarget = Join-Path $deviceRoot 'extensions'
New-Item -ItemType Directory -Force -Path $kronTarget, $extensionsTarget | Out-Null
Copy-Item -Path (Join-Path $sourceRoot 'kron-runtime\*') -Destination $kronTarget -Recurse -Force
Copy-Item -Path (Join-Path $sourceRoot 'extensions\*') -Destination $extensionsTarget -Recurse -Force
New-Item -ItemType File -Path (Join-Path $deviceRoot 'dash-autostart.disabled') -Force | Out-Null

if (-not (Test-Path -LiteralPath (Join-Path $deviceRoot 'dash-autostart.env'))) {
  Write-Warning 'dash-autostart.env is absent. The private dashboard URL configuration must be restored before activation.'
}
Write-Output "Dashboard files copied to $deviceRoot. Open KUAL -> Extensions -> Codex Dashboard -> Bật Codex Dashboard."
