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

# Copy only tracked product files. This excludes local drafts and unrelated
# untracked documents by construction, while preserving the exact Git artifact.
$tracked = @(& git -C $Root ls-files)
if ($LASTEXITCODE -ne 0) { throw "git ls-files failed" }
$excludedPrefixes = @("data/", "dist/", ".tmp/", "logs/", "_private_archive/")
foreach ($relative in $tracked) {
  $normalized = $relative.Replace("\", "/")
  if ($excludedPrefixes | Where-Object { $normalized.StartsWith($_, [System.StringComparison]::OrdinalIgnoreCase) }) { continue }
  if ($normalized -match '(^|/)(__pycache__|node_modules|\.venv)(/|$)' -or $normalized -match '\.pyc$') { continue }
  $source = Join-Path $Root $relative
  if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { continue }
  $destination = Join-Path $Stage $relative
  New-Item -ItemType Directory -Force -Path (Split-Path $destination) | Out-Null
  Copy-Item -LiteralPath $source -Destination $destination -Force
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
  ".env",
  ".cheat-state.json"
)
foreach ($relativePath in $sensitiveFiles) {
  Remove-Item -Force (Join-Path $Stage $relativePath) -ErrorAction SilentlyContinue
}
$sensitiveDirs = @(
  "data\edge-cookie-profile",
  "data\authors",
  "data\wechat_accounts",
  "_private_archive"
)
foreach ($relativePath in $sensitiveDirs) {
  Remove-Item -Recurse -Force (Join-Path $Stage $relativePath) -ErrorAction SilentlyContinue
}

Compress-Archive -Force (Join-Path $Stage "*") $ZipPath
Write-Output $ZipPath
