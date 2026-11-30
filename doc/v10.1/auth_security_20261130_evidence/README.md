# Evidence bundle — auth fix 2026-11-30

Logs and the exact scripts used for the isolated verification of
[`doc/v10.1/auth_security_20261130.md`](../auth_security_20261130.md).

| File | What it is |
|---|---|
| `verify.log` | fixed-config instance (gw 5196 / fe 5181): new token accepted at frontend and gateway, old empty-secret JWT rejected, default/wrong-secret JWT rejected, no-token 401, `local-*` bypass demo |
| `verify_old.log` | old empty-secret instance (gw 5296 / fe 5281): forged empty-key JWT accepted (vulnerability reproduced), same token rejected by the fixed instance |
| `verify_live.log` | instance built from the **actual live** `config/phoenix.json` + `config/research/w5_production_armed.json` (gw 5396 / fe 5381): login → token → `/auth/me` 200 → gateway 200, old-secret token 401 |
| `prepare_iso.py` / `prepare_live.py` / `prepare_old.py` | build the three isolated roots under `tmp/` (exe + DLLs, isolated config/store/ports, heavy subsystems disabled). `prepare_iso.py` reads the secret from the current `config/phoenix.json`. |
| `verify_auth.ps1` / `verify_live.ps1` / `verify_old.ps1` | the request matrix that produced the logs |

The isolated roots (and the local copies of the secret they contained) were deleted after the
audit; only these logs and scripts are kept.

## Re-run

```powershell
$repo = 'E:\079\v6.0Alixander\phoenix'
$py   = "$repo\Python314\python.exe"
$ev   = "$repo\doc\v10.1\auth_security_20261130_evidence"
$tmp  = 'E:\079\v6.0Alixander\tmp'

& $py "$ev\prepare_iso.py"    # fixed config  -> E:\079\v6.0Alixander\tmp\auth_iso
& $py "$ev\prepare_live.py"   # live config   -> ...\auth_iso_live
& $py "$ev\prepare_old.py"    # old config    -> ...\auth_iso_old

# --- instance A: fixed config (gateway 5196, frontend 5181) ---
$env:CONTROLLER_PORT='5196'; $env:AI_FRONTEND_ENABLED='false'; $env:AI_DISABLE_WATCHDOG='1'; $env:AI_RESEARCH_PROFILE=''
Start-Process "$tmp\auth_iso\phoenix_main.exe" -ArgumentList '--disable-watchdog=1' -WorkingDirectory "$tmp\auth_iso" -WindowStyle Hidden
$env:FRONTEND_PORT='5181'; $env:AI_API_BASE='http://127.0.0.1:5196'
Start-Process "$tmp\auth_iso\phoenix_main.exe" -ArgumentList '--frontend-only=1' -WorkingDirectory "$tmp\auth_iso" -WindowStyle Hidden
& $ev\verify_auth.ps1

# --- instance B: live files (gateway 5396, frontend 5381) ---
$env:CONTROLLER_PORT='5396'; $env:AI_FRONTEND_ENABLED='false'; $env:AI_DISABLE_WATCHDOG='1'
Start-Process "$tmp\auth_iso_live\phoenix_main.exe" -ArgumentList '--disable-watchdog=1' -WorkingDirectory "$tmp\auth_iso_live" -WindowStyle Hidden
$env:FRONTEND_PORT='5381'; $env:AI_API_BASE='http://127.0.0.1:5396'
Start-Process "$tmp\auth_iso_live\phoenix_main.exe" -ArgumentList '--frontend-only=1' -WorkingDirectory "$tmp\auth_iso_live" -WindowStyle Hidden
& $ev\verify_live.ps1

# --- instance C: old empty-secret config (gateway 5296, frontend 5281) ---
$env:CONTROLLER_PORT='5296'; $env:AI_FRONTEND_ENABLED='false'; $env:AI_DISABLE_WATCHDOG='1'
Start-Process "$tmp\auth_iso_old\phoenix_main.exe" -ArgumentList '--disable-watchdog=1' -WorkingDirectory "$tmp\auth_iso_old" -WindowStyle Hidden
$env:FRONTEND_PORT='5281'; $env:AI_API_BASE='http://127.0.0.1:5296'
Start-Process "$tmp\auth_iso_old\phoenix_main.exe" -ArgumentList '--frontend-only=1' -WorkingDirectory "$tmp\auth_iso_old" -WindowStyle Hidden
& $ev\verify_old.ps1
```

Stop the isolated instances afterwards by their recorded `gw.pid` / `fe.pid`. The two leftover
directories `tmp/auth_iso_old` and `tmp/auth_iso_live` contain only hard links to production
binaries plus a `README.txt`: those links cannot be unlinked while the production image is mapped,
and their configs were deleted, so they hold no secret.

**Never point a forged token at the live :5096/:5081.**
