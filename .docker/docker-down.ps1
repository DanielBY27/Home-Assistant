<#
.SYNOPSIS
    docker-down.ps1 - Gracefully stops and removes Central AI & MCP Docker Stack containers.

.DESCRIPTION
    Stops all containers defined in docker-compose.yml. Optional switches allow
    removing persistent volumes or orphaned containers.
#>

[CmdletBinding()]
param(
    [switch]$Volumes,
    [switch]$RemoveOrphans
)

$ErrorActionPreference = "Stop"
$StackDir = $PSScriptRoot

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "      Stopping Central AI & MCP Docker Stack (Docker Down) " -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# 1. Check Docker Daemon
Write-Host "[1/2] Checking Docker daemon status..." -ForegroundColor Yellow
$prevErrorAction = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    $dockerInfo = docker info 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host "  [!] Docker daemon error: $dockerInfo" -ForegroundColor Red
        throw "Docker is not running or accessible."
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

# 2. Stop Containers via Docker Compose
Write-Host "[2/2] Stopping containers via Docker Compose..." -ForegroundColor Yellow
Push-Location $StackDir
try {
    $downArgs = @("compose", "down")
    if ($Volumes) {
        $downArgs += "-v"
        Write-Host "  [!] Warning: -Volumes specified. Persistent named volumes will be removed." -ForegroundColor DarkYellow
    }
    if ($RemoveOrphans) {
        $downArgs += "--remove-orphans"
    }

    & docker @downArgs
    if ($LASTEXITCODE -ne 0) {
        throw "docker compose down failed with exit code $LASTEXITCODE"
    }
    Write-Host "  -> All containers stopped and removed successfully." -ForegroundColor Green
}
catch {
    Write-Error "ERROR during container stop: $_"
    Pop-Location
    exit 1
}
finally {
    Pop-Location
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "Stack shutdown complete." -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Cyan
