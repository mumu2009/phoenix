#Requires -Version 7.0
<#
  log_probe.ps1 - isolated Phoenix instance log-volume measurement.
  Starts a phoenix_main.exe on an isolated port + AI_BASE_DIR/AI_EXPORT_DIR
  (debug logging on), waits for /api/health, then measures runtime_debug.log
  growth (MB/min) and the new runtime_debug.verbose.log sink.  Kills only the
  process tree it started (never the live gateway).
#>
param(
  [Parameter(Mandatory)][string]$Exe,
  [int]$Port = 5100,
  [int]$Seconds = 180,
  [int]$IntervalSec = 10,
  [string]$Label = 'probe',
  [string]$OutDir = '',
  [switch]$Matrix,
  [string]$MatrixPython = '',
  [string]$MatrixScript = '',
  [int]$MatrixStartMs = 1500,
  [string]$MissionGoal = '',
  [int]$MissionWarmupSec = 30,
  [string]$AuthToken = 'local-rdk-debug',
  [switch]$MatrixRespawnProbe,
  [switch]$KeepLogs
)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (-not $OutDir) { $OutDir = Join-Path $repo 'build\tmp\log_probe' }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$base = Join-Path $OutDir ("{0}-{1}" -f $Label, $stamp)
$dirs = @{
  base   = $base
  root   = $base
  logs   = (Join-Path $base 'export\logs')
  export = Join-Path $base 'export'
  lmdb   = Join-Path $base 'lmdb'
  snaps  = Join-Path $base 'snapshots'
}
foreach ($d in $dirs.Values) { New-Item -ItemType Directory -Force -Path $d | Out-Null }

$livePort = 0
$portFile = Join-Path $repo 'runtime_store\long_run\port.txt'
if (Test-Path -LiteralPath $portFile) {
  $raw = (Get-Content -LiteralPath $portFile -Raw).Trim()
  if ($raw -match '^\d+$') { $livePort = [int]$raw }
}
$livePid = 0
if ($livePort -gt 0) {
  $conn = Get-NetTCPConnection -LocalPort $livePort -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($conn) { $livePid = [int]$conn.OwningProcess }
}
if ($Port -eq $livePort) { throw "refusing to use the live gateway port $livePort" }

$envNames = @('CONTROLLER_PORT', 'AI_GATEWAY_HOST', 'AI_BASE_DIR', 'AI_EXPORT_DIR', 'AI_LOG_MODE',
  'AI_FRONTEND_ENABLED', 'AI_HTTP_LOG', 'AI_PID_FILE', 'AI_GGUF_MODELS_DIR', 'AI_ROBOTS_DIR',
  'AI_LEMMA_CSV', 'LMDB_DIR', 'AI_SNAPSHOT_DIR', 'AI_IO_MATRIX_ENABLED', 'AI_IO_MATRIX_MODE',
  'AI_IO_MATRIX_SERVICE_PORT', 'AI_IO_MATRIX_SERVICE_PYTHON', 'AI_IO_MATRIX_SERVICE_SCRIPT',
  'AI_IO_MATRIX_SERVICE_START_MS', 'PATH', 'PYTHONHOME')
$saved = @{}
foreach ($n in $envNames) { $saved[$n] = [Environment]::GetEnvironmentVariable($n, 'Process') }

$setEnv = {
  param($name, $value)
  [Environment]::SetEnvironmentVariable($name, $value, 'Process')
}
& $setEnv 'CONTROLLER_PORT' ([string]$Port)
& $setEnv 'AI_GATEWAY_HOST' '127.0.0.1'
& $setEnv 'AI_BASE_DIR' $dirs.root
& $setEnv 'AI_EXPORT_DIR' $dirs.export
& $setEnv 'AI_LOG_MODE' 'debug'
& $setEnv 'AI_FRONTEND_ENABLED' 'false'
& $setEnv 'AI_HTTP_LOG' 'false'
& $setEnv 'AI_PID_FILE' (Join-Path $dirs.root 'phoenix_main.pid')
& $setEnv 'LMDB_DIR' $dirs.lmdb
& $setEnv 'AI_SNAPSHOT_DIR' $dirs.snaps
& $setEnv 'AI_GGUF_MODELS_DIR' (Join-Path $repo 'GGUF_models')
& $setEnv 'AI_ROBOTS_DIR' (Join-Path $repo 'robots')
& $setEnv 'AI_LEMMA_CSV' (Join-Path $repo 'lemma.csv')
if ($Matrix) {
  & $setEnv 'AI_IO_MATRIX_ENABLED' 'true'
  & $setEnv 'AI_IO_MATRIX_MODE' 'persistent'
  & $setEnv 'AI_IO_MATRIX_SERVICE_PORT' ([string]($Port + 1))
  & $setEnv 'AI_IO_MATRIX_SERVICE_START_MS' ([string]$MatrixStartMs)
  if ($MatrixPython) {
    & $setEnv 'AI_IO_MATRIX_SERVICE_PYTHON' $MatrixPython
    & $setEnv 'AI_IO_MATRIX_PY_IMAGE' $MatrixPython
    & $setEnv 'AI_IO_MATRIX_PY_AUDIO' $MatrixPython
  }
  if ($MatrixScript) { & $setEnv 'AI_IO_MATRIX_SERVICE_SCRIPT' $MatrixScript }
}
$dllDirs = @($repo, (Join-Path $repo 'Python314'), (Join-Path $repo 'poppler-25.12.0\Library\bin'),
  'C:\msys64\mingw64\bin') | Where-Object { Test-Path -LiteralPath $_ }
& $setEnv 'PATH' (($dllDirs -join ';') + ';' + $saved['PATH'])
& $setEnv 'PYTHONHOME' (Join-Path $repo 'Python314')

$stdout = Join-Path $base 'stdout.log'
$stderr = Join-Path $base 'stderr.log'
$proc = $null
$health = $false
$startupSec = -1
$swStart = [System.Diagnostics.Stopwatch]::StartNew()
try {
  Write-Host ("[log-probe:{0}] starting {1} on :{2} (base={3})" -f $Label, $Exe, $Port, $base)
  $proc = Start-Process -FilePath $Exe -WorkingDirectory $repo -PassThru -WindowStyle Hidden `
    -RedirectStandardOutput $stdout -RedirectStandardError $stderr
  while ($swStart.Elapsed.TotalSeconds -lt 300) {
    if ($proc.HasExited) { break }
    try {
      $r = Invoke-RestMethod -Uri ("http://127.0.0.1:{0}/api/health" -f $Port) -TimeoutSec 3
      if ($r.ok) { $health = $true; break }
    } catch { }
    Start-Sleep -Seconds 2
  }
  $swStart.Stop()
  if ($health) { $startupSec = [math]::Round($swStart.Elapsed.TotalSeconds, 1) }
  if (-not $health) {
    $tail = (Get-Content -LiteralPath $stderr -Tail 8 -ErrorAction SilentlyContinue) -join "`n"
    throw ("isolated instance never became healthy (exit={0}); stderr tail: {1}" -f ($proc.HasExited ? $proc.ExitCode : 'running'), $tail)
  }

  # optional workload: assign a mission so the autonomy/deliberator loop drives
  # the same KV world-evidence traffic the live long run produces.
  if ($MissionGoal) {
    $hdr = @{ Authorization = "Bearer $AuthToken" }
    $assignBody = (@{ goal = $MissionGoal } | ConvertTo-Json -Compress)
    try {
      $resp = Invoke-RestMethod -Uri ("http://127.0.0.1:{0}/api/mission/assign" -f $Port) -Method Post `
        -Body $assignBody -ContentType 'application/json' -Headers $hdr -TimeoutSec 60
      Write-Host ("[log-probe:{0}] mission assigned ok={1}" -f $Label, ($resp | ConvertTo-Json -Compress -Depth 3))
    } catch {
      Write-Host ("[log-probe:{0}] mission assign failed: {1}" -f $Label, $_.Exception.Message)
    }
    Start-Sleep -Seconds $MissionWarmupSec
  }

  # v10.4 respawn probe: drive the matrix async channel with a fake service that
  # dies after the first request; the client must log bounded respawn attempts
  # and fail open (mission tick unaffected).
  $matrixProbeJob = $null
  if ($MatrixRespawnProbe) {
    $marker = Join-Path $repo 'build\tmp\matrix_fake_used.marker'
    Remove-Item -LiteralPath $marker -Force -ErrorAction SilentlyContinue
    # 1x1 transparent PNG
    $png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
    $matrixProbeJob = Start-Job -ScriptBlock {
      param($port, $token)
      $hdr = @{ Authorization = "Bearer $token" }
      $schedule = @(5, 15, 40, 105)   # attempt 1, 2 (5s), 3 (20s), then attempt-cap
      $start = Get-Date
      $out = @()
      foreach ($off in $schedule) {
        $wait = $off - ((Get-Date) - $start).TotalSeconds
        if ($wait -gt 0) { Start-Sleep -Seconds ([int][math]::Ceiling($wait)) }
        # random payload => unique matrix key => cache miss => real job submit
        $rnd = [guid]::NewGuid().ToByteArray()
        $content = [Convert]::ToBase64String($rnd)
        $body = @{ action = 'attachImage'; content = $content; mimeType = 'image/png'; path = "probe-$off.png" } | ConvertTo-Json -Compress
        try {
          $r = Invoke-WebRequest -Uri ("http://127.0.0.1:{0}/api/mission/file" -f $port) -Method Post `
            -Body $body -ContentType 'application/json' -Headers $hdr -TimeoutSec 180
          $out += ("t={0}s attach status={1}" -f $off, $r.StatusCode)
        } catch {
          $out += ("t={0}s attach failed={1}" -f $off, $_.Exception.Message)
        }
      }
      return $out
    } -ArgumentList $Port, $AuthToken
    Write-Host ("[log-probe:{0}] matrix respawn probe started (fake service dies after first request)" -f $Label)
  }

  $logMain = Join-Path $dirs.logs 'runtime_debug.log'
  $logVerbose = Join-Path $dirs.logs 'runtime_debug.verbose.log'
  $deadline = (Get-Date).AddSeconds($Seconds)
  $s0 = if (Test-Path $logMain) { (Get-Item $logMain).Length } else { 0 }
  $v0 = if (Test-Path $logVerbose) { (Get-Item $logVerbose).Length } else { 0 }
  $t0 = Get-Date
  $rows = @()
  while ((Get-Date) -lt $deadline) {
    if ($proc.HasExited) { break }
    $s = if (Test-Path $logMain) { (Get-Item $logMain).Length } else { 0 }
    $v = if (Test-Path $logVerbose) { (Get-Item $logVerbose).Length } else { 0 }
    $elapsed = ((Get-Date) - $t0).TotalSeconds
    $rows += [pscustomobject]@{
      elapsedSec = [math]::Round($elapsed, 1)
      mainBytes  = $s
      verboseBytes = $v
      mainMbPerMin = if ($elapsed -gt 0) { [math]::Round((($s - $s0) / 1MB) / ($elapsed / 60.0), 3) } else { 0 }
      totalMbPerMin = if ($elapsed -gt 0) { [math]::Round(((($s - $s0) + ($v - $v0)) / 1MB) / ($elapsed / 60.0), 3) } else { 0 }
    }
    $lastRow = $rows[$rows.Count - 1]
    Write-Host ("[log-probe:{0}] t={1}s main={2} MB/min verbose={3} MB/min total={4} MB/min" -f $Label, $lastRow.elapsedSec, $lastRow.mainMbPerMin, ([math]::Round((($lastRow.verboseBytes - $v0) / 1MB) / ([math]::Max($lastRow.elapsedSec,1) / 60.0),3)), $lastRow.totalMbPerMin)
    Start-Sleep -Seconds $IntervalSec
  }
  $elapsedMin = ((Get-Date) - $t0).TotalMinutes
  $sEnd = if (Test-Path $logMain) { (Get-Item $logMain).Length } else { 0 }
  $vEnd = if (Test-Path $logVerbose) { (Get-Item $logVerbose).Length } else { 0 }
  $crashed = $proc.HasExited
  $exitCode = if ($crashed) { $proc.ExitCode } else { $null }

  $matrixProbeOut = @()
  if ($matrixProbeJob) {
    $matrixProbeJob | Wait-Job -Timeout 120 | Out-Null
    $matrixProbeOut = @($matrixProbeJob | Receive-Job)
    $matrixProbeJob | Remove-Job -Force
  }
  $respawnLogLines = @()
  if (Test-Path -LiteralPath $stdout) {
    $respawnLogLines = @(Select-String -LiteralPath $stdout -Pattern 'service respawn' -ErrorAction SilentlyContinue |
        ForEach-Object { $_.Line.Trim() })
  }

  # tag histogram of the main log tail
  $tailTagged = @()
  if (Test-Path $logMain) {
    $tailTagged = Get-Content -LiteralPath $logMain -Tail 3000 | ForEach-Object {
      if ($_ -match '\[type=([^\]]+)\]\[channel=([^\]]+)\].*? ts=\S+ (.*)$') {
        $msg = $Matches[3]
        if ($msg -match '^([^\s=]+(\s+[A-Za-z]+)?)') { "{0}|{1}" -f $Matches[1], $Matches[2] } else { "(other)|$($Matches[2])" }
      } else { '(unparsed)' }
    } | Group-Object | Sort-Object Count -Descending | Select-Object -First 10 | ForEach-Object { [pscustomobject]@{ tag = $_.Name; n = $_.Count } }
  }

  $result = [pscustomobject]@{
    label          = $Label
    ts             = (Get-Date).ToString('o')
    exe            = $Exe
    exeSha256      = (Get-FileHash -Algorithm SHA256 -LiteralPath $Exe).Hash.ToLower()
    port           = $Port
    startupSec     = $startupSec
    healthy        = $health
    crashed        = $crashed
    exitCode       = $exitCode
    measuredSec    = [math]::Round($elapsedMin * 60, 1)
    mainBytesStart = $s0
    mainBytesEnd   = $sEnd
    verboseBytesStart = $v0
    verboseBytesEnd   = $vEnd
    mainMbPerMin   = if ($elapsedMin -gt 0) { [math]::Round((($sEnd - $s0) / 1MB) / $elapsedMin, 3) } else { 0 }
    verboseMbPerMin = if ($elapsedMin -gt 0) { [math]::Round((($vEnd - $v0) / 1MB) / $elapsedMin, 3) } else { 0 }
    totalMbPerMin  = if ($elapsedMin -gt 0) { [math]::Round(((($sEnd - $s0) + ($vEnd - $v0)) / 1MB) / $elapsedMin, 3) } else { 0 }
    verboseExists  = (Test-Path $logVerbose)
    logDir         = $dirs.logs
    stdout         = $stdout
    stderr         = $stderr
    samples        = $rows
    tailTags       = $tailTagged
    matrixProbe    = $matrixProbeOut
    respawnLogLines = $respawnLogLines
  }
  Write-Host ''
  Write-Host ("[log-probe:{0}] healthy startup={1}s measured={2}s crash={3}" -f $Label, $startupSec, $result.measuredSec, $crashed)
  Write-Host ("[log-probe:{0}] main  = {1} MB/min ({2} -> {3} bytes)" -f $Label, $result.mainMbPerMin, $s0, $sEnd)
  Write-Host ("[log-probe:{0}] .verbose = {1} MB/min (exists={2}) ; total = {3} MB/min" -f $Label, $result.verboseMbPerMin, $result.verboseExists, $result.totalMbPerMin)
  Write-Host ("[log-probe:{0}] tail tags: {1}" -f $Label, (($tailTagged | ForEach-Object { "$($_.tag)=$($_.n)" }) -join ', '))
  if ($matrixProbeOut.Count -gt 0) {
    Write-Host ("[log-probe:{0}] matrix probe: {1}" -f $Label, (($matrixProbeOut) -join ' | '))
  }
  if ($respawnLogLines.Count -gt 0) {
    Write-Host ("[log-probe:{0}] respawn log lines:" -f $Label)
    foreach ($rl in $respawnLogLines) { Write-Host ("    " + $rl) }
  } else {
    Write-Host ("[log-probe:{0}] WARNING: no '[io-matrix] service respawn' lines observed" -f $Label)
  }
  $utf8 = New-Object System.Text.UTF8Encoding($false)
  $jsonPath = Join-Path $OutDir ("result_{0}.json" -f $Label)
  [System.IO.File]::WriteAllText($jsonPath, ($result | ConvertTo-Json -Depth 8), $utf8)
  Write-Host ("[log-probe:{0}] wrote {1}" -f $Label, $jsonPath)
} finally {
  if ($matrixProbeJob) { Stop-Job $matrixProbeJob -ErrorAction SilentlyContinue; Remove-Job $matrixProbeJob -Force -ErrorAction SilentlyContinue }
  if ($proc) {
    if (-not $proc.HasExited) {
      # kill only the process tree we spawned (never the live gateway)
      if ($livePid -gt 0 -and $proc.Id -eq $livePid) { throw 'refusing to kill live gateway pid' }
      $all = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
      $toKill = New-Object System.Collections.Generic.List[int]
      $queue = New-Object System.Collections.Generic.Queue[int]
      $queue.Enqueue($proc.Id)
      while ($queue.Count -gt 0) {
        $parentId = $queue.Dequeue()
        foreach ($c in @($all | Where-Object { $_.ParentProcessId -eq $parentId })) {
          if ($livePid -gt 0 -and [int]$c.ProcessId -eq $livePid) { throw 'child tree contains live gateway' }
          $queue.Enqueue([int]$c.ProcessId)
          $toKill.Add([int]$c.ProcessId)
        }
      }
      for ($i = $toKill.Count - 1; $i -ge 0; $i--) { Stop-Process -Id $toKill[$i] -Force -ErrorAction SilentlyContinue }
      Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
      try { $proc.WaitForExit(10000) | Out-Null } catch { }
    }
    $proc.Dispose()
  }
  foreach ($n in $envNames) { [Environment]::SetEnvironmentVariable($n, $saved[$n], 'Process') }
  if (-not $KeepLogs -and $base) {
    # keep the result/log dir either way - it is the evidence
  }
}

