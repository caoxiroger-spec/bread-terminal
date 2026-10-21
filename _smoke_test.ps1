$ErrorActionPreference = "Stop"
$base = "http://127.0.0.1:8000/api"
$results = @()

function Summarize($obj, $max = 220) {
    try {
        $s = $obj | ConvertTo-Json -Depth 4 -Compress
        if ($s.Length -gt $max) { $s = $s.Substring(0, $max) + "...(truncated)" }
        return $s
    } catch { return "<unserializable>" }
}

function Test-Get($name, $uri) {
    try {
        $r = Invoke-RestMethod -Uri $uri -Method GET -TimeoutSec 60
        $script:results += [PSCustomObject]@{ name = $name; ok = $true; info = (Summarize $r) }
    } catch {
        $script:results += [PSCustomObject]@{ name = $name; ok = $false; info = $_.Exception.Message }
    }
}

function Test-Post($name, $uri, $body) {
    try {
        $json = $body | ConvertTo-Json -Depth 8 -Compress
        $r = Invoke-RestMethod -Uri $uri -Method POST -ContentType "application/json" -Body $json -TimeoutSec 90
        $script:results += [PSCustomObject]@{ name = $name; ok = $true; info = (Summarize $r) }
    } catch {
        $resp = $_.Exception.Response
        $msg = $_.Exception.Message
        if ($resp) { try { $sr = New-Object IO.StreamReader($resp.GetResponseStream()); $msg = $sr.ReadToEnd() } catch {} }
        $script:results += [PSCustomObject]@{ name = $name; ok = $false; info = $msg }
    }
}

# ---- 基础 ----
Test-Get "health" "http://127.0.0.1:8000/health"
Test-Get "system/providers" "$base/system/providers"

# ---- 公司 / 行情 / 财报 ----
Test-Get "search q=NVIDIA" "$base/company/search?q=NVIDIA&limit=5"
foreach ($tk in @("NVDA", "AMD", "TSM", "AAPL")) {
    Test-Get "profile $tk" "$base/company/$tk"
    Test-Get "market $tk" "$base/company/$tk/market"
}
foreach ($tk in @("NVDA", "AMD")) {
    Test-Get "financials $tk" "$base/company/$tk/financials"
    Test-Get "estimates $tk" "$base/company/$tk/estimates"
    Test-Get "earnings $tk" "$base/company/$tk/earnings"
    Test-Get "snapshot $tk" "$base/company/$tk/snapshot"
    Test-Get "price-history $tk" "$base/company/$tk/price-history?range=6m"
}

# ---- X / 社交 ----
foreach ($tk in @("NVDA", "TSLA")) {
    Test-Get "x/posts $tk" "$base/company/$tk/x/posts?limit=30"
    Test-Get "x/summary $tk" "$base/company/$tk/x/summary"
    Test-Get "x/events $tk" "$base/company/$tk/x/events"
    Test-Get "x/dcf-impacts $tk" "$base/company/$tk/x/dcf-impacts"
}
Test-Post "x/apply-impact NVDA" "$base/company/NVDA/x/apply-impact" @{ impact = @{ tag = "revenue"; direction = "up"; pct = 0.02; note = "smoke test" } }

# ---- Guidance ----
Test-Get "guidance NVDA" "$base/company/NVDA/guidance"

# ---- DCF ----
foreach ($tk in @("NVDA", "AMD", "AAPL", "TSM")) {
    Test-Get "dcf/default-assumptions $tk" "$base/dcf/default-assumptions?ticker=$tk"
}
Test-Get "dcf/sensitivity GET NVDA" "$base/dcf/sensitivity?ticker=NVDA"
Test-Post "dcf/calculate NVDA" "$base/dcf/calculate" @{ ticker = "NVDA" }
Test-Post "dcf/scenario NVDA" "$base/dcf/scenario" @{ ticker = "NVDA"; scenarios = @{} }
Test-Post "dcf/reverse NVDA" "$base/dcf/reverse" @{ ticker = "NVDA" }
Test-Post "dcf/sensitivity NVDA" "$base/dcf/sensitivity" @{ ticker = "NVDA" }
Test-Post "dcf/cross-check NVDA" "$base/dcf/cross-check" @{ ticker = "NVDA" }
Test-Post "dcf/scenario-matrix NVDA" "$base/dcf/scenario-matrix" @{ ticker = "NVDA" }

# ---- 市场 / 新闻 ----
Test-Get "market/indices" "$base/market/indices"
Test-Get "news/macro" "$base/news/macro"

# ---- Export 异步导出 ----
try {
    $job = Invoke-RestMethod -Uri "$base/export/excel" -Method POST -ContentType "application/json" -Body (@{ ticker = "NVDA"; scenario = "base"; unit = "millions" } | ConvertTo-Json -Compress) -TimeoutSec 60
    $fid = $job.file_id
    $status = $null
    for ($i = 0; $i -lt 12; $i++) {
        Start-Sleep -Seconds 5
        $status = Invoke-RestMethod -Uri "$base/export/$fid" -TimeoutSec 30
        if ($status.status -eq "completed") { break }
    }
    $results += [PSCustomObject]@{ name = "export/excel NVDA"; ok = ($status.status -eq "completed"); info = (Summarize $status) }
    if ($status.status -eq "completed") {
        try {
            $dl = Invoke-WebRequest -Uri "$base/export/$fid/download" -UseBasicParsing -TimeoutSec 60
            $results += [PSCustomObject]@{ name = "export/download"; ok = ($dl.StatusCode -eq 200 -and $dl.RawContentLength -gt 0); info = "bytes=$($dl.RawContentLength) type=$($dl.Headers['Content-Type'])" }
        } catch {
            $results += [PSCustomObject]@{ name = "export/download"; ok = $false; info = $_.Exception.Message }
        }
    }
} catch {
    $results += [PSCustomObject]@{ name = "export/excel NVDA"; ok = $false; info = $_.Exception.Message }
}

# ---- 汇总 ----
$report = @()
$report += "================ SUMMARY ================"
$results | ForEach-Object { $report += "{0}`t{1}`t{2}" -f ($(if ($_.ok) { "PASS" } else { "FAIL" })), $_.name, $_.info }
$report += "================ DONE ================"
$report | Set-Content -Path 'c:\Users\htlh\CodeBuddy\20260820121955\_smoke_report.txt' -Encoding UTF8
$report
