# run_exploratory.ps1 - detached runner for the PRE-REGISTERED EXPLORATORY
# norm controls, launched only after the locked 5-arm gate finished.
#   gold_scaled : gold row rescaled to norm 0.55, 200 items x K16,K8
#   gold_norm25 : gold row rescaled to norm 2.5, 50-item subset x K16,K8
#   norm ~24    : the raw `gold` arm already in the main results (no new requests)
$ErrorActionPreference = 'Continue'
$root = 'E:\079\v6.0Alixander\phoenix'
Set-Location $root
$out = 'build\tmp\append_tip_impl'
$log = "$out\run_exploratory.log"
$done = "$out\exploratory.done"
Remove-Item $done -ErrorAction SilentlyContinue
Remove-Item "$out\exploratory_progress.txt" -ErrorAction SilentlyContinue
"=== EXPLORATORY START $(Get-Date -Format o) runner_pid=$PID ===" | Out-File -Append -Encoding utf8 $log
$t0 = Get-Date

$t = Get-Date
python tools\unit_row_rig.py run --server http://127.0.0.1:8103 --placement tip `
  --ks 16 --arms gold_scaled --out-jsonl "$out\results_goldscaled_k16.jsonl" `
  *>> "$out\run_goldscaled_k16.log"
$rc1 = $LASTEXITCODE
"=== goldscaled K16 END $(Get-Date -Format o) rc=$rc1 elapsed=$([math]::Round(((Get-Date)-$t).TotalMinutes,1))min ===" |
  Out-File -Append -Encoding utf8 $log

$t = Get-Date
python tools\unit_row_rig.py run --server http://127.0.0.1:8103 --placement tip `
  --ks 8 --arms gold_scaled --out-jsonl "$out\results_goldscaled_k8.jsonl" `
  *>> "$out\run_goldscaled_k8.log"
$rc2 = $LASTEXITCODE
"=== goldscaled K8 END $(Get-Date -Format o) rc=$rc2 elapsed=$([math]::Round(((Get-Date)-$t).TotalMinutes,1))min ===" |
  Out-File -Append -Encoding utf8 $log

$t = Get-Date
python tools\unit_row_rig.py run --server http://127.0.0.1:8103 --placement tip `
  --ks 16 --arms gold_norm25 --subset-stride 4 `
  --out-jsonl "$out\results_goldnorm25_k16.jsonl" `
  *>> "$out\run_goldnorm25_k16.log"
$rc3 = $LASTEXITCODE
"=== gold_norm25 K16 END $(Get-Date -Format o) rc=$rc3 elapsed=$([math]::Round(((Get-Date)-$t).TotalMinutes,1))min ===" |
  Out-File -Append -Encoding utf8 $log

$t = Get-Date
python tools\unit_row_rig.py run --server http://127.0.0.1:8103 --placement tip `
  --ks 8 --arms gold_norm25 --subset-stride 4 `
  --out-jsonl "$out\results_goldnorm25_k8.jsonl" `
  *>> "$out\run_goldnorm25_k8.log"
$rc4 = $LASTEXITCODE
"=== gold_norm25 K8 END $(Get-Date -Format o) rc=$rc4 elapsed=$([math]::Round(((Get-Date)-$t).TotalMinutes,1))min ===" |
  Out-File -Append -Encoding utf8 $log

$el = [math]::Round(((Get-Date) - $t0).TotalMinutes, 1)
"=== EXPLORATORY DONE $(Get-Date -Format o) rc=$rc1,$rc2,$rc3,$rc4 elapsed=${el}min ===" |
  Out-File -Append -Encoding utf8 $log
Set-Content -Path $done -Value (Get-Date -Format o) -Encoding utf8
