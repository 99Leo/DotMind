param([switch]$Desktop)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
Push-Location -LiteralPath (Join-Path $PSScriptRoot '..')
try {
    $python = '.\backend\.venv-project\Scripts\python.exe'
    $node = '.\tools-local\node-v22.22.3\node.exe'
    if (-not (Test-Path -LiteralPath $node -PathType Leaf)) {
        $node = '.\tools-local\nvm-1.2.2\v22.22.3\node.exe'
    }
    $required = @($python, $node, 'tools-local\python-3.12.10\tools\python.exe',
        'frontend\node_modules\vite\bin\vite.js', 'frontend\node_modules\vue\package.json')
    if ($Desktop) { $required += 'DotMind.exe' }
    foreach ($path in $required) {
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
            throw "缺少 $path，请先运行 .\scripts\build.ps1。"
        }
    }

    & $python -X utf8 -B -m unittest discover -s tests -p 'test_*.py'
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & $node --experimental-strip-types --test 'tests/*.test.mjs'
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    foreach ($test in (Get-ChildItem -LiteralPath tests -File -Filter '*_smoke.ps1' | Sort-Object Name)) {
        if (-not $Desktop -and $test.Name -eq 'desktop_smoke.ps1') { continue }
        Write-Host "运行 $($test.Name)"
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $test.FullName
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
} finally {
    Pop-Location
}
