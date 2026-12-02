#requires -Version 5.1
<#
.SYNOPSIS
    Build a portable Windows executable for a Python project with PyInstaller.

.DESCRIPTION
    Picks a Python interpreter, checks/installs PyInstaller, converts a PNG logo
    to a multi-size .ico, generates a portable .spec + version resource, builds
    with --clean, optionally signs, optionally runs the app's --selftest,
    then writes SHA256, build info and build history.

    Run from the project root. Re-run the same command to rebuild.

    The generated .spec resolves paths from its own location (SPECPATH), so it
    can be committed and reused on another machine or folder.

.PARAMETER Entry
    Entry script, e.g. main.py (required unless -ArgsFile supplies it)

.PARAMETER Name
    Output exe name (ASCII recommended). Default: entry file name.

.PARAMETER Icon
    .ico or .png/.jpg. A PNG is converted to icon.ico next to it.

.PARAMETER AddData
    "source;dest" pairs, comma separated: -AddData "assets;assets,drivers;drivers"
    (paths containing a comma must use -ArgsFile)

.PARAMETER ArgsFile
    UTF-8 JSON with the same option names. Values from the file fill in options
    not given on the command line. Use this for CJK ProductName on PowerShell
    5.1, where non-ASCII command-line arguments get mangled.

.PARAMETER SelfTest
    Run the built exe after building and fail the build if it exits non-zero.
    The exe needs a self-test mode, e.g. --selftest <outfile>.
    See references/smoke-test.md.

.PARAMETER SelfTestArg
    Argument line for the self-test. {out} is replaced with the output file
    path. Default: "--selftest {out}"

.PARAMETER SelfTestOut
    Where the self-test writes its report. Default: build\selftest.txt

.PARAMETER Manifest
    Custom Windows application manifest (path or inline XML) for EXE(manifest=).

.PARAMETER DpiManifest
    Generate a manifest that declares per-monitor DPI awareness instead of
    relying on SetProcessDpiAwareness() alone.

.PARAMETER UacAdmin
    Require elevation (EXE uac_admin=True).

.PARAMETER SignThumbprint
    Sign the built exe with signtool using this certificate SHA1 thumbprint.

.PARAMETER StrictWarnings
    Fail the build when PyInstaller emitted hidden-import / missing-lib
    warnings. Default: report them and keep going.

.PARAMETER ForceSpec
    Overwrite an existing .spec whose content differs (old one is kept as
    build\<Name>.spec.old).

.PARAMETER BootstrapVenv
    Create .venv with the found Python when no virtualenv exists.

.PARAMETER NoBuild
    Generate icon / manifest / version info / .spec, then stop before
    PyInstaller. Useful to inspect what the build would produce.

.EXAMPLE
    .\build.ps1 -Entry main.py -Name BisReportTool -Icon assets\logo.png -SelfTest

.EXAMPLE
    .\build.ps1 -ArgsFile build.args.json -SelfTest

.EXAMPLE
    .\build.ps1 -Entry main.py -Name Tool -Icon assets\logo.png -OneDir -Console
#>
param(
    [string]$Entry = "",
    [string]$Name = "",
    [string]$Icon = "",
    [string]$Version = "1.0.0",
    [string]$Company = "",
    [string]$ProductName = "",
    [string]$FileDescription = "",
    [string]$OutDir = "dist",
    [string]$WorkDir = "build",
    [string[]]$AddData = @(),
    [string[]]$HiddenImport = @(),
    [string[]]$Exclude = @(),
    [string]$Python = "",
    [string]$ArgsFile = "",
    [string]$Manifest = "",
    [string]$SignThumbprint = "",
    [string]$SelfTestArg = "--selftest {out}",
    [string]$SelfTestOut = "",
    [int]$SelfTestTimeoutSec = 180,
    [switch]$OneDir,
    [switch]$Console,
    [switch]$SelfTest,
    [switch]$DpiManifest,
    [switch]$UacAdmin,
    [switch]$StrictWarnings,
    [switch]$ForceSpec,
    [switch]$NoBuild,
    [switch]$BootstrapVenv,
    [switch]$SkipInstall,
    [switch]$NoVersionInfo
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Get-Location).Path

function Fail([string]$message) {
    Write-Host ""
    Write-Host "ERROR: $message" -ForegroundColor Red
    exit 1
}

function Info([string]$message) {
    Write-Host $message
}

function Warn([string]$message) {
    Write-Host "WARNING: $message" -ForegroundColor Yellow
}

function PyLit([string]$value) {
    if ($null -eq $value) { return "''" }
    $escaped = $value.Replace("\", "\\").Replace("'", "\'")
    return "'$escaped'"
}

function Write-Utf8NoBom([string]$path, [string]$content) {
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($path, $content, $utf8)
}

function Read-Utf8([string]$path) {
    return [System.IO.File]::ReadAllText($path, [System.Text.Encoding]::UTF8)
}

function Resolve-FullPath([string]$path) {
    if ([System.IO.Path]::IsPathRooted($path)) {
        return [System.IO.Path]::GetFullPath($path)
    }
    return [System.IO.Path]::GetFullPath((Join-Path $ProjectRoot $path))
}

# Emit a spec expression for a path: relative to the spec file when possible,
# so the .spec stays valid after moving the project or cloning it elsewhere.
function SpecPathExpr([string]$fullPath, [string]$root) {
    $literal = PyLit $fullPath
    try {
        $baseUri = New-Object System.Uri(($root.TrimEnd('\') + '\'))
        $targetUri = New-Object System.Uri($fullPath)
        if ($baseUri.Scheme -ne $targetUri.Scheme) { return $literal }
        $rel = [System.Uri]::UnescapeDataString($baseUri.MakeRelativeUri($targetUri).ToString())
        if (-not $rel) { return $literal }
        if ($rel.StartsWith('..') -or [System.IO.Path]::IsPathRooted($rel)) { return $literal }
        $rel = $rel.Replace('\', '/')
        return "os.path.join(ROOT, $(PyLit $rel))"
    } catch {
        return $literal
    }
}

function Set-SwitchFromJson($cfg, [string]$key) {
    if ($null -eq $cfg) { return $false }
    $prop = $cfg.PSObject.Properties[$key]
    if ($null -eq $prop) { return $false }
    return [bool]$prop.Value
}

function Get-JsonValue($cfg, [string]$key) {
    if ($null -eq $cfg) { return $null }
    $prop = $cfg.PSObject.Properties[$key]
    if ($null -eq $prop) { return $null }
    return $prop.Value
}

# Run a native tool and return its exit code.
# PowerShell 5.1 turns anything a native tool writes to stderr into a
# terminating error while $ErrorActionPreference is "Stop" - pip, signtool and
# PyInstaller all write progress/warnings there, so relax it for the call.
function Invoke-Cli {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$Arguments = @(),
        [string]$TeeTo = ""
    )
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        # [string] strips the PowerShell ErrorRecord wrapper ("python.exe : ...")
        # that native stderr otherwise gets, so the log stays readable.
        if ($TeeTo) {
            & $FilePath @Arguments 2>&1 | ForEach-Object { [string]$_ } |
                Tee-Object -FilePath $TeeTo | Out-Host
        } else {
            & $FilePath @Arguments 2>&1 | ForEach-Object { [string]$_ } | Out-Host
        }
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previous
    }
    if ($null -eq $code) { $code = 0 }
    return $code
}

# ---------------------------------------------------------------- args file
# Lets callers keep CJK / long values out of the command line (PowerShell 5.1
# mangles non-ASCII arguments) and makes rebuilds a single short command.
if ($ArgsFile) {
    $argsPath = Resolve-FullPath $ArgsFile
    if (-not (Test-Path -LiteralPath $argsPath)) { Fail "args file not found: $argsPath" }
    try {
        $cfg = (Read-Utf8 $argsPath) | ConvertFrom-Json
    } catch {
        Fail "args file is not valid UTF-8 JSON: $argsPath ($($_.Exception.Message))"
    }
    if (-not $Entry) { $Entry = [string](Get-JsonValue $cfg 'Entry') }
    if (-not $Name) { $Name = [string](Get-JsonValue $cfg 'Name') }
    if (-not $Icon) { $Icon = [string](Get-JsonValue $cfg 'Icon') }
    if (-not $PSBoundParameters.ContainsKey('Version')) { $v = Get-JsonValue $cfg 'Version'; if ($v) { $Version = [string]$v } }
    if (-not $Company) { $Company = [string](Get-JsonValue $cfg 'Company') }
    if (-not $ProductName) { $ProductName = [string](Get-JsonValue $cfg 'ProductName') }
    if (-not $FileDescription) { $FileDescription = [string](Get-JsonValue $cfg 'FileDescription') }
    if (-not $PSBoundParameters.ContainsKey('OutDir')) { $o = Get-JsonValue $cfg 'OutDir'; if ($o) { $OutDir = [string]$o } }
    if (-not $PSBoundParameters.ContainsKey('WorkDir')) { $w = Get-JsonValue $cfg 'WorkDir'; if ($w) { $WorkDir = [string]$w } }
    if (-not $Python) { $Python = [string](Get-JsonValue $cfg 'Python') }
    if (-not $Manifest) { $Manifest = [string](Get-JsonValue $cfg 'Manifest') }
    if (-not $SignThumbprint) { $SignThumbprint = [string](Get-JsonValue $cfg 'SignThumbprint') }
    if (-not $PSBoundParameters.ContainsKey('SelfTestArg')) { $s = Get-JsonValue $cfg 'SelfTestArg'; if ($s) { $SelfTestArg = [string]$s } }
    if (-not $SelfTestOut) { $SelfTestOut = [string](Get-JsonValue $cfg 'SelfTestOut') }
    $timeout = Get-JsonValue $cfg 'SelfTestTimeoutSec'
    if ($timeout -and -not $PSBoundParameters.ContainsKey('SelfTestTimeoutSec')) { $SelfTestTimeoutSec = [int]$timeout }

    if (-not $AddData.Count) { $jsonAdd = Get-JsonValue $cfg 'AddData'; if ($jsonAdd) { $AddData = @($jsonAdd | ForEach-Object { [string]$_ }) } }
    if (-not $HiddenImport.Count) { $jsonHidden = Get-JsonValue $cfg 'HiddenImport'; if ($jsonHidden) { $HiddenImport = @($jsonHidden | ForEach-Object { [string]$_ }) } }
    if (-not $Exclude.Count) { $jsonExclude = Get-JsonValue $cfg 'Exclude'; if ($jsonExclude) { $Exclude = @($jsonExclude | ForEach-Object { [string]$_ }) } }

    if ((Set-SwitchFromJson $cfg 'OneDir')) { $OneDir = [switch]$true }
    if ((Set-SwitchFromJson $cfg 'Console')) { $Console = [switch]$true }
    if ((Set-SwitchFromJson $cfg 'SelfTest')) { $SelfTest = [switch]$true }
    if ((Set-SwitchFromJson $cfg 'DpiManifest')) { $DpiManifest = [switch]$true }
    if ((Set-SwitchFromJson $cfg 'UacAdmin')) { $UacAdmin = [switch]$true }
    if ((Set-SwitchFromJson $cfg 'StrictWarnings')) { $StrictWarnings = [switch]$true }
    if ((Set-SwitchFromJson $cfg 'NoBuild')) { $NoBuild = [switch]$true }
    if ((Set-SwitchFromJson $cfg 'SkipInstall')) { $SkipInstall = [switch]$true }
    if ((Set-SwitchFromJson $cfg 'NoVersionInfo')) { $NoVersionInfo = [switch]$true }
    Info "args   : $argsPath"
}

if (-not $Entry) { Fail "-Entry is required (on the command line or in -ArgsFile)." }

# PowerShell only splits "a,b" into an array when the argument is unquoted, so
# accept both "-HiddenImport a,b" and "-HiddenImport `"a,b`"" (and lists in the
# args file) by normalising here. A comma is never part of a module name.
$HiddenImport = @($HiddenImport | ForEach-Object { if ($_) { $_ -split ',' } } |
    ForEach-Object { $_.Trim() } | Where-Object { $_ })
$Exclude = @($Exclude | ForEach-Object { if ($_) { $_ -split ',' } } |
    ForEach-Object { $_.Trim() } | Where-Object { $_ })
# "-AddData 'a;b,c;d'" = two pairs. Paths containing a comma must go through
# the args file as an array instead.
$AddData = @($AddData | ForEach-Object { if ($_) { $_ -split ',' } } |
    ForEach-Object { $_.Trim() } | Where-Object { $_ })

# ---------------------------------------------------------------- paths
$EntryPath = Resolve-FullPath $Entry
if (-not (Test-Path -LiteralPath $EntryPath)) { Fail "entry not found: $EntryPath" }
if ([System.IO.Path]::GetExtension($EntryPath) -ne ".py") {
    Warn "entry has no .py extension; PyInstaller treats non-.py files as data, not as the script."
}

if (-not $Name) { $Name = [System.IO.Path]::GetFileNameWithoutExtension($EntryPath) }
if ($Name -match '[^\x20-\x7E]') {
    Warn "non-ASCII exe name. Prefer an ASCII file name and put the Chinese name in -ProductName."
}

$OutPath = Resolve-FullPath $OutDir
$WorkPath = Resolve-FullPath $WorkDir
New-Item -ItemType Directory -Force -Path $OutPath | Out-Null
New-Item -ItemType Directory -Force -Path $WorkPath | Out-Null

# ---------------------------------------------------------------- python
$hasVenv = (Test-Path -LiteralPath (Join-Path $ProjectRoot ".venv\Scripts\python.exe")) -or
           (Test-Path -LiteralPath (Join-Path $ProjectRoot "venv\Scripts\python.exe"))

if (-not $Python -and -not $hasVenv -and $BootstrapVenv) {
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if (-not $launcher) { $launcher = Get-Command python -ErrorAction SilentlyContinue }
    if (-not $launcher) { Fail "no Python found; install Python and re-run with -BootstrapVenv." }
    Info "creating .venv with $($launcher.Source) ..."
    if ($launcher.Name -eq "py.exe" -or $launcher.Name -eq "py") {
        $venvExit = Invoke-Cli -FilePath $launcher.Source -Arguments @("-3", "-m", "venv", ".venv")
    } else {
        $venvExit = Invoke-Cli -FilePath $launcher.Source -Arguments @("-m", "venv", ".venv")
    }
    if ($venvExit -ne 0) { Fail "venv creation failed." }
    $pyExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
    if (Test-Path -LiteralPath (Join-Path $ProjectRoot "requirements.txt")) {
        Info "installing requirements.txt into .venv ..."
        $null = Invoke-Cli -FilePath $pyExe -Arguments @("-m", "pip", "install", "--upgrade", "pip")
        $reqExit = Invoke-Cli -FilePath $pyExe -Arguments @("-m", "pip", "install", "-r", (Join-Path $ProjectRoot "requirements.txt"))
        if ($reqExit -ne 0) { Fail "pip install -r requirements.txt failed." }
    }
    $hasVenv = $true
}

if ($Python) {
    $Py = Resolve-FullPath $Python
} elseif (Test-Path -LiteralPath (Join-Path $ProjectRoot ".venv\Scripts\python.exe")) {
    $Py = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
} elseif (Test-Path -LiteralPath (Join-Path $ProjectRoot "venv\Scripts\python.exe")) {
    $Py = Join-Path $ProjectRoot "venv\Scripts\python.exe"
} else {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $cmd) { Fail "python not found. Create a venv first: py -3.12 -m venv .venv (or re-run with -BootstrapVenv)" }
    $Py = $cmd.Source
}

& $Py -c "import sys; assert sys.version_info >= (3, 8)" 2>$null
if ($LASTEXITCODE -ne 0) { Fail "Python >= 3.8 required: $Py" }

$prefix = (& $Py -c "import sys; print(sys.prefix)").Trim()
$pyVer = (& $Py -c "import platform; print(platform.python_version())").Trim()
Info "python : $Py ($pyVer)"
Info "prefix : $prefix"

if ($prefix -match 'anaconda|miniconda|miniforge') {
    Warn "building with a conda base environment bundles conda DLLs and often bloats or breaks the exe."
    Info "         Recommended: py -3.12 -m venv .venv ; .venv\Scripts\python -m pip install -r requirements.txt pyinstaller"
}

& $Py -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    if ($SkipInstall) { Fail "PyInstaller is not installed and -SkipInstall was given." }
    Info "installing PyInstaller ..."
    $piInstallExit = Invoke-Cli -FilePath $Py -Arguments @("-m", "pip", "install", "--upgrade", "pyinstaller>=6.10")
    if ($piInstallExit -ne 0) { Fail "pip install pyinstaller failed." }
}
$piVer = (& $Py -c "import PyInstaller; print(PyInstaller.__version__)").Trim()
Info "pyinst : $piVer"

# ---------------------------------------------------------------- icon
$IconPath = ""
if ($Icon) {
    $IconSource = Resolve-FullPath $Icon
    if (-not (Test-Path -LiteralPath $IconSource)) { Fail "icon not found: $IconSource" }
    $ext = [System.IO.Path]::GetExtension($IconSource).ToLowerInvariant()
    if ($ext -eq ".ico") {
        $IconPath = $IconSource
    } elseif ($ext -in @(".png", ".jpg", ".jpeg", ".bmp", ".webp")) {
        & $Py -c "import PIL" 2>$null
        if ($LASTEXITCODE -ne 0) {
            if ($SkipInstall) { Fail "Pillow is required to convert $ext to .ico. Install it: `"$Py`" -m pip install pillow" }
            Info "installing Pillow (needed for .ico conversion) ..."
            $pillowExit = Invoke-Cli -FilePath $Py -Arguments @("-m", "pip", "install", "pillow")
            if ($pillowExit -ne 0) { Fail "pip install pillow failed." }
        }
        $IconPath = Join-Path (Split-Path $IconSource -Parent) "icon.ico"
        $makeIcon = Join-Path $PSScriptRoot "make_icon.py"
        $iconExit = Invoke-Cli -FilePath $Py -Arguments @($makeIcon, "-i", $IconSource, "-o", $IconPath, "--pad", "4")
        if ($iconExit -ne 0) { Fail "PNG -> ICO conversion failed." }
    } else {
        Fail "unsupported icon type: $ext (use .ico or .png)"
    }
    Info "icon   : $IconPath"
} else {
    Warn "no -Icon given; the exe will use the default PyInstaller icon."
}

# ---------------------------------------------------------------- manifest
$ManifestArg = ""
if ($Manifest) {
    $candidate = Resolve-FullPath $Manifest
    if (Test-Path -LiteralPath $candidate) {
        $ManifestArg = $candidate
    } elseif ($Manifest.TrimStart().StartsWith("<")) {
        $inlinePath = Join-Path $WorkPath "app.manifest"
        Write-Utf8NoBom $inlinePath $Manifest
        $ManifestArg = $inlinePath
    } else {
        Fail "manifest not found: $candidate (pass a path or inline manifest XML)"
    }
} elseif ($DpiManifest) {
    $ManifestArg = Join-Path $WorkPath "app.manifest"
    $manifestXml = @'
<?xml version="1.0" encoding="utf-8"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <application xmlns="urn:schemas-microsoft-com:asm.v3">
    <windowsSettings>
      <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true/pm</dpiAware>
      <dpiAwareness xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">permonitorv2,permonitor</dpiAwareness>
    </windowsSettings>
  </application>
</assembly>
'@
    Write-Utf8NoBom $ManifestArg $manifestXml
}
if ($ManifestArg) { Info "manifest: $ManifestArg" }

# ---------------------------------------------------------------- version info
$VersionFile = ""
if (-not $NoVersionInfo) {
    $VersionFile = Join-Path $WorkPath "version_info.txt"
    $m = [regex]::Match($Version, '(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?')
    if ($m.Success) {
        $v1 = [int]$m.Groups[1].Value
        $v2 = [int]$m.Groups[2].Value
        $v3 = [int]$m.Groups[3].Value
        $v4 = if ($m.Groups[4].Success) { [int]$m.Groups[4].Value } else { 0 }
    } else {
        $v1 = 1; $v2 = 0; $v3 = 0; $v4 = 0
    }
    if (-not $ProductName) { $ProductName = $Name }
    if (-not $FileDescription) { $FileDescription = $ProductName }
    $verTuple = "($v1, $v2, $v3, $v4)"

    $template = @'
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=__TUPLE__,
    prodvers=__TUPLE__,
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [StringStruct('CompanyName', __COMPANY__),
         StringStruct('FileDescription', __DESC__),
         StringStruct('FileVersion', __VERSION__),
         StringStruct('InternalName', __NAME__),
         StringStruct('LegalCopyright', __COPYRIGHT__),
         StringStruct('OriginalFilename', __FILENAME__),
         StringStruct('ProductName', __PRODUCT__),
         StringStruct('ProductVersion', __VERSION__)])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
'@
    $copy = if ($Company) { "Copyright (C) $Company" } else { "" }
    $template = $template.Replace("__TUPLE__", $verTuple)
    $template = $template.Replace("__COMPANY__", (PyLit $Company))
    $template = $template.Replace("__DESC__", (PyLit $FileDescription))
    $template = $template.Replace("__VERSION__", (PyLit $Version))
    $template = $template.Replace("__NAME__", (PyLit $Name))
    $template = $template.Replace("__COPYRIGHT__", (PyLit $copy))
    $template = $template.Replace("__FILENAME__", (PyLit "$Name.exe"))
    $template = $template.Replace("__PRODUCT__", (PyLit $ProductName))
    Write-Utf8NoBom $VersionFile $template
    Info "version: $Version"
}

# ---------------------------------------------------------------- spec
$dataLines = @()
foreach ($pair in $AddData) {
    if (-not $pair) { continue }
    $parts = $pair.Split(";", 2)
    $src = $parts[0].Trim()
    if (-not $src) { continue }
    $dst = if ($parts.Count -gt 1 -and $parts[1].Trim()) { $parts[1].Trim() } else { Split-Path $src -Leaf }
    $srcFull = Resolve-FullPath $src
    if (-not (Test-Path -LiteralPath $srcFull)) { Fail "add-data source not found: $srcFull" }
    $dataLines += "    ($(SpecPathExpr $srcFull $ProjectRoot), $(PyLit $dst)),"
}

$hiddenLines = @()
foreach ($h in $HiddenImport) { if ($h) { $hiddenLines += "    $(PyLit $h)," } }

$excludeLines = @()
foreach ($e in $Exclude) { if ($e) { $excludeLines += "    $(PyLit $e)," } }

$iconLit = if ($IconPath) { SpecPathExpr $IconPath $ProjectRoot } else { "None" }
$consoleLit = if ($Console) { "True" } else { "False" }
$versionLit = if ($VersionFile) { SpecPathExpr $VersionFile $ProjectRoot } else { "None" }
$entryLit = SpecPathExpr $EntryPath $ProjectRoot
$nameLit = PyLit $Name
$manifestLit = if ($ManifestArg) { SpecPathExpr $ManifestArg $ProjectRoot } else { "None" }
$manifestLine = if ($ManifestArg) { "`r`n    manifest=$manifestLit," } else { "" }
$uacLine = if ($UacAdmin) { "`r`n    uac_admin=True," } else { "" }

# Entry outside the project root (rare): add its folder to pathex so analysis
# still finds sibling modules.
$pathExtra = ""
$entryDir = Split-Path -Path $EntryPath -Parent
$normRoot = $ProjectRoot.TrimEnd('\', '/')
$normEntryDir = $entryDir.TrimEnd('\', '/')
if ($normEntryDir -ne $normRoot) {
    try {
        $rootUri = New-Object System.Uri(($normRoot + '\'))
        $dirUri = New-Object System.Uri(($normEntryDir + '\'))
        $relDir = [System.Uri]::UnescapeDataString($rootUri.MakeRelativeUri($dirUri).ToString())
        if ($relDir.StartsWith('..') -or [System.IO.Path]::IsPathRooted($relDir)) {
            $pathExtra = ", $(PyLit $entryDir)"
        }
    } catch {
        $pathExtra = ", $(PyLit $entryDir)"
    }
}

$datasBlock = if ($dataLines.Count) { $dataLines -join "`r`n" } else { "    # (os.path.join(ROOT, 'assets'), 'assets')," }
$hiddenBlock = if ($hiddenLines.Count) { $hiddenLines -join "`r`n" } else { "    # 'module_name'," }
$excludeBlock = if ($excludeLines.Count) { $excludeLines -join "`r`n" } else { "    # 'pytest'," }

$common = @'
# Generated by the pyinstaller-portable skill. Re-run build.ps1 instead of
# hand-editing; keep this file in version control for reproducible builds.
#
# ROOT resolves from this spec file, so the spec keeps working after the
# project is moved or cloned to another path / machine.
import os

_spec_home = os.path.abspath(SPECPATH)
ROOT = _spec_home if os.path.isdir(_spec_home) else os.path.dirname(_spec_home)

datas = [
__DATAS__
]
hiddenimports = [
__HIDDEN__
]
excludes = [
__EXCLUDES__
]

a = Analysis(
    [__ENTRY__],
    pathex=[ROOT__PATHEXTRA__],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
'@

if ($OneDir) {
    $tail = @'

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=__NAME__,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=__CONSOLE__,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=__ICON__,
    version=__VERSIONFILE__,__MANIFEST_LINE____UAC_LINE__
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=__NAME__,
    contents_directory='_internal',
)
'@
} else {
    $tail = @'

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=__NAME__,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=__CONSOLE__,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=__ICON__,
    version=__VERSIONFILE__,__MANIFEST_LINE____UAC_LINE__
)
'@
}

$spec = $common.Replace("__DATAS__", $datasBlock)
$spec = $spec.Replace("__HIDDEN__", $hiddenBlock)
$spec = $spec.Replace("__EXCLUDES__", $excludeBlock)
$spec = $spec.Replace("__ENTRY__", $entryLit)
$spec = $spec.Replace("__PATHEXTRA__", $pathExtra)
$spec = $spec + $tail
$spec = $spec.Replace("__NAME__", $nameLit)
$spec = $spec.Replace("__CONSOLE__", $consoleLit)
$spec = $spec.Replace("__ICON__", $iconLit)
$spec = $spec.Replace("__VERSIONFILE__", $versionLit)
$spec = $spec.Replace("__MANIFEST_LINE__", $manifestLine)
$spec = $spec.Replace("__UAC_LINE__", $uacLine)

# Normalise to CRLF so the committed spec has no mixed line endings.
$spec = ($spec -replace "`r`n", "`n") -replace "`n", "`r`n"

$specPath = Join-Path $ProjectRoot "$Name.spec"
if ((Test-Path -LiteralPath $specPath) -and -not $ForceSpec) {
    $oldSpec = Read-Utf8 $specPath
    if ($oldSpec.Trim() -ne $spec.Trim()) {
        $oldCopy = Join-Path $WorkPath "$Name.spec.old"
        Write-Utf8NoBom $oldCopy $oldSpec
        Fail "existing $Name.spec differs from what this build would generate. Previous file saved to $oldCopy. Re-run with -ForceSpec to overwrite (build.ps1 owns this file; don't hand-edit it)."
    }
}
Write-Utf8NoBom $specPath $spec
Info "spec   : $specPath"

if ($NoBuild) {
    Info ""
    Info "-NoBuild set: icon / manifest / version info / .spec generated, PyInstaller not run."
    exit 0
}

# ---------------------------------------------------------------- build
Info ""
Info "building ($(if ($OneDir) { 'onedir' } else { 'onefile' }), console=$consoleLit) ..."
$logPath = Join-Path $WorkPath "pyinstaller.log"
$buildExit = Invoke-Cli -FilePath $Py -TeeTo $logPath -Arguments @(
    "-m", "PyInstaller", "--noconfirm", "--clean",
    "--distpath", $OutPath, "--workpath", $WorkPath, $specPath)
if ($buildExit -ne 0) {
    Write-Host "last log lines:" -ForegroundColor Yellow
    Get-Content -LiteralPath $logPath -Tail 15 | ForEach-Object { Write-Host "  $_" }
    Fail "PyInstaller failed (exit $buildExit). Full log: $logPath"
}

# Hidden-import / missing-library warnings mean "the code imported something
# PyInstaller could not see" - the classic boot-only ModuleNotFoundError.
$warnPatterns = @('Hidden import .+ not found', 'lib not found', 'Library not found', 'Unable to find')
$warnHits = @(Select-String -LiteralPath $logPath -Pattern $warnPatterns -CaseSensitive:$false)
$warnCount = $warnHits.Count
$warnFile = Join-Path $WorkPath "pyinstaller-warnings.txt"
if ($warnCount) {
    $warnHits | ForEach-Object { "$($_.LineNumber): $($_.Line.Trim())" } | Set-Content -LiteralPath $warnFile -Encoding UTF8
    Warn "PyInstaller reported $warnCount import/library warning(s):"
    $warnHits | Select-Object -First 10 | ForEach-Object { Write-Host "  $($_.Line.Trim())" -ForegroundColor Yellow }
    if ($warnCount -gt 10) { Info "  ... see $warnFile" }
    Info "  If the exe crashes at startup with ModuleNotFoundError, add those modules with -HiddenImport, then rebuild."
    if ($StrictWarnings) { Fail "-StrictWarnings is set and PyInstaller emitted $warnCount warning(s)." }
} else {
    if (Test-Path -LiteralPath $warnFile) { Remove-Item -LiteralPath $warnFile -Force }
}

if ($OneDir) {
    $exePath = Join-Path (Join-Path $OutPath $Name) "$Name.exe"
} else {
    $exePath = Join-Path $OutPath "$Name.exe"
}
if (-not (Test-Path -LiteralPath $exePath)) { Fail "build reported success but exe is missing: $exePath" }

# ---------------------------------------------------------------- sign
$signed = $false
if ($SignThumbprint) {
    $signtool = (Get-Command signtool.exe -ErrorAction SilentlyContinue).Source
    if (-not $signtool) {
        $kits = Join-Path ${env:ProgramFiles(x86)} "Windows Kits\10\bin"
        if (Test-Path -LiteralPath $kits) {
            $signtool = Get-ChildItem -LiteralPath $kits -Recurse -Filter signtool.exe -ErrorAction SilentlyContinue |
                Where-Object { $_.FullName -match '\\x64\\' } |
                Select-Object -Last 1 -ExpandProperty FullName
        }
    }
    if (-not $signtool) { Fail "signtool.exe not found; install the Windows SDK or drop -SignThumbprint." }
    Info "signing: $signtool"
    $signExit = Invoke-Cli -FilePath $signtool -Arguments @(
        "sign", "/sha1", $SignThumbprint, "/fd", "SHA256",
        "/tr", "http://timestamp.digicert.com", "/td", "SHA256", "/v", $exePath)
    if ($signExit -ne 0) { Fail "signtool failed (exit $signExit)." }
    $signed = $true
}

# ---------------------------------------------------------------- selftest
$selfTestStatus = "skipped"
if ($SelfTest) {
    $stOut = if ($SelfTestOut) { Resolve-FullPath $SelfTestOut } else { Join-Path $WorkPath "selftest.txt" }
    if (Test-Path -LiteralPath $stOut) { Remove-Item -LiteralPath $stOut -Force }
    $argLine = $SelfTestArg.Replace("{out}", "`"$stOut`"")
    Info "selftest: $exePath $argLine"
    $proc = Start-Process -FilePath $exePath -ArgumentList $argLine -PassThru `
        -WorkingDirectory (Split-Path -Path $exePath -Parent)
    if (-not $proc.WaitForExit($SelfTestTimeoutSec * 1000)) {
        try { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue } catch { }
        Fail "selftest timed out after $SelfTestTimeoutSec s. The exe may be waiting for input, or the self-test never returns."
    }
    $code = $proc.ExitCode
    $content = if (Test-Path -LiteralPath $stOut) { Read-Utf8 $stOut } else { "" }
    if ($content) {
        Info "--- selftest output ($stOut) ---"
        Write-Host $content.TrimEnd()
        Info "--- end selftest output ---"
    }
    if (-not $content) {
        Fail "selftest produced no report at $stOut (exit code $code). Does the exe support $SelfTestArg ?"
    }
    if ($content -match 'SELFTEST FAILED') { Fail "selftest reported SELFTEST FAILED (exit code $code). See $stOut" }
    if ($code -ne 0) { Fail "selftest exited with $code. See $stOut" }
    $selfTestStatus = "OK"
    Info "selftest: OK" -ForegroundColor Green
}

# ---------------------------------------------------------------- report
$hash = (Get-FileHash -LiteralPath $exePath -Algorithm SHA256).Hash
$sizeMb = [math]::Round((Get-Item -LiteralPath $exePath).Length / 1MB, 2)
$shaFile = Join-Path $OutPath "SHA256.txt"
"$hash *$Name.exe" | Set-Content -LiteralPath $shaFile -Encoding ASCII

$totalMb = $sizeMb
if ($OneDir) {
    $totalMb = [math]::Round(((Get-ChildItem -LiteralPath (Join-Path $OutPath $Name) -Recurse -File |
        Measure-Object -Property Length -Sum).Sum) / 1MB, 2)
}

$mode = if ($OneDir) { 'onedir' } else { 'onefile' }

# Size history: qa.md asks for "compared with the last build"; BUILD_INFO.txt
# is overwritten every run, so keep an append-only record too.
$historyPath = Join-Path $OutPath "BUILD_HISTORY.tsv"
$previousMb = $null
if (Test-Path -LiteralPath $historyPath) {
    $rows = Get-Content -LiteralPath $historyPath | Where-Object { $_ -and -not $_.StartsWith('built' + "`t") }
    foreach ($row in $rows) {
        $cols = $row.Split("`t")
        if ($cols.Count -ge 5 -and $cols[1] -eq $Name -and $cols[3] -eq $mode) {
            $previousMb = [double]$cols[4]
        }
    }
}
if (-not (Test-Path -LiteralPath $historyPath)) {
    "built`tname`tversion`tmode`tsizeMB`tsha256" | Set-Content -LiteralPath $historyPath -Encoding UTF8
}
"$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')`t$Name`t$Version`t$mode`t$totalMb`t$hash" |
    Add-Content -LiteralPath $historyPath -Encoding UTF8
if ($previousMb -and $previousMb -gt 0) {
    $growthPct = [math]::Round((($totalMb - $previousMb) / $previousMb) * 100, 1)
    if ($growthPct -ge 20) {
        Warn "size grew from $previousMb MB to $totalMb MB (+$growthPct%). Check for a stray heavyweight dependency (pandas/numpy/anaconda) before shipping."
    }
}

$info = @(
    "name        : $Name",
    "version     : $Version",
    "built       : $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')",
    "python      : $pyVer ($Py)",
    "pyinstaller : $piVer",
    "mode        : $mode",
    "console     : $consoleLit",
    "manifest    : $(if ($ManifestArg) { $ManifestArg } else { '(default)' })",
    "uac_admin   : $($UacAdmin.IsPresent)",
    "signed      : $signed",
    "selftest    : $selfTestStatus",
    "warnings    : $warnCount",
    "exe         : $exePath",
    "exe size    : $sizeMb MB",
    "total size  : $totalMb MB",
    "sha256      : $hash"
)
$info | Set-Content -LiteralPath (Join-Path $OutPath "BUILD_INFO.txt") -Encoding UTF8

Info ""
$info | ForEach-Object { Write-Host $_ }
Info ""
Info "NEXT: test on a machine without Python, and from a path with spaces/CJK." -ForegroundColor Green
if (-not $signed) { Info "NOTE: unsigned exe -> SmartScreen may warn on first run. Tell users, or pass -SignThumbprint." -ForegroundColor Yellow }
if (-not $SelfTest) { Info "NOTE: no self-test ran. Pass -SelfTest so a missing module fails this build, not the user's first launch." -ForegroundColor Yellow }

# Native tools write progress to stderr, which leaves $? false; be explicit so
# CI and callers see 0 on success (every failure path calls Fail -> exit 1).
exit 0
