$ErrorActionPreference = "Stop"

$source = Join-Path $PSScriptRoot "data\ocs_ai_bank.sqlite3"
if (-not (Test-Path -LiteralPath $source)) {
  throw "数据库文件不存在：$source"
}

$backupDir = Join-Path $PSScriptRoot "backups"
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null

$timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$target = Join-Path $backupDir "ocs_ai_bank_$timestamp.sqlite3"
Copy-Item -LiteralPath $source -Destination $target

Write-Output "已备份到 $target"
