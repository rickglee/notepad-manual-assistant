$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $projectRoot
try {
    python scripts/rebuild_index.py
    if ($LASTEXITCODE -ne 0) { throw 'Index build failed' }
    python -m PyInstaller packaging/assistant.spec --distpath release --workpath build --noconfirm
    if ($LASTEXITCODE -ne 0) { throw 'Executable build failed' }
} finally {
    Pop-Location
}
