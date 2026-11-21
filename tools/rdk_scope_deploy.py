#!/usr/bin/env python3
"""SCP isolation sources to RDK and incremental-rebuild. Never kill llama."""
from __future__ import annotations

import argparse
import os
import sys
import time

import paramiko

HOST = os.environ.get("RDK_HOST", "192.168.0.107")
USER = os.environ.get("RDK_USER", "sunrise")
PASS = os.environ.get("RDK_PASS", "sunrise")
REMOTE_ROOT = "/media/KINGSTON/v6.0Alixander/phoenix"
LOCAL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def connect():
    last = None
    for i in range(8):
        try:
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            client.connect(
                HOST,
                username=USER,
                password=PASS,
                timeout=30,
                banner_timeout=90,
                auth_timeout=90,
            )
            return client
        except Exception as e:
            last = e
            print(f"ssh-fail {i} {type(e).__name__}: {e}", flush=True)
            time.sleep(4)
    raise last


def put(sftp, rel: str) -> None:
    local = os.path.join(LOCAL_ROOT, rel.replace("/", os.sep))
    if not os.path.isfile(local):
        print(f"skip-missing {rel}", flush=True)
        return
    remote = f"{REMOTE_ROOT}/{rel}"
    parent = os.path.dirname(remote).replace("\\", "/")
    parts = parent.split("/")
    acc = ""
    for part in parts:
        if not part:
            acc += "/"
            continue
        acc = f"{acc.rstrip('/')}/{part}"
        try:
            sftp.stat(acc)
        except OSError:
            try:
                sftp.mkdir(acc)
            except OSError:
                pass
    print(f"put {rel} -> {remote}", flush=True)
    sftp.put(local, remote)


def run(cmd: str, timeout: int = 7200) -> int:
    client = connect()
    print(f"ssh-run {cmd}", flush=True)
    try:
        stdin, stdout, stderr = client.exec_command(cmd, get_pty=False, timeout=timeout)
        chan = stdout.channel
        deadline = time.time() + timeout
        while True:
            if chan.recv_ready():
                chunk = chan.recv(8192).decode("utf-8", errors="replace")
                if chunk:
                    sys.stdout.write(chunk)
                    sys.stdout.flush()
            if chan.recv_stderr_ready():
                chunk = chan.recv_stderr(8192).decode("utf-8", errors="replace")
                if chunk:
                    sys.stderr.write(chunk)
                    sys.stderr.flush()
            if chan.exit_status_ready() and not chan.recv_ready() and not chan.recv_stderr_ready():
                break
            if time.time() > deadline:
                print("ssh-timeout", flush=True)
                break
            time.sleep(0.2)
        rc = chan.recv_exit_status() if chan.exit_status_ready() else 124
        print(f"ssh-rc {rc}", flush=True)
        return rc
    finally:
        client.close()


def upload() -> None:
    files = [
        "autonomy_stack.cpp",
        "autonomy_stack.hpp",
        "memory_scope.hpp",
        "scoped_trainable_memory.hpp",
        "inference_abort.hpp",
        "mission_reply_parse.hpp",
        "mission_workspace.hpp",
        "mission_workspace.cpp",
        "mission_lifecycle.hpp",
        "mission_lifecycle.cpp",
        "mission_experience.hpp",
        "cross_context_memory.hpp",
        "phoenix_config.hpp",
        "addons/builtin_registry.hpp",
        "product_ops.hpp",
        "main.cpp",
        "main_hub_parts/000_section_before_config.inc",
        "main_hub_parts/041_class_memegraph.inc",
        "main_hub_parts/065_class_runtimestate.inc",
        "main_hub_parts/111_class_gatewayserver.inc",
        "main_hub_parts/112_section_before_contexthint.inc",
        "main_hub_parts/116_section_tail.inc",
        "frontend_server.cpp",
        "module_overrides/llama_split_backend_client.cpp",
        "module_overrides/llama_split_backend_client.hpp",
        "tools/_tmp_rdk_inc_rebuild_scope.sh",
        "tools/_tmp_rdk_relink_scope.sh",
        "tools/_tmp_rdk_rebuild_llama_client.sh",
        "tools/_tmp_rdk_rebuild_autonomy.sh",
        "tools/_tmp_rdk_rebuild_retest8_slot.sh",
        "tools/_tmp_rdk_rebuild_retest9_cancel.sh",
        "tools/_tmp_rdk_rebuild_retest9_cancel2.sh",
        "tools/_tmp_r9cancel_short_test.py",
        "tools/_tmp_rdk_rebuild_retest7_loop.sh",
        "tools/_tmp_rdk_rebuild_canary_slot.sh",
        "tools/_tmp_rdk_revive_llama.sh",
        "tools/_tmp_cxa_call_terminate_stub.cpp",
        "tools/_tmp_rdk_main_link_compat.cpp",
        "tools/_tmp_rdk_local_chat.py",
        "tools/_tmp_rdk_restart_keep_llama.sh",
        "tools/_tmp_start_rdk_scope_soak.sh",
        "tools/scope_isolation_soak.py",
        "tools/phoenix_runtime_opt.py",
        "tools/phoenix_mlock.py",
        "tools/phoenix_process_guard.py",
    ]
    hub = os.path.join(LOCAL_ROOT, "main_hub_parts")
    if os.path.isdir(hub):
        for name in sorted(os.listdir(hub)):
            if name.endswith((".inc", ".hpp", ".h")):
                files.append(f"main_hub_parts/{name}")
    for name in sorted(os.listdir(LOCAL_ROOT)):
        if name.endswith((".hpp", ".h")):
            files.append(name)
    for sub in ("module_overrides", "addons", "util", "runtime_opt",
                "runtime_supervisor"):
        d = os.path.join(LOCAL_ROOT, sub)
        if not os.path.isdir(d):
            continue
        for root, _dirs, names in os.walk(d):
            for name in names:
                if name.endswith((".hpp", ".h", ".inc")):
                    rel = os.path.relpath(os.path.join(root, name), LOCAL_ROOT)
                    files.append(rel.replace("\\", "/"))
    seen = set()
    uniq = []
    for rel in files:
        if rel in seen:
            continue
        seen.add(rel)
        uniq.append(rel)
    client = connect()
    sftp = client.open_sftp()
    try:
        for rel in uniq:
            put(sftp, rel)
    finally:
        sftp.close()
        client.close()
    print("put-ok", flush=True)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["probe", "upload", "rebuild", "relink", "restart", "all", "run"])
    p.add_argument("cmd", nargs="?", default="")
    args = p.parse_args()
    if args.action == "run":
        if not args.cmd:
            print("run needs cmd", flush=True)
            return 2
        return run(args.cmd, 7200)
    if args.action == "relink":
        upload()
        return run(
            f"chmod +x {REMOTE_ROOT}/tools/_tmp_rdk_relink_scope.sh && "
            f"bash {REMOTE_ROOT}/tools/_tmp_rdk_relink_scope.sh",
            300,
        )
    if args.action == "probe":
        return run(
            "hostname; date; ss -lnt | grep -E ':22|:5080|:5081|:8082' || true; "
            "pgrep -af 'llama-server|phoenix_main' | head -20; "
            "ls -l --time-style=long-iso /tmp/phoenix_main.gw "
            f"{REMOTE_ROOT}/autonomy_stack.cpp 2>/dev/null || true",
            90,
        )
    if args.action == "upload":
        upload()
        return 0
    if args.action == "rebuild":
        return run(
            f"chmod +x {REMOTE_ROOT}/tools/_tmp_rdk_inc_rebuild_scope.sh && "
            f"bash {REMOTE_ROOT}/tools/_tmp_rdk_inc_rebuild_scope.sh",
            7200,
        )
    if args.action == "restart":
        return run(
            f"chmod +x {REMOTE_ROOT}/tools/_tmp_rdk_restart_keep_llama.sh && "
            f"bash {REMOTE_ROOT}/tools/_tmp_rdk_restart_keep_llama.sh",
            240,
        )
    upload()
    rc = run(
        f"chmod +x {REMOTE_ROOT}/tools/_tmp_rdk_inc_rebuild_scope.sh && "
        f"bash {REMOTE_ROOT}/tools/_tmp_rdk_inc_rebuild_scope.sh",
        7200,
    )
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
