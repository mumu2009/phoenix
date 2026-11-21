# Sequential HA resume: organ ablation first (already-loaded 8B), then Ollama G12.
# Never overwrites original experiment JSON. PowerShell only. No /health.

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$here = $PSScriptRoot
$store = Join-Path (Split-Path -Parent $here) 'runtime_store'
$organLog = Join-Path $store 'phoenix_llama_organ_ablation.ha.out.log'
$g12Log = Join-Path $store 'ollama_meme_generality.continued.out.log'

function Invoke-LoggedScript([string]$scriptPath, [string]$logPath) {
    Write-Host ("RUN {0}" -f $scriptPath)
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $scriptPath *>> $logPath
    if ($LASTEXITCODE -ne 0) {
        throw ("failed {0} exit={1}" -f $scriptPath, $LASTEXITCODE)
    }
}

Invoke-LoggedScript (Join-Path $here 'phoenix_llama_organ_ablation.ps1') $organLog
Invoke-LoggedScript (Join-Path $here 'ollama_complete_missing.ps1') $g12Log
Write-Host 'Unfinished groups complete.'
