[CmdletBinding()]
param()
$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $root
$python = Join-Path $root ".venv\Scripts\python.exe"
$homeDir = Join-Path $root ".local_runtime"
$owned = Join-Path $root ".runtime\public\installation.json"
if (-not (Test-Path -LiteralPath $owned)) { throw "No public installation here." }
& $python scripts/public_database.py --config
if ($LASTEXITCODE -ne 0) { throw "Installation identity mismatch." }
$meta = Get-Content -LiteralPath $owned -Raw | ConvertFrom-Json
$ports = $meta.ports
function Get-InstallationProcess([int]$Port, [string]$Image) {
    $listener = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
    if (-not $listener.Count) { return }
    $ids = @($listener.OwningProcess | Sort-Object -Unique)
    if ($ids.Count -ne 1) { throw "Multiple processes use port $Port." }
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$($ids[0])"
    if ($proc.Name -ne $Image) { throw "Unexpected program on port $Port." }
    return $proc
}
$ui = Get-InstallationProcess $ports.COURSE_UI_PORT "node.exe"
$java = Get-InstallationProcess $ports.SERVER_PORT "java.exe"
$redis = Get-InstallationProcess $ports.REDIS_PORT "redis-server.exe"
$rabbit = Get-InstallationProcess $ports.RABBITMQ_PORT "erl.exe"
$mysql = Get-InstallationProcess $ports.DB_PORT "mysqld.exe"
if ($ui -and ($ui.ProcessId -ne [int](Get-Content ".runtime\course-ui.pid") -or
        $ui.CommandLine -notmatch "node_modules/vite/bin/vite.js --host 127\.0\.0\.1 --port $($ports.COURSE_UI_PORT) --strictPort")) {
    throw "Unrecognized Vue process."
}
if ($java) {
    $latest = Get-ChildItem -LiteralPath ".runtime\logs" -Filter "course-api*.out" |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($java.ProcessId -ne [int](Get-Content ".runtime\course-api.pid") -or
        $java.CommandLine -notmatch 'backend-java/target/finsight-api-3.1.0.jar' -or
        -not (Select-String -LiteralPath $latest.FullName -SimpleMatch -Pattern "$root\backend-java\target" -Quiet)) {
        throw "Unrecognized Spring process."
    }
}
if ($redis -and -not $redis.CommandLine.Contains("$homeDir\redis.conf")) { throw "Unrecognized Redis process." }
if ($rabbit -and -not $rabbit.ExecutablePath.StartsWith("$homeDir\native\erlang\",[StringComparison]::OrdinalIgnoreCase)) {
    throw "Unrecognized RabbitMQ process."
}
if ($mysql -and -not $mysql.CommandLine.Contains("$root\.runtime\public\mysql\instance")) { throw "Unrecognized MySQL process." }
& "$PSScriptRoot\stop-public-agent.ps1"
if ($ui) { Stop-Process -Id $ui.ProcessId }
if ($java) { Stop-Process -Id $java.ProcessId }
if ($rabbit) {
    $env:ERLANG_HOME = Join-Path $homeDir "native\erlang"
    $env:RABBITMQ_BASE = Join-Path $homeDir "rabbitmq"
    $env:RABBITMQ_ERLANG_COOKIE = (Get-Content -LiteralPath "$env:RABBITMQ_BASE\node.cookie" -Raw).Trim()
    $env:ERL_FLAGS = "-setcookie $env:RABBITMQ_ERLANG_COOKIE +S 2:2"
    $env:RABBITMQ_NODENAME = "fs_" + $meta.token.Substring(0,10) + "@localhost"
    $ctl = Get-ChildItem -Path "$homeDir\native\rabbitmq\*\sbin\rabbitmqctl.bat" | Select-Object -First 1
    & $ctl.FullName -n $env:RABBITMQ_NODENAME shutdown
    if ($LASTEXITCODE -ne 0) { throw "RabbitMQ could not shut down." }
}
if ($redis) {
    & $python scripts/stop_public_redis.py
    if ($LASTEXITCODE -ne 0) { throw "Redis could not shut down." }
}
if ($mysql) {
    & $python scripts/public_database.py --stop
    if ($LASTEXITCODE -ne 0) { throw "MySQL could not shut down." }
}
$allPorts = @($ports.PSObject.Properties.Value)
for ($i=0; $i -lt 15; $i++) {
    $open = @(Get-NetTCPConnection -State Listen | Where-Object { $allPorts -contains $_.LocalPort })
    if (-not $open.Count) { Write-Output "Local FinSight services stopped. Data retained."; return }
    Start-Sleep -Seconds 1
}
throw "Some local ports are still occupied. Check .runtime/logs."
