# Builds the installed application (no OM-A inside - checked) and, with -Pack, the Velopack installer.
#
#   powershell -ExecutionPolicy Bypass -File packaging\build.ps1                 # app folder only
#   powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -Pack           # + installer in build\releases
#
# Version: 1.0.<number of commits> (same formula as the GitHub release workflow). Used by
# .github/workflows/release.yml, which also uploads the installer to the public releases repository.
param([string]$Version, [switch]$Pack, [switch]$SkipTests, [string]$Python)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
if (-not $Python) { $Python = if (Test-Path '.venv\Scripts\python.exe') { '.venv\Scripts\python.exe' } else { 'python' } }

if (-not $Version) {
    $count = 0
    try { $count = [int](git rev-list --count HEAD 2>$null) } catch { }
    $Version = "1.0.$count"
}
Write-Host "Version $Version"

if (-not $SkipTests) {
    $env:QT_QPA_PLATFORM = 'offscreen'
    & $Python -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed - nothing built' }
}

# version of the installed application (not committed)
Set-Content -Path cleartogo\_build.py -Encoding utf8 -Value "VERSION = `"$Version`""
try {
    $res = Join-Path $root 'cleartogo\resources'
    & $Python -m PyInstaller --noconfirm --clean --windowed --name 'ClearToGo' `
        --icon (Join-Path $res 'app.ico') --optimize 2 `
        --exclude-module cleartogo.rules.oma_rev41 --exclude-module pytest --exclude-module tkinter `
        --add-data "$res;cleartogo/resources" `
        --distpath build\dist --workpath build\work --specpath build packaging\launcher.py
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }
} finally {
    Remove-Item cleartogo\_build.py -ErrorAction SilentlyContinue
}

# release gate: the public installer must not carry the OM-A
& $Python packaging\check_no_oma.py 'build\dist\ClearToGo'
if ($LASTEXITCODE -ne 0) { throw 'OM-A content found in the build - NOT released' }

if ($Pack) {
    $out = 'build\releases'
    New-Item -ItemType Directory -Force $out | Out-Null
    # Pack id ClearToGo: installs to %LOCALAPPDATA%\ClearToGo. The data stays in
    # %LOCALAPPDATA%\ClearToGo-data (cleartogo/config.py DATA_FOLDER), so updates and uninstall never touch it.
    vpk pack --packId ClearToGo --packVersion $Version --packDir 'build\dist\ClearToGo' `
        --mainExe 'ClearToGo.exe' --packTitle 'ClearToGo' --packAuthors 'ClearToGo' --runtime win-x64 `
        --icon 'cleartogo\resources\app.ico' --outputDir $out
    if ($LASTEXITCODE -ne 0) { throw 'vpk pack failed' }
    Write-Host "Installer: $out\ClearToGo-win-Setup.exe"
}
