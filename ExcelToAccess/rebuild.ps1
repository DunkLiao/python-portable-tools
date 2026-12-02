#requires -Version 5.1
<#
.SYNOPSIS
    重新建置 ExcelToAccess.exe。

.DESCRIPTION
    在 ExcelToAccess 資料夾執行，會呼叫專案的 pyinstaller-portable 技能腳本，
    使用專案根目錄的 .venv 與本資料夾的 build.args.json。輸出在 dist\。

.EXAMPLE
    .\rebuild.ps1
#>
$ErrorActionPreference = "Stop"

$ToolDir = $PSScriptRoot
$BuildScript = Join-Path $ToolDir "..\.agents\skills\pyinstaller-portable\scripts\build.ps1"
$ArgsFile = Join-Path $ToolDir "build.args.json"
$Python = Join-Path $ToolDir "..\.venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $BuildScript)) { throw "找不到建置腳本：$BuildScript" }
if (-not (Test-Path -LiteralPath $ArgsFile)) { throw "找不到建置設定：$ArgsFile" }
if (-not (Test-Path -LiteralPath $Python)) { throw "找不到 Python：$Python（請先在專案根目錄建立 .venv）" }

# build.ps1 以「目前工作目錄」解析相對路徑，先切到本資料夾再呼叫。
Push-Location -LiteralPath $ToolDir
try {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $BuildScript -ArgsFile $ArgsFile -Python $Python
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
