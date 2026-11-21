# Screen 12 most + 12 least on frozen merge snap, then continuation then dialogue.
# New result files only. Does not overwrite frozen snap or prior serial JSON.
param(
  [int]$Take = 12,
  [int]$ContinuationRounds = 6,
  [int]$DialogueRounds = 12
)
$ErrorActionPreference = 'Stop'
$Phoenix = 'D:\_phoenix\_079\v6.0Alixander\phoenix'
$store = Join-Path $Phoenix 'runtime_store'
$exe = Join-Path $Phoenix 'build\meme_barrier_instrument.exe'
$snap = Join-Path $store 'gnn_instrument_merge.txt'
$screen = Join-Path $store 'gnn_sig_screen_merge24.json'
$oldScreen = Join-Path $store 'gnn_sig_screen_merge.json'
$oldSnapUtc = (Get-Item -LiteralPath $snap).LastWriteTimeUtc
if (-not (Get-Process -Name llama-server -ErrorAction SilentlyContinue)) {
  throw 'llama-server is not running; do not start a second one'
}

Write-Host ("screen take={0} snap={1}" -f $Take, $snap)
$screenRaw = & $exe screen --snap $snap --take $Take
if ($LASTEXITCODE -ne 0) { throw ("screen exit " + $LASTEXITCODE) }
$utf8 = New-Object System.Text.UTF8Encoding $false
[IO.File]::WriteAllText($screen, $screenRaw, $utf8)
$obj = $screenRaw | ConvertFrom-Json
Write-Host ("screen memes={0} phrase={1} nodes={2}" -f @($obj.memes).Count, $obj.phraseMemes, $obj.nodes)
$newSnapUtc = (Get-Item -LiteralPath $snap).LastWriteTimeUtc
if ($newSnapUtc -ne $oldSnapUtc) { throw 'frozen snap timestamp changed; stop' }
if (Test-Path -LiteralPath $oldScreen) {
  $old = Get-Item -LiteralPath $oldScreen
  Write-Host ("kept old screen {0} utc={1:o}" -f $old.Name, $old.LastWriteTimeUtc)
}

$contOut = Join-Path $store 'gnn_sig_serial_tensor3_24.out.log'
$contErr = Join-Path $store 'gnn_sig_serial_tensor3_24.err.log'
$dlgOut = Join-Path $store 'gnn_sig_serial_dialogue_24.out.log'
$dlgErr = Join-Path $store 'gnn_sig_serial_dialogue_24.err.log'
foreach ($f in @($contOut, $contErr, $dlgOut, $dlgErr)) {
  if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force }
}

Write-Host ("==== continuation tensor3_24 rounds={0} ====" -f $ContinuationRounds)
& (Join-Path $Phoenix 'tools\phoenix_gnn_sig_serial_rag.ps1') -OutName 'gnn_sig_serial_tensor3_24' -SnapFile $snap -ScreenFile $screen -Rounds $ContinuationRounds *>&1 | Tee-Object -FilePath $contOut
if ($LASTEXITCODE -ne 0) { throw ("continuation exit " + $LASTEXITCODE) }
if ((Get-Item -LiteralPath $snap).LastWriteTimeUtc -ne $oldSnapUtc) { throw 'snap changed after continuation' }

Write-Host ("==== dialogue_24 rounds={0} ====" -f $DialogueRounds)
& (Join-Path $Phoenix 'tools\phoenix_gnn_sig_serial_dialogue.ps1') -OutName 'gnn_sig_serial_dialogue_24' -SnapFile $snap -ScreenFile $screen -Rounds $DialogueRounds *>&1 | Tee-Object -FilePath $dlgOut
if ($LASTEXITCODE -ne 0) { throw ("dialogue exit " + $LASTEXITCODE) }
if ((Get-Item -LiteralPath $snap).LastWriteTimeUtc -ne $oldSnapUtc) { throw 'snap changed after dialogue' }
Write-Host 'Done both expanded serials'
