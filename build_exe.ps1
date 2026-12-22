[CmdletBinding()]
param(
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

$venv = Join-Path $PSScriptRoot ".build-venv"
$venvPython = Join-Path $venv "Scripts\python.exe"

if (-not (Test-Path -LiteralPath $venvPython)) {
    Write-Host "正在创建打包环境..."
    & $Python -m venv $venv
    if ($LASTEXITCODE -ne 0) {
        throw "创建打包环境失败。请确认已安装 Python 3.10 或更新版本。"
    }
}

Write-Host "正在安装 PyInstaller..."
& $venvPython -m pip install --disable-pip-version-check --quiet "pyinstaller==6.22.3"
if ($LASTEXITCODE -ne 0) {
    throw "安装 PyInstaller 失败，请检查网络连接。"
}

Write-Host "正在生成单文件 EXE..."
& $venvPython -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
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

$file = Get-Item -LiteralPath $exe
$hash = Get-FileHash -LiteralPath $exe -Algorithm SHA256
Write-Host ""
Write-Host "已生成：$($file.FullName)"
Write-Host "大小：$([math]::Round($file.Length / 1MB, 2)) MB"
Write-Host "SHA256：$($hash.Hash)"
