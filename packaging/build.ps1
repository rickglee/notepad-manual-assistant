$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $projectRoot
try {
    python scripts/build_release.py
    if ($LASTEXITCODE -ne 0) { throw 'Release gates failed; inspect reports.' }
} finally {
    Pop-Location
}
