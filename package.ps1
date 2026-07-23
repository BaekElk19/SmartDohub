param(
  [string]$OutputRoot = ".tmp"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$OutputBase = Join-Path $Root $OutputRoot
$Stage = Join-Path $OutputBase "SmartDohub-package"
$ZipPath = Join-Path $OutputBase "SmartDohub-package.zip"

Remove-Item -Recurse -Force $Stage -ErrorAction SilentlyContinue
Remove-Item -Force $ZipPath -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $Stage | Out-Null

$robocopyArgs = @(
  $Root,
  $Stage,
  "/E",
  "/XD", "node_modules", ".venv", "__pycache__", ".tmp", "logs", "data\\edge-cookie-profile", "data\\wechat_sidecar\\.venv",
  "/XF", ".codex-server.err.log", ".codex-server.out.log", "*.pyc"
)

robocopy @robocopyArgs | Out-Null
if ($LASTEXITCODE -gt 7) {
  throw "robocopy failed with exit code $LASTEXITCODE"
}

$sensitiveFiles = @(
  "data\\llm_config.json",
  "data\\cookie_sync_state.json",
  "data\\wechat_config.json",
  "data\\wechat_sidecar\\wechat-download-api\\.env"
)

foreach ($relativePath in $sensitiveFiles) {
  Remove-Item -Force (Join-Path $Stage $relativePath) -ErrorAction SilentlyContinue
}

$sensitiveDirs = @(
  "data\\edge-cookie-profile",
  "data\\wechat_sidecar\\.venv"
)

foreach ($relativePath in $sensitiveDirs) {
  Remove-Item -Recurse -Force (Join-Path $Stage $relativePath) -ErrorAction SilentlyContinue
}

Compress-Archive -Force (Join-Path $Stage "*") $ZipPath
Write-Output $ZipPath
