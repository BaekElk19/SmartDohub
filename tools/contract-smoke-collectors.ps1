param([switch]$WechatInlineCore)

$ErrorActionPreference = "Stop"

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$tempBase = [System.IO.Path]::GetTempPath()
$tempRoot = Join-Path $tempBase ("smartdohub-collector-smoke-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $tempRoot | Out-Null
$readyPath = Join-Path $tempRoot "ready.txt"
$stdoutPath = Join-Path $tempRoot "stdout.log"
$stderrPath = Join-Path $tempRoot "stderr.log"
$storagePath = Join-Path $tempRoot "storage"
$process = $null

function Assert-True {
  param([bool]$Condition, [string]$Message)
  if (-not $Condition) { throw $Message }
}

try {
  $serverArgs = @(
    "tools/collector_fixture_server.py",
    "--ready", $readyPath,
    "--storage", $storagePath
  )
  if ($WechatInlineCore) { $serverArgs += "--wechat-inline-core" }
  $process = Start-Process -FilePath "python" -ArgumentList $serverArgs -WorkingDirectory $repoRoot -PassThru -WindowStyle Hidden -RedirectStandardOutput $stdoutPath -RedirectStandardError $stderrPath

  $deadline = [DateTime]::UtcNow.AddSeconds(15)
  while (-not (Test-Path -LiteralPath $readyPath)) {
    if ($process.HasExited) {
      throw "fixture collector server exited: $(Get-Content -LiteralPath $stderrPath -Raw -ErrorAction SilentlyContinue)"
    }
    if ([DateTime]::UtcNow -gt $deadline) { throw "fixture collector server did not become ready" }
    Start-Sleep -Milliseconds 100
  }

  $port = [int](Get-Content -LiteralPath $readyPath -Raw)
  $base = "http://127.0.0.1:$port"
  $engine = Invoke-RestMethod "$base/api/wechat/engine/status"
  $expectedMode = if ($WechatInlineCore) { "fixture-inline" } else { "fixture" }
  Assert-True ($engine.running -and $engine.mode -eq $expectedMode) "engine status contract failed"

  $search = Invoke-RestMethod "$base/api/wechat/search?query=Fixture%20Account"
  Assert-True ($search.accounts.Count -eq 1 -and $search.accounts[0].external_id -eq "fixture-account-5fab5f1d3efa") "search contract failed"

  $collect = Invoke-RestMethod -Method Post "$base/api/wechat/accounts/collect" -ContentType "application/json" -Body (@{ fakeid = "fixture-account-5fab5f1d3efa"; limit = 30 } | ConvertTo-Json)
  Assert-True ($collect.items.Count -eq 1 -and $collect.items[0].external_id -eq "fixture-article-001") "account collection contract failed"

  $fetch = Invoke-RestMethod -Method Post "$base/api/wechat/accounts/fixture-account-5fab5f1d3efa/articles/fixture-article-001/fetch" -ContentType "application/json" -Body "{}"
  Assert-True ($fetch.content_text -like "Fixture article body*") "content fetch contract failed"

  if (-not $WechatInlineCore) {
    $metrics = Invoke-RestMethod -Method Post "$base/api/wechat/accounts/fixture-account-5fab5f1d3efa/metrics/refresh" -ContentType "application/json" -Body "{}"
    Assert-True ($metrics.items[0].metrics.views -eq 42) "metrics refresh contract failed"
  }

  $douyin = Invoke-RestMethod -Method Post "$base/api/collect" -ContentType "application/json" -Body (@{ input = "fixture"; limit = 30 } | ConvertTo-Json)
  Assert-True ($douyin.items[0].external_id -eq "fixture-video-001") "douyin collection contract failed"

  Write-Output "Collector fixture HTTP smoke OK ($expectedMode)"
} finally {
  if ($process -and -not $process.HasExited) {
    Stop-Process -Id $process.Id -Force
    $process.WaitForExit(5000) | Out-Null
  }
  $resolvedTemp = [System.IO.Path]::GetFullPath($tempRoot)
  $resolvedBase = [System.IO.Path]::GetFullPath($tempBase)
  if ($resolvedTemp.StartsWith($resolvedBase, [System.StringComparison]::OrdinalIgnoreCase) -and (Split-Path $resolvedTemp -Leaf).StartsWith("smartdohub-collector-smoke-")) {
    Remove-Item -LiteralPath $resolvedTemp -Recurse -Force -ErrorAction SilentlyContinue
  }
}
