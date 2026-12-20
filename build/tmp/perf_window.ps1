# perf_window.ps1 - cooperative B perf-window CLI.
# acquire : announce a quiet measurement window (fails if another live owner holds it)
# release : remove the window ONLY with the token returned by acquire
# status  : read-only inspection
# renew   : extend the lease with the acquire token
#
# It never kills, suspends or enumerates processes by image name/port.
param(
    [Parameter(Mandatory)][ValidateSet('acquire', 'release', 'status', 'renew')][string]$Action,
    [string]$OwnerLine = 'B-perf',
    [string]$Workspace = '',
    [int]$LeaseSec = 7200,
    [string]$LockPath = '',
    [string]$Token = '',
    [switch]$BreakStale,
    [switch]$Json
)
$ErrorActionPreference = 'Continue'
. (Join-Path $PSScriptRoot 'phoenix_process_ownership.ps1')
if (-not $Workspace) { $Workspace = (Get-Location).Path }
switch ($Action) {
    'status' {
        $st = Get-PhoenixPerfWindowStatus -LockPath $LockPath
        if ($Json) { $st | ConvertTo-Json -Depth 6 } else { Write-Output ('perf_window: active={0} owner={1} pid={2} workspace={3} stale={4} expired={5}' -f $st.active, $st.ownerLine, $st.pid, $st.workspace, $st.stale, $st.expired) }
        if ($st.active) { exit 0 } else { exit 0 }
    }
    'acquire' {
        $r = Enter-PhoenixPerfWindowLock -OwnerLine $OwnerLine -Workspace $Workspace -LeaseSec $LeaseSec -LockPath $LockPath -BreakStale:$BreakStale
        if ($Json) { $r | ConvertTo-Json -Depth 6 } else {
            if ($r.acquired) { Write-Output ('perf_window acquired owner={0} pid={1} token={2} lock={3}' -f $OwnerLine, $PID, $r.token, $r.status.lockPath) }
            else { Write-Output ('perf_window NOT acquired: active={0} owner={1} pid={2}' -f $r.status.active, $r.status.ownerLine, $r.status.pid) }
        }
        if ($r.acquired) { exit 0 } else { exit 4 }
    }
    'renew' {
        $ok = Update-PhoenixPerfWindowLock -Token $Token -Workspace $Workspace -LeaseSec $LeaseSec -LockPath $LockPath
        if ($Json) { [pscustomobject]@{ renewed = $ok } | ConvertTo-Json } else { Write-Output ('perf_window renew ok={0}' -f $ok) }
        if ($ok) { exit 0 } else { exit 4 }
    }
    'release' {
        $ok = Exit-PhoenixPerfWindowLock -Token $Token -Workspace $Workspace -LockPath $LockPath
        if ($Json) { [pscustomobject]@{ released = $ok } | ConvertTo-Json } else { Write-Output ('perf_window release ok={0}' -f $ok) }
        if ($ok) { exit 0 } else { exit 4 }
    }
}
