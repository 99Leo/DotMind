$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\scripts\build.ps1') -LibraryOnly

function Test-Connectivity([string]$Url, [bool]$Google, $Proxy) {
    $script:probes++
    if ($Google) { return $script:googleReachable }
    return $script:baiduReachable
}

foreach ($case in @(
    @{ Google = $true; Baidu = $true; Expected = 'official' },
    @{ Google = $true; Baidu = $false; Expected = 'official' },
    @{ Google = $false; Baidu = $true; Expected = 'mirror' }
)) {
    $script:DownloadMode = $null
    $script:probes = 0
    $script:googleReachable = $case.Google
    $script:baiduReachable = $case.Baidu
    if ((Get-DownloadMode $null) -ne $case.Expected) { throw 'Incorrect source selected.' }
    if ((Get-DownloadMode $null) -ne $case.Expected -or $script:probes -ne 2) { throw 'Expected both probes and cached selection.' }
}
$script:DownloadMode = $null
$script:googleReachable = $false
$script:baiduReachable = $false
try {
    Get-DownloadMode $null | Out-Null
    throw 'Offline selection should fail.'
} catch {
    if ($_.Exception.Message -eq 'Offline selection should fail.') { throw }
}
Write-Host 'Verified source selection, both probes, caching and offline handling.'

$Project = Join-Path $PSScriptRoot ('.proxy-test-' + [Guid]::NewGuid().ToString('N'))
$legacy = Join-Path $Project 'data\workspace.json'
$current = Join-Path $Project 'draft\.workspace.json'
try {
    New-Item -ItemType Directory -Path (Split-Path -Parent $legacy), (Split-Path -Parent $current) -Force | Out-Null
    if ($null -ne (Get-ProjectProxy)) { throw 'Unexpected initial project proxy.' }
    Set-Content -LiteralPath $legacy -Value '{"downloadProxy":{"enabled":true,"httpProxy":"7890","httpsProxy":""}}' -Encoding ASCII
    if ($null -ne (Get-ProjectProxy)) { throw 'Unexpected proxy outside draft.' }
    Set-Content -LiteralPath $current -Value '{"downloadProxy":{"enabled":true,"httpProxy":"8888","httpsProxy":""}}' -Encoding ASCII
    if ((Get-ProjectProxy).https -ne 'http://127.0.0.1:8888') { throw 'Expected current project proxy.' }
    Set-Content -LiteralPath $current -Value '{}' -Encoding ASCII
    if ($null -ne (Get-ProjectProxy)) { throw 'Expected no proxy when draft settings are empty.' }
    foreach ($invalid in @('{broken', '{"downloadProxy":{"enabled":true,"httpProxy":"invalid"}}')) {
        Set-Content -LiteralPath $current -Value $invalid -Encoding ASCII
        try {
            Get-ProjectProxy | Out-Null
            throw 'Invalid proxy settings should fail.'
        } catch {
            if (-not $_.Exception.Message.Contains($current)) { throw }
        }
    }
    Write-Host 'Verified proxy settings are read only from draft.'
} finally {
    $resolved = (Resolve-Path -LiteralPath $Project).Path
    Assert-InDirectory $resolved $PSScriptRoot
    Assert-OrdinaryDirectory $resolved
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
