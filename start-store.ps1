$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
docker compose up -d --build
if ($LASTEXITCODE -ne 0) { throw 'Compose failed' }
docker compose exec -T nginx nginx -s reload
$listener = Get-NetTCPConnection -LocalPort 8766 -State Listen -ErrorAction SilentlyContinue
if (-not $listener) {
    Start-Process -FilePath python -ArgumentList 'demo/serve.py --port 8766' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden
}
Start-Process 'http://127.0.0.1:8766'
