<#
.SYNOPSIS
    docker-up.ps1 - Central AI & MCP Docker Stack startup & health check script.

.DESCRIPTION
    Verifies prerequisites (Docker daemon, .env configuration), launches all services
    via Docker Compose with build support, performs endpoint health checks, and prints
    a comprehensive service dashboard.
#>

[CmdletBinding()]
param(
    [switch]$Build,
    [switch]$NoHealthCheck,
    [int]$TimeoutSeconds = 90
)

$ErrorActionPreference = "Stop"
$StackDir = $PSScriptRoot

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "      Starting Central AI & MCP Docker Stack (Docker Up)   " -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# 1. Check Docker Daemon
Write-Host "[1/5] Checking Docker daemon status..." -ForegroundColor Yellow
$prevErrorAction = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    $dockerInfo = docker info 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host "  [!] Docker daemon error: $dockerInfo" -ForegroundColor Red
        throw "Docker is not running or accessible. Please ensure Docker Desktop is running and you have sufficient permissions."
    }
    Write-Host "  -> Docker daemon is operational." -ForegroundColor Green
}
catch {
    Write-Error "ERROR: $_"
    exit 1
}
finally {
    $ErrorActionPreference = $prevErrorAction
}

# 2. Check .env configuration file
Write-Host "[2/5] Checking .env configuration..." -ForegroundColor Yellow
$EnvPath = Join-Path $StackDir ".env"
$EnvExamplePath = Join-Path $StackDir ".env.example"

if (-not (Test-Path $EnvPath)) {
    Write-Host "  [!] .env file not found at: $EnvPath" -ForegroundColor Red
    if (Test-Path $EnvExamplePath) {
        Write-Host "  [!] Found .env.example. Please copy it to .env and configure your secrets:" -ForegroundColor Red
        Write-Host "      Copy-Item `"$EnvExamplePath`" `"$EnvPath`"" -ForegroundColor White
        Write-Host "      Then edit .env with your API keys and credentials before starting." -ForegroundColor White
    }
    exit 1
}
Write-Host "  -> .env file is present." -ForegroundColor Green

# 3. Build & Launch Containers via Docker Compose
Write-Host "[3/5] Starting containers via Docker Compose..." -ForegroundColor Yellow
Push-Location $StackDir
try {
    $composeArgs = @("compose", "up", "-d")
    if ($Build) {
        $composeArgs += "--build"
    } else {
        $composeArgs += "--build"
    }

    & docker @composeArgs
    if ($LASTEXITCODE -ne 0) {
        throw "docker compose up failed with exit code $LASTEXITCODE"
    }
    Write-Host "  -> Docker Compose started successfully." -ForegroundColor Green
}
catch {
    Write-Error "ERROR during container start: $_"
    Pop-Location
    exit 1
}
finally {
    Pop-Location
}

# 4. Perform Endpoint Health Checks
if ($NoHealthCheck) {
    Write-Host "[4/5] Skipping HTTP endpoint health checks (-NoHealthCheck specified)." -ForegroundColor Gray
} else {
    Write-Host "[4/5] Waiting for services and verifying HTTP endpoints (Timeout: ${TimeoutSeconds}s)..." -ForegroundColor Yellow

    $Endpoints = @(
        @{ Name = "LiteLLM Proxy";  Url = "http://localhost:4000/health/liveliness"; ExpectedCode = 200 },
        @{ Name = "MCP Hub";        Url = "http://localhost:8080/status";            ExpectedCode = 200 },
        @{ Name = "SearXNG";        Url = "http://localhost:8081/";                   ExpectedCode = 200 },
        @{ Name = "Open WebUI";     Url = "http://localhost:3000/";                   ExpectedCode = 200 },
        @{ Name = "AgentsView";     Url = "http://localhost:3001/";                   ExpectedCode = 200 }
    )

    $Stopwatch = [System.Diagnostics.Stopwatch]::StartNew()
    $PendingEndpoints = [System.Collections.ArrayList]::new($Endpoints)

    while ($PendingEndpoints.Count -gt 0 -and $Stopwatch.Elapsed.TotalSeconds -lt $TimeoutSeconds) {
        $Remaining = [System.Collections.ArrayList]::new()
        foreach ($ep in $PendingEndpoints) {
            try {
                $response = Invoke-WebRequest -Uri $ep.Url -UseBasicParsing -TimeoutSec 3 -Method Get -ErrorAction Stop
                if ($response -and ($response.StatusCode -ge 200 -and $response.StatusCode -lt 400)) {
                    Write-Host "  [OK] $($ep.Name) reachable at $($ep.Url) (Status: $($response.StatusCode))" -ForegroundColor Green
                } else {
                    [void]$Remaining.Add($ep)
                }
            } catch {
                [void]$Remaining.Add($ep)
            }
        }
        $PendingEndpoints = $Remaining
        if ($PendingEndpoints.Count -gt 0) {
            Start-Sleep -Seconds 3
        }
    }

    $Stopwatch.Stop()

    if ($PendingEndpoints.Count -gt 0) {
        Write-Host "  [!] Notice: Some endpoints did not become ready within ${TimeoutSeconds}s:" -ForegroundColor DarkYellow
        foreach ($ep in $PendingEndpoints) {
            Write-Host "      - $($ep.Name) ($($ep.Url))" -ForegroundColor DarkYellow
        }
        Write-Host "      They may still be initializing in the background. Check logs via: docker compose logs <service>" -ForegroundColor DarkYellow
    } else {
        Write-Host "  -> All HTTP endpoints are healthy!" -ForegroundColor Green
    }
}

# 5. Summary & Service Dashboard
Write-Host ""
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "               Central AI & MCP Stack Dashboard             " -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "Service            URL / Port                     Description" -ForegroundColor White
Write-Host "-----------------  -----------------------------  --------------------------------------" -ForegroundColor DarkGray
Write-Host "LiteLLM API        http://localhost:4000/v1       LLM Proxy with Free->Paid Routing" -ForegroundColor White
Write-Host "LiteLLM Admin UI   http://localhost:4000/ui       Spend, Token & Usage Analytics" -ForegroundColor White
Write-Host "MCP-Hub (SSE)      http://localhost:8080/servers/ Memory, Workspace, HA & SearXNG" -ForegroundColor White
Write-Host "SearXNG Search     http://localhost:8081          Local Meta-Search Engine (JSON API)" -ForegroundColor White
Write-Host "Open WebUI         http://localhost:3000          Browser Chat & Prompt Preparation" -ForegroundColor White
Write-Host "AgentsView         http://localhost:3001          Agent Session Observability Dashboard" -ForegroundColor White
Write-Host "PostgreSQL         localhost:5432 (internal)      DBs: litellm, agentsview" -ForegroundColor White
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "Useful commands:" -ForegroundColor Gray
Write-Host "  - View logs:   docker compose -f `"$StackDir\docker-compose.yml`" logs -f [service]" -ForegroundColor Gray
Write-Host "  - Stop stack:  & `"$StackDir\docker-down.ps1`"" -ForegroundColor Gray
Write-Host "============================================================" -ForegroundColor Cyan
