$PROJ = "C:\Users\htlh\CodeBuddy\20260820121955"
$bp = Start-Process -FilePath "$PROJ\backend\.venv\Scripts\python.exe" -ArgumentList "-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8011" -WorkingDirectory "$PROJ\backend" -RedirectStandardOutput "$PROJ\launcher\_be2.log" -RedirectStandardError "$PROJ\launcher\_be2.err" -WindowStyle Hidden -PassThru
Start-Sleep -Seconds 6

function Check($name,$url,$method="GET",$file=$null){
  if($method -eq "POST"){ $r = curl.exe -s -X POST -H "Content-Type: application/json" -d "@$file" $url }
  else { $r = curl.exe -s $url }
  Write-Host "=== $name ==="; Write-Host $r
}
Check "market" "http://localhost:8011/api/company/NVDA/market"
Check "dcf" "http://localhost:8011/api/dcf/calculate" POST "$PROJ\launcher\_dcf.json"
Check "xposts" "http://localhost:8011/api/company/AAPL/x/posts?limit=50"
Check "xposts-NVDA" "http://localhost:8011/api/company/NVDA/x/posts?limit=3"

Stop-Process -Id $bp.Id -Force -ErrorAction SilentlyContinue
Write-Host "DONE"
