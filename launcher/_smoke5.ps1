$n = Get-ChildItem -Path $env:LOCALAPPDATA, $env:ProgramFiles -Recurse -Filter npm.cmd -ErrorAction SilentlyContinue | Select-Object -First 1
$env:PATH = "$($n.DirectoryName);$env:PATH"
$PROJ = "C:\Users\htlh\CodeBuddy\20260820121955"
Get-Process node -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match "next" } | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1

$bp = Start-Process -FilePath "$PROJ\backend\.venv\Scripts\python.exe" -ArgumentList "-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8011" -WorkingDirectory "$PROJ\backend" -RedirectStandardOutput "$PROJ\launcher\_be5.log" -RedirectStandardError "$PROJ\launcher\_be5.err" -WindowStyle Hidden -PassThru
$fp = Start-Process -FilePath $n.FullName -ArgumentList "run","dev" -WorkingDirectory "$PROJ\frontend" -RedirectStandardOutput "$PROJ\launcher\_fe5.log" -RedirectStandardError "$PROJ\launcher\_fe5.err" -WindowStyle Hidden -PassThru

# 等待并取得 dev 端口
$port = $null
for ($i = 0; $i -lt 20; $i++) {
  Start-Sleep -Seconds 2
  if (Test-Path "$PROJ\launcher\_fe5.log") {
    $m = Select-String -Path "$PROJ\launcher\_fe5.log" -Pattern "localhost:(\d+)"
    if ($m) { $port = $m.Matches[0].Groups[1].Value; break }
  }
}
Write-Host "dev port = $port"

# 等待 Ready
Start-Sleep -Seconds 6
$pcode = curl.exe -s -o "$PROJ\launcher\_page3.html" -w "%{http_code}" "http://localhost:$port/"
Write-Host "=== dashboard page status: $pcode ==="
Select-String -Path "$PROJ\launcher\_page3.html" -Pattern "root|__next|关注列表" | Select-Object -First 3

Stop-Process -Id $bp.Id -Force -ErrorAction SilentlyContinue
Stop-Process -Id $fp.Id -Force -ErrorAction SilentlyContinue
Get-Process node -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match "next" } | Stop-Process -Force -ErrorAction SilentlyContinue
Write-Host "DONE"
