[CmdletBinding()]
param([string]$EnvFile = "", [switch]$CheckOnly)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if (-not $EnvFile) { $EnvFile = Join-Path $Root ".env" }
$EnvFile = (Resolve-Path -LiteralPath $EnvFile).Path
$providedLLM = $env:LLM_API_KEY
$providedEmbedding = $env:DASHSCOPE_API_KEY
. (Join-Path $PSScriptRoot "Load-Env.ps1") -EnvFile $EnvFile -Override -SkipCredentialPreparation
if ($env:COURSE_ENABLED -ne "true" -or $env:DB_NAME -notmatch '^finsight_course_[a-zA-Z0-9_]+$' -or
    $env:MYSQL_DATABASE -ne $env:DB_NAME -or $env:SQL_DB_NAME -ne $env:DB_NAME -or
    $env:SQL_DB_USER -eq $env:DB_USER -or $env:DB_USER -eq "root") {
    throw "Use an independent course database, application user and read-only user."
}
foreach ($key in @("ADMIN_PASSWORD","JWT_SECRET","DB_PASSWORD","SQL_DB_PASSWORD","INTERNAL_API_TOKEN","RABBITMQ_PASSWORD","REDIS_PASSWORD")) {
    if (-not [Environment]::GetEnvironmentVariable($key)) { throw "Missing private setting $key" }
}
if ($env:DB_PASSWORD -cne $env:MYSQL_PASSWORD) { throw "DB_PASSWORD must match MYSQL_PASSWORD." }
$logs = Join-Path $Root ".runtime\logs"
$python = Join-Path $Root ".venv\Scripts\python.exe"
$frontend = Join-Path $Root "frontend"
$uiPort = if ($env:COURSE_UI_PORT) { [int]$env:COURSE_UI_PORT } else { 5210 }
$java = if ($env:JAVA_HOME) { Join-Path $env:JAVA_HOME "bin\java.exe" } else { (Get-Command java.exe).Source }
$jar = Get-Item -LiteralPath (Join-Path $Root "backend-java\target\finsight-api-3.1.0.jar") -ErrorAction SilentlyContinue
if (-not $jar) { throw "Package backend-java first." }
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
if (-not $CheckOnly) { New-Item -ItemType Directory -Force -Path $logs | Out-Null }
function Test-CoursePort([string]$Address, [int]$Port) {
    $socket = [Net.Sockets.TcpClient]::new()
    try { return $socket.ConnectAsync($Address,$Port).Wait(1200) -and $socket.Connected }
    catch { return $false }
    finally { $socket.Dispose() }
}
function Test-CourseReady([string]$Uri, [string]$Pattern) {
    try {
        $response = Invoke-WebRequest -Uri $Uri -TimeoutSec 6 -UseBasicParsing
        $body = if ($response.Content -is [byte[]]) { [Text.Encoding]::UTF8.GetString($response.Content) } else { $response.Content }
        return $response.StatusCode -eq 200 -and $body -match $Pattern
    } catch { return $false }
}
function Start-CourseComponent([string]$Component, [string]$Directory, [string]$File, [string[]]$Arguments,
                               [int]$Port, [string]$Path, [string]$Pattern) {
    $uri = "http://127.0.0.1:$Port$Path"
    if (Test-CourseReady $uri $Pattern) { Write-Output "$Component ready at $uri"; return }
    if ($CheckOnly) { throw "$Component unavailable at $uri" }
    if (Test-CoursePort "127.0.0.1" $Port) { throw "Port $Port is busy or not ready. No process was stopped." }
    $stamp = Get-Date -Format "yyyyMMddHHmmss"
    $base = Join-Path $logs "$Component-$stamp"
    $proc = Start-Process -FilePath $File -ArgumentList $Arguments -WorkingDirectory $Directory -WindowStyle Hidden -RedirectStandardOutput "$base.out" -RedirectStandardError "$base.err" -PassThru
    $proc.Id | Set-Content -Encoding ascii -LiteralPath (Join-Path $Root ".runtime\$Component.pid")
    for ($i=0; $i -lt 75; $i++) {
        if ($proc.HasExited) { break }
        Start-Sleep -Seconds 1
        if (Test-CourseReady $uri $Pattern) { Write-Output "$Component started at $uri"; return }
    }
    throw "$Component startup failed. Check $base.out and $base.err"
}
if (-not (Test-CoursePort $env:DB_HOST $env:DB_PORT)) { throw "Start MySQL first." }
function Test-CourseQueues {
    return (Test-CoursePort $env:REDIS_HOST $env:REDIS_PORT) -and (Test-CoursePort $env:RABBITMQ_HOST $env:RABBITMQ_PORT)
}
if (-not (Test-CourseQueues)) {
    if ($CheckOnly) { throw "Redis or RabbitMQ is unavailable." }
    & (Join-Path $PSScriptRoot "start-native-dependencies.ps1") -EnvFile $EnvFile
    for ($i=0; $i -lt 60 -and -not (Test-CourseQueues); $i++) { Start-Sleep -Seconds 1 }
    if (-not (Test-CourseQueues)) { throw "Check Redis and RabbitMQ logs in .local_runtime." }
}
if ($env:PUBLIC_INSTALL_ID) {
    if ($providedLLM -and -not $env:LLM_API_KEY) { $env:LLM_API_KEY = $providedLLM }
    if ($providedEmbedding -and -not $env:DASHSCOPE_API_KEY) { $env:DASHSCOPE_API_KEY = $providedEmbedding }
}
Start-CourseComponent "course-agent" $Root $python @("-m","uvicorn","src.api.main:app","--host","127.0.0.1","--port",$env:API_PORT) $env:API_PORT "/api/health" '"knowledge_base"'
if ($env:PUBLIC_INSTALL_ID) { $env:LLM_API_KEY = $null; $env:DASHSCOPE_API_KEY = $null }
Start-CourseComponent "course-api" $Root $java @("-jar","backend-java/target/$($jar.Name)","--server.address=127.0.0.1") $env:SERVER_PORT "/actuator/health" '"status"\s*:\s*"UP"'
# Keep service credentials out of Vite and its plugins.
foreach ($key in @("LLM_API_KEY","DASHSCOPE_API_KEY","ADMIN_PASSWORD","JWT_SECRET","INTERNAL_API_TOKEN","DB_PASSWORD","SQL_DB_PASSWORD","MYSQL_PASSWORD","RABBITMQ_PASSWORD","REDIS_PASSWORD","PADDLEOCR_API_TOKEN","RABBITMQ_ERLANG_COOKIE","ERL_FLAGS")) {
    [Environment]::SetEnvironmentVariable($key, $null, "Process")
}
Start-CourseComponent "course-ui" $frontend (Get-Command node.exe).Source @("node_modules/vite/bin/vite.js","--host","127.0.0.1","--port","$uiPort","--strictPort") $uiPort "/" "FinSight"
Write-Output "Open http://127.0.0.1:$uiPort/experiments"
