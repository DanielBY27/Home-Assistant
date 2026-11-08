<#
.SYNOPSIS
    Runs the Dashboard YAML/JSON conversion, validation, diff, and python_transform generator inside Docker.
.DESCRIPTION
    Executes tools/dashboard_cli.py inside the container 'home-assistant-tests' without
    requiring a host Python installation.
.EXAMPLE
    .\tools\run_dashboard_cli.ps1 validate dashboards/kiosk.yaml --strict
.EXAMPLE
    .\tools\run_dashboard_cli.ps1 diff dashboards/kiosk.yaml --live-json tests/live_export.tmp.json
.EXAMPLE
    .\tools\run_dashboard_cli.ps1 to-json dashboards/kiosk.yaml -o dashboards/kiosk.json
.EXAMPLE
    .\tools\run_dashboard_cli.ps1 build-transform dashboards/kiosk.yaml --sections button_card_templates.energy_flow_section
#>

[CmdletBinding()]
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$CommandArgs
)

$ErrorActionPreference = "Stop"

# Check if Docker is running
try {
    docker info | Out-Null
} catch {
    Write-Error "Docker is not running or not accessible. Please start Docker Desktop."
    exit 1
}

# Check if Docker image exists, build if missing
$imageCheck = docker images -q home-assistant-tests
if (-not $imageCheck) {
    Write-Host "Docker image 'home-assistant-tests' not found. Building..." -ForegroundColor Cyan
    docker build -t home-assistant-tests ./tests/
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Docker build failed."
        exit $LASTEXITCODE
    }
}

docker run --rm -v "${PWD}:/app" -w /app home-assistant-tests python tools/dashboard_cli.py $CommandArgs
exit $LASTEXITCODE
