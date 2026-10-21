param([ValidateRange(1024, 65535)][int]$Port = 8000)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$python = Join-Path $backend '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run scripts/setup_local.ps1 first.' }
if (-not $env:DATABASE_URL) {
    $env:DATABASE_URL = 'sqlite:///' + (Join-Path $backend 'bread_terminal.db').Replace('\', '/')
}
$env:SEED_DEMO_DATA = 'false'
Push-Location $backend
try {
    & $python -m app.database.init
    if ($LASTEXITCODE -ne 0) { throw 'Database initialization failed.' }
    & $python -m uvicorn app.main:app --host 127.0.0.1 --port $Port
    if ($LASTEXITCODE -ne 0) { throw "Backend exited with code $LASTEXITCODE. Check whether port $Port is occupied." }
} finally { Pop-Location }
