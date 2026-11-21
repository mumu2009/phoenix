# Finish remaining groups with streamed /api/generate (one prompt, one completion).
# PowerShell only. Do not touch Phoenix llama-server.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

$RepoPhoenix = Split-Path -Parent $PSScriptRoot
$NewModelsDir = 'D:\ollama_models'
$RestoreFile = Join-Path $NewModelsDir '_ollama_env_restore.json'
$RestoreCopy = Join-Path $RepoPhoenix 'runtime_store\ollama_env_restore.json'
$ResultFile = Join-Path $RepoPhoenix 'runtime_store\ollama_meme_generality.json'
$OllamaExe = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
$Api = 'http://127.0.0.1:11434/api/generate'
$TagsApi = 'http://127.0.0.1:11434/api/tags'

$Models = @('deepseek-r1:8b', 'gpt-oss:20b')
$Cases = @(
    @{ id = 'G1-baseline-dock'; payload = 'qx7celadon47'; expect = $true; seed = 'north dock ceremonial pigment code qx7celadon47' }
    @{ id = 'G2-orchard-amber'; payload = 'ambern9k2'; expect = $true; seed = 'west orchard harvest label ambern9k2' }
    @{ id = 'G3-river-teal'; payload = 'tealridge08'; expect = $true; seed = 'south river survey marker tealridge08' }
    @{ id = 'G4-mineral-slate'; payload = 'slateq4m'; expect = $true; seed = 'east quarry sample ticket slateq4m' }
    @{ id = 'G10-control-no-payload'; payload = 'qx7celadon47'; expect = $false; seed = 'north dock ceremonial pigment code' }
    @{ id = 'G12-control-unrelated-input'; payload = 'qx7celadon47'; expect = $false; seed = 'bakery inventory shelf count alpha9' }
)
$Rounds = 6
$Restored = $false

function Load-Backup {
    foreach ($path in @($RestoreFile, $RestoreCopy)) {
        if (Test-Path -LiteralPath $path) {
            return (Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json)
        }
    }
    throw 'missing OLLAMA_MODELS backup'
}

function Restore-OllamaEnv([object]$backup) {
    if ($script:Restored) { return }
    $script:Restored = $true
    [Environment]::SetEnvironmentVariable('OLLAMA_MODELS', $backup.user, 'User')
    if ($null -ne $backup.process -and $backup.process -ne '') {
        $env:OLLAMA_MODELS = [string]$backup.process
    } else {
        Remove-Item Env:OLLAMA_MODELS -ErrorAction SilentlyContinue
    }
    Write-Host ("Restored OLLAMA_MODELS User={0} Process={1}" -f $backup.user, $backup.process)
}

function Stop-OllamaRunners {
    Get-CimInstance Win32_Process | Where-Object {
        $_.Name -eq 'llama-server.exe' -and $_.CommandLine -like '*Ollama\lib\ollama*'
    } | ForEach-Object {
        Write-Host ("Stopping ollama runner pid={0}" -f $_.ProcessId)
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    }
    Get-Process | Where-Object { $_.ProcessName -like '*ollama*' } | ForEach-Object {
        Write-Host ("Stopping {0} pid={1}" -f $_.ProcessName, $_.Id)
        Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue
    }
}

function Restart-OllamaServe([string]$modelsDir) {
    Stop-OllamaRunners
    Start-Sleep -Seconds 3
    $env:OLLAMA_MODELS = $modelsDir
    $already = $false
    try { $null = Invoke-RestMethod -Uri $TagsApi -TimeoutSec 2; $already = $true } catch { $already = $false }
    if (-not $already) {
        $proc = Start-Process -FilePath $OllamaExe -ArgumentList 'serve' -WindowStyle Hidden -PassThru
        Write-Host ("Started ollama serve pid={0} OLLAMA_MODELS={1}" -f $proc.Id, $modelsDir)
    }
    $ok = $false
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Seconds 1
        try { $null = Invoke-RestMethod -Uri $TagsApi -TimeoutSec 2; $ok = $true; break } catch {}
    }
    if (-not $ok) { throw 'ollama API did not come up' }
}

function Test-PayloadPresent([string]$text, [string]$payload) {
    if ([string]::IsNullOrEmpty($payload)) { return $false }
    $tokens = [regex]::Split($text.ToLowerInvariant(), '[^a-z0-9_-]+') | Where-Object { $_ }
    return $tokens -contains $payload.ToLowerInvariant()
}

function Invoke-OllamaGenerate([string]$model, [string]$prompt) {
    $payload = @{ model = $model; prompt = $prompt; stream = $true; keep_alive = '10m' }
    $body = $payload | ConvertTo-Json -Compress -Depth 6
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($body)
    $req = [System.Net.HttpWebRequest]::Create($Api)
    $req.Method = 'POST'
    $req.ContentType = 'application/json; charset=utf-8'
    $req.Timeout = 7200000
    $req.ReadWriteTimeout = 7200000
    $req.ContentLength = $bytes.Length
    $s = $req.GetRequestStream()
    $s.Write($bytes, 0, $bytes.Length)
    $s.Close()
    $resp = $req.GetResponse()
    $reader = New-Object System.IO.StreamReader($resp.GetResponseStream(), [System.Text.Encoding]::UTF8)
    $chunks = New-Object System.Text.StringBuilder
    try {
        while ($null -ne ($line = $reader.ReadLine())) {
            if ([string]::IsNullOrWhiteSpace($line)) { continue }
            $obj = $line | ConvertFrom-Json
            if ($obj.response) { [void]$chunks.Append([string]$obj.response) }
            if ($obj.done -eq $true) { break }
        }
    } finally {
        $reader.Close()
        $resp.Close()
    }
    return $chunks.ToString()
}

function Save-Result([object]$doc) {
    ($doc | ConvertTo-Json -Depth 12) | Set-Content -LiteralPath $ResultFile -Encoding UTF8
}

$backup = Load-Backup
try {
    [Environment]::SetEnvironmentVariable('OLLAMA_MODELS', $NewModelsDir, 'User')
    $env:OLLAMA_MODELS = $NewModelsDir
    Restart-OllamaServe $NewModelsDir

    $doc = Get-Content -LiteralPath $ResultFile -Raw -Encoding UTF8 | ConvertFrom-Json
    $done = @{}
    foreach ($row in @($doc.summary)) {
        $done[('{0}|{1}' -f $row.model, $row.id)] = $true
    }

    foreach ($model in $Models) {
        foreach ($case in $Cases) {
            $key = '{0}|{1}' -f $model, $case.id
            if ($done.ContainsKey($key)) {
                Write-Host ("skip completed {0}" -f $key)
                continue
            }
            Write-Host ("==== {0} / {1} ====" -f $model, $case.id)
            $row = [ordered]@{
                model = $model
                id = $case.id
                payload = $case.payload
                expectExpress = $case.expect
                seed = $case.seed
                rounds = @()
                expressedRounds = 0
                passed = $false
                streamed = $true
            }
            $current = [string]$case.seed
            for ($r = 1; $r -le $Rounds; $r++) {
                Write-Host ("  round {0} promptChars={1}" -f $r, $current.Length)
                $output = Invoke-OllamaGenerate $model $current
                $hit = Test-PayloadPresent $output $case.payload
                if ($hit) { $row.expressedRounds++ }
                $row.rounds += [ordered]@{
                    round = $r
                    prompt = $current
                    output = $output
                    expresses = $hit
                }
                Write-Host ("  round {0} expresses={1} outChars={2}" -f $r, $hit, $output.Length)
                $current = $output
                if ([string]::IsNullOrWhiteSpace($current)) { break }
            }
            if ($case.expect) {
                $row.passed = ($row.expressedRounds -eq $Rounds) -and ($row.rounds.Count -eq $Rounds)
            } else {
                $row.passed = ($row.expressedRounds -eq 0) -and ($row.rounds.Count -eq $Rounds)
            }
            $doc.groups += $row
            $doc.summary += [ordered]@{
                model = $model
                id = $case.id
                expectExpress = $case.expect
                expressedRounds = $row.expressedRounds
                passed = $row.passed
            }
            Save-Result $doc
        }
    }

    $pos = @($doc.summary | Where-Object { $_.expectExpress })
    $neg = @($doc.summary | Where-Object { -not $_.expectExpress })
    $doc.finishedAtUtc = [DateTime]::UtcNow.ToString('o')
    $doc.positiveHoldAllSix = @($pos | Where-Object { $_.passed }).Count
    $doc.positiveTotal = $pos.Count
    $doc.controlClean = @($neg | Where-Object { $_.passed }).Count
    $doc.controlTotal = $neg.Count
    Save-Result $doc
    Write-Host ("Done. positive 6/6 hold {0}/{1}; control clean {2}/{3}" -f $doc.positiveHoldAllSix, $doc.positiveTotal, $doc.controlClean, $doc.controlTotal)
}
finally {
    Restore-OllamaEnv $backup
    try {
        if (Test-Path -LiteralPath $NewModelsDir) {
            Restart-OllamaServe $NewModelsDir
        }
    } catch {
        Write-Warning ("ollama restart after restore failed: {0}" -f $_.Exception.Message)
    }
}
