param(
    [ValidateRange(1024, 65535)][int]$Port = 3001,
    [ValidateRange(1024, 65535)][int]$BackendPort = 8000
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$env:NEXT_DIST_DIR = '.next-dev'
$env:BREAD_BACKEND_URL = "http://127.0.0.1:$BackendPort"
Push-Location (Join-Path $root 'frontend')
try {
    $node = Join-Path $env:ProgramFiles 'nodejs/node.exe'
    if (-not (Test-Path -LiteralPath $node)) { $node = (Get-Command node.exe -ErrorAction Stop).Source }
    & $node node_modules/next/dist/bin/next dev --hostname 127.0.0.1 --port $Port
    if ($LASTEXITCODE -ne 0) { throw "Frontend exited with code $LASTEXITCODE. Check whether port $Port is occupied." }
} finally { Pop-Location }
