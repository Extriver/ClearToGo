# Builds the installed application with Nuitka (compiled code; no OM-A inside - checked) and, with -Pack, the Velopack installer.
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
# Read-only access code for the license key list (rule OPR-LIC-001): written into the compiled program only, from the
# environment (release workflow: secret KEYLIST_TOKEN); the source file is put back afterwards. Never committed.
$tokenFile = 'cleartogo\online\keylist_token.py'
$tokenSource = [IO.File]::ReadAllText((Join-Path $root $tokenFile))
if ($env:KEYLIST_TOKEN) {
    if ($env:KEYLIST_TOKEN -notmatch '^[A-Za-z0-9_]+$') { throw 'KEYLIST_TOKEN has unexpected characters' }
    [IO.File]::WriteAllText((Join-Path $root $tokenFile), $tokenSource.Replace('TOKEN = ""', "TOKEN = `"$env:KEYLIST_TOKEN`""))
} else {
    Write-Warning 'KEYLIST_TOKEN not set: this build cannot read the key list (it will not open with a license key).'
}
$dist = 'build\dist\ClearToGo'
$report = 'build\nuitka-report.xml'
try {
    # Code protection (the product is sold, 2026-12-06): Nuitka compiles ClearToGo's Python code to machine code
    # (no .py / .pyc of the application in the installer). The OM-A rules module is never compiled in.
    # PyMuPDF is too large to compile (out of memory): it is copied in unchanged below (public library).
    $std = 'argparse,atexit,base64,binascii,bisect,codecs,collections,contextvars,dataclasses,glob,html,importlib,inspect,' +
           'io,itertools,json,logging,math,multiprocessing,operator,pathlib,platform,random,re,statistics,string,subprocess,' +
           'tarfile,tempfile,textwrap,traceback,types,typing,unicodedata,warnings,weakref,zipfile'  # used by PyMuPDF
    $res = Join-Path $root 'cleartogo\resources'
    $nargs = @('-m', 'nuitka', '--standalone', '--assume-yes-for-downloads', '--enable-plugin=pyside6',
        '--windows-console-mode=disable', "--windows-icon-from-ico=$res\app.ico",
        "--include-data-dir=$res=cleartogo/resources",
        '--nofollow-import-to=cleartogo.rules.oma_rev41', '--nofollow-import-to=pymupdf', '--nofollow-import-to=fitz',
        '--nofollow-import-to=pytest', '--nofollow-import-to=tkinter', '--nofollow-import-to=PyInstaller',
        '--python-flag=no_docstrings', '--python-flag=no_asserts', "--report=$report",
        '--output-dir=build\nuitka', '--output-filename=ClearToGo.exe') +
        ($std.Split(',') | ForEach-Object { "--include-module=$_" }) + @('packaging\launcher.py')
    & $Python @nargs
    if ($LASTEXITCODE -ne 0) { throw 'Nuitka failed' }
} finally {
    Remove-Item cleartogo\_build.py -ErrorAction SilentlyContinue
    [IO.File]::WriteAllText((Join-Path $root $tokenFile), $tokenSource)
}
if (Test-Path $dist) { Remove-Item -Recurse -Force $dist }
New-Item -ItemType Directory -Force 'build\dist' | Out-Null
Move-Item 'build\nuitka\launcher.dist' $dist
$mupdf = & $Python -c "import os, pymupdf; print(os.path.dirname(pymupdf.__file__))"
robocopy $mupdf (Join-Path $dist 'pymupdf') /E /XD __pycache__ mupdf-devel /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw 'Copying PyMuPDF failed' }

# the compiled program must work (PDF, license check, database, Qt) - checked without opening a window
$st = Join-Path $root 'build\self-test.txt'
Remove-Item $st -ErrorAction SilentlyContinue
$p = Start-Process -FilePath (Join-Path $dist 'ClearToGo.exe') -ArgumentList '--self-test', "`"$st`"" -Wait -PassThru
if (Test-Path $st) { Get-Content $st }
if ($p.ExitCode -ne 0 -or -not (Test-Path $st)) { throw 'Self-test of the compiled program failed - NOT released' }

# release gate: the public installer must not carry the OM-A
& $Python packaging\check_no_oma.py $dist $report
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
