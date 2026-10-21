$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$frontend = Join-Path $root "frontend"
$log = Join-Path $PSScriptRoot "_build.log"
$nodeCandidates = @(
  (Join-Path $env:LOCALAPPDATA "OpenAI\Codex\runtimes\codex-primary-runtime\dependencies\node\bin\node.exe"),
  (Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe"),
  (Join-Path $env:LOCALAPPDATA "Programs\nodejs\node.exe"),
  (Join-Path $env:ProgramFiles "nodejs\node.exe")
)
$node = $nodeCandidates | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
if (-not $node) {
  $node = (Get-Command node.exe -ErrorAction SilentlyContinue).Source
}
if (-not $node) { throw "Node.js was not found." }

$next = Join-Path $frontend "node_modules\next\dist\bin\next"
if (-not (Test-Path -LiteralPath $next)) { throw "Next.js dependencies are missing. Run the local setup script first." }

Push-Location $frontend
try {
  $env:NEXT_DIST_DIR = ".next-bread"
  $env:NODE_ENV = "production"
  & $node $next build *> $log
  $code = $LASTEXITCODE
} finally {
  Pop-Location
}
Get-Content -LiteralPath $log
if ($code -ne 0) { throw "Frontend build failed with exit code $code. See $log" }
if (-not (Test-Path -LiteralPath (Join-Path $frontend ".next-bread\BUILD_ID"))) {
  throw "Build completed without .next-bread/BUILD_ID."
}
Write-Host "Bread-terminal frontend build is ready: $frontend\.next-bread"
