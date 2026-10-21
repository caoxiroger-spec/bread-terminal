$n = Get-ChildItem -Path $env:LOCALAPPDATA, $env:ProgramFiles -Recurse -Filter npm.cmd -ErrorAction SilentlyContinue | Select-Object -First 1
$env:PATH = "$($n.DirectoryName);$env:PATH"
$PROJ = "C:\Users\htlh\CodeBuddy\20260820121955"
Get-Process node -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match "next" } | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1

$bp = Start-Process -FilePath "$PROJ\backend\.venv\Scripts\python.exe" -ArgumentList "-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8011" -WorkingDirectory "$PROJ\backend" -RedirectStandardOutput "$PROJ\launcher\_be4.log" -RedirectStandardError "$PROJ\launcher\_be4.err" -WindowStyle Hidden -PassThru
$fp = Start-Process -FilePath $n.FullName -ArgumentList "run","dev" -WorkingDirectory "$PROJ\frontend" -RedirectStandardOutput "$PROJ\launcher\_fe4.log" -RedirectStandardError "$PROJ\launcher\_fe4.err" -WindowStyle Hidden -PassThru
Start-Sleep -Seconds 20

$pcode = curl.exe -s -o "$PROJ\launcher\_page2.html" -w "%{http_code}" "http://localhost:3000/"
Write-Host "=== dashboard page status: $pcode ==="
Select-String -Path "$PROJ\launcher\_fe4.log" -Pattern "Ready|error|Error|compiled" | Select-Object -First 5
Write-Host "=== NVDA x posts count ==="
curl.exe -s "http://localhost:8011/api/company/NVDA/x/posts?limit=50" | Select-String -Pattern '"id":' | Select-Object -First 1
Write-Host "=== market NVDA ==="
curl.exe -s "http://localhost:8011/api/company/NVDA/market" | Select-String -Pattern 'price|change_percent'

Stop-Process -Id $bp.Id -Force -ErrorAction SilentlyContinue
Stop-Process -Id $fp.Id -Force -ErrorAction SilentlyContinue
Get-Process node -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match "next" } | Stop-Process -Force -ErrorAction SilentlyContinue
Write-Host "DONE"
