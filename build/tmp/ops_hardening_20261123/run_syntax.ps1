Set-Location 'E:\079\v6.0Alixander\phoenix'
$sw=[Diagnostics.Stopwatch]::StartNew()
& 'C:\msys64\mingw64\bin\g++.exe' '@E:\079\v6.0Alixander\phoenix\build\tmp\ops_hardening_20261123\syntax_only.rsp' 2>&1 | Tee-Object -FilePath 'E:\079\v6.0Alixander\phoenix\build\tmp\ops_hardening_20261123\syntax_main.log'
$code=$LASTEXITCODE
$sw.Stop()
Write-Output ("SYNTAX_EXIT={0} elapsed={1}s" -f $code, [math]::Round($sw.Elapsed.TotalSeconds,1))
