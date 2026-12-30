$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\scripts\build.ps1') -LibraryOnly

$testRoot = Join-Path $PSScriptRoot ('.frontend-test-' + [Guid]::NewGuid().ToString('N'))
$Tools = Join-Path $testRoot 'tools'
$Frontend = Join-Path $testRoot 'frontend'
$legacy = Join-Path $Tools 'nvm-1.2.2\v22.22.3'
$log = Join-Path $Frontend 'calls.log'
function Install-Archive { throw 'Expected to reuse the existing Node installation.' }
function Get-ProjectProxy { return $null }
function Get-DownloadMode { return 'mirror' }
function Assert-BuildCalls([int]$Installs, [int]$Builds) {
    $calls = Get-Content -LiteralPath $log
    if (@($calls -like 'ci *--registry=https://registry.npmmirror.com/*').Count -ne $Installs -or
        @($calls -eq 'run build').Count -ne $Builds) { throw "Unexpected npm calls: $calls" }
}

try {
    New-Item -ItemType Directory -Path $legacy -Force | Out-Null
    foreach ($dir in @('components', 'node_modules\vite\bin', 'dist\assets')) {
        New-Item -ItemType Directory -Path (Join-Path $Frontend $dir) -Force | Out-Null
    }
    foreach ($name in @('index.html', 'package-lock.json', 'components\Test.vue', 'node_modules\vite\bin\vite.js')) {
        Set-Content -LiteralPath (Join-Path $Frontend $name) -Value 'fixture'
    }
    $node = Join-Path $legacy 'node.exe'
    New-Item -ItemType File -Path $node | Out-Null
    @'
@echo off
echo %*>>calls.log
if "%1"=="ci" exit /b 0
if exist fail-build exit /b 1
echo html>dist\index.html
echo icon>dist\favicon.ico
echo js>dist\assets\main-A.js
echo js>dist\assets\lazy-B.js
echo css>dist\assets\main-C.css
exit /b 0
'@ | Set-Content -LiteralPath (Join-Path $legacy 'npm.cmd') -Encoding ASCII

    Update-Frontend
    Assert-BuildCalls 1 1
    Remove-Item -LiteralPath $node
    Update-Frontend
    Assert-BuildCalls 1 1
    New-Item -ItemType File -Path $node | Out-Null

    $component = Get-Item -LiteralPath (Join-Path $Frontend 'components\Test.vue')
    $time = $component.LastWriteTimeUtc
    Set-Content -LiteralPath $component.FullName -Value 'changed'
    $component.LastWriteTimeUtc = $time
    Update-Frontend
    Set-Content -LiteralPath (Join-Path $Frontend '.env.production') -Value 'X=1'
    Update-Frontend
    Remove-Item -LiteralPath (Join-Path $Frontend 'dist\assets\lazy-B.js')
    Update-Frontend
    Assert-BuildCalls 1 4

    Set-Content -LiteralPath (Join-Path $Frontend 'package-lock.json') -Value 'new deps'
    $failure = Join-Path $Frontend 'fail-build'
    New-Item -ItemType File -Path $failure | Out-Null
    $failed = $false
    try { Update-Frontend } catch { $failed = $true }
    if (-not $failed) { throw 'A failed build was accepted.' }
    Remove-Item -LiteralPath $failure
    Update-Frontend
    Update-Frontend
    Assert-BuildCalls 2 6
    Write-Host 'Verified offline cache hits, source changes, missing chunks and failed build recovery.'
} finally {
    $resolved = (Resolve-Path -LiteralPath $testRoot).Path
    Assert-InDirectory $resolved $PSScriptRoot
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
