$n = Get-ChildItem -Path $env:LOCALAPPDATA, $env:ProgramFiles -Recurse -Filter npm.cmd -ErrorAction SilentlyContinue | Select-Object -First 1
$env:PATH = "$($n.DirectoryName);$env:PATH"
$PROJ = "C:\Users\htlh\CodeBuddy\20260820121955"
# 清理可能残留的 next 进程,确保我们启动的 dev 占用 3000
Get-Process node -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match "next" } | Stop-Process -Force -ErrorAction SilentlyContinue

$bp = Start-Process -FilePath "$PROJ\backend\.venv\Scripts\python.exe" -ArgumentList "-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8000" -WorkingDirectory "$PROJ\backend" -RedirectStandardOutput "$PROJ\launcher\_be.log" -RedirectStandardError "$PROJ\launcher\_be.err" -WindowStyle Hidden -PassThru
$fp = Start-Process -FilePath $n.FullName -ArgumentList "run","dev" -WorkingDirectory "$PROJ\frontend" -RedirectStandardOutput "$PROJ\launcher\_fe.log" -RedirectStandardError "$PROJ\launcher\_fe.err" -WindowStyle Hidden -PassThru

Start-Sleep -Seconds 22

function Check($name,$url,$method="GET",$file=$null){
  if($method -eq "POST"){ $r = curl.exe -s -X POST -H "Content-Type: application/json" -d "@$file" $url }
  else { $r = curl.exe -s $url }
  Write-Host "=== $name ==="; Write-Host $r
}

Check "market" "http://localhost:8000/api/company/NVDA/market"
Check "dcf" "http://localhost:8000/api/dcf/calculate" POST "$PROJ\launcher\_dcf.json"
Check "xposts" "http://localhost:8000/api/company/AAPL/x/posts?limit=50"

$code = curl.exe -s -o "$PROJ\launcher\_page.html" -w "%{http_code}" "http://localhost:3000/"
Write-Host "=== page status: $code ==="
Select-String -Path "$PROJ\launcher\_page.html" -Pattern "关注列表|DCF 投研终端" | Select-Object -First 2

Stop-Process -Id $bp.Id -Force -ErrorAction SilentlyContinue
Stop-Process -Id $fp.Id -Force -ErrorAction SilentlyContinue
Get-Process node -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match "next" } | Stop-Process -Force -ErrorAction SilentlyContinue
Write-Host "DONE"
