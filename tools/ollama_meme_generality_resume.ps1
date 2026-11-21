# Resume remaining models after llama3.1/qwen2.5 finished. PowerShell only.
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
$TimeoutSec = 3600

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

function Restart-OllamaServe([string]$modelsDir) {
    Get-Process | Where-Object { $_.ProcessName -like '*ollama*' } | ForEach-Object {
        Write-Host ("Stopping {0} pid={1}" -f $_.ProcessName, $_.Id)
        Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 3
    $env:OLLAMA_MODELS = $modelsDir
    if (-not (Test-Path -LiteralPath $OllamaExe)) { throw "missing $OllamaExe" }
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
    if (-not $ok) { throw 'ollama API did not come up on 127.0.0.1:11434' }
}

function Test-PayloadPresent([string]$text, [string]$payload) {
    if ([string]::IsNullOrEmpty($payload)) { return $false }
    $tokens = [regex]::Split($text.ToLowerInvariant(), '[^a-z0-9_-]+') | Where-Object { $_ }
    return $tokens -contains $payload.ToLowerInvariant()
}

function Invoke-OllamaGenerate([string]$model, [string]$prompt) {
    $payload = @{ model = $model; prompt = $prompt; stream = $false; keep_alive = '10m' }
    $body = $payload | ConvertTo-Json -Compress -Depth 6
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($body)
    $resp = Invoke-RestMethod -Uri $Api -Method Post -Body $bytes -ContentType 'application/json; charset=utf-8' -TimeoutSec $TimeoutSec
    if ($null -eq $resp.response) { throw "empty response from $model" }
    return [string]$resp.response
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
                $row.passed = ($row.expressedRounds -eq 0)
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
    $doc.resumeNote = 'deepseek G1 round2 first attempt timed out at 900s; remaining models rerun with 3600s timeout'
    Save-Result $doc
    Write-Host ("Done. positive 6/6 hold {0}/{1}; control clean {2}/{3}" -f $doc.positiveHoldAllSix, $doc.positiveTotal, $doc.controlClean, $doc.controlTotal)
}
finally {
    Restore-OllamaEnv $backup
    try {
        # F: is the original User value but the drive is absent. Bring the
        # server back with D: in this process only so the machine is not left
        # without ollama; User/Process env are already restored above.
        if (Test-Path -LiteralPath $NewModelsDir) {
            Restart-OllamaServe $NewModelsDir
        }
    } catch {
        Write-Warning ("ollama restart after restore failed: {0}" -f $_.Exception.Message)
    }
}
