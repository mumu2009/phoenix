# Complete only missing Ollama groups. Never overwrite the original JSON.
# Streamed generate, 2h I/O timeout, JSONL + atomic continued file.
# PowerShell only. Restores OLLAMA_MODELS at the end.

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
. (Join-Path $PSScriptRoot 'experiment_ha.ps1')

$RepoPhoenix = Split-Path -Parent $PSScriptRoot
$NewModelsDir = 'D:\ollama_models'
$RestoreFile = Join-Path $NewModelsDir '_ollama_env_restore.json'
$RestoreCopy = Join-Path $RepoPhoenix 'runtime_store\ollama_env_restore.json'
$Original = Join-Path $RepoPhoenix 'runtime_store\ollama_meme_generality.json'
$ResultFile = Join-Path $RepoPhoenix 'runtime_store\ollama_meme_generality.continued.json'
$Journal = Join-Path $RepoPhoenix 'runtime_store\ollama_meme_generality.continued.jsonl'
$OllamaExe = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
$Api = 'http://127.0.0.1:11434/api/generate'
$TagsApi = 'http://127.0.0.1:11434/api/tags'
$TimeoutMs = 7200000
$Rounds = 6
$Restored = $false

$Missing = @(
    @{ model = 'gpt-oss:20b'; id = 'G12-control-unrelated-input'; payload = 'qx7celadon47'; expect = $false; seed = 'bakery inventory shelf count alpha9' }
)

function Load-EnvBackup {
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
    Write-Host ("Restored OLLAMA_MODELS User={0}" -f $backup.user)
}

function Stop-OllamaRunners {
    Get-CimInstance Win32_Process | Where-Object {
        $_.Name -eq 'llama-server.exe' -and $_.CommandLine -like '*Ollama\lib\ollama*'
    } | ForEach-Object {
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    }
    Get-Process | Where-Object { $_.ProcessName -like '*ollama*' } | ForEach-Object {
        Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue
    }
}

function Restart-OllamaServe([string]$modelsDir) {
    Stop-OllamaRunners
    Start-Sleep -Seconds 3
    $env:OLLAMA_MODELS = $modelsDir
    $up = $false
    try { $null = Invoke-RestMethod -Uri $TagsApi -TimeoutSec 2; $up = $true } catch { $up = $false }
    if (-not $up) {
        $proc = Start-Process -FilePath $OllamaExe -ArgumentList 'serve' -WindowStyle Hidden -PassThru
        Write-Host ("Started ollama serve pid={0}" -f $proc.Id)
    }
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Seconds 1
        try { $null = Invoke-RestMethod -Uri $TagsApi -TimeoutSec 2; return } catch {}
    }
    throw 'ollama API did not come up'
}

function Invoke-OllamaGenerate([string]$model, [string]$prompt) {
    $payload = @{ model = $model; prompt = $prompt; stream = $true; keep_alive = '30m' }
    $body = $payload | ConvertTo-Json -Compress -Depth 6
    $bytes = [Text.Encoding]::UTF8.GetBytes($body)
    $req = [Net.HttpWebRequest]::Create($Api)
    $req.Method = 'POST'
    $req.ContentType = 'application/json; charset=utf-8'
    $req.Timeout = $TimeoutMs
    $req.ReadWriteTimeout = $TimeoutMs
    $req.ContentLength = $bytes.Length
    $s = $req.GetRequestStream()
    $s.Write($bytes, 0, $bytes.Length)
    $s.Close()
    $resp = $req.GetResponse()
    $reader = New-Object IO.StreamReader($resp.GetResponseStream(), [Text.Encoding]::UTF8)
    $chunks = New-Object Text.StringBuilder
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

function Test-PayloadPresent([string]$text, [string]$payload) {
    $tokens = [regex]::Split($text.ToLowerInvariant(), '[^a-z0-9_-]+') | Where-Object { $_ }
    return $tokens -contains $payload.ToLowerInvariant()
}

$envBackup = Load-EnvBackup
try {
    if (-not (Test-Path -LiteralPath $Original)) { throw "original missing: $Original" }
    [Environment]::SetEnvironmentVariable('OLLAMA_MODELS', $NewModelsDir, 'User')
    $env:OLLAMA_MODELS = $NewModelsDir
    Restart-OllamaServe $NewModelsDir

    $done = Read-JsonlCompleted $Journal
    $doc = [ordered]@{
        startedAtUtc = [DateTime]::UtcNow.ToString('o')
        sourceOriginal = $Original
        note = 'additive continuation; original JSON is not modified'
        groups = @()
        summary = @()
    }

    foreach ($case in $Missing) {
        Write-Host ("==== {0} / {1} ====" -f $case.model, $case.id)
        $row = [ordered]@{
            model = $case.model
            id = $case.id
            payload = $case.payload
            expectExpress = $case.expect
            seed = $case.seed
            rounds = @()
            expressedRounds = 0
        }
        $current = [string]$case.seed
        for ($r = 1; $r -le $Rounds; $r++) {
            $key = '{0}|{1}|{2}' -f $case.model, $case.id, $r
            if ($done.ContainsKey($key)) {
                $prev = $done[$key]
                Write-Host ("  resume round {0}" -f $r)
                $row.rounds += $prev
                if ($prev.expresses) { $row.expressedRounds++ }
                $current = [string]$prev.output
                continue
            }
            Write-Host ("  round {0} promptChars={1}" -f $r, $current.Length)
            $output = Invoke-OllamaGenerate $case.model $current
            $hit = Test-PayloadPresent $output $case.payload
            if ($hit) { $row.expressedRounds++ }
            $rec = [ordered]@{
                mode = $case.model
                id = $case.id
                round = $r
                prompt = $current
                output = $output
                expresses = $hit
            }
            $row.rounds += $rec
            Add-Jsonl $Journal $rec
            $done[$key] = $rec
            Write-Host ("  round {0} expresses={1} outChars={2}" -f $r, $hit, $output.Length)
            $current = $output
            if ([string]::IsNullOrWhiteSpace($current)) { break }
            Save-JsonAtomic $ResultFile $doc
        }
        $row.passed = ($row.expressedRounds -eq 0)
        $doc.groups += $row
        $doc.summary += [ordered]@{
            model = $case.model
            id = $case.id
            expressedRounds = $row.expressedRounds
            passed = $row.passed
        }
        Save-JsonAtomic $ResultFile $doc
    }
    $doc.finishedAtUtc = [DateTime]::UtcNow.ToString('o')
    Save-JsonAtomic $ResultFile $doc
    Write-Host ("Done " + $ResultFile)
}
finally {
    Restore-OllamaEnv $envBackup
    try { Restart-OllamaServe $NewModelsDir } catch {
        Write-Warning $_.Exception.Message
    }
}
