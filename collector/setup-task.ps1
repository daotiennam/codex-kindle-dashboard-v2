param(
  [Parameter(Mandatory=$true)][string]$AppsScriptUrl,
  [Parameter(Mandatory=$true)][string]$PythonExe
)
$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot 'post_codex.py'
$credPath = Join-Path $env:LOCALAPPDATA 'CodexKindle\bridge.credential.xml'
New-Item -ItemType Directory -Force (Split-Path $credPath) | Out-Null
$secret = Read-Host 'Apps Script INGEST_TOKEN' -AsSecureString
$credential = [PSCredential]::new($AppsScriptUrl, $secret)
$credential | Export-Clixml -LiteralPath $credPath
$runner = Join-Path $PSScriptRoot 'run-collector.ps1'
$runnerText = @"
`$ErrorActionPreference = 'Stop'
`$credential = Import-Clixml -LiteralPath '$credPath'
`$env:GAS_WEBAPP_URL = `$credential.UserName
`$env:GAS_INGEST_TOKEN = [Net.NetworkCredential]::new('', `$credential.Password).Password
& '$PythonExe' '$script'
if (`$LASTEXITCODE -ne 0) { throw "Codex collector exited with `$LASTEXITCODE" }
"@
Set-Content -LiteralPath $runner -Value $runnerText -Encoding UTF8
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$runner`""
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1) -RepetitionDuration (New-TimeSpan -Days 3650)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 2)
Register-ScheduledTask -TaskName 'Codex Kindle Usage Bridge' -Action $action -Trigger $trigger -Settings $settings -Description 'Posts local Claude and Codex usage snapshots to the private dashboard bridge.' -Force | Out-Null
Write-Host "Scheduled every 1 minute. Encrypted local credential: $credPath"
