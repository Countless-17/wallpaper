[CmdletBinding()]
param(
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

# Keep installer scratch files inside the project. Besides being tidy, this
# avoids the sandbox TEMP folder when the project is built from DSH.
$buildTemp = Join-Path $PSScriptRoot ".build-tmp"
New-Item -ItemType Directory -Force -Path $buildTemp | Out-Null
$env:TEMP = $buildTemp
$env:TMP = $buildTemp

# Python 3.14 on Windows creates temp folders with a restrictive ACL that a
# sandboxed build process (for example, one launched from DSH) cannot clean
# up.  A tiny sitecustomize shim only for this build lets pip use normal
# inherited permissions; it does not affect the packaged application.
$buildSupport = Join-Path $buildTemp "support"
New-Item -ItemType Directory -Force -Path $buildSupport | Out-Null
@'
import os
import tempfile


def _mkdtemp_compatible(suffix=None, prefix=None, dir=None):
    prefix, suffix, dir, output_type = tempfile._sanitize_params(prefix, suffix, dir)
    names = tempfile._get_candidate_names()
    if output_type is bytes:
        names = map(os.fsencode, names)
    for attempt in range(tempfile.TMP_MAX):
        name = next(names)
        path = os.path.join(dir, prefix + name + suffix)
        try:
            os.mkdir(path)
        except FileExistsError:
            continue
        except PermissionError:
            if os.name == "nt" and os.path.isdir(dir) and attempt < tempfile.TMP_MAX - 1:
                continue
            raise
        return os.path.abspath(path)
    raise FileExistsError("No usable temporary directory name found")


tempfile.mkdtemp = _mkdtemp_compatible
'@ | Set-Content -LiteralPath (Join-Path $buildSupport "sitecustomize.py") -Encoding ASCII
$env:PYTHONPATH = $buildSupport

$venv = Join-Path $PSScriptRoot ".build-venv"
$venvPython = Join-Path $venv "Scripts\python.exe"

if (-not (Test-Path -LiteralPath $venvPython)) {
    Write-Host "正在创建打包环境..."
    # --without-pip keeps venv from invoking ensurepip in isolated mode, where
    # our build-only sitecustomize shim would not be loaded on Windows.
    & $Python -m venv --without-pip $venv
    if ($LASTEXITCODE -ne 0) {
        throw "创建打包环境失败。请确认已安装 Python 3.10 或更新版本。"
    }
    & $venvPython -m ensurepip --upgrade --default-pip
    if ($LASTEXITCODE -ne 0) {
        throw "初始化 pip 失败。请确认已安装 Python 3.10 或更新版本。"
    }
}

Write-Host "正在安装 PyInstaller 与 Pillow..."
& $venvPython -m pip install --disable-pip-version-check --quiet "pyinstaller==6.22.3" "pillow==13.0.0"
if ($LASTEXITCODE -ne 0) {
    Write-Host "默认软件源不可用，改为从阿里云镜像安装..."
    & $venvPython -m pip install --disable-pip-version-check --quiet --index-url "https://mirrors.aliyun.com/pypi/simple/" "pyinstaller==6.22.3" "pillow==13.0.0"
}
if ($LASTEXITCODE -ne 0) {
    Write-Host "阿里云镜像不可用，改为从 pypi.org 安装..."
    & $venvPython -m pip install --disable-pip-version-check --quiet --index-url "https://pypi.org/simple" "pyinstaller==6.22.3" "pillow==13.0.0"
}
if ($LASTEXITCODE -ne 0) {
    throw "安装打包依赖失败，请检查网络连接。"
}

Write-Host "正在生成单文件 EXE..."
& $venvPython -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --runtime-tmpdir "%USERPROFILE%\AppData\LocalLow\LightWallpaper\Runtime" `
    --name "LightWallpaper" `
    --distpath (Join-Path $PSScriptRoot "dist") `
    --workpath (Join-Path $PSScriptRoot "build") `
    --specpath (Join-Path $PSScriptRoot "build") `
    (Join-Path $PSScriptRoot "wallpaper_gui.py")
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller 打包失败。"
}

$exe = Join-Path $PSScriptRoot "dist\LightWallpaper.exe"
if (-not (Test-Path -LiteralPath $exe)) {
    throw "打包结束但未找到 $exe。"
}

# One-file EXEs unpack their libraries into a temporary folder. A workspace
# opened from DSH can carry a Low integrity label, and Windows may start the
# EXE at Low integrity too; a normal %TEMP% folder then rejects the restricted
# extraction directory. AppData\LocalLow already exists, is explicitly
# writable at that level, and is also fine for a normal Medium-integrity
# launch, so extract there with --runtime-tmpdir. We use an application
# subdirectory instead of LocalLow root so the bootloader's temporary-name
# probe only touches our own folder. The bootloader creates the Runtime
# directory tree itself on first launch.

$file = Get-Item -LiteralPath $exe
$hash = Get-FileHash -LiteralPath $exe -Algorithm SHA256
Write-Host ""
Write-Host "已生成：$($file.FullName)"
Write-Host "大小：$([math]::Round($file.Length / 1MB, 2)) MB"
Write-Host "SHA256：$($hash.Hash)"

$versionMatch = Select-String -LiteralPath (Join-Path $PSScriptRoot "wallpaper.py") -Pattern '^VERSION = "([^"]+)"$' | Select-Object -First 1
if (-not $versionMatch) {
    throw "无法从 wallpaper.py 读取应用版本号。"
}
$version = $versionMatch.Matches[0].Groups[1].Value
$releaseZip = Join-Path $PSScriptRoot "dist\LightWallpaper-$version.zip"
$releaseFiles = @($exe, (Join-Path $PSScriptRoot "README.md"))
Compress-Archive -LiteralPath $releaseFiles -DestinationPath $releaseZip -Force
$zipFile = Get-Item -LiteralPath $releaseZip
$zipHash = Get-FileHash -LiteralPath $releaseZip -Algorithm SHA256
Write-Host ""
Write-Host "已生成发布包：$($zipFile.FullName)"
Write-Host "大小：$([math]::Round($zipFile.Length / 1MB, 2)) MB"
Write-Host "SHA256：$($zipHash.Hash)"
# `.build-tmp` is ignored by Git and can be removed manually after a build.
