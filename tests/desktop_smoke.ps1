$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$staging = Join-Path $root 'tools-local\staging'
$testDir = Join-Path $staging ('desktop-' + [Guid]::NewGuid().ToString('N'))
$fixture = Join-Path $testDir '桌面 验证'
New-Item -ItemType Directory -Path $fixture -Force | Out-Null
try {
    $app = Join-Path $fixture 'DotMind.exe'
    $runner = Join-Path $fixture 'DesktopSmoke.exe'
    Copy-Item -LiteralPath (Join-Path $root 'DotMind.exe') -Destination $app
    New-Item -ItemType File -Path (Join-Path $fixture 'isolated.test') | Out-Null
    & "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /codepage:65001 /target:winexe /platform:x64 /reference:Microsoft.CSharp.dll /reference:System.Windows.Forms.dll /reference:System.Drawing.dll "/out:$runner" (Join-Path $PSScriptRoot 'DesktopSmoke.cs')
    if ($LASTEXITCODE) { throw 'Smoke test compilation failed.' }
    foreach ($round in 'create','reopen') {
        if ($round -eq 'reopen') { New-Item -ItemType File -Path (Join-Path $fixture 'reopen.test') | Out-Null }
        $process = Start-Process -FilePath $runner -WorkingDirectory $fixture -WindowStyle Hidden -PassThru
        if (-not $process.WaitForExit(45000)) {
            $process.Kill()
            $process.WaitForExit()
            throw 'No response from packaged app.'
        }
        if ($process.ExitCode) { throw "Desktop smoke test failed ($($process.ExitCode))." }
    }
    Write-Host 'Verified packaged UI, data bridge, save on close and reopen.'
} finally {
    $log = Join-Path $fixture 'result.txt'
    if (Test-Path -LiteralPath $log) { Get-Content -LiteralPath $log -Encoding UTF8 }
    $resolved = (Resolve-Path -LiteralPath $testDir).Path
    if ($resolved -ne $testDir -or (Split-Path -Parent $resolved) -ne $staging) { throw 'Unexpected test path.' }
    foreach ($dir in @($resolved,$staging,(Split-Path -Parent $staging))) {
        if ((Get-Item -LiteralPath $dir -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected link.' }
    }
    if (Get-ChildItem -LiteralPath $resolved -Force -Recurse | Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint }) { throw 'Unexpected link.' }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
