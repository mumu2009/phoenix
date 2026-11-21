#!/usr/bin/env python3
"""Observe retest10 soaks. Host local. RDK via SSH fetch only. No llama /health."""
from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

STORE = Path(__file__).resolve().parents[1] / "runtime_store"


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def report_tail(name: str) -> dict:
    path = STORE / name
    if not path.is_file():
        return {"missing": True, "path": str(path)}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        return {"error": str(e), "path": str(path)}
    keep = (
        "retest",
        "retestRound",
        "previousVerdict",
        "label",
        "phase",
        "t",
        "startedUtc",
        "endedUtc",
        "elapsedSec",
        "missionId",
        "verdict",
        "verdictReason",
        "engineeringStop",
        "leak",
        "canaryCrosstalk",
        "canaryCrosstalkCount",
        "canaryOk",
        "chatCounts",
        "immediateAsk",
        "immediateAskNotBusy",
        "immediateAskHasBody",
        "reportMs",
        "waitIdle",
        "cancelDrain",
        "deliverableChars",
        "ticksSeen",
        "distinctBodies",
        "canarySeen",
        "onesJunk",
        "instructionEcho",
        "infoChars",
        "generateTimeout",
        "missionReplyLenMax",
        "clientDowns",
        "reconciledOk",
        "askHourCompleted",
        "askHadBodies",
        "gwAskEvidence",
        "live",
        "llamaPid",
        "llamaKept",
    )
    return {k: doc.get(k) for k in keep if k in doc}


def host_llama() -> dict:
    try:
        r = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "(Get-Process -Name llama-server -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id) -join ','",
            ],
            capture_output=True,
            text=True,
            timeout=12,
        )
        pids = [p for p in (r.stdout or "").strip().split(",") if p]
        return {"pids": pids, "alive8160": "8160" in pids}
    except Exception as e:
        return {"error": str(e)}


def host_soak() -> dict:
    try:
        r = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
                "Where-Object { $_.CommandLine -match 'scope_isolation_soak' } | "
                "Select-Object -ExpandProperty ProcessId",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        pids = [p.strip() for p in (r.stdout or "").splitlines() if p.strip().isdigit()]
        return {"pids": pids, "alive": bool(pids)}
    except Exception as e:
        return {"error": str(e)}


def fetch_rdk() -> dict:
    try:
        import paramiko
    except Exception as e:
        return {"error": f"paramiko {e}"}
    out = {"ok": False}
    try:
        c = paramiko.SSHClient()
        c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        c.connect(
            "192.168.0.107",
            username="sunrise",
            password="sunrise",
            timeout=25,
            banner_timeout=60,
            auth_timeout=60,
        )
        cmd = (
            "echo PIDS=$(pgrep -x llama-server | tr '\\n' ' '); "
            "echo GW=$(ls -l --time-style=long-iso /tmp/phoenix_main.gw 2>/dev/null | awk '{print $6,$7,$8}'); "
            "echo GWPIDS=$(pgrep -af phoenix_main | grep -v grep || true); "
            "echo GENTO=$(grep -c generate-timeout /tmp/phoenix_v8.log 2>/dev/null || echo 0); "
            "echo SOAK=$(pgrep -af scope_isolation_soak | grep -v grep || true); "
            "echo CANCEL=$(grep -E 'wait-idle|cancel-drain|abort-drain|last-tick still' /tmp/phoenix_v8.log | tail -n 8 || true); "
            "if [ -f /tmp/rdk_scope_soak_3h_retest10.json ]; then "
            "python3 -c \"import json; d=json.load(open('/tmp/rdk_scope_soak_3h_retest10.json')); "
            "ks=['phase','t','missionId','engineeringStop','deliverableChars','ticksSeen','distinctBodies',"
            "'canarySeen','onesJunk','instructionEcho','infoChars',"
            "'generateTimeout','missionReplyLenMax','leak','canaryCrosstalk','canaryCrosstalkCount',"
            "'reportMs','waitIdle','cancelDrain','immediateAsk','immediateAskHasBody','chatCounts',"
            "'live','verdict','verdictReason',"
            "'clientDowns','reconciledOk','askHourCompleted','askHadBodies']; "
            "print('JSON='+json.dumps({k:d.get(k) for k in ks if k in d},ensure_ascii=False))\"; "
            "fi"
        )
        _, stdout, _stderr = c.exec_command(cmd, timeout=40)
        text = stdout.read().decode("utf-8", "replace")
        out["raw"] = text[-2500:]
        sftp = c.open_sftp()
        dest = str(STORE / "rdk_scope_soak_3h_retest10.json")
        try:
            sftp.get("/tmp/rdk_scope_soak_3h_retest10.json", dest)
            out["fetched"] = dest
        except Exception as e:
            out["fetchError"] = str(e)
        sftp.close()
        c.close()
        out["ok"] = True
        for line in text.splitlines():
            if line.startswith("PIDS="):
                pids = line[5:].split()
                out["llamaPids"] = pids
                out["alive1033191"] = "1033191" in pids
            if line.startswith("GW="):
                out["gwMtime"] = line[3:].strip()
            if line.startswith("GENTO="):
                out["generateTimeout"] = line[6:].strip()
            if line.startswith("SOAK="):
                out["soak"] = line[5:].strip()
            if line.startswith("CANCEL="):
                out["cancelTail"] = line[7:].strip()
            if line.startswith("JSON="):
                try:
                    out["report"] = json.loads(line[5:])
                except Exception:
                    out["reportRaw"] = line[5:400]
        return out
    except Exception as e:
        out["error"] = str(e)
        return out


def main() -> None:
    rdk = fetch_rdk()
    snap = {
        "t": now(),
        "retest": True,
        "retestRound": 10,
        "hostLlama": host_llama(),
        "hostSoak": host_soak(),
        "hostReport": report_tail("host_scope_soak_2h_retest10.json"),
        "rdk": {k: rdk.get(k) for k in rdk if k != "raw"},
        "rdkReport": report_tail("rdk_scope_soak_3h_retest10.json"),
    }
    path = STORE / "scope_soak_observe_retest10.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(snap, ensure_ascii=False) + "\n")
    print(json.dumps(snap, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
