#requires -Version 5.1
# Day 15 unified verification (no install / no download; no paid real-model eval).
# Usage (from the repository root):
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\verify-day15.ps1
# Prerequisites: MySQL80 Running, campus-redis reachable, port 5173 free.
# Real-model quality eval costs tokens and is deliberately NOT part of this script;
# run: agent-service\.venv\Scripts\python.exe agent-service\eval\run_eval.py --suite real --compare-baseline

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Agent = Join-Path $Root 'agent-service'
$Frontend = Join-Path $Root 'frontend'
$Backend = Join-Path $Root 'backend'
$Python = Join-Path $Agent '.venv\Scripts\python.exe'
$Npm = (Get-Command npm.cmd -ErrorAction Stop).Source
$Mvnw = Join-Path $Backend 'mvnw.cmd'

$script:Failures = New-Object System.Collections.Generic.List[string]
$script:StepNumber = 0

function Invoke-Step {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$Executable,
        [string[]]$Arguments = @(),
        [Parameter(Mandatory = $true)][string]$WorkingDirectory
    )
    $script:StepNumber += 1
    Write-Host ''
    Write-Host ('=== [{0}] {1} ===' -f $script:StepNumber, $Name) -ForegroundColor Cyan
    Push-Location -LiteralPath $WorkingDirectory
    try {
        & $Executable @Arguments
        $code = $LASTEXITCODE
    } finally {
        Pop-Location
    }
    if ($code -eq 0) {
        Write-Host ('[PASS] {0} -> exit 0' -f $Name) -ForegroundColor Green
    } else {
        Write-Host ('[FAIL] {0} -> exit {1}' -f $Name, $code) -ForegroundColor Red
        $script:Failures.Add(($Name + ' (exit ' + $code + ')'))
    }
}

function Invoke-ExpectedFailure {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$Executable,
        [string[]]$Arguments = @(),
        [Parameter(Mandatory = $true)][string]$WorkingDirectory,
        [int]$ExpectedExitCode = 1
    )
    $script:StepNumber += 1
    Write-Host ''
    Write-Host ('=== [{0}] {1} (expected exit {2}) ===' -f $script:StepNumber, $Name, $ExpectedExitCode) -ForegroundColor Cyan
    Push-Location -LiteralPath $WorkingDirectory
    try {
        & $Executable @Arguments
        $code = $LASTEXITCODE
    } finally {
        Pop-Location
    }
    if ($code -eq $ExpectedExitCode) {
        Write-Host ('[PASS] {0} -> expected exit {1}' -f $Name, $code) -ForegroundColor Green
    } else {
        Write-Host ('[FAIL] {0} -> expected exit {1}, got {2}' -f $Name, $ExpectedExitCode, $code) -ForegroundColor Red
        $script:Failures.Add(($Name + ' (expected exit ' + $ExpectedExitCode + ', got ' + $code + ')'))
    }
}

if (-not (Test-Path -LiteralPath $Python)) { throw "Missing virtualenv python: $Python" }
if (-not (Test-Path -LiteralPath $Mvnw)) { throw "Missing Maven wrapper: $Mvnw" }

$mysql = Get-Service MySQL80 -ErrorAction SilentlyContinue
if ($null -eq $mysql -or $mysql.Status -ne 'Running') {
    Write-Host '[WARN] MySQL80 is not Running; backend tests need it.' -ForegroundColor Yellow
}
try {
    $pong = (& docker exec campus-redis redis-cli PING 2>$null | Out-String).Trim()
    if ($pong -ne 'PONG') { Write-Host '[WARN] campus-redis PING was not PONG.' -ForegroundColor Yellow }
} catch {
    Write-Host '[WARN] Could not PING campus-redis via docker.' -ForegroundColor Yellow
}

Invoke-Step -Name 'pytest (new agent tests)' -Executable $Python -Arguments @('-m', 'pytest') -WorkingDirectory $Agent

Invoke-Step -Name 'Golden contract eval (fixed fixtures + baseline compare)' -Executable $Python -Arguments @('eval\run_eval.py', '--suite', 'contract', '--compare-baseline') -WorkingDirectory $Agent
Invoke-ExpectedFailure -Name 'negative control: fake citation must fail' -Executable $Python -Arguments @('eval\run_eval.py', '--suite', 'contract', '--negative-control', 'fake-citation') -WorkingDirectory $Agent -ExpectedExitCode 1

$oldChecks = @(
    'check_auth.py',
    'check_sessions.py',
    'check_sessions_api.py',
    'check_chat_memory.py',
    'check_history_trim.py',
    'check_knowledge.py',
    'check_knowledge_index.py',
    'check_knowledge_tool.py',
    'check_knowledge_agent.py',
    'check_knowledge_concurrency.py',
    'check_d11_contract.py',
    'check_d12_rate_limit.py'
)
foreach ($check in $oldChecks) {
    $label = 'legacy offline ' + $check
    Invoke-Step -Name $label -Executable $Python -Arguments @($check) -WorkingDirectory $Agent
}

Invoke-Step -Name 'Vitest unit' -Executable $Npm -Arguments @('run', 'test:unit') -WorkingDirectory $Frontend
Invoke-Step -Name 'Playwright e2e (local Edge)' -Executable $Npm -Arguments @('run', 'test:e2e') -WorkingDirectory $Frontend
Invoke-Step -Name 'frontend production build' -Executable $Npm -Arguments @('run', 'build') -WorkingDirectory $Frontend
Invoke-Step -Name 'backend tests (offline)' -Executable $Mvnw -Arguments @('-o', 'test') -WorkingDirectory $Backend
Invoke-Step -Name 'backend package (offline, skip tests)' -Executable $Mvnw -Arguments @('-o', '-DskipTests', 'package') -WorkingDirectory $Backend

Write-Host ''
if ($script:Failures.Count -gt 0) {
    Write-Host ('FAILED: ' + ($script:Failures -join '; ')) -ForegroundColor Red
    exit 1
}
Write-Host ('ALL DAY 15 CHECKS PASSED (' + $script:StepNumber + ' steps)') -ForegroundColor Green
exit 0