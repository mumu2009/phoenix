# Run the code-bridge/supervisor fix tests.  Temp dirs + local mock shim only;
# production is never read or written.
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$bridgeRoot = (Resolve-Path (Join-Path $here '..')).Path
$repo = (Resolve-Path (Join-Path $here '..\..\..')).Path
$py = Join-Path $repo 'Python314\python.exe'
if (-not (Test-Path -LiteralPath $py)) { $py = 'python' }

& $py (Join-Path $here 'test_bridge_fixes.py')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& (Join-Path $here 'test_supervisor_bridge_state.ps1')
exit $LASTEXITCODE
