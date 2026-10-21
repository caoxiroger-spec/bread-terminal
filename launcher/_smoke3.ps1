$PROJ = "C:\Users\htlh\CodeBuddy\20260820121955"
$bp = Start-Process -FilePath "$PROJ\backend\.venv\Scripts\python.exe" -ArgumentList "-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8011" -WorkingDirectory "$PROJ\backend" -RedirectStandardOutput "$PROJ\launcher\_be3.log" -RedirectStandardError "$PROJ\launcher\_be3.err" -WindowStyle Hidden -PassThru
Start-Sleep -Seconds 6
Write-Host "=== NVDA market (-i) ==="
curl.exe -s -i "http://localhost:8011/api/company/NVDA/market"
Write-Host ""
Write-Host "=== AAPL market (-i) ==="
curl.exe -s -i "http://localhost:8011/api/company/AAPL/market"
Stop-Process -Id $bp.Id -Force -ErrorAction SilentlyContinue
Write-Host "DONE"
