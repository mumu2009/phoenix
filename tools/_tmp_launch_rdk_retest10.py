#!/usr/bin/env python3
"""Upload soak fixture and start RDK retest10. SSH + 127.0.0.1. No llama /health."""
from __future__ import annotations

import os
import sys
import time

import paramiko

HOST = os.environ.get("RDK_HOST", "192.168.0.107")
USER = os.environ.get("RDK_USER", "sunrise")
PASS = os.environ.get("RDK_PASS", "sunrise")
REMOTE_ROOT = "/media/KINGSTON/v6.0Alixander/phoenix"
LOCAL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRTY = {
    "135922",
    "147347",
    "147717",
    "144317",
    "145718",
    "rdk-retest9-135922",
    "r9cancel-rdk-147347",
}


def connect():
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username=USER, password=PASS, timeout=30, banner_timeout=90, auth_timeout=90)
    return c


def main() -> int:
    mid = (sys.argv[1] if len(sys.argv) > 1 else "").strip()
    if not mid:
        print("need mission id", flush=True)
        return 2
    if mid in DIRTY or mid.startswith("rdk-retest9-") or mid.startswith("r9cancel-"):
        print(f"refuse dirty id {mid}", flush=True)
        return 2
    files = [
        "tools/scope_isolation_soak.py",
        "tools/_tmp_start_rdk_scope_soak.sh",
    ]
    c = connect()
    sftp = c.open_sftp()
    try:
        for rel in files:
            local = os.path.join(LOCAL_ROOT, rel.replace("/", os.sep))
            remote = f"{REMOTE_ROOT}/{rel}"
            print(f"put {rel}", flush=True)
            sftp.put(local, remote)
    finally:
        sftp.close()
    cmd = (
        f"chmod +x {REMOTE_ROOT}/tools/_tmp_start_rdk_scope_soak.sh && "
        f"bash {REMOTE_ROOT}/tools/_tmp_start_rdk_scope_soak.sh {mid}"
    )
    print(f"ssh-run {cmd}", flush=True)
    _, stdout, stderr = c.exec_command(cmd, timeout=60)
    time.sleep(4)
    print(stdout.read().decode("utf-8", "replace"), flush=True)
    err = stderr.read().decode("utf-8", "replace")
    if err.strip():
        print("STDERR " + err, flush=True)
    c.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
