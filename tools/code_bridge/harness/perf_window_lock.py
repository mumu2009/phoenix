#!/usr/bin/env python3
"""Read the cooperative B perf-window lease (same format as
build/tmp/phoenix_process_ownership.ps1).

Heavy Python workers (bridge build, candidate build, eval drivers) call
``status()`` and defer while another line holds the window.  This module never
stops, suspends or enumerates processes and never deletes a lock it does not
own.  Acquisition/release is done by the owner via perf_window.ps1 (or an
equivalent implementation of the documented JSON schema).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

SCHEMA = "phoenix.perf_window.lock.v1"


def lock_path() -> Path:
    override = os.environ.get("PHOENIX_PERF_WINDOW_LOCK", "").strip()
    if override:
        return Path(override)
    if Path(r"E:\phx_data").exists():
        return Path(r"E:\phx_data\coord\perf_window.lock")
    return Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Phoenix" / "coord" / "perf_window.lock"


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes

            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            h = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not h:
                return False
            try:
                code = ctypes.c_ulong(0)
                if not ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code)):
                    return True
                return code.value == 259  # STILL_ACTIVE
            finally:
                ctypes.windll.kernel32.CloseHandle(h)
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def status() -> dict:
    lp = lock_path()
    result = {
        "lockPath": str(lp),
        "exists": lp.exists(),
        "active": False,
        "stale": False,
        "expired": False,
        "ownerLine": "",
        "workspace": "",
        "pid": 0,
        "pidAlive": False,
        "expiresAt": "",
    }
    if not lp.exists():
        return result
    try:
        data = json.loads(lp.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        result["stale"] = True
        return result
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        result["stale"] = True
        return result
    result["ownerLine"] = str(data.get("ownerLine", ""))
    result["workspace"] = str(data.get("workspace", ""))
    try:
        result["pid"] = int(data.get("pid", 0))
    except Exception:
        result["pid"] = 0
    result["expiresAt"] = str(data.get("expiresAt", ""))
    result["pidAlive"] = _pid_alive(result["pid"])
    # Same safety rule as the PowerShell reader: while the owner pid is alive
    # the window is held (even if the lease elapsed).  A dead pid is stale.
    result["active"] = result["pidAlive"]
    result["stale"] = not result["pidAlive"]
    return result


def active() -> bool:
    return bool(status().get("active"))


def defer_message() -> str:
    s = status()
    return (
        "PERF_WINDOW_ACTIVE owner=%s pid=%s workspace=%s expires=%s"
        % (s.get("ownerLine", ""), s.get("pid", 0), s.get("workspace", ""), s.get("expiresAt", ""))
    )
