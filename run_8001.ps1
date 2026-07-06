# OCS AI Bank 启动脚本（使用 8001 端口）
Write-Host "Starting OCS AI Bank on port 8001..." -ForegroundColor Green
$env:PORT = "8001"
uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload
