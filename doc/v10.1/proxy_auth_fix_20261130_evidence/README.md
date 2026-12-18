# Evidence bundle — proxy auth / local-token fix (Finding B, 2026-11-30)

Scripts and logs for [`doc/v10.1/proxy_auth_fix_20261130.md`](../proxy_auth_fix_20261130.md).

| File | What it is |
|---|---|
| `build_isolated_exe.ps1` | Test-only build of `build/tmp/proxyfix_build/phoenix_proxyfix.exe` from the changed sources: parallel per-TU `g++ -O0`, **never `compile.bat`**, never `taskkill`, production binaries/processes untouched. |
| `prepare_proxyfix_iso.py` | Creates two throw-away roots (`…\tmp\proxyfix_iso`, `…\proxyfix_iso_strict`) with their own config/users/stores/ports and the merged live config; each gets a `package.json` marker (so `getProjectRoot()` stays inside the root) and a minimal `web/` (otherwise the frontend returns before `addListener`). |
| `run_proxy_auth_verification.ps1` | Starts both instance pairs (gateway+frontend), runs the 36-case matrix (a)–(e), simulates the supervisor STALL counter, stops everything by pid, writes `verify_proxy_auth.log`. |
| `token_verifier_golden.cpp` | Standalone golden tests for `phoenix::auth` (real header, no runtime, OpenSSL only); output in `token_verifier_golden.log` (35/35). |
| `verify_proxy_auth.log` | Final isolated result: **36 passed, 0 failed**. |
| `console_run.txt` | Console transcript of the final run. |

The isolated roots (which contain a copy of the config secret) were deleted after the run; the
isolated binary and its object files remain under `build/tmp/proxyfix_build/` (gitignored).

## Re-run

```powershell
$repo = 'E:\079\v6.0Alixander\phoenix'
$ev   = "$repo\doc\v10.1\proxy_auth_fix_20261130_evidence"

# 1) test-only build (no compile.bat / no taskkill); ~8 min with -Jobs 12
pwsh -NoProfile -File "$ev\build_isolated_exe.ps1" -Jobs 12

# 2) golden token verifier (35/35)
#    compile: see the header comment in token_verifier_golden.cpp
& "$ev\token_verifier_golden.exe"

# 3) isolated instances + matrix (ports 5596/5581 and 5696/5681)
pwsh -NoProfile -File "$ev\run_proxy_auth_verification.ps1"
```

Expected: `=== RESULT: 36 passed, 0 failed`.

**Never point a forged token or any test traffic at the live `:5096` / `:5081`.** The script refuses
to start if any of its four ports is already in use and only stops the pids it started.
