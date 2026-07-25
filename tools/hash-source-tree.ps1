param(
  [Parameter(Mandatory = $true)]
  [string]$Root,

  [string[]]$Exclude = @()
)

$ErrorActionPreference = "Stop"

$resolvedRoot = (Resolve-Path -LiteralPath $Root).Path.TrimEnd("\", "/")
$defaultExcludes = @(
  '(^|/)(\.git|\.venv|venv|node_modules|__pycache__|dist|build|logs?)(/|$)',
  '(^|/)\.env($|\.)',
  '(^|/)(credentials?|cookies?|tokens?|session|state)\.(json|ya?ml)$',
  '\.(db|sqlite|sqlite3|log|pyc|pyo)$'
)
$patterns = @($defaultExcludes + $Exclude)

$entries = Get-ChildItem -LiteralPath $resolvedRoot -Recurse -File -Force |
  ForEach-Object {
    $relative = [IO.Path]::GetRelativePath($resolvedRoot, $_.FullName).Replace("\", "/")
    [pscustomobject]@{
      File = $_
      RelativePath = $relative
    }
  } |
  Where-Object {
    $relative = $_.RelativePath
    -not ($patterns | Where-Object { $relative -match $_ })
  } |
  Sort-Object RelativePath |
  ForEach-Object {
    $digest = (Get-FileHash -LiteralPath $_.File.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    [pscustomobject]@{
      Line = "$digest  $($_.RelativePath)"
      Size = $_.File.Length
    }
  }

$manifest = (($entries | ForEach-Object Line) -join "`n") + "`n"
$bytes = [Text.UTF8Encoding]::new($false).GetBytes($manifest)
$sha = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)).ToLowerInvariant()

[pscustomobject]@{
  root = $resolvedRoot
  sha256 = $sha
  files = @($entries).Count
  bytes = ($entries | Measure-Object -Property Size -Sum).Sum
  excluded_patterns = $patterns
}
