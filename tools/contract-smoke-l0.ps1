$ErrorActionPreference = "Stop"
$base = if ($env:SMARTDOHUB_BASE) { $env:SMARTDOHUB_BASE } else { "http://127.0.0.1:8765" }

function Assert-HttpStatus {
  param([Parameter(Mandatory)][scriptblock]$Call, [int[]]$Expect = @(400, 422))
  try {
    & $Call | Out-Null
    throw "expected HTTP error, got success"
  } catch {
    $resp = $_.Exception.Response
    if (-not $resp) {
      $msg = "$_"
      if ($msg -match "\b(400|422|404)\b") { return }
      throw "no HTTP response: $msg"
    }
    $code = [int]$resp.StatusCode
    if ($Expect -notcontains $code) { throw "status $code not in $($Expect -join ',')" }
  }
}

Invoke-RestMethod "$base/api/cheat/profiles" | Out-Null
Assert-HttpStatus -Call {
  Invoke-RestMethod -Method Post "$base/api/cheat/ai-score" -Body (@{ text = "draft" } | ConvertTo-Json) -ContentType "application/json"
}
Assert-HttpStatus -Call {
  Invoke-RestMethod -Method Post "$base/api/cheat/ai-score" -Body (@{ target_form = "not_a_profile"; script_path = "scripts/__missing__.md" } | ConvertTo-Json) -ContentType "application/json"
}
try {
  Invoke-RestMethod -Method Post "$base/api/cheat/ai-score" -Body (@{ target_form = "douyin_speech"; script_path = "scripts/__contract_missing__.md" } | ConvertTo-Json) -ContentType "application/json"
} catch {
  if ("$_" -match "MISSING_TARGET_FORM") { throw "legit form treated as missing" }
}
foreach ($path in @("/api/cheat/ai-revision", "/api/cheat/ai-prediction")) {
  $url = "$base$path"
  Assert-HttpStatus -Call ({
    Invoke-RestMethod -Method Post $url -Body (@{ text = "x" } | ConvertTo-Json) -ContentType "application/json"
  }.GetNewClosure())
}
Assert-HttpStatus -Expect @(409) -Call {
  Invoke-RestMethod -Method Post "$base/api/cheat/retro" -Body (@{ text = "x" } | ConvertTo-Json) -ContentType "application/json"
}
Write-Output "L0 contract smoke OK"
