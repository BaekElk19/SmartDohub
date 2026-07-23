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

# Exclude runtime/private/build noise; product code + templates only
$robocopyArgs = @(
  $Root,
  $Stage,
  "/E",
  "/XD",
  "node_modules", ".venv", "__pycache__", ".tmp", "logs", "_private_archive", ".git",
  "data", "dist",
  "data\edge-cookie-profile", "data\wechat_sidecar\.venv",
  "/XF",
  ".codex-server.err.log", ".codex-server.out.log", "*.pyc", ".cheat-state.json",
  "candidates.md", "STATUS.md", ".env"
)

robocopy @robocopyArgs | Out-Null
if ($LASTEXITCODE -gt 7) {
  throw "robocopy failed with exit code $LASTEXITCODE"
}

# Keep empty data skeleton in package
New-Item -ItemType Directory -Force (Join-Path $Stage "data") | Out-Null
Copy-Item (Join-Path $Root "data\.gitkeep") (Join-Path $Stage "data\.gitkeep") -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force (Join-Path $Stage "scripts") | Out-Null
Copy-Item (Join-Path $Root "scripts\.gitkeep") (Join-Path $Stage "scripts\.gitkeep") -ErrorAction SilentlyContinue

# Defense-in-depth: strip any leaked secrets if present
$sensitiveFiles = @(
  "data\llm_config.json",
  "data\cookie_sync_state.json",
  "data\wechat_config.json",
  "data\wechat_sidecar\wechat-download-api\.env",
  ".env",
  ".cheat-state.json"
)
foreach ($relativePath in $sensitiveFiles) {
  Remove-Item -Force (Join-Path $Stage $relativePath) -ErrorAction SilentlyContinue
}
$sensitiveDirs = @(
  "data\edge-cookie-profile",
  "data\wechat_sidecar\.venv",
  "data\authors",
  "data\wechat_accounts",
  "_private_archive"
)
foreach ($relativePath in $sensitiveDirs) {
  Remove-Item -Recurse -Force (Join-Path $Stage $relativePath) -ErrorAction SilentlyContinue
}

Compress-Archive -Force (Join-Path $Stage "*") $ZipPath
Write-Output $ZipPath
