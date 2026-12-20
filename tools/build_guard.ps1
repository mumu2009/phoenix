# build_guard.ps1
# ---------------------------------------------------------------------------
# Preflight for compile.bat / heavy production builds.
#
#   exit 0  : clear to build
#   exit 75 : a cooperative B perf window is active -> DEFER, do not build
#   exit 3  : a process launched from THIS workspace is running -> refuse to
#             overwrite its image; human should stop that own task/PID first
#   exit 1  : guard error
#
# It NEVER kills anything, never looks at image names globally, and never
# treats another line's processes as its own.
# ---------------------------------------------------------------------------
param(
    [string]$Root = '',
    [string]$PerfLockPath = '',
    [string[]]$Names = @('phoenix_main.exe', 'bug_shooter.exe', 'llama-server.exe'),
    [switch]$IgnorePerfWindow,
    [switch]$AllowRunning,
    [switch]$Json
)
$ErrorActionPreference = 'Continue'
$helper = Join-Path $PSScriptRoot 'build\tmp\phoenix_process_ownership.ps1'
if (-not (Test-Path -LiteralPath $helper)) {
    $helper = Join-Path (Split-Path -Parent $PSScriptRoot) 'build\tmp\phoenix_process_ownership.ps1'
}
if (-not (Test-Path -LiteralPath $helper)) {
    [Console]::Error.WriteLine('build_guard: ownership helper not found: ' + $helper)
    exit 1
}
. $helper
if (-not $Root) { $Root = (Get-Location).Path }
$rootFull = (Resolve-Path -LiteralPath $Root -ErrorAction Stop).Path.TrimEnd('\', '/')
$rootPrefix = $rootFull + '\'
$result = [ordered]@{
    schema          = 'phoenix.build_guard.v1'
    root            = $rootFull
    perfWindow      = $null
    runningOwn      = @()
    decision        = 'build'
    code            = 0
    checkedAt       = (Get-Date).ToString('o')
}

if (-not $IgnorePerfWindow) {
    $perf = Get-PhoenixPerfWindowStatus -LockPath $PerfLockPath
    $result.perfWindow = $perf
    if ($perf.active) {
        $result.decision = 'defer-perf-window'
        $result.code = 75
    }
}
if ($result.code -eq 0) {
    try {
        $all = @(Get-CimInstance Win32_Process -ErrorAction Stop)
    } catch {
        $result.decision = 'guard-error'
        $result.code = 1
        $all = @()
    }
    foreach ($p in $all) {
        $exe = [string]$p.ExecutablePath
        $cmd = [string]$p.CommandLine
        $name = [string]$p.Name
        if (-not ($Names -contains $name)) { continue }
        $exeInRoot = $exe -and ($exe.IndexOf($rootPrefix, [System.StringComparison]::OrdinalIgnoreCase) -eq 0)
        $cmdInRoot = $cmd -and ($cmd.IndexOf($rootFull, [System.StringComparison]::OrdinalIgnoreCase) -ge 0)
        if ($exeInRoot -or $cmdInRoot) {
            $result.runningOwn += [ordered]@{
                pid = [int]$p.ProcessId; name = $name; executable = $exe
            }
        }
    }
    if ($result.runningOwn.Count -gt 0 -and -not $AllowRunning) {
        $result.decision = 'refuse-own-process-running'
        $result.code = 3
    }
}
if ($Json) { $result | ConvertTo-Json -Depth 6 } else {
    switch ($result.decision) {
        'build' { Write-Output ('build guard: clear root=' + $rootFull) }
        'defer-perf-window' {
            Write-Output ('build guard: DEFER - cooperative perf window held by {0} pid={1} workspace={2}' -f `
                $result.perfWindow.ownerLine, $result.perfWindow.pid, $result.perfWindow.workspace)
        }
        'refuse-own-process-running' {
            Write-Output ('build guard: REFUSE - processes launched from this workspace are running:')
            $result.runningOwn | ForEach-Object { Write-Output ('  pid={0} name={1}' -f $_.pid, $_.name) }
            Write-Output 'Stop the owning task/PID yourself; no process was killed.'
        }
    }
}
exit [int]$result.code
