# Local Windows setup; existing configuration is never overwritten.
param([string]$PythonExe = '')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    if (-not (Test-Path -LiteralPath 'backend/.env')) {
        Copy-Item -LiteralPath 'backend/.env.example' -Destination 'backend/.env'
    }
    if (-not (Test-Path -LiteralPath 'backend/.venv/Scripts/python.exe')) {
        if (-not $PythonExe) {
            $localPython = Join-Path $env:USERPROFILE '.workbuddy/binaries/python/versions/3.11.9/python.exe'
            $PythonExe = if (Test-Path -LiteralPath $localPython) { $localPython } else { (Get-Command python.exe -ErrorAction Stop).Source }
        }
        if ($PythonExe -match 'WindowsApps') { throw 'Install Python 3.11 or pass -PythonExe with its full path.' }
        & $PythonExe -m venv backend/.venv
        if ($LASTEXITCODE -ne 0) { throw 'Python virtual environment creation failed.' }
    }
    & backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Backend dependency installation failed.' }
    Push-Location frontend
    try {
        $npm = Join-Path $env:ProgramFiles 'nodejs/npm.cmd'
        if (-not (Test-Path -LiteralPath $npm)) { $npm = (Get-Command npm.cmd -ErrorAction Stop).Source }
        & $npm ci
        if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency installation failed.' }
    } finally { Pop-Location }
    Write-Host 'Dependencies are ready. Local mode uses SQLite; Redis is optional.'
    Write-Host 'Desktop entry: launcher/Bread-terminal.exe (requires an existing production build).'
    Write-Host 'Development: scripts/run_backend.ps1 and scripts/run_frontend.ps1'
} finally { Pop-Location }
