# tools/gdb_probe.ps1
#
# One-shot, transcript-producing gdb session for Phoenix sidecar binaries.
# It exists so the debug protocol in doc/v10.1/debug_protocol.md is repeatable:
# the same command file + transcript layout every time, no interactive gdb.
#
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\gdb_probe.ps1 `
#       -Exe phoenix_main.next.exe -Break main -Post 'bt','info registers rip rsp'
#
#   # attach-style workflow is NOT done here on purpose: attaching pauses the
#   # process (never attach to the live gateway on :5097).  Run a sidecar.
#
# The transcript is written to build\tmp\gdb_transcript.log (UTF-8) and also
# echoed.  Exit code is gdb's.
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Exe,

    # Breakpoint specs (function, file:line, *0xADDR). Repeatable.
    [string[]]$Break = @('main'),

    [string]$RunArgs = '',

    # Commands executed after the first stop (default: backtrace + registers).
    [string[]]$Post = @('bt', 'info registers rip rsp rbp', 'x/3i $pc'),

    [string]$Transcript = 'build\tmp\gdb_transcript.log',

    [string]$Gdb = '',
    [string]$GdbRoot = '',
    [switch]$NoRun
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $ProjectRoot
try {
    if (-not $GdbRoot) { $GdbRoot = Join-Path $ProjectRoot 'build\tmp\gdb' }
    if (-not $Gdb) { $Gdb = Join-Path $GdbRoot 'mingw64\bin\gdb.exe' }
    if (-not (Test-Path $Gdb)) {
        throw "gdb not found: $Gdb  (run tools\setup_gdb_local.ps1 first)"
    }
    $env:PATH = (Join-Path $GdbRoot 'mingw64\bin') + ';C:\msys64\mingw64\bin;' + $env:PATH

    $exePath = if (Test-Path $Exe) { (Resolve-Path $Exe).Path }
               else { throw "exe not found: $Exe" }
    $transcriptPath = if ([IO.Path]::IsPathRooted($Transcript)) { $Transcript }
                      else { Join-Path $ProjectRoot $Transcript }
    New-Item -ItemType Directory -Force (Split-Path -Parent $transcriptPath) | Out-Null

    $cmdFile = Join-Path (Join-Path $ProjectRoot 'build\tmp') ('gdb_cmds_' + [IO.Path]::GetFileNameWithoutExtension($exePath) + '.gdb')
    $cmd = @(
        'set pagination off',
        'set confirm off',
        'set breakpoint pending on',
        'set width 0',
        'echo \n=== gdb: target/exe ===\n',
        'info file',
        'echo \n=== gdb: version ===\n',
        'show version'
    )
    foreach ($b in $Break) { $cmd += ('break ' + $b) }
    $cmd += 'echo \n=== gdb: breakpoints ===\n'
    $cmd += 'info breakpoints'
    if (-not $NoRun) {
        $runLine = if ($RunArgs) { 'run ' + $RunArgs } else { 'run' }
        $cmd += 'echo \n=== gdb: run ===\n'
        $cmd += $runLine
        $cmd += 'echo \n=== gdb: stopped ===\n'
        foreach ($p in $Post) { $cmd += $p }
    }
    $cmd += 'echo \n=== gdb: done ===\n'
    $cmd += 'quit'
    Set-Content -Path $cmdFile -Value $cmd -Encoding ascii

    Write-Host "[gdb_probe] gdb   = $Gdb"
    Write-Host "[gdb_probe] exe   = $exePath"
    Write-Host "[gdb_probe] cmds  = $cmdFile"
    Write-Host "[gdb_probe] break = $($Break -join ', ')"
    Write-Host "[gdb_probe] out   = $transcriptPath"

    $out = & $Gdb -batch -nx -x $cmdFile $exePath 2>&1
    $code = $LASTEXITCODE
    $out | ForEach-Object { $_ } | Tee-Object -FilePath $transcriptPath | ForEach-Object { Write-Host $_ }
    Write-Host "[gdb_probe] exit=$code transcript=$transcriptPath"
    exit $code
} finally {
    Pop-Location
}
