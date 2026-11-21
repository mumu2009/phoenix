# write_exploratory_progress.ps1 - one line/minute until exploratory.done.
$root = 'E:\079\v6.0Alixander\phoenix'
$out = Join-Path $root 'build\tmp\append_tip_impl'
$done = Join-Path $out 'exploratory.done'
function Count-Lines([string]$p) {
  if (Test-Path $p) { return (Get-Content $p -ErrorAction SilentlyContinue | Measure-Object -Line).Lines }
  return 0
}
while (-not (Test-Path $done)) {
  $a = Count-Lines (Join-Path $out 'results_goldscaled_k16.jsonl')
  $b = Count-Lines (Join-Path $out 'results_goldscaled_k8.jsonl')
  $c = Count-Lines (Join-Path $out 'results_goldnorm25_k16.jsonl')
  $d = Count-Lines (Join-Path $out 'results_goldnorm25_k8.jsonl')
  $srv = 'dead'
  if (Get-Process -Id 38264 -ErrorAction SilentlyContinue) { $srv = 'alive' }
  "$(Get-Date -Format o) gs_k16=$a/200 gs_k8=$b/200 norm25_k16=$c/50 norm25_k8=$d/50 server=$srv" |
    Out-File -Append -Encoding utf8 (Join-Path $out 'exploratory_progress.txt')
  Start-Sleep 60
}
"=== exploratory progress writer stop $(Get-Date -Format o) ===" |
  Out-File -Append -Encoding utf8 (Join-Path $out 'exploratory_progress.txt')
