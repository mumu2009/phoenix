# phoenix_process_ownership.ps1
# ---------------------------------------------------------------------------
# Process-isolation primitives shared by supervisor.ps1, the build guard and
# the process-isolation tests (doc/v10.1/PROCESS_ISOLATION_FIX.md).
#
# RULES (no subsystem may interrupt an unrelated process):
#   * A process is "owned" ONLY if this line started it and has a record with
#     (pid, start time, workspace, role).  Ownership is never inferred from a
#     port, an image name, a window title or a command-line substring alone.
#   * A foreign listener/PID is read-only information.  Nothing here kills it.
#   * Supervisor-owned services must listen on a private port >= 20000.  The
#     well-known ports (5080/5081/5096/5101/5118/5181/5183/5185/8082/8085/
#     8093/8097/8199) are shared service ports: externally owned and read-only.
#   * The only intentional cross-line serialization is the cooperative B perf
#     window.  It is a file/ownership lease: holders announce, others defer.
#     There is no kill, no process sweep, and no global single-instance lock.
# ---------------------------------------------------------------------------
#requires -Version 5.1
$ErrorActionPreference = 'Continue'

$script:PhoenixSharedPorts = @(
    5080, 5081, 5096, 5101, 5118,
    5181, 5183, 5185,
    8082, 8085, 8093, 8097, 8199
)
$script:PhoenixMinOwnedPort = 20000

function Resolve-PhoenixWorkspace {
    param([Parameter(Mandatory)][string]$Path)
    $full = [System.IO.Path]::GetFullPath($Path)
    return $full.TrimEnd('\', '/')
}

function Get-PhoenixRepoKey {
    # Stable per-workspace key.  Two physical copies (A5 / A1.4 / B / prod)
    # have different keys, so their mutex names and lock files never collide.
    param([Parameter(Mandatory)][string]$RepoRoot)
    $norm = (Resolve-PhoenixWorkspace $RepoRoot).ToLowerInvariant()
    $sha = [System.Security.Cryptography.SHA1]::Create()
    try {
        $bytes = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($norm))
    } finally {
        $sha.Dispose()
    }
    return [System.BitConverter]::ToString($bytes).Replace('-', '').Substring(0, 12)
}

function Get-PhoenixMutexName {
    param(
        [Parameter(Mandatory)][string]$RepoRoot,
        [string]$Kind = 'LongRunSupervisor'
    )
    return ('Global\Phoenix{0}_{1}' -f $Kind, (Get-PhoenixRepoKey -RepoRoot $RepoRoot))
}

function Get-PhoenixPortOwner {
    # READ-ONLY.  Returns the listening PID or 0.  Never stops anything.
    param([Parameter(Mandatory)][int]$Port)
    try {
        $c = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($c) { return [int]$c.OwningProcess }
    } catch {
        # A host without Get-NetTCPConnection returns 0 (unknown), never kills.
    }
    return 0
}

function Test-PhoenixPortFree {
    param([Parameter(Mandatory)][int]$Port)
    return ((Get-PhoenixPortOwner -Port $Port) -eq 0)
}

function Test-PhoenixSharedPort {
    param([Parameter(Mandatory)][int]$Port)
    if ($Port -lt $script:PhoenixMinOwnedPort) { return $true }
    return ($script:PhoenixSharedPorts -contains $Port)
}

function Assert-PhoenixOwnedPort {
    param([Parameter(Mandatory)][int]$Port)
    if (Test-PhoenixSharedPort -Port $Port) {
        throw ("port {0} is a shared/reserved service port; a supervisor-owned service must use a private port >= {1}" -f $Port, $script:PhoenixMinOwnedPort)
    }
}

function New-PhoenixOwnedRecord {
    # Snapshot the identity of a process THIS line just started.  The record is
    # the only thing that authorizes a later stop.
    param(
        [Parameter(Mandatory)]$Process,
        [Parameter(Mandatory)][string]$Workspace,
        [Parameter(Mandatory)][string]$Role,
        [int]$Port = 0,
        [switch]$AllowExternalExe
    )
    $ws = Resolve-PhoenixWorkspace $Workspace
    $procId = [int]$Process.Id
    $startUtc = $null
    try { $startUtc = $Process.StartTime.ToUniversalTime().ToString('o') } catch {
        try { $startUtc = (Get-Process -Id $procId -ErrorAction Stop).StartTime.ToUniversalTime().ToString('o') } catch {}
    }
    $exe = ''
    try { $exe = [string]$Process.Path } catch {
        try { $exe = [string](Get-Process -Id $procId -ErrorAction Stop).Path } catch {}
    }
    return [pscustomobject]@{
        schema            = 'phoenix.owner.record.v1'
        recordId          = [guid]::NewGuid().ToString('n')
        ownerLine         = ('line:' + (Get-PhoenixRepoKey -RepoRoot $ws))
        workspace         = $ws
        role              = $Role
        pid               = $procId
        startUtc          = $startUtc
        port              = [int]$Port
        exe               = $exe
        allowExternalExe  = [bool]$AllowExternalExe
        recordedAt        = (Get-Date).ToString('o')
    }
}

function Test-PhoenixOwnedRecord {
    # Verify a record still identifies the SAME live process in THIS workspace.
    # A PID reused by another process fails the start-time check; a process
    # from another copy fails the workspace check.  Read-only.
    param(
        [Parameter(Mandatory)]$Record,
        [Parameter(Mandatory)][string]$Workspace,
        [switch]$SkipStartTimeCheck
    )
    if ($null -eq $Record) { return $false }
    $pid2 = 0
    try { $pid2 = [int]$Record.pid } catch { return $false }
    if ($pid2 -le 0) { return $false }
    $ws = Resolve-PhoenixWorkspace $Workspace
    $recWs = ''
    try { $recWs = Resolve-PhoenixWorkspace ([string]$Record.workspace) } catch { return $false }
    if (-not ($recWs -ieq $ws)) { return $false }
    $proc = Get-Process -Id $pid2 -ErrorAction SilentlyContinue
    if (-not $proc) { return $false }
    if (-not $SkipStartTimeCheck -and $Record.startUtc) {
        try {
            $recStart = ([datetime]$Record.startUtc).ToUniversalTime()
            $curStart = $proc.StartTime.ToUniversalTime()
            if ([math]::Abs(($curStart - $recStart).TotalSeconds) -gt 3) { return $false }
        } catch {}
    }
    if (-not $Record.allowExternalExe) {
        $exe = ''
        try { $exe = [string]$proc.Path } catch {}
        if (-not $exe) { return $false }
        $prefix = $ws + '\'
        if ($exe.IndexOf($prefix, [System.StringComparison]::OrdinalIgnoreCase) -ne 0) { return $false }
    }
    return $true
}

function Stop-PhoenixOwnedProcess {
    # Stop ONLY the exact PID described by a verified owned record.  Returns
    # $true when this function issued the stop.  A foreign/mismatched record
    # returns $false and the process is left untouched.
    param(
        [Parameter(Mandatory)]$Record,
        [Parameter(Mandatory)][string]$Workspace
    )
    if (-not (Test-PhoenixOwnedRecord -Record $Record -Workspace $Workspace)) { return $false }
    $pid2 = [int]$Record.pid
    $proc = Get-Process -Id $pid2 -ErrorAction SilentlyContinue
    if (-not $proc) { return $false }
    try {
        Stop-Process -Id $pid2 -Force -ErrorAction Stop
        return $true
    } catch {
        return $false
    }
}

# ---------------------------------------------------------------------------
# Cooperative B perf-window lease
# ---------------------------------------------------------------------------
# One shared file (default E:\phx_data\coord\perf_window.lock, override with
# PHOENIX_PERF_WINDOW_LOCK or -PerfWindowLockPath).  The B perf runner acquires
# it for the duration of its measurement window.  Heavy work (builds, bridge
# converts, evals, A5/B perf arms) checks Get-PhoenixPerfWindowStatus and
# defers while it is active.  Acquisition/release are serialized by a
# short-lived metadata mutex; the lease itself is NOT a process lock and never
# kills or suspends another process.
# ---------------------------------------------------------------------------
function Get-PhoenixPerfWindowLockPath {
    param([string]$Override = '')
    if ($Override) { return [System.IO.Path]::GetFullPath($Override) }
    if ($env:PHOENIX_PERF_WINDOW_LOCK) { return $env:PHOENIX_PERF_WINDOW_LOCK }
    if (Test-Path -LiteralPath 'E:\phx_data') { return 'E:\phx_data\coord\perf_window.lock' }
    return (Join-Path $env:ProgramData 'Phoenix\coord\perf_window.lock')
}

function Read-PhoenixPerfWindowLock {
    param([string]$LockPath = '')
    $lp = Get-PhoenixPerfWindowLockPath -Override $LockPath
    if (-not (Test-Path -LiteralPath $lp)) { return $null }
    try {
        $j = Get-Content -LiteralPath $lp -Raw -ErrorAction Stop | ConvertFrom-Json
        if ($j -and $j.schema -eq 'phoenix.perf_window.lock.v1') { return $j }
    } catch {}
    return $null
}

function Get-PhoenixPerfWindowStatus {
    param([string]$LockPath = '')
    $lp = Get-PhoenixPerfWindowLockPath -Override $LockPath
    $res = [pscustomobject]@{
        schema     = 'phoenix.perf_window.status.v1'
        lockPath   = $lp
        exists     = $false
        active     = $false
        stale      = $false
        expired    = $false
        ownerLine  = ''
        workspace  = ''
        pid        = 0
        pidAlive   = $false
        acquiredAt = ''
        expiresAt  = ''
        reason     = ''
    }
    if (-not (Test-Path -LiteralPath $lp)) { return $res }
    $res.exists = $true
    $lock = Read-PhoenixPerfWindowLock -LockPath $lp
    if (-not $lock) {
        $res.stale = $true
        $res.reason = 'lock file is unparsable (treated as stale; acquire will reclaim)'
        return $res
    }
    $res.ownerLine = [string]$lock.ownerLine
    $res.workspace = [string]$lock.workspace
    try { $res.pid = [int]$lock.pid } catch {}
    $res.acquiredAt = [string]$lock.acquiredAt
    $res.expiresAt = [string]$lock.expiresAt
    if ($res.pid -gt 0) {
        $res.pidAlive = ($null -ne (Get-Process -Id $res.pid -ErrorAction SilentlyContinue))
    }
    try {
        if ($lock.expiresAt) {
            $exp = [DateTimeOffset]::Parse([string]$lock.expiresAt).UtcDateTime
            if ((Get-Date).ToUniversalTime() -gt $exp) { $res.expired = $true }
        }
    } catch {}
    if ($res.pidAlive) {
        # While the owner is alive the window is held, even if its lease is
        # overdue (safety-first: B and a builder must never overlap).  A human
        # may break an expired/abandoned lock explicitly with -BreakStale.
        $res.active = $true
        if ($res.expired) { $res.reason = 'lease expired but owner pid is still alive; renew or break explicitly' }
    } else {
        $res.stale = $true
        $res.reason = 'owner pid is not running (stale; acquire will reclaim)'
    }
    return $res
}

function Enter-PhoenixPerfWindowLock {
    # Returns @{ acquired = bool; status = <status>; token = <guid or ''> }.
    # -BreakStale only reclaims a lock whose owner pid is dead or whose lease
    # expired; it never touches the owner process.
    param(
        [Parameter(Mandatory)][string]$OwnerLine,
        [Parameter(Mandatory)][string]$Workspace,
        [int]$LeaseSec = 7200,
        [string]$LockPath = '',
        [switch]$BreakStale
    )
    $lp = Get-PhoenixPerfWindowLockPath -Override $LockPath
    $dir = Split-Path -Parent $lp
    if ($dir -and -not (Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Force -Path $dir -ErrorAction SilentlyContinue | Out-Null
    }
    $mutexName = Get-PhoenixMutexName -RepoRoot $lp -Kind 'PerfWindowLock'
    $mutex = $null
    $acquiredMutex = $false
    try {
        $mutex = New-Object System.Threading.Mutex($false, $mutexName)
        try { $acquiredMutex = $mutex.WaitOne(5000) } catch { $acquiredMutex = $false }
    } catch { $acquiredMutex = $false }
    try {
        $st = Get-PhoenixPerfWindowStatus -LockPath $lp
        if ($st.exists) {
            $canReclaim = ($st.stale -or ($st.pid -eq 0))
            if ($st.expired -and $BreakStale) { $canReclaim = $true }
            if (-not $canReclaim) {
                return [pscustomobject]@{ acquired = $false; status = $st; token = '' }
            }
            if ($st.pidAlive -and -not $BreakStale) {
                return [pscustomobject]@{ acquired = $false; status = $st; token = '' }
            }
        }
        $token = [guid]::NewGuid().ToString('n')
        $now = Get-Date
        $rec = [ordered]@{
            schema     = 'phoenix.perf_window.lock.v1'
            ownerLine  = $OwnerLine
            workspace  = (Resolve-PhoenixWorkspace $Workspace)
            pid        = $PID
            acquiredAt = $now.ToString('o')
            leaseSec   = [int]$LeaseSec
            expiresAt  = $now.ToUniversalTime().AddSeconds($LeaseSec).ToString('o')
            token      = $token
            note       = 'Cooperative B perf window. Check before heavy work; never kill another line.'
        }
        $tmp = $lp + '.' + $PID + '.tmp'
        ($rec | ConvertTo-Json -Compress) | Set-Content -LiteralPath $tmp -Encoding utf8 -ErrorAction Stop
        Move-Item -LiteralPath $tmp -Destination $lp -Force -ErrorAction Stop
        $st2 = Get-PhoenixPerfWindowStatus -LockPath $lp
        return [pscustomobject]@{ acquired = $true; status = $st2; token = $token }
    } catch {
        return [pscustomobject]@{
            acquired = $false
            status   = (Get-PhoenixPerfWindowStatus -LockPath $lp)
            token    = ''
        }
    } finally {
        if ($acquiredMutex) { try { $mutex.ReleaseMutex() } catch {} }
        if ($mutex) { try { $mutex.Dispose() } catch {} }
    }
}

function Update-PhoenixPerfWindowLock {
    # Renew this owner's lease.  A token mismatch is refused (never overwrite a
    # different owner's window).
    param(
        [Parameter(Mandatory)][string]$Token,
        [Parameter(Mandatory)][string]$Workspace,
        [int]$LeaseSec = 7200,
        [string]$LockPath = ''
    )
    $lp = Get-PhoenixPerfWindowLockPath -Override $LockPath
    $lock = Read-PhoenixPerfWindowLock -LockPath $lp
    if (-not $lock) { return $false }
    if ([string]$lock.token -ne $Token) { return $false }
    if (-not ([string]$lock.workspace -ieq (Resolve-PhoenixWorkspace $Workspace))) { return $false }
    try {
        $lock.expiresAt = (Get-Date).ToUniversalTime().AddSeconds($LeaseSec).ToString('o')
        $lock | Add-Member -NotePropertyName updatedAt -NotePropertyValue ((Get-Date).ToString('o')) -Force
        $tmp = $lp + '.' + $PID + '.tmp'
        ($lock | ConvertTo-Json -Depth 5 -Compress) | Set-Content -LiteralPath $tmp -Encoding utf8 -ErrorAction Stop
        Move-Item -LiteralPath $tmp -Destination $lp -Force -ErrorAction Stop
        return $true
    } catch { return $false }
}

function Exit-PhoenixPerfWindowLock {
    # Release only if the token (and workspace) match.  A non-owner can never
    # delete another line's window announcement.
    param(
        [Parameter(Mandatory)][string]$Token,
        [Parameter(Mandatory)][string]$Workspace,
        [string]$LockPath = ''
    )
    $lp = Get-PhoenixPerfWindowLockPath -Override $LockPath
    $lock = Read-PhoenixPerfWindowLock -LockPath $lp
    if (-not $lock) { return $false }
    if ([string]$lock.token -ne $Token) { return $false }
    if (-not ([string]$lock.workspace -ieq (Resolve-PhoenixWorkspace $Workspace))) { return $false }
    try {
        Remove-Item -LiteralPath $lp -Force -ErrorAction Stop
        return $true
    } catch { return $false }
}
