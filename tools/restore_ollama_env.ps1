# Restore OLLAMA_MODELS after the generality lab. PowerShell only.
$ErrorActionPreference = 'Stop'
$candidates = @(
    'D:\ollama_models\_ollama_env_restore.json',
    (Join-Path (Split-Path -Parent $PSScriptRoot) 'runtime_store\ollama_env_restore.json')
)
$backup = $null
foreach ($path in $candidates) {
    if (Test-Path -LiteralPath $path) {
        $backup = Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json
        Write-Host "Loaded backup $path"
        break
    }
}
if (-not $backup) { throw 'no OLLAMA_MODELS backup json found' }
[Environment]::SetEnvironmentVariable('OLLAMA_MODELS', $backup.user, 'User')
if ($null -ne $backup.process -and $backup.process -ne '') {
    $env:OLLAMA_MODELS = [string]$backup.process
} else {
    Remove-Item Env:OLLAMA_MODELS -ErrorAction SilentlyContinue
}
Write-Host ("Restored User={0} Process={1}" -f $backup.user, $backup.process)
