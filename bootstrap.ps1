param(
  [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

function Copy-IfMissing([string]$Source, [string]$Dest) {
  if (-not (Test-Path $Source)) { return }
  if (Test-Path $Dest) {
    # directory: fill missing children only
    if ((Get-Item $Source).PSIsContainer) {
      Get-ChildItem $Source -Recurse -File | ForEach-Object {
        $rel = $_.FullName.Substring((Resolve-Path $Source).Path.Length).TrimStart('\','/')
        $target = Join-Path $Dest $rel
        if (-not (Test-Path $target)) {
          New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
          Copy-Item $_.FullName $target -Force
        }
      }
    }
    return
  }
  New-Item -ItemType Directory -Force -Path (Split-Path $Dest) | Out-Null
  if ((Get-Item $Source).PSIsContainer) {
    Copy-Item $Source $Dest -Recurse -Force
  } else {
    Copy-Item $Source $Dest -Force
  }
}

# Runtime dirs
New-Item -ItemType Directory -Force -Path data, data/collectors, data/prompts, data/rubrics, data/predictions, scripts | Out-Null
if (-not (Test-Path data/.gitkeep)) { New-Item -ItemType File data/.gitkeep | Out-Null }
if (-not (Test-Path scripts/.gitkeep)) { New-Item -ItemType File scripts/.gitkeep | Out-Null }

# Product templates -> runtime (never overwrite user edits)
if (-not (Test-Path templates/prompts)) {
  Write-Warning "templates/prompts missing — cold start prompts may be incomplete"
} else {
  Copy-IfMissing (Join-Path $Root "templates/prompts") (Join-Path $Root "data/prompts")
}
if (-not (Test-Path templates/rubrics)) {
  Write-Warning "templates/rubrics missing — cold start rubrics may be incomplete"
} else {
  Copy-IfMissing (Join-Path $Root "templates/rubrics") (Join-Path $Root "data/rubrics")
}

& $Python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt

if (Test-Path package-lock.json) {
  npm ci
} else {
  npm install
}

npm run build
Write-Output "bootstrap complete"
