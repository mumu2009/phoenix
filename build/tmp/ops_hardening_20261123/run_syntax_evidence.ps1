Set-Location 'E:\079\v6.0Alixander\phoenix'
$log = 'E:\079\v6.0Alixander\phoenix\build\tmp\ops_hardening_20261123\syntax_main.log'
if (Test-Path $log) { Remove-Item -LiteralPath $log -Force }
$rsp = 'E:\079\v6.0Alixander\phoenix\build\tmp\ops_hardening_20261123\syntax_only.rsp'
$sw = [Diagnostics.Stopwatch]::StartNew()
$out = & 'C:\msys64\mingw64\bin\g++.exe' "@$rsp" 2>&1 | Out-String
$code = $LASTEXITCODE
$sw.Stop()
$body = $out + "SYNTAX_EXIT=$code elapsed_sec=" + [math]::Round($sw.Elapsed.TotalSeconds, 1) + " command=g++ -fsyntax-only main.cpp" + [Environment]::NewLine
Set-Content -LiteralPath $log -Value $body -Encoding utf8
Write-Output ('SYNTAX_EXIT=' + $code + ' elapsed=' + [math]::Round($sw.Elapsed.TotalSeconds, 1) + 's log=' + $log)
