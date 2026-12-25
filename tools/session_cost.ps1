<#
.SYNOPSIS
  Shows token usage per agent for a Claude Code session. Prints numbers only, no message content.
.EXAMPLE
  .\tools\session_cost.ps1                                  # latest session of this repository
  .\tools\session_cost.ps1 -SessionId <uuid> -Until 2026-12-25
.NOTES
  Weighted = input + 1.25 * cache write + 0.1 * cache read + 5 * output (input token equivalents).
  It ignores price differences between models and is not an invoice.
  Rewrites = calls after a pause of at least 5 minutes that wrote more than 50,000 cache tokens.
#>
param(
    [string]$SessionId,
    [datetime]$Since = [datetime]::MinValue,
    [datetime]$Until = [datetime]::MaxValue
)
$ErrorActionPreference = 'Stop'

$repo = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..')).TrimEnd('\')
# Claude Code replaces every non-alphanumeric character. The drive letter case may differ, Windows ignores it.
$base = Join-Path $env:USERPROFILE ('.claude\projects\' + ($repo -replace '[^A-Za-z0-9]', '-'))
if (-not (Test-Path $base)) { throw "No session logs found: $base" }
if (-not $SessionId) {
    $SessionId = (Get-ChildItem $base -Filter *.jsonl | Sort-Object LastWriteTime -Descending | Select-Object -First 1).BaseName
}
$main = Join-Path $base "$SessionId.jsonl"
if (-not (Test-Path $main)) { throw "Session not found: $SessionId" }

$files = @(Get-Item $main)
$subDir = Join-Path $base "$SessionId\subagents"
if (Test-Path $subDir) { $files += Get-ChildItem $subDir -Filter 'agent-*.jsonl' | Sort-Object LastWriteTime }

$rows = foreach ($file in $files) {
    $calls = @{}
    $web = @{}
    foreach ($line in [System.IO.File]::ReadLines($file.FullName)) {
        if ($line -notmatch '"usage"') { continue }
        try { $entry = $line | ConvertFrom-Json } catch { continue }
        if ($entry.type -ne 'assistant' -or -not $entry.message.usage) { continue }
        $time = [datetime]$entry.timestamp
        if ($time -lt $Since -or $time -ge $Until) { continue }
        # One API call spans several log lines with the same message id
        $calls[$entry.message.id] = [pscustomobject]@{ Time = $time; Model = $entry.message.model; Usage = $entry.message.usage }
        foreach ($block in $entry.message.content) {
            if ($block.type -eq 'tool_use' -and $block.name -match '^(WebSearch|WebFetch|mcp__web_search__.*)$') { $web[$block.id] = 1 }
        }
    }
    if ($calls.Count -eq 0) { continue }

    $in = 0; $write = 0; $read = 0; $out = 0; $max = 0; $rewrites = 0; $previous = $null
    foreach ($call in ($calls.Values | Sort-Object Time)) {
        $u = $call.Usage
        $in += $u.input_tokens; $write += $u.cache_creation_input_tokens
        $read += $u.cache_read_input_tokens; $out += $u.output_tokens
        $max = [math]::Max($max, $u.input_tokens + $u.cache_creation_input_tokens + $u.cache_read_input_tokens)
        if ($previous -and ($call.Time - $previous).TotalMinutes -ge 5 -and $u.cache_creation_input_tokens -gt 50000) { $rewrites++ }
        $previous = $call.Time
    }
    $name = 'main session'
    if ($file.FullName -ne $main) {
        $name = $file.BaseName
        $meta = $file.FullName -replace '\.jsonl$', '.meta.json'
        if (Test-Path $meta) {
            $m = [System.IO.File]::ReadAllText($meta) | ConvertFrom-Json
            $name = "$($m.agentType): $($m.description)"
        }
    }
    [pscustomobject]@{
        Agent = $name; Model = (($calls.Values.Model | Sort-Object -Unique) -join ',') -replace 'claude-', ''
        Calls = $calls.Count; MaxContext = $max; CacheWrite = $write; CacheRead = $read; Output = $out
        Rewrites = $rewrites; Web = $web.Count; Weighted = [math]::Round($in + 1.25 * $write + 0.1 * $read + 5 * $out)
    }
}
if (-not $rows) { throw 'No model calls in this time range.' }
"Session $SessionId"
$rows | Format-Table -AutoSize | Out-String -Width 220
