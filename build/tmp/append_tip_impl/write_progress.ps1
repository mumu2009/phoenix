# write_progress.ps1 - detached progress writer (one line/minute) so a silent
# runner death is visible.  Stops when main_gate.done appears.
$root = 'E:\079\v6.0Alixander\phoenix'
$out = Join-Path $root 'build\tmp\append_tip_impl'
$done = Join-Path $out 'main_gate.done'
while (-not (Test-Path $done)) {
  $c16 = 0
  $c8 = 0
  $f16 = Join-Path $out 'results_tip_k16.jsonl'
  $f8 = Join-Path $out 'results_tip_k8.jsonl'
  if (Test-Path $f16) { $c16 = (Get-Content $f16 -ErrorAction SilentlyContinue | Measure-Object -Line).Lines }
  if (Test-Path $f8) { $c8 = (Get-Content $f8 -ErrorAction SilentlyContinue | Measure-Object -Line).Lines }
  $srv = 'dead'
  $sp = Get-Process -Id 38264 -ErrorAction SilentlyContinue
  if ($sp) { $srv = 'alive' }
  "$(Get-Date -Format o) K16=$c16/1000 K8=$c8/1000 server=$srv" |
    Out-File -Append -Encoding utf8 (Join-Path $out 'progress.txt')
  Start-Sleep 60
}
"=== progress writer stop $(Get-Date -Format o) ===" |
  Out-File -Append -Encoding utf8 (Join-Path $out 'progress.txt')
