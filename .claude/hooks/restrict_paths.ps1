# PreToolUse hook: limits Edit/Write of a role agent to its allowed paths.
# Usage: restrict_paths.ps1 <developer|tester|documentation>   (hook JSON on stdin)
# Exit 0 = allow, exit 2 = block (stderr is shown to the agent). Fails closed.
param([Parameter(Mandatory = $true)][string]$Role)

function Deny-Write([string]$Reason) {
    [Console]::Error.WriteLine("Blocked for role '$Role': $Reason Do not work around this with shell commands. Report BLOCKED if the change is required.")
    exit 2
}

try {
    $reader = New-Object System.IO.StreamReader([Console]::OpenStandardInput(), [System.Text.Encoding]::UTF8)
    $payload = $reader.ReadToEnd() | ConvertFrom-Json -ErrorAction Stop
    $target = $payload.tool_input.file_path
    if (-not $target) { $target = $payload.tool_input.notebook_path }
    if (-not $target) { Deny-Write 'no file path in the tool input.' }

    $root = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..')).TrimEnd('\') + '\'
    if ($target -match '^/([A-Za-z])/(.*)$') { $target = "$($Matches[1]):/$($Matches[2])" }
    if (-not [System.IO.Path]::IsPathRooted($target)) { $target = Join-Path $root $target }
    $full = [System.IO.Path]::GetFullPath($target)
} catch {
    Deny-Write "path check failed ($($_.Exception.Message))."
}

if (-not $full.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)) {
    Deny-Write "'$full' is outside the repository."
}
$path = $full.Substring($root.Length).Replace('\', '/')

# Never writable for any role agent
if ($path -match '^(\.git|\.agents/submodules|\.agents/skills/ha-bubble-card|\.agents/tasks)/' -or
    $path -match '^\.docker/(data|credentials)/' -or $path -match '(^|/)(\.env[^/]*|secrets\.yaml)$') {
    Deny-Write "'$path' is protected."
}

$allowed = switch ($Role) {
    'developer'     { $path -notmatch '^tests/' }
    'tester'        { $path -match '^(tests|tools|logs)/' }
    'documentation' { $path -match '\.md$' }
    default         { $false }
}
if (-not $allowed) { Deny-Write "'$path' is not in the allowed paths." }
exit 0
