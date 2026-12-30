#requires -Version 5.1
# One-command local start for CampusTrade (Day 16 current): MySQL80 -> Redis -> Spring -> Agent -> Vite
# Usage (repository root): powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-dev.ps1

[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$Agent = Join-Path $Root 'agent-service'
$Frontend = Join-Path $Root 'frontend'
$Jar = Join-Path $Backend 'target\backend-0.0.1-SNAPSHOT.jar'
$Mvnw = Join-Path $Backend 'mvnw.cmd'
$script:TouchLogs = New-Object System.Collections.Generic.List[string]

function Test-Http200 {
    param([string]$Url)
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 2 -ErrorAction Stop
        return ([int]$response.StatusCode -eq 200)
    } catch {
        return $false
    }
}

function Wait-Http200 {
    param([string]$Url, [int]$TimeoutSeconds = 60)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-Http200 $Url) { return $true }
        Start-Sleep -Milliseconds 800
    }
    return $false
}

function Get-PortOwner {
    param([int]$Port)
    $conn = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -eq $conn) { return $null }
    return [int]$conn.OwningProcess
}

function Show-StartupLogs {
    param([string]$OutPath, [string]$ErrPath)
    if (Test-Path -LiteralPath $OutPath) { Write-Host "--- $OutPath ---"; Get-Content -LiteralPath $OutPath -Tail 20 }
    if (Test-Path -LiteralPath $ErrPath) { Write-Host "--- $ErrPath ---"; Get-Content -LiteralPath $ErrPath -Tail 20 }
}

function Ensure-MySql {
    $svc = Get-Service -Name MySQL80 -ErrorAction SilentlyContinue
    if ($null -eq $svc) { throw '找不到 MySQL80 服务，请先安装或确认服务名。' }
    if ($svc.Status -ne 'Running') {
        Write-Host 'MySQL80 未运行，尝试启动（若权限不足，请用管理员 PowerShell: Start-Service MySQL80）…'
        try { Start-Service -Name MySQL80 -ErrorAction Stop } catch { throw "无法启动 MySQL80：$($_.Exception.Message)" }
        $svc.WaitForStatus('Running', [TimeSpan]::FromSeconds(20))
    }
    Write-Host '[OK] MySQL80：Running'
}

function Ensure-Redis {
    $dockerCommand = Get-Command docker.exe -ErrorAction SilentlyContinue
    if ($null -eq $dockerCommand) { throw '找不到 docker.exe，请先安装/启动 Docker Desktop。' }
    $docker = $dockerCommand.Source
    & $docker info *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'Docker Engine 未就绪，尝试启动 Docker Desktop…'
        $candidates = @(
            (Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\Docker Desktop.exe'),
            (Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'),
            (Join-Path $env:LOCALAPPDATA 'Docker\Docker Desktop.exe')
        )
        $desktop = $candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
        if ($null -eq $desktop) { throw 'Docker Engine 未运行，且找不到 Docker Desktop.exe；请手动启动 Docker Desktop 后重试。' }
        Start-Process -FilePath $desktop | Out-Null
        $deadline = (Get-Date).AddSeconds(120)
        while ((Get-Date) -lt $deadline) {
            Start-Sleep -Seconds 2
            & $docker info *> $null
            if ($LASTEXITCODE -eq 0) { break }
        }
        if ($LASTEXITCODE -ne 0) { throw "等待 Docker Engine 就绪超时（120s）；请确认 Docker Desktop 左下角 Engine running。" }
    }
    Write-Host '[OK] Docker Engine 可达'
    $state = (& $docker inspect -f '{{.State.Running}}' campus-redis 2>$null | Out-String).Trim()
    if ($LASTEXITCODE -ne 0) { throw '找不到 Docker 容器 campus-redis；首次创建命令见 README 第 6 节。' }
    if ($state -ne 'true') {
        Write-Host 'campus-redis 未运行，执行 docker start campus-redis…'
        & $docker start campus-redis | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'docker start campus-redis 失败。' }
    }
    $pong = ''
    for ($i = 0; $i -lt 30; $i++) {
        $pong = (& $docker exec campus-redis redis-cli PING 2>$null | Out-String).Trim()
        if ($pong -eq 'PONG') { break }
        Start-Sleep -Milliseconds 500
    }
    if ($pong -ne 'PONG') { throw 'campus-redis 未返回 PONG，请查看 docker logs campus-redis。' }
    Write-Host '[OK] campus-redis：PONG（127.0.0.1:6379）'
}

function Start-Backend {
    $owner = Get-PortOwner 8080
    if ($null -ne $owner) {
        if (Wait-Http200 'http://127.0.0.1:8080/api/hello' 15) { Write-Host "[OK] Spring Boot 已在 8080 运行（PID $owner）"; return }
        throw "8080 被 PID $owner 占用，但 /api/hello 不是 200；请先处理占用进程。"
    }
    if (-not (Test-Path -LiteralPath $Jar)) {
        Write-Host '未找到后端 JAR，先执行离线打包…'
        Push-Location $Backend
        try { & $Mvnw -o -DskipTests package; $buildExit = $LASTEXITCODE } finally { Pop-Location }
        if ($buildExit -ne 0 -or -not (Test-Path -LiteralPath $Jar)) { throw '后端 JAR 打包失败。' }
    }
    $javaCommand = Get-Command java.exe -ErrorAction SilentlyContinue
    if ($null -eq $javaCommand) { throw '找不到 java.exe。' }
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $out = Join-Path $env:TEMP "campus-start-backend-$stamp.out.log"
    $err = Join-Path $env:TEMP "campus-start-backend-$stamp.err.log"
    Write-Host '正在启动 Spring Boot（JAR，工作目录=仓库根）…'
    $proc = Start-Process -FilePath $javaCommand.Source -ArgumentList @('-jar', $Jar, '--spring.config.additional-location=file:./backend/src/main/resources/application-local.properties') -WorkingDirectory $Root -RedirectStandardOutput $out -RedirectStandardError $err -WindowStyle Hidden -PassThru
    $script:TouchLogs.Add("Spring Boot: $out")
    if (-not (Wait-Http200 'http://127.0.0.1:8080/api/hello' 90)) { Show-StartupLogs $out $err; throw 'Spring Boot 在 90 秒内未就绪。' }
    Write-Host "[OK] Spring Boot 已启动：http://127.0.0.1:8080（启动器 PID $($proc.Id)，日志 $out）"
}

function Start-Agent {
    $owner = Get-PortOwner 8000
    if ($null -ne $owner) {
        if (Wait-Http200 'http://127.0.0.1:8000/health' 15) { Write-Host "[OK] Agent 已在 8000 运行（PID $owner）"; return }
        throw "8000 被 PID $owner 占用，但 /health 不是 200；请先处理占用进程。"
    }
    $python = Join-Path $Agent '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $python)) { throw "找不到 Agent 虚拟环境：$python" }
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $out = Join-Path $env:TEMP "campus-start-agent-$stamp.out.log"
    $err = Join-Path $env:TEMP "campus-start-agent-$stamp.err.log"
    Write-Host '正在启动 Agent（单 Uvicorn worker，工作目录=agent-service）…'
    $proc = Start-Process -FilePath $python -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000') -WorkingDirectory $Agent -RedirectStandardOutput $out -RedirectStandardError $err -WindowStyle Hidden -PassThru
    $script:TouchLogs.Add("Agent: $out")
    if (-not (Wait-Http200 'http://127.0.0.1:8000/health' 60)) { Show-StartupLogs $out $err; throw 'Agent 在 60 秒内未就绪。' }
    Write-Host "[OK] Agent 已启动：http://127.0.0.1:8000（启动器 PID $($proc.Id)，日志 $out）"
}

function Start-Frontend {
    $owner = Get-PortOwner 5173
    if ($null -ne $owner) {
        if (Wait-Http200 'http://127.0.0.1:5173/' 15) { Write-Host "[OK] Vite 已在 5173 运行（PID $owner）"; return }
        throw "5173 被 PID $owner 占用，但页面不是 200；请先处理占用进程。"
    }
    $nodeCommand = Get-Command node.exe -ErrorAction SilentlyContinue
    if ($null -eq $nodeCommand) { throw '找不到 node.exe。' }
    $vite = Join-Path $Frontend 'node_modules\vite\bin\vite.js'
    if (-not (Test-Path -LiteralPath $vite)) { throw '找不到前端 node_modules；先在 frontend 执行 npm install。' }
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $out = Join-Path $env:TEMP "campus-start-vite-$stamp.out.log"
    $err = Join-Path $env:TEMP "campus-start-vite-$stamp.err.log"
    Write-Host '正在启动 Vite（127.0.0.1:5173）…'
    $proc = Start-Process -FilePath $nodeCommand.Source -ArgumentList @($vite, '--host', '127.0.0.1', '--port', '5173', '--strictPort') -WorkingDirectory $Frontend -RedirectStandardOutput $out -RedirectStandardError $err -WindowStyle Hidden -PassThru
    $script:TouchLogs.Add("Vite: $out")
    if (-not (Wait-Http200 'http://127.0.0.1:5173/' 60)) { Show-StartupLogs $out $err; throw 'Vite 在 60 秒内未就绪。' }
    Write-Host "[OK] Vite 已启动：http://127.0.0.1:5173（启动器 PID $($proc.Id)，日志 $out）"
}

try {
    Ensure-MySql
    Ensure-Redis
    Start-Backend
    Start-Agent
    Start-Frontend
    Write-Host ''
    Write-Host '全部服务已就绪：http://127.0.0.1:5173' -ForegroundColor Green
    if ($script:TouchLogs.Count -gt 0) {
        Write-Host '本轮启动的日志：'
        foreach ($line in $script:TouchLogs) { Write-Host ("  " + $line) }
    }
    exit 0
} catch {
    Write-Host ('[启动失败] ' + $_.Exception.Message) -ForegroundColor Red
    Write-Host '常见处理：确认 MySQL80 / Docker Desktop / 端口占用 8080、8000、5173。'
    exit 1
}
