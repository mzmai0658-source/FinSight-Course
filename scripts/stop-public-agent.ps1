[CmdletBinding()]
param()
$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$meta = Get-Content -LiteralPath (Join-Path $root ".runtime\public\installation.json") -Raw | ConvertFrom-Json
$port = [int]$meta.ports.API_PORT
$listener = Get-NetTCPConnection -LocalAddress "127.0.0.1" -LocalPort $port -State Listen -ErrorAction SilentlyContinue
if (-not $listener) { return }
$launcher = [int](Get-Content -LiteralPath (Join-Path $root ".runtime\course-agent.pid"))
$process = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
$parent = Get-CimInstance Win32_Process -Filter "ProcessId=$launcher"
if ($process.ParentProcessId -ne $launcher -or
    $parent.ExecutablePath -ne (Join-Path $root ".venv\Scripts\python.exe") -or
    $process.CommandLine.TrimEnd() -notmatch "uvicorn src\.api\.main:app --host 127\.0\.0\.1 --port $port$") {
    throw "Cannot establish that this process belongs to the current checkout. Nothing stopped."
}
Stop-Process -Id $process.ProcessId -ErrorAction Stop
Wait-Process -Id $process.ProcessId -Timeout 10 -ErrorAction SilentlyContinue
