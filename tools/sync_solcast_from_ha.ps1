<#
.SYNOPSIS
    Liest solcast_data_logger.csv von Home Assistant, synchronisiert nach Google Sheets (Import + Auswertung),
    leert die Datei auf Home Assistant und gibt die aktuellen Pivot-Werte sowie intelligente Dämpfungs-Empfehlungen aus.
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [int]$Month = 0,

    [Parameter(Mandatory = $false)]
    [switch]$AnalyzeOnly
)

$ErrorActionPreference = "Stop"

# 0. Vorab-Prüfung auf Google-Zugangsdaten
if (-not (Test-Path "credentials")) {
    New-Item -ItemType Directory -Path "credentials" -Force | Out-Null
}

$hasServiceAccount = Test-Path "credentials/service_account.json"
$hasOAuthToken = (Test-Path "credentials/token.json") -or (Test-Path "credentials/client_secret.json")

if (-not ($hasServiceAccount -or $hasOAuthToken)) {
    Write-Host "FEHLER: Keine Google-Zugangsdaten im Ordner 'credentials/' gefunden!" -ForegroundColor Red
    Write-Host "Bitte lege 'credentials/service_account.json' (oder 'client_secret.json' / 'token.json') ab, bevor du das Skript ausführst." -ForegroundColor Yellow
    exit 1
}

$monthArg = if ($Month -gt 0) { @("--month", "$Month") } else { @() }

if (-not $AnalyzeOnly) {
    Write-Host "1. Lese /config/solcast_data_logger.csv von Home Assistant via SSH..." -ForegroundColor Cyan
    $csvData = ssh -o BatchMode=yes homeassistant "cat /config/solcast_data_logger.csv"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "FEHLER: SSH-Verbindung zu 'homeassistant' fehlgeschlagen (Exit-Code $LASTEXITCODE). Hinweis: Bei Ausführung durch AI-Agents muss BypassSandbox aktiv sein." -ForegroundColor Red
        exit $LASTEXITCODE
    }

    if (-not $csvData -or $csvData.Trim() -eq "") {
        Write-Host "Keine neuen Solcast-Daten in Home Assistant vorhanden. Fahre direkt mit der Auswertung fort..." -ForegroundColor Yellow
    } else {
        $nonEmptyLines = ($csvData.Trim() -split "`r?`n") | Where-Object { $_.Trim() -ne "" }
        $lineCount = $nonEmptyLines.Count
        Write-Host "Gefundene Datenzeilen: $lineCount" -ForegroundColor Green

        $tempCsv = "credentials/temp_solcast_import.csv"
        $csvData | Out-File -FilePath $tempCsv -Encoding utf8

        try {
            Write-Host "2. Synchronisiere Daten nach Google Sheets ('Import' & 'Auswertung')..." -ForegroundColor Cyan
            docker run --rm -v "${PWD}:/app" -e PYTHONPATH=/app/.docker/mcp-hub/google_workspace/src:/app -w /app home-assistant-tests python -m google_workspace.cli sync-solcast --csv-file $tempCsv
            if ($LASTEXITCODE -ne 0) {
                Write-Error "Fehler bei der Google Sheets Synchronisation."
                exit $LASTEXITCODE
            }

            Write-Host "3. Leere /config/solcast_data_logger.csv auf Home Assistant..." -ForegroundColor Cyan
            ssh -o BatchMode=yes homeassistant "sudo truncate -s 0 /config/solcast_data_logger.csv"
            Write-Host "Datei auf Home Assistant erfolgreich geleert." -ForegroundColor Green
        } finally {
            if (Test-Path $tempCsv) {
                Remove-Item -Force $tempCsv -ErrorAction SilentlyContinue
            }
        }
    }
}

Write-Host "`n4. Lese aktuelle Dämpfungsfaktoren aus 'Pivot-Tabelle 1'..." -ForegroundColor Cyan
docker run --rm -v "${PWD}:/app" -e PYTHONPATH=/app/.docker/mcp-hub/google_workspace/src:/app -w /app home-assistant-tests python -m google_workspace.cli get-pivot @monthArg

Write-Host "`n5. Berechne wettergewichtete Dämpfungs-Empfehlungen aus 'Auswertung'..." -ForegroundColor Cyan
docker run --rm -v "${PWD}:/app" -e PYTHONPATH=/app/.docker/mcp-hub/google_workspace/src:/app -w /app home-assistant-tests python -m google_workspace.cli analyze-dampening @monthArg
