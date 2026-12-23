[CmdletBinding()]
param(
    [string]$LocalAssets = "",
    [switch]$SkipModels,
    [switch]$RestoreOnly,
    [switch]$CheckOnly,
    [switch]$CheckVersions,
    [switch]$TestOnline,
    [switch]$RestartAgent,
    [int]$PortOffset = 0
)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$env:PYTHONUTF8 = "1"
$env:PYTHONNOUSERSITE = "1"
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PIP_DISABLE_PIP_VERSION_CHECK = "1"
$python = Join-Path $PWD ".venv\Scripts\python.exe"
if ((Test-Path .env) -and -not (Test-Path .runtime\public\installation.json)) {
    throw "Use a fresh checkout. This directory already has a private .env."
}
if ($RestoreOnly -and ($CheckOnly -or $CheckVersions -or $RestartAgent -or $TestOnline)) {
    throw "RestoreOnly cannot be combined with service checks."
}
if ($CheckOnly -and $RestartAgent) { throw "Choose one operation." }
if (-not (Test-Path -LiteralPath $python)) {
    if ($CheckOnly) { throw "Install the course first." }
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        & py.exe -3.11 -m venv .venv
    } else {
        & python.exe -m venv .venv
    }
    if ($LASTEXITCODE -ne 0) { throw "Install Python 3.11 x64 with venv and pip." }
}
$flags = @()
if ($LocalAssets) { $flags += @("--local", (Resolve-Path -LiteralPath $LocalAssets).Path) }
if ($PortOffset) { $flags += @("--port-offset", "$PortOffset") }
if ($RestoreOnly) { $flags += "--restore-only" }
if ($SkipModels) { $flags += "--skip-models" }
if ($CheckOnly) { $flags += "--check-only" }
if ($TestOnline) { $flags += "--online" }
if ($CheckVersions) { $flags += "--versions" }
if ($RestartAgent) { $flags += "--restart-agent" }
& $python -u scripts\install_public.py @flags
if ($LASTEXITCODE -ne 0) { throw "Deployment stopped. Fix the reported error, then retry the same command." }
