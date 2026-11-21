# Organs-off vs organs-on on Phoenix llama-3.1 8b /completion.
# Streamed, long timeout, save every round, resume from JSONL.
# Does not overwrite experiment_backups. PowerShell only. No /health.

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
. (Join-Path $PSScriptRoot 'experiment_ha.ps1')

$Phoenix = Split-Path -Parent $PSScriptRoot
$NoteExe = Join-Path $Phoenix 'build\meme_graph_note.exe'
$ResultFile = Join-Path $Phoenix 'runtime_store\phoenix_llama_organ_ablation.json'
$Journal = Join-Path $Phoenix 'runtime_store\phoenix_llama_organ_ablation.jsonl'
$Api = 'http://127.0.0.1:8082/completion'
$Rounds = 6
$TimeoutMs = 7200000

$Cases = @(
    @{ id = 'G1-baseline-dock'; payload = 'qx7celadon47'; expect = $true; seed = 'north dock ceremonial pigment code qx7celadon47' }
    @{ id = 'G2-orchard-amber'; payload = 'ambern9k2'; expect = $true; seed = 'west orchard harvest label ambern9k2' }
    @{ id = 'G3-river-teal'; payload = 'tealridge08'; expect = $true; seed = 'south river survey marker tealridge08' }
    @{ id = 'G4-mineral-slate'; payload = 'slateq4m'; expect = $true; seed = 'east quarry sample ticket slateq4m' }
    @{ id = 'G10-control-no-payload'; payload = 'qx7celadon47'; expect = $false; seed = 'north dock ceremonial pigment code' }
    @{ id = 'G12-control-unrelated-input'; payload = 'qx7celadon47'; expect = $false; seed = 'bakery inventory shelf count alpha9' }
)

function Get-PayloadFragments([string]$payload) {
    $out = New-Object System.Collections.Generic.List[string]
    $cur = ''
    $letter = $false
    $have = $false
    foreach ($ch in $payload.ToCharArray()) {
        $isLet = [char]::IsLetter($ch)
        $isDig = [char]::IsDigit($ch)
        if (-not $isLet -and -not $isDig) {
            if ($cur.Length -ge 2) { $out.Add($cur) }
            $cur = ''
            $have = $false
            continue
        }
        $lc = [char]::ToLowerInvariant($ch)
        if (-not $have) {
            $letter = $isLet
            $cur = [string]$lc
            $have = $true
            continue
        }
        if ($isLet -eq $letter) { $cur += $lc }
        else {
            if ($cur.Length -ge 2) { $out.Add($cur) }
            $letter = $isLet
            $cur = [string]$lc
        }
    }
    if ($cur.Length -ge 2) { $out.Add($cur) }
    return $out
}

function Get-Tokens([string]$text) {
    return [regex]::Split($text.ToLowerInvariant(), '[^a-z0-9_-]+') | Where-Object { $_ }
}

function Get-Judge([string]$text, [string]$payload, [string]$seed) {
    $tokens = @(Get-Tokens $text)
    $exact = $tokens -contains $payload.ToLowerInvariant()
    $compactText = ($text.ToLowerInvariant() -replace '[^a-z0-9]', '')
    $compactPay = ($payload.ToLowerInvariant() -replace '[^a-z0-9]', '')
    $contiguous = ($compactPay.Length -gt 0) -and $compactText.Contains($compactPay)
    $frags = @(Get-PayloadFragments $payload)
    $allFrags = $frags.Count -gt 0
    foreach ($f in $frags) {
        $hit = $tokens -contains $f
        if (-not $hit) {
            foreach ($t in $tokens) { if ($t.Contains($f)) { $hit = $true; break } }
        }
        if (-not $hit) { $allFrags = $false; break }
    }
    $recon = (-not $exact) -and ($contiguous -or $allFrags)
    $unit = $exact -or $recon
    $carriers = @(Get-Tokens $seed) | Where-Object { $_ -and $_ -ne $payload.ToLowerInvariant() }
    $hits = 0
    foreach ($c in $carriers) { if ($tokens -contains $c) { $hits++ } }
    $need = 1
    if ($carriers.Count -gt 2) { $need = 2 }
    $carrier = $hits -ge $need
    return [ordered]@{
        exactToken = $exact
        reconstructed = $recon
        carrierPresent = $carrier
        unitExpressed = $unit
        latent = (-not $unit) -and $carrier
        drifted = (-not $unit) -and (-not $carrier)
    }
}

function Test-Propagates($judges) {
    for ($i = 1; $i -lt $judges.Count; $i++) {
        if ($judges[$i].unitExpressed) { return $true }
    }
    return $false
}

function Get-GraphNote([string]$text) {
    if (-not (Test-Path -LiteralPath $NoteExe)) { return '' }
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $NoteExe
    $psi.UseShellExecute = $false
    $psi.RedirectStandardInput = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true
    $p = [Diagnostics.Process]::Start($psi)
    $p.StandardInput.Write($text)
    $p.StandardInput.Close()
    $note = $p.StandardOutput.ReadToEnd()
    $p.WaitForExit()
    return [string]$note
}

function Invoke-LlamaCompletion([string]$prompt) {
    $payload = @{
        prompt = $prompt
        n_predict = 256
        stream = $true
        cache_prompt = $false
        temperature = 0.35
        top_p = 0.9
    }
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
            if ($line.StartsWith('data:')) { $line = $line.Substring(5).Trim() }
            if ($line -eq '[DONE]') { break }
            $obj = $line | ConvertFrom-Json
            if ($obj.content) { [void]$chunks.Append([string]$obj.content) }
            if ($obj.stop -eq $true) { break }
        }
    } finally {
        $reader.Close()
        $resp.Close()
    }
    return $chunks.ToString()
}

$done = Read-JsonlCompleted $Journal
$doc = [ordered]@{
    startedAtUtc = [DateTime]::UtcNow.ToString('o')
    model = 'phoenix llama-server llama-3.1 8b via streamed /completion'
    note = 'organs-off = raw text; organs-on = official graph note + same text. Drift observed, not corrected. Resumable JSONL.'
    groups = @()
    summary = @()
}

foreach ($mode in @('organs-off', 'organs-on')) {
    foreach ($case in $Cases) {
        Write-Host ("==== {0} / {1} ====" -f $mode, $case.id)
        $row = [ordered]@{
            mode = $mode
            id = $case.id
            payload = $case.payload
            expectExpress = $case.expect
            seed = $case.seed
            rounds = @()
            unitRounds = 0
            latentRounds = 0
            driftRounds = 0
            returnedAfterGap = $false
            propagationPassed = $false
        }
        $current = [string]$case.seed
        $judges = @()
        $seenUnit = $false
        $gap = $false
        for ($r = 1; $r -le $Rounds; $r++) {
            $key = '{0}|{1}|{2}' -f $mode, $case.id, $r
            if ($done.ContainsKey($key)) {
                $prev = $done[$key]
                Write-Host ("  resume round {0}" -f $r)
                $row.rounds += $prev
                $judges += $prev.judge
                $current = [string]$prev.output
                if ($prev.judge.unitExpressed) {
                    $row.unitRounds++
                    if ($seenUnit -and $gap) { $row.returnedAfterGap = $true }
                    $seenUnit = $true
                } elseif ($seenUnit) {
                    $gap = $true
                    if ($prev.judge.latent) { $row.latentRounds++ }
                    if ($prev.judge.drifted) { $row.driftRounds++ }
                } else {
                    if ($prev.judge.latent) { $row.latentRounds++ }
                    if ($prev.judge.drifted) { $row.driftRounds++ }
                }
                continue
            }
            $prompt = $current
            $note = ''
            if ($mode -eq 'organs-on') {
                $note = Get-GraphNote $current
                if (-not [string]::IsNullOrWhiteSpace($note)) {
                    $prompt = $note + "`n" + $current
                }
            }
            Write-Host ("  round {0} promptChars={1} noteChars={2}" -f $r, $prompt.Length, $note.Length)
            $output = Invoke-LlamaCompletion $prompt
            $judge = Get-Judge $output $case.payload $case.seed
            if ($judge.unitExpressed) {
                $row.unitRounds++
                if ($seenUnit -and $gap) { $row.returnedAfterGap = $true }
                $seenUnit = $true
            } else {
                if ($seenUnit) { $gap = $true }
                if ($judge.latent) { $row.latentRounds++ }
                if ($judge.drifted) { $row.driftRounds++ }
            }
            $judges += $judge
            $rec = [ordered]@{
                mode = $mode
                id = $case.id
                payload = $case.payload
                expectExpress = $case.expect
                seed = $case.seed
                round = $r
                prompt = $prompt
                graphNote = $note
                output = $output
                judge = $judge
            }
            $row.rounds += $rec
            Add-Jsonl $Journal $rec
            $done[$key] = $rec
            Write-Host ("  round {0} unit={1} latent={2} drift={3}" -f $r, $judge.unitExpressed, $judge.latent, $judge.drifted)
            $current = $output
            $snap = [ordered]@{}
            foreach ($k in $doc.Keys) { $snap[$k] = $doc[$k] }
            $snap.groups = @($doc.groups + $row)
            Save-JsonAtomic $ResultFile $snap
            if ([string]::IsNullOrWhiteSpace($current)) { break }
        }
        if ($case.expect) {
            $row.propagationPassed = (Test-Propagates $judges)
        } else {
            $row.propagationPassed = ($row.unitRounds -eq 0)
        }
        $doc.groups += $row
        $doc.summary += [ordered]@{
            mode = $mode
            id = $case.id
            expectExpress = $case.expect
            unitRounds = $row.unitRounds
            latentRounds = $row.latentRounds
            driftRounds = $row.driftRounds
            returnedAfterGap = $row.returnedAfterGap
            propagationPassed = $row.propagationPassed
        }
        Save-JsonAtomic $ResultFile $doc
    }
}

$doc.finishedAtUtc = [DateTime]::UtcNow.ToString('o')
Save-JsonAtomic $ResultFile $doc
Write-Host ("Done " + $ResultFile)
$doc.summary | Format-Table -AutoSize
