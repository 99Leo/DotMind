$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\scripts\build.ps1') -LibraryOnly

if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    Write-Host 'Skipped backend cache check: project Python is not installed.'
    exit 0
}
$Project = Join-Path $PSScriptRoot ('.backend-test-' + [Guid]::NewGuid().ToString('N'))
$Tools = Join-Path $Project 'tools'
$BackendVenv = Join-Path $Project 'backend\.venv-project'
$BackendPython = $Python
function Get-InstallProxy { return $null }
function Get-DownloadMode { return 'official' }

try {
    New-Item -ItemType Directory -Path $Tools, $BackendVenv -Force | Out-Null
    $env:PYTHONPATH = $Project
    $env:PYTHONDONTWRITEBYTECODE = '1'
    $requests = Join-Path $Project 'requests.py'
    $log = Join-Path $Project 'backend\calls.log'
    Set-Content -LiteralPath (Join-Path $Project 'flask.py') -Value '# fixture' -Encoding ASCII
    Set-Content -LiteralPath $requests -Value '# fixture' -Encoding ASCII
    Set-Content -LiteralPath (Join-Path $Project 'backend\requirements.txt') -Value 'fixture' -Encoding ASCII
    Set-Content -LiteralPath (Join-Path $Project 'backend\setup.py') -Encoding ASCII -Value @'
from pathlib import Path
with Path(__file__).with_name('calls.log').open('a') as log:
    print('install', file=log)
'@
    Update-Backend
    Update-Backend
    if (@(Get-Content -LiteralPath $log).Count -ne 1) { throw 'Expected a cached backend.' }
    Set-Content -LiteralPath $requests -Value 'raise ImportError()' -Encoding ASCII
    Update-Backend
    if (@(Get-Content -LiteralPath $log).Count -ne 2 -or -not (Test-Path -LiteralPath $BackendVenv)) {
        throw 'Missing dependencies must be repaired in place.'
    }
    $PythonHome = $Project
    Update-Backend
    $backups = Get-ChildItem -LiteralPath (Join-Path $Project 'backend') -Directory -Filter '.venv-project-backup-*'
    if (@($backups).Count -ne 1 -or @(Get-Content -LiteralPath $log).Count -ne 3) {
        throw 'A mismatched Python base must trigger a backup and reinstall.'
    }
    Write-Host 'Verified cached backend, in-place dependency repair and incompatible environment backup.'
} finally {
    $resolved = (Resolve-Path -LiteralPath $Project).Path
    Assert-InDirectory $resolved $PSScriptRoot
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
