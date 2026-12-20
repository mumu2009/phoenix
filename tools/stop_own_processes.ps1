# stop_own_processes.ps1
# ---------------------------------------------------------------------------
# Stop ONLY processes launched from THIS physical workspace.  Replaces global
# "taskkill /IM phoenix_main.exe" / "Get-Process phoenix_main | Stop-Process"
# launches, which killed other lines' gateways (A5 / A1.4 / A-B / B).
#
# Ownership rule:
#   * executable path is under -Root (the physical copy), OR
#   * command line contains the literal -Root AND the process name is in
#     -Name, OR
#   * command line contains the literal -Root AND matches -CommandLineMatch.
# A process from another copy never matches, even if it has the same image
# name.  This script never looks at ports and never kills by image name alone.
# ---------------------------------------------------------------------------
param(
    [Parameter(Mandatory)][string]$Root,
    [string[]]$Name = @('phoenix_main.exe', 'bug_shooter.exe', 'llama-server.exe'),
    [string[]]$CommandLineMatch = @(),
    [switch]$ListOnly,
    [switch]$PassThru,
    [switch]$Quiet
)
$ErrorActionPreference = 'Continue'
# -File invocation passes arrays as one comma-separated string; normalize.
$Name = @($Name | ForEach-Object { $_ -split ',' } | Where-Object { $_ })
$CommandLineMatch = @($CommandLineMatch | ForEach-Object { $_ -split ',' } | Where-Object { $_ })
$rootFull = (Resolve-Path -LiteralPath $Root -ErrorAction Stop).Path.TrimEnd('\', '/')
$rootPrefix = $rootFull + '\'
try {
    $all = @(Get-CimInstance Win32_Process -ErrorAction Stop)
} catch {
    if (-not $Quiet) { [Console]::Error.WriteLine('stop_own_processes: CIM enumeration failed: ' + $_.Exception.Message) }
    exit 2
}
$targets = @()
foreach ($p in $all) {
    $exe = [string]$p.ExecutablePath
    $cmd = [string]$p.CommandLine
    $name = [string]$p.Name
    $exeInRoot = $exe -and ($exe.IndexOf($rootPrefix, [System.StringComparison]::OrdinalIgnoreCase) -eq 0)
    $cmdInRoot = $cmd -and ($cmd.IndexOf($rootFull, [System.StringComparison]::OrdinalIgnoreCase) -ge 0)
    $nameMatch = ($Name -contains $name)
    $clMatch = $false
    if ($CommandLineMatch.Count -gt 0 -and $cmdInRoot) {
        foreach ($rx in $CommandLineMatch) {
            if ($cmd -match $rx) { $clMatch = $true; break }
        }
    }
    if (($nameMatch -and ($exeInRoot -or $cmdInRoot)) -or $clMatch) {
        $targets += [pscustomobject]@{
            pid         = [int]$p.ProcessId
            name        = $name
            executable  = $exe
            commandLine = $cmd
        }
    }
}
if ($targets.Count -eq 0) {
    if (-not $Quiet) { Write-Output ('no own processes found under ' + $rootFull) }
    exit 0
}
if ($ListOnly) {
    $targets | Format-Table pid, name, executable -AutoSize
    if ($PassThru) { $targets }
    exit 0
}
foreach ($t in $targets) {
    # Re-check the exact PID at stop time; never re-enumerate by name.
    $proc = Get-Process -Id $t.pid -ErrorAction SilentlyContinue
    if (-not $proc) { continue }
    if (-not $Quiet) { Write-Output ("stopping own pid={0} name={1} exe={2}" -f $t.pid, $t.name, $t.executable) }
    try {
        Stop-Process -Id $t.pid -Force -ErrorAction Stop
    } catch {
        if (-not $Quiet) { Write-Output ("failed to stop own pid={0}: {1}" -f $t.pid, $_.Exception.Message) }
    }
    if ($PassThru) { $t }
}
exit 0
