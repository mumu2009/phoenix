# start_moe_experts.ps1 - launch single-expert MoE llama-server instances
#
# Each instance loads the SAME GGUF (OS page cache / mmap shares the file
# pages) but runs with LLAMA_FORCE_MOE_EXPERT=<N>, so every MoE layer routes
# every token to expert N only (see llama_server_mods/force_moe_expert.patch).
# Instance name convention: `${ModelName}_e${ExpertId}` - register them under
# `summon.models` in config/phoenix.json so the EFE planner can summon helper
# boxes onto them (framework adapts to the model; no prompt teaching).
#
# Discipline: probe by pid + TCP port only, NEVER curl /health (a --parallel 1
# server cancels in-flight generates on health probes); never touch the main
# llama-server (8082) or any running phoenix_main.
#
# Usage:
#   .\start_moe_experts.ps1 -Model .\GGUF_models\qwen3-30b-a3b-q4.gguf -Experts 0,3,7 -ModelName qwen3-30b
#   .\start_moe_experts.ps1 -Stop -ModelName qwen3-30b
[CmdletBinding()]
param(
    [string]$Model = "",
    [int[]]$Experts = @(),
    [string]$ModelName = "",
    [int]$BasePort = 8091,
    [int]$Ctx = 8192,
    [int]$Threads = 6,
    [int]$Parallel = 1,
    [string]$ServerExe = "",
    [string]$HostBind = "127.0.0.1",
    # How many experts fire together. 0 = leave it to the GGUF, or to the
    # length of -ExpertList. Not hardcoded to 1.
    [int]$ActiveCount = 0,
    # Comma list, e.g. "0,3,7". One process, router pins this set.
    [string]$ExpertList = "",
    [switch]$Stop
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
# Default to llama-server.exe; pass -ServerExe to use a side-by-side binary
# (e.g. llama-server-new.exe while the main instance keeps the old exe locked).
$serverExe = if ($ServerExe) { $ServerExe } else { Join-Path $root "outsides\llamacpp\build-gcc\bin\llama-server.exe" }
$stateDir = Join-Path $root "runtime_store\moe_experts"
$logDir = Join-Path $root "runtime_store\logs"
New-Item -ItemType Directory -Force -Path $stateDir, $logDir | Out-Null

if ([string]::IsNullOrWhiteSpace($ModelName)) {
    if ([string]::IsNullOrWhiteSpace($Model)) {
        throw "-ModelName is required for -Stop; otherwise pass -Model and optionally -ModelName"
    }
    $ModelName = [System.IO.Path]::GetFileNameWithoutExtension($Model) -replace '[^A-Za-z0-9_.-]', '_'
}

function Stop-ExpertInstances {
    $stopped = @()
    foreach ($pidFile in Get-ChildItem $stateDir -Filter "$ModelName`_e*.pid" -ErrorAction SilentlyContinue) {
        $procId = [int](Get-Content $pidFile -Raw).Trim()
        $p = Get-Process -Id $procId -ErrorAction SilentlyContinue
        if ($p -and $p.ProcessName -match 'llama-server') {
            Stop-Process -Id $procId -Force
            $stopped += "$($pidFile.BaseName) (pid $procId)"
        }
        Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
    }
    if ($stopped.Count -eq 0) { Write-Host "[stop] no expert instances found for $ModelName" }
    else { $stopped | ForEach-Object { Write-Host "[stop] stopped $_" } }
}

if ($Stop) { Stop-ExpertInstances; return }

if ([string]::IsNullOrWhiteSpace($Model)) { throw "-Model is required" }
if ($Experts.Count -eq 0 -and [string]::IsNullOrWhiteSpace($ExpertList) -and $ActiveCount -le 0) {
    throw "-Experts, -ExpertList, or -ActiveCount is required"
}
if ($Experts.Count -eq 0) { $Experts = @(0) }
if (-not (Test-Path $serverExe)) { throw "llama-server.exe not found: $serverExe (run llama_server_mods\build_llama_server.bat)" }
if (-not (Test-Path $Model)) { throw "model not found: $Model" }

function Test-PortFree([int]$port) {
    $c = New-Object System.Net.Sockets.TcpClient
    try { $c.Connect("127.0.0.1", $port); $c.Close(); return $false }
    catch { return $true }
}

$started = @()
foreach ($expertId in $Experts) {
    $port = $BasePort + $expertId
    $instName = "${ModelName}_e${expertId}"
    $pidFile = Join-Path $stateDir "$instName.pid"
    $outLog = Join-Path $logDir "moe_$instName.out.log"
    $errLog = Join-Path $logDir "moe_$instName.err.log"

    if (Test-Path $pidFile) {
        $oldId = [int](Get-Content $pidFile -Raw).Trim()
        $old = Get-Process -Id $oldId -ErrorAction SilentlyContinue
        if ($old) { Write-Host "[skip] $instName already running (pid $oldId, port $port)"; continue }
        Remove-Item $pidFile -Force
    }
    if (-not (Test-PortFree $port)) {
        Write-Host "[skip] port $port already in use - not starting $instName"
        continue
    }

    # Child inherits this process env at spawn; set per-instance value here.
    Remove-Item Env:LLAMA_FORCE_MOE_EXPERT -ErrorAction SilentlyContinue
    Remove-Item Env:LLAMA_FORCE_MOE_EXPERTS -ErrorAction SilentlyContinue
    Remove-Item Env:LLAMA_MOE_ACTIVE -ErrorAction SilentlyContinue
    if (-not [string]::IsNullOrWhiteSpace($ExpertList)) {
        $env:LLAMA_FORCE_MOE_EXPERTS = $ExpertList
        $nList = @($ExpertList.Split(',') | Where-Object { $_.Trim() -ne '' }).Count
        $k = if ($ActiveCount -gt 0) { $ActiveCount } else { $nList }
        $env:LLAMA_MOE_ACTIVE = "$k"
    } elseif ($ActiveCount -gt 0) {
        $env:LLAMA_MOE_ACTIVE = "$ActiveCount"
    } else {
        $env:LLAMA_FORCE_MOE_EXPERT = "$expertId"
    }
    $proc = Start-Process -FilePath $serverExe -PassThru -WindowStyle Hidden `
        -ArgumentList @("-m", "`"$Model`"", "--host", "$HostBind", "--port", "$port",
                        "-c", "$Ctx", "-t", "$Threads", "--parallel", "$Parallel",
                        "--no-webui") `
        -RedirectStandardOutput $outLog -RedirectStandardError $errLog
    Set-Content -Path $pidFile -Value $proc.Id -Encoding ascii

    # Probe by pid + port only (never /health).
    $ready = $false
    for ($i = 0; $i -lt 240; $i++) {
        Start-Sleep -Milliseconds 500
        if ($proc.HasExited) { break }
        if (-not (Test-PortFree $port)) { $ready = $true; break }
    }
    if ($ready) {
        Write-Host "[ok] $instName pid=$($proc.Id) port=$port expert=$expertId active=$env:LLAMA_MOE_ACTIVE list=$env:LLAMA_FORCE_MOE_EXPERTS"
        $started += [pscustomobject]@{ name = $instName; pid = $proc.Id; port = $port; expert = $expertId }
    } else {
        Write-Host "[ERROR] $instName failed to open port $port within 120s (see $errLog)"
    }
    if (-not [string]::IsNullOrWhiteSpace($ExpertList)) { break }
}
Remove-Item Env:LLAMA_FORCE_MOE_EXPERT -ErrorAction SilentlyContinue

if ($started.Count -gt 0) {
    Write-Host ""
    Write-Host "Suggested summon.models entries (review before adding to config/phoenix.json):"
    $entries = $started | ForEach-Object {
        @{
            name        = $_.name
            kind        = "llamacpp"
            url         = "http://127.0.0.1:$($_.port)"
            model       = ""
            timeoutMs   = 120000
            maxTokens   = 128
            description = "forced MoE expert $($_.expert) of $ModelName"
        }
    }
    ($entries | ConvertTo-Json -Depth 4) | Write-Host
    Write-Host "Reminder: set `"summon.enabled`": true; the planner registers one"
    Write-Host "summon.<name> action per entry - no prompt text is involved."
}
