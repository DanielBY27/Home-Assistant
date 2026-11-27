<#
.SYNOPSIS
    Universal Python script runner for local Docker container ('home-assistant-tests') or remote Home Assistant SSH execution.
.DESCRIPTION
    Executes any Python script (from tools/, .agents/skills/, or .agents/submodules/) with arbitrary arguments
    either inside the local Docker container 'home-assistant-tests' (default, zero host Python dependency)
    or directly on Home Assistant over SSH (-Ssh) when direct access to /homeassistant or SQLite is needed.
.EXAMPLE
    .\tools\run_python.ps1 tools/dashboard_cli.py validate dashboards/kiosk.yaml --strict
.EXAMPLE
    .\tools\run_python.ps1 .agents/skills/ha-bubble-card/scripts/verify.py
.EXAMPLE
    .\tools\run_python.ps1 -Ssh tools/ha_system_health.py
#>

[CmdletBinding()]
param(
    [switch]$Ssh,

    [Parameter(Mandatory = $true, Position = 0)]
    [string]$ScriptPath,

    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ScriptArgs
)

$ErrorActionPreference = "Stop"

# Normalize path relative to workspace root
$repoRoot = Split-Path -Parent $PSScriptRoot
$resolvedPath = if ([System.IO.Path]::IsPathRooted($ScriptPath)) {
    $ScriptPath
} else {
    Join-Path $repoRoot $ScriptPath
}

if (-not (Test-Path $resolvedPath)) {
    Write-Error "Python script not found at: $resolvedPath"
    exit 1
}

if ($Ssh) {
    # Remote execution on Home Assistant via SSH
    $envPrefix = ""
    if ($ScriptPath -match "ha_system_health\.py$") {
        $purgeYamlPath = Join-Path $repoRoot "examples\automation\ha_database_purge.yaml"
        if (Test-Path $purgeYamlPath) {
            $rawContent = [System.IO.File]::ReadAllText($purgeYamlPath, [System.Text.Encoding]::UTF8)
            $b64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($rawContent))
            $envPrefix = "LOCAL_PURGE_B64='$b64' "
        }
    }

    $escapedArgs = ""
    if ($ScriptArgs) {
        $escapedArgs = ($ScriptArgs | ForEach-Object { "'$_'" }) -join " "
    }

    $pyScript = Get-Content $resolvedPath -Raw -Encoding UTF8
    $pyScript | ssh homeassistant "${envPrefix}python3 - $escapedArgs"
    exit $LASTEXITCODE
} else {
    # Local execution inside Docker container 'home-assistant-tests'
    $oldEAP = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $null = docker info --format '{{.ServerVersion}}' 2>$null
    $dockerExit = $LASTEXITCODE
    $ErrorActionPreference = $oldEAP

    if ($dockerExit -ne 0) {
        Write-Error "Docker is not running or not accessible. Please start Docker Desktop (or run with BypassSandbox: true)."
        exit 1
    }

    $imageCheck = docker images -q home-assistant-tests
    if (-not $imageCheck) {
        Write-Host "Docker image 'home-assistant-tests' not found. Building..." -ForegroundColor Cyan
        docker build -t home-assistant-tests (Join-Path $repoRoot "tests")
        if ($LASTEXITCODE -ne 0) {
            Write-Error "Docker build failed."
            exit $LASTEXITCODE
        }
    }

    # Convert script path to container-relative forward-slash path (PowerShell 5.1 compatible)
    $fullRepoRoot = (Resolve-Path $repoRoot).Path.TrimEnd('\', '/')
    $fullScriptPath = (Resolve-Path $resolvedPath).Path
    if ($fullScriptPath.StartsWith($fullRepoRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
        $relScript = $fullScriptPath.Substring($fullRepoRoot.Length).TrimStart('\', '/') -replace '\\', '/'
    } else {
        $relScript = $ScriptPath -replace '\\', '/'
    }

    docker run --rm -v "${fullRepoRoot}:/app" -w /app home-assistant-tests python $relScript @ScriptArgs
    exit $LASTEXITCODE
}
