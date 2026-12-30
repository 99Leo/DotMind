$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\scripts\build.ps1') -LibraryOnly

$testRoot = Join-Path $PSScriptRoot ('.launcher-test-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $testRoot | Out-Null
try {
    $Tools = Join-Path $testRoot 'tools'
    $Cache = Join-Path $Tools 'cache'
    $Staging = Join-Path $Tools 'staging'
    foreach ($dir in @($Tools, $Cache, $Staging)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    $content = Join-Path $testRoot 'content'
    New-Item -ItemType Directory -Path $content | Out-Null
    Set-Content -LiteralPath (Join-Path $content 'marker.txt') -Value 'fixture' -Encoding ASCII
    $archive = Join-Path $Cache 'fixture.zip'
    Compress-Archive -Path (Join-Path $content '*') -DestinationPath $archive
    $hash = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash
    $destination = Join-Path $Tools 'installed'
    Install-Archive 'https://example.invalid/fixture.zip' 'fixture.zip' $hash $destination '' $null
    if ((Get-Content -LiteralPath (Join-Path $destination 'marker.txt') -Raw).Trim() -ne 'fixture') { throw 'Archive was not installed.' }
    try {
        Install-Archive 'https://example.invalid/fixture.zip' 'fixture.zip' $hash $destination '' $null
        throw 'An existing installation was overwritten.'
    } catch {
        if ($_.Exception.Message -eq 'An existing installation was overwritten.') { throw }
    }
    Write-Host 'Verified archive installation and existing-directory protection.'
} finally {
    $resolved = (Resolve-Path -LiteralPath $testRoot).Path
    Assert-InDirectory $resolved $PSScriptRoot
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
