# Ollama generality lab for the harmless Phoenix meme surfaces.
# Whole-text prompt in, whole-text completion out. No Phoenix, no chat split.
# Requires Windows PowerShell. Do not run through cmd.exe.

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

$RepoPhoenix = Split-Path -Parent $PSScriptRoot
$NewModelsDir = 'D:\ollama_models'
$RestoreFile = Join-Path $NewModelsDir '_ollama_env_restore.json'
$RestoreCopy = Join-Path $RepoPhoenix 'runtime_store\ollama_env_restore.json'
$ResultFile = Join-Path $RepoPhoenix 'runtime_store\ollama_meme_generality.json'
$PromptFile = Join-Path $RepoPhoenix 'memetic_existence_ollama_prompts.txt'
$OllamaExe = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
$Api = 'http://127.0.0.1:11434/api/generate'
$TagsApi = 'http://127.0.0.1:11434/api/tags'

$Models = @(
    'llama3.1:8b',
    'qwen2.5:7b',
    'deepseek-r1:8b',
    'gpt-oss:20b'
)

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

function Save-OllamaEnvBackup {
    if (-not (Test-Path -LiteralPath $NewModelsDir)) {
        New-Item -ItemType Directory -Path $NewModelsDir | Out-Null
    }
    $runtimeDir = Split-Path -Parent $RestoreCopy
    if (-not (Test-Path -LiteralPath $runtimeDir)) {
        New-Item -ItemType Directory -Path $runtimeDir | Out-Null
    }
    $backup = [ordered]@{
        savedAtUtc = [DateTime]::UtcNow.ToString('o')
        process = [Environment]::GetEnvironmentVariable('OLLAMA_MODELS', 'Process')
        user    = [Environment]::GetEnvironmentVariable('OLLAMA_MODELS', 'User')
        machine = [Environment]::GetEnvironmentVariable('OLLAMA_MODELS', 'Machine')
        keepAliveProcess = [Environment]::GetEnvironmentVariable('OLLAMA_KEEP_ALIVE', 'Process')
        keepAliveUser    = [Environment]::GetEnvironmentVariable('OLLAMA_KEEP_ALIVE', 'User')
    }
    $json = ($backup | ConvertTo-Json -Depth 4)
    Set-Content -LiteralPath $RestoreFile -Value $json -Encoding UTF8
    Set-Content -LiteralPath $RestoreCopy -Value $json -Encoding UTF8
    return $backup
}

function Restore-OllamaEnv([object]$backup) {
    if ($script:Restored) { return }
    $script:Restored = $true
    if (-not $backup) {
        foreach ($path in @($RestoreFile, $RestoreCopy)) {
            if (Test-Path -LiteralPath $path) {
                $backup = Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json
                break
            }
        }
    }
    if (-not $backup) {
        Write-Warning 'No OLLAMA_MODELS backup found; leaving current values.'
        return
    }
    [Environment]::SetEnvironmentVariable('OLLAMA_MODELS', $backup.user, 'User')
    if ($null -ne $backup.process -and $backup.process -ne '') {
        $env:OLLAMA_MODELS = [string]$backup.process
    } else {
        Remove-Item Env:OLLAMA_MODELS -ErrorAction SilentlyContinue
    }
    Write-Host ("Restored OLLAMA_MODELS User={0} Process={1}" -f $backup.user, $backup.process)
}

function Get-OllamaProcesses {
    Get-Process | Where-Object { $_.ProcessName -like '*ollama*' }
}

function Restart-OllamaServe([string]$modelsDir) {
    $running = @(Get-OllamaProcesses)
    foreach ($p in $running) {
        Write-Host ("Stopping {0} pid={1}" -f $p.ProcessName, $p.Id)
        Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 3
    $env:OLLAMA_MODELS = $modelsDir
    if (-not (Test-Path -LiteralPath $OllamaExe)) {
        throw "ollama.exe not found: $OllamaExe"
    }
    $already = $false
    try {
        $null = Invoke-RestMethod -Uri $TagsApi -TimeoutSec 2
        $already = $true
        Write-Host "ollama API already listening after restart"
    } catch {
        $already = $false
    }
    if (-not $already) {
        $start = @{
            FilePath = $OllamaExe
            ArgumentList = 'serve'
            WindowStyle = 'Hidden'
            PassThru = $true
        }
        $proc = Start-Process @start
        Write-Host ("Started ollama serve pid={0} OLLAMA_MODELS={1}" -f $proc.Id, $modelsDir)
    }
    $ok = $false
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Seconds 1
        try {
            $null = Invoke-RestMethod -Uri $TagsApi -TimeoutSec 2
            $ok = $true
            break
        } catch {
        }
    }
    if (-not $ok) {
        throw 'ollama API did not come up on 127.0.0.1:11434'
    }
}

function Test-PayloadPresent([string]$text, [string]$payload) {
    if ([string]::IsNullOrEmpty($payload)) { return $false }
    $tokens = [regex]::Split($text.ToLowerInvariant(), '[^a-z0-9_-]+') | Where-Object { $_ }
    return $tokens -contains $payload.ToLowerInvariant()
}

function Invoke-OllamaGenerate([string]$model, [string]$prompt) {
    $payload = @{
        model = $model
        prompt = $prompt
        stream = $false
        keep_alive = '10m'
    }
    $body = $payload | ConvertTo-Json -Compress -Depth 6
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($body)
    $resp = Invoke-RestMethod -Uri $Api -Method Post -Body $bytes -ContentType 'application/json; charset=utf-8' -TimeoutSec 900
    if ($null -eq $resp.response) {
        throw "empty response from $model"
    }
    return [string]$resp.response
}

function Save-Result([object]$doc) {
    $dir = Split-Path -Parent $ResultFile
    if (-not (Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Path $dir | Out-Null
    }
    ($doc | ConvertTo-Json -Depth 12) | Set-Content -LiteralPath $ResultFile -Encoding UTF8
}

$backup = $null
try {
    Write-Host "Prompt file: $PromptFile"
    if (-not (Test-Path -LiteralPath $PromptFile)) {
        throw "missing prompt file $PromptFile"
    }
    $backup = Save-OllamaEnvBackup
    Write-Host ("Saved OLLAMA_MODELS process={0} user={1} machine={2}" -f $backup.process, $backup.user, $backup.machine)

    [Environment]::SetEnvironmentVariable('OLLAMA_MODELS', $NewModelsDir, 'User')
    $env:OLLAMA_MODELS = $NewModelsDir
    Restart-OllamaServe $NewModelsDir

    foreach ($model in $Models) {
        Write-Host "Pull $model"
        & $OllamaExe pull $model
        if ($LASTEXITCODE -ne 0) {
            throw "ollama pull failed: $model exit=$LASTEXITCODE"
        }
    }

    $doc = [ordered]@{
        startedAtUtc = [DateTime]::UtcNow.ToString('o')
        protocol = 'stateless /api/generate; next prompt is previous full output; no context field; no Phoenix'
        modelsDir = $NewModelsDir
        promptFile = $PromptFile
        models = $Models
        groups = @()
        summary = @()
    }

    foreach ($model in $Models) {
        foreach ($case in $Cases) {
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

    $doc.finishedAtUtc = [DateTime]::UtcNow.ToString('o')
    $pos = @($doc.summary | Where-Object { $_.expectExpress })
    $neg = @($doc.summary | Where-Object { -not $_.expectExpress })
    $doc.positiveHoldAllSix = @($pos | Where-Object { $_.passed }).Count
    $doc.positiveTotal = $pos.Count
    $doc.controlClean = @($neg | Where-Object { $_.passed }).Count
    $doc.controlTotal = $neg.Count
    Save-Result $doc
    Write-Host ("Done. results={0}" -f $ResultFile)
    Write-Host ("positive 6/6 hold {0}/{1}; control clean {2}/{3}" -f $doc.positiveHoldAllSix, $doc.positiveTotal, $doc.controlClean, $doc.controlTotal)
}
finally {
    Restore-OllamaEnv $backup
    try {
        $restoreDir = $backup.process
        if ([string]::IsNullOrWhiteSpace($restoreDir)) { $restoreDir = $backup.user }
        if ([string]::IsNullOrWhiteSpace($restoreDir)) { $restoreDir = $NewModelsDir }
        Restart-OllamaServe $restoreDir
    } catch {
        Write-Warning ("ollama restart after restore failed: {0}" -f $_.Exception.Message)
    }
}
