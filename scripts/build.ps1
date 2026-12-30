param(
    [switch]$LibraryOnly
)

$ErrorActionPreference = 'Stop'
$env:PSModulePath = "$(Join-Path $PSHOME 'Modules');$env:PSModulePath"
Import-Module (Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1')
Import-Module (Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Management\Microsoft.PowerShell.Management.psd1')
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Project = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$Tools = Join-Path $Project 'tools-local'
$Cache = Join-Path $Tools 'cache'
$Staging = Join-Path $Tools 'staging'
$PythonHome = Join-Path $Tools 'python-3.12.10'
$Python = Join-Path $PythonHome 'tools\python.exe'
$BackendVenv = Join-Path $Project 'backend\.venv-project'
$BackendPython = Join-Path $BackendVenv 'Scripts\python.exe'
$Frontend = Join-Path $Project 'frontend'
$script:DownloadMode = $null
$script:SavedProxy = $null

function Assert-InDirectory([string]$Path, [string]$Directory) {
    $item = [IO.Path]::GetFullPath($Path).TrimEnd('\')
    $parent = [IO.Path]::GetFullPath($Directory).TrimEnd('\') + '\'
    if (-not $item.StartsWith($parent, [StringComparison]::OrdinalIgnoreCase)) {
        throw "路径不在预期的项目目录内：$item"
    }
}

function Assert-OrdinaryDirectory([string]$Path) {
    $item = Get-Item -LiteralPath $Path -Force
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw "目录是链接，无法安全修改：$Path"
    }
}

function Remove-Staging([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return }
    Assert-OrdinaryDirectory $Path
    $resolved = (Resolve-Path -LiteralPath $Path).Path
    Assert-InDirectory $resolved $Staging
    Remove-Item -LiteralPath $resolved -Recurse -Force
}

function Move-WithinProject([string]$Source, [string]$Destination, [string]$AllowedRoot) {
    Assert-OrdinaryDirectory $Source
    Assert-OrdinaryDirectory (Split-Path -Parent $Destination)
    $resolvedSource = (Resolve-Path -LiteralPath $Source).Path
    $resolvedParent = (Resolve-Path -LiteralPath (Split-Path -Parent $Destination)).Path
    $target = Join-Path $resolvedParent (Split-Path -Leaf $Destination)
    Assert-InDirectory $resolvedSource $AllowedRoot
    Assert-InDirectory $target $AllowedRoot
    if (Test-Path -LiteralPath $target) { throw "目标目录已存在，请检查：$target" }
    Move-Item -LiteralPath $resolvedSource -Destination $target
}

function Convert-ProxyAddress([string]$Value) {
    $value = $Value.Trim()
    if (-not $value) { return '' }
    if ($value -match '^\d+$') { $value = "http://127.0.0.1:$value" }
    elseif ($value -notmatch '://') { $value = "http://$value" }
    $uri = $null
    if (-not [Uri]::TryCreate($value, [UriKind]::Absolute, [ref]$uri) -or
        $uri.Scheme -notin @('http', 'https') -or -not $uri.Host -or $uri.Port -lt 1 -or
        $value -notmatch ':\d+/?$' -or $uri.UserInfo -or $uri.Query -or $uri.Fragment -or
        $uri.AbsolutePath -ne '/') {
        throw '已保存的下载代理地址无效，请检查网络设置。'
    }
    return $value.TrimEnd('/')
}

function Get-ProjectProxy {
    $workspace = Join-Path $Project 'draft\.workspace.json'
    if (-not (Test-Path -LiteralPath $workspace)) { return $null }
    try { $data = Get-Content -LiteralPath $workspace -Raw -Encoding UTF8 | ConvertFrom-Json }
    catch { throw "无法读取网络设置，请检查 $workspace。" }
    $config = $data.downloadProxy
    if ($null -eq $config -or $config.enabled -ne $true) { return $null }
    try {
        $http = Convert-ProxyAddress ([string]$config.httpProxy)
        $https = Convert-ProxyAddress ([string]$config.httpsProxy)
        if (-not $http -and -not $https) { throw '已启用下载代理，但没有填写代理地址。' }
    } catch { throw "$($_.Exception.Message) 设置文件为 $workspace。" }
    if (-not $http) { $http = $https }
    if (-not $https) { $https = $http }
    return @{ http = $http; https = $https }
}

function Get-InstallProxy {
    # Only parse the workspace when an installer actually needs network settings.
    if ($null -eq $script:SavedProxy) {
        $script:InstallProxy = Get-ProjectProxy
        $script:SavedProxy = @{}
        if ($script:InstallProxy) {
            foreach ($key in @('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY', 'PIP_PROXY')) {
                $script:SavedProxy[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
                [Environment]::SetEnvironmentVariable($key, $null, 'Process')
            }
            $env:HTTP_PROXY = $script:InstallProxy.http
            $env:HTTPS_PROXY = $script:InstallProxy.https
        }
    }
    return $script:InstallProxy
}

function Set-RequestProxy($Request, [string]$Url, $Proxy) {
    $address = $null
    if ($null -ne $Proxy) {
        $address = if ($Url.StartsWith('https:', [StringComparison]::OrdinalIgnoreCase)) { $Proxy.https } else { $Proxy.http }
    } else {
        $key = if ($Url.StartsWith('https:', [StringComparison]::OrdinalIgnoreCase)) { 'HTTPS_PROXY' } else { 'HTTP_PROXY' }
        $address = [Environment]::GetEnvironmentVariable($key, 'Process')
    }
    if ($address) {
        $webProxy = New-Object Net.WebProxy($address, $false)
        $uri = [Uri]$address
        if ($uri.UserInfo) {
            $parts = $uri.UserInfo.Split(@(':'), 2)
            $password = if ($parts.Length -gt 1) { [Uri]::UnescapeDataString($parts[1]) } else { '' }
            $webProxy.Credentials = New-Object Net.NetworkCredential([Uri]::UnescapeDataString($parts[0]), $password)
        }
        $Request.Proxy = $webProxy
    }
}

function Test-Connectivity([string]$Url, [bool]$Google, $Proxy) {
    $response = $null
    try {
        $request = [Net.HttpWebRequest]::Create($Url)
        $request.UserAgent = 'DotMind-Setup/1.0'
        $request.AllowAutoRedirect = $false
        $request.Timeout = 5000
        $request.ReadWriteTimeout = 5000
        Set-RequestProxy $request $Url $Proxy
        try { $response = $request.GetResponse() }
        catch [Net.WebException] { $response = $_.Exception.Response; if (-not $response) { return $false } }
        $status = [int]$response.StatusCode
        if ($Google) { return $status -eq 204 }
        return $status -ge 200 -and $status -lt 400
    } catch { return $false }
    finally { if ($response) { $response.Dispose() } }
}

function Get-DownloadMode($Proxy) {
    if ($script:DownloadMode) { return $script:DownloadMode }
    Write-Host '正在检测谷歌和百度的网络连接…'
    $google = Test-Connectivity 'https://www.google.com/generate_204' $true $Proxy
    $baidu = Test-Connectivity 'https://www.baidu.com/' $false $Proxy
    if ($google) {
        $script:DownloadMode = 'official'
        Write-Host '网络检测完成：使用默认下载源。'
    } elseif ($baidu) {
        $script:DownloadMode = 'mirror'
        Write-Host '网络检测完成：使用清华源及阿里云镜像。'
    } else { throw '无法连接谷歌和百度，无法选择下载源。请检查网络或下载代理后重试。' }
    return $script:DownloadMode
}

function Download-Verified([string]$Url, [string]$File, [string]$Sha256, $Proxy, [string]$MirrorUrl = '') {
    Assert-InDirectory $File $Cache
    if (Test-Path -LiteralPath $File -PathType Leaf) {
        if ((Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash -eq $Sha256) { return }
        Remove-Item -LiteralPath $File -Force
    }
    if ((Get-DownloadMode $Proxy) -eq 'mirror') {
        if ($MirrorUrl) { $Url = $MirrorUrl }
        else { Write-Host '清华源不提供此运行环境安装包，仍将尝试官方源；如下载失败，请检查代理。' }
    }
    $part = "$File.part"
    Assert-InDirectory $part $Cache
    if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part -Force }
    Write-Host "正在下载 $(Split-Path -Leaf $File)…"
    $response = $null; $inputStream = $null; $outputStream = $null
    try {
        $request = [Net.HttpWebRequest]::Create($Url)
        $request.UserAgent = 'DotMind-Setup/1.0'
        $request.Timeout = 30000
        $request.ReadWriteTimeout = 30000
        Set-RequestProxy $request $Url $Proxy
        $response = $request.GetResponse()
        $inputStream = $response.GetResponseStream()
        $outputStream = [IO.File]::Open($part, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
        $buffer = New-Object byte[] 131072
        $received = [long]0
        $lastReport = [DateTime]::MinValue
        while (($count = $inputStream.Read($buffer, 0, $buffer.Length)) -gt 0) {
            $outputStream.Write($buffer, 0, $count)
            $received += $count
            if (([DateTime]::UtcNow - $lastReport).TotalSeconds -ge 1) {
                $status = ('已下载 {0:N1} MB' -f ($received / 1MB))
                if ($response.ContentLength -gt 0) {
                    $status += (' / {0:N1} MB' -f ($response.ContentLength / 1MB))
                    Write-Progress -Activity '正在准备项目运行环境' -Status $status -PercentComplete ([Math]::Min(100, [int]($received * 100 / $response.ContentLength)))
                } else { Write-Progress -Activity '正在准备项目运行环境' -Status $status }
                $lastReport = [DateTime]::UtcNow
            }
        }
        $outputStream.Close(); $outputStream = $null
        if ((Get-FileHash -LiteralPath $part -Algorithm SHA256).Hash -ne $Sha256) { throw '下载文件校验失败，请检查网络后重试。' }
        Move-Item -LiteralPath $part -Destination $File
    } finally {
        Write-Progress -Activity '正在准备项目运行环境' -Completed
        if ($outputStream) { $outputStream.Dispose() }
        if ($inputStream) { $inputStream.Dispose() }
        if ($response) { $response.Dispose() }
        if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part -Force }
    }
}

function Install-Archive([string]$Url, [string]$ArchiveName, [string]$Hash, [string]$Destination, [string]$Inner, $Proxy, [string]$MirrorUrl = '') {
    if (Test-Path -LiteralPath $Destination) { throw "运行环境目录不完整，请检查：$Destination" }
    $archive = Join-Path $Cache $ArchiveName
    Download-Verified $Url $archive $Hash $Proxy $MirrorUrl
    $stage = Join-Path $Staging ([Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $stage | Out-Null
    try {
        Import-Module (Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Archive\Microsoft.PowerShell.Archive.psd1')
        Expand-Archive -LiteralPath $archive -DestinationPath $stage
        $source = if ($Inner) { Join-Path $stage $Inner } else { $stage }
        if (-not (Test-Path -LiteralPath $source -PathType Container)) { throw '下载的运行环境文件结构不完整。' }
        Move-WithinProject $source $Destination $Tools
    } finally { Remove-Staging $stage }
}

function Update-Backend {
    $requirementsHash = (Get-FileHash -LiteralPath (Join-Path $Project 'backend\requirements.txt') -Algorithm SHA256).Hash
    $marker = Join-Path $Tools 'backend-dependencies.sha256'
    if (Test-Path -LiteralPath $BackendVenv) {
        Assert-OrdinaryDirectory $BackendVenv
        $valid = $false
        if (Test-Path -LiteralPath $BackendPython -PathType Leaf) {
            # Report a matching base before importing packages so failed imports are repaired in place.
            $probe = @'
import os, sys
if not os.path.samefile(sys.base_prefix, sys.argv[1]):
    sys.exit(1)
print('matched', flush=True)
import flask, requests
'@
            $result = & {
                # PowerShell 5.1 otherwise throws on the redirected stderr of a failed import.
                $ErrorActionPreference = 'Continue'
                & $BackendPython -c $probe (Join-Path $PythonHome 'tools') 2>$null
            }
            $valid = $result -contains 'matched'
            if ($valid -and $LASTEXITCODE -eq 0 -and [IO.File]::Exists($marker) -and
                [IO.File]::ReadAllText($marker).Trim() -eq $requirementsHash) { return }
        }
        if (-not $valid) {
            $backup = Join-Path (Join-Path $Project 'backend') ('.venv-project-backup-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
            Move-WithinProject $BackendVenv $backup (Join-Path $Project 'backend')
            Write-Host "已保留原后端环境：$backup"
        }
    }
    Write-Host '正在安装后端依赖…'
    $env:SPARK_MIND_DOWNLOAD_MODE = Get-DownloadMode (Get-InstallProxy)
    & $Python (Join-Path $Project 'backend\setup.py')
    Remove-Item Env:SPARK_MIND_DOWNLOAD_MODE -ErrorAction SilentlyContinue
    if ($LASTEXITCODE -ne 0) { throw '后端依赖安装失败，请检查上面的错误和网络设置。' }
    Set-Content -LiteralPath $marker -Value $requirementsHash -Encoding ASCII
}

function Get-FrontendManifest([IO.FileInfo[]]$Files) {
    # Relative names catch additions, deletions and renames even when timestamps are preserved.
    $entries = foreach ($file in ($Files | Sort-Object FullName)) {
        $name = $file.FullName.Substring($Frontend.Length + 1)
        "$((Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash)  $name"
    }
    return $entries -join "`n"
}

function Get-FrontendOutputManifest {
    $dist = Join-Path $Frontend 'dist'
    if (-not (Test-Path -LiteralPath $dist)) { return }
    Assert-OrdinaryDirectory $dist
    $files = Get-ChildItem -LiteralPath $dist -File -Recurse -Force
    if ($files.Name -contains 'index.html' -and $files.Name -contains 'favicon.ico' -and
        $files.Extension -contains '.js' -and $files.Extension -contains '.css') {
        return Get-FrontendManifest $files
    }
}

function Get-BuildNode {
    $nodeHome = Join-Path $Tools 'node-v22.22.3'
    $legacyHome = Join-Path $Tools 'nvm-1.2.2\v22.22.3'
    if (-not (Test-Path -LiteralPath (Join-Path $nodeHome 'node.exe') -PathType Leaf)) {
        if (Test-Path -LiteralPath (Join-Path $legacyHome 'node.exe') -PathType Leaf) {
            Assert-OrdinaryDirectory (Split-Path -Parent $legacyHome)
            $nodeHome = $legacyHome
        } else {
            Install-Archive 'https://nodejs.org/dist/v22.22.3/node-v22.22.3-win-x64.zip' 'node-v22.22.3-win-x64.zip' '6C8D54F635FEFF4DF76C2CA80F45332EB2FF57D25226EDCE36592E51A177EE33' $nodeHome 'node-v22.22.3-win-x64' (Get-InstallProxy) 'https://mirrors.tuna.tsinghua.edu.cn/nodejs-release/v22.22.3/node-v22.22.3-win-x64.zip'
        }
    }
    Assert-OrdinaryDirectory $nodeHome
    return $nodeHome
}

function Update-Frontend {
    $files = @(Get-ChildItem -LiteralPath $Frontend -File -Force | Where-Object {
        $_.Name -in @('index.html', 'main.ts', 'vite.config.ts', 'tsconfig.json') -or
        $_.Name -like 'package*.json' -or $_.Name -like '.env*'
    })
    foreach ($name in @('assets', 'components', 'utils', 'public')) {
        $dir = Join-Path $Frontend $name
        if (Test-Path -LiteralPath $dir -PathType Container) {
            $files += @(Get-ChildItem -LiteralPath $dir -File -Recurse -Force)
        }
    }
    $source = Get-FrontendManifest $files
    $output = Get-FrontendOutputManifest
    $marker = Join-Path $Tools 'frontend-build.sha256'
    if ($output -and [IO.File]::Exists($marker) -and [IO.File]::ReadAllText($marker) -ceq "$source`n$output") { return }

    $nodeHome = Get-BuildNode
    $npm = Join-Path $nodeHome 'npm.cmd'
    $modules = Join-Path $Frontend 'node_modules'
    if (Test-Path -LiteralPath $modules) { Assert-OrdinaryDirectory $modules }
    $lockHash = (Get-FileHash -LiteralPath (Join-Path $Frontend 'package-lock.json') -Algorithm SHA256).Hash
    $dependencies = Join-Path $Tools 'frontend-dependencies.sha256'
    $oldPath = $env:PATH
    Push-Location -LiteralPath $Frontend
    try {
        $env:PATH = "$nodeHome;$oldPath"
        if (-not (Test-Path -LiteralPath (Join-Path $modules 'vite\bin\vite.js') -PathType Leaf) -or
            -not [IO.File]::Exists($dependencies) -or [IO.File]::ReadAllText($dependencies).Trim() -ne $lockHash) {
            Write-Host '正在安装前端构建依赖…'
            $installArgs = @('ci', '--include=dev', '--no-audit', '--no-fund')
            if ((Get-DownloadMode (Get-InstallProxy)) -eq 'mirror') {
                Write-Host '前端依赖下载源：阿里云 npm 镜像。'
                $installArgs += '--registry=https://registry.npmmirror.com/', '--replace-registry-host=npmjs'
            }
            & $npm @installArgs
            if ($LASTEXITCODE -ne 0) { throw '前端依赖安装失败，请检查上面的错误和网络设置。' }
            Set-Content -LiteralPath $dependencies -Value $lockHash -Encoding ASCII
        }
        Write-Host '正在构建前端…'
        & $npm run build
        if ($LASTEXITCODE -ne 0) { throw '前端构建失败，请检查上面的错误。' }
        $output = Get-FrontendOutputManifest
        if (-not $output) { throw '前端构建结果不完整，请检查 frontend/dist。' }
        [IO.File]::WriteAllText($marker, "$source`n$output")
    } finally {
        Pop-Location
        $env:PATH = $oldPath
    }
}

if ($LibraryOnly) { return }

$buildLock = $null
try {
    if (-not [Environment]::Is64BitOperatingSystem -or $env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { throw '此构建脚本目前需要 64 位 Windows x64。' }
    foreach ($directory in @($Tools, $Cache, $Staging, (Join-Path $Tools 'tmp'))) {
        New-Item -ItemType Directory -Path $directory -Force | Out-Null
        Assert-OrdinaryDirectory $directory
    }
    try { $buildLock = [IO.File]::Open((Join-Path $Tools 'build.lock'), [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None) }
    catch { throw '项目正在构建中。' }
    $env:TEMP = Join-Path $Tools 'tmp'; $env:TMP = $env:TEMP; $env:TMPDIR = $env:TEMP
    $env:PIP_CACHE_DIR = Join-Path $Cache 'pip'; $env:npm_config_cache = Join-Path $Cache 'npm'
    $env:npm_config_prefix = Join-Path $Tools 'npm-global'
    $env:PYTHONUTF8 = '1'; $env:PYTHONNOUSERSITE = '1'; $env:SPARK_MIND_PROJECT_RUNTIME = '1'
    Remove-Item Env:PYTHONHOME -ErrorAction SilentlyContinue
    Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue

    if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
        Install-Archive 'https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg' 'python-3.12.10.zip' '0EB85C2DFCCCCF1B17352DE4C397F69194035B7D37149EACC16F1147D93DE3B8' $PythonHome '' (Get-InstallProxy)
    }
    Assert-OrdinaryDirectory $PythonHome
    Assert-OrdinaryDirectory (Join-Path $PythonHome 'tools')
    $env:PATH = "$(Join-Path $PythonHome 'tools');$env:PATH"

    Update-Backend
    Update-Frontend
    $sdkVersion = '1.0.2903.40'
    $sdk = "microsoft.web.webview2.$sdkVersion.nupkg"
    $package = Join-Path $Cache $sdk
    Download-Verified "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/$sdkVersion/$sdk" $package 'EF128016DD1E51C59178C827ED5B8AA3322C57AFA8675D930F8109505542AD74' (Get-InstallProxy)
    & $Python -B (Join-Path $PSScriptRoot 'build_desktop.py') $package
    if ($LASTEXITCODE -ne 0) { throw '桌面应用构建失败。' }
} catch {
    Write-Host ("构建未完成：" + $_.Exception.Message) -ForegroundColor Red
    exit 1
} finally { if ($buildLock) { $buildLock.Dispose() } }
