# run_main_gate.ps1 - detached runner for the locked 5-arm append-before-tip gate.
# Resumes the partial JSONL files (K=16 then K=8) on the single units2 server.
$ErrorActionPreference = 'Continue'
$root = 'E:\079\v6.0Alixander\phoenix'
Set-Location $root
$out = 'build\tmp\append_tip_impl'
$log = "$out\run_main_gate.log"
$done = "$out\main_gate.done"
Remove-Item $done -ErrorAction SilentlyContinue
Remove-Item "$out\progress.txt" -ErrorAction SilentlyContinue
"=== MAIN GATE START $(Get-Date -Format o) runner_pid=$PID ===" | Out-File -Append -Encoding utf8 $log
$t0 = Get-Date

python tools\unit_row_rig.py run --server http://127.0.0.1:8103 --placement tip `
  --ks 16 --arms no_units,gold,shuffled,zero,random_scaled `
  --out-jsonl "$out\results_tip_k16.jsonl" *>> "$out\run_k16_resume.log"
$rc16 = $LASTEXITCODE
$t1 = Get-Date
"=== K16 END $(Get-Date -Format o) rc=$rc16 elapsed=$([math]::Round(($t1-$t0).TotalMinutes,1))min ===" |
  Out-File -Append -Encoding utf8 $log

if ($rc16 -eq 0) {
  $t2 = Get-Date
  python tools\unit_row_rig.py run --server http://127.0.0.1:8103 --placement tip `
    --ks 8 --arms no_units,gold,shuffled,zero,random_scaled `
    --out-jsonl "$out\results_tip_k8.jsonl" *>> "$out\run_k8_resume.log"
  $rc8 = $LASTEXITCODE
  $t3 = Get-Date
  "=== K8 END $(Get-Date -Format o) rc=$rc8 elapsed=$([math]::Round(($t3-$t2).TotalMinutes,1))min ===" |
    Out-File -Append -Encoding utf8 $log
} else {
  "K16 failed; skipped K8" | Out-File -Append -Encoding utf8 $log
}

$el = [math]::Round(((Get-Date) - $t0).TotalMinutes, 1)
"=== MAIN GATE DONE $(Get-Date -Format o) total=${el}min ===" |
  Out-File -Append -Encoding utf8 $log
Set-Content -Path $done -Value (Get-Date -Format o) -Encoding utf8
