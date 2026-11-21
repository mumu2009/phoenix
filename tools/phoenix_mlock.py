#!/usr/bin/env python3
"""mlock / VirtualLock for small overlay buffers. Failure degrades; never abort."""

from __future__ import annotations

import ctypes
import os
from typing import Any


def try_lock(buf: bytearray | memoryview, overlay: dict[str, Any] | None = None) -> dict[str, Any]:
    from phoenix_runtime_opt import MLOCK_HARD_CAP_BYTES, clamp_mlock_bytes

    cfg = (overlay or {}).get("mlock") if overlay else {}
    max_bytes = clamp_mlock_bytes((cfg or {}).get("maxBytes") or 0)
    hard = min(int((cfg or {}).get("hardCapBytes") or MLOCK_HARD_CAP_BYTES), MLOCK_HARD_CAP_BYTES)
    max_bytes = min(max_bytes, hard)
    degrade = bool((cfg or {}).get("degradeOnFail", True))
    raw = buf
    if isinstance(buf, bytearray):
        addr = ctypes.addressof((ctypes.c_char * len(buf)).from_buffer(buf))
        n = len(buf)
    else:
        mv = memoryview(buf)
        n = mv.nbytes
        addr = ctypes.addressof((ctypes.c_char * n).from_buffer(mv))
    if n == 0:
        return {"locked": False, "degraded": True, "reason": "empty_region", "bytes": 0}
    if max_bytes > 0 and n > max_bytes:
        return {"locked": False, "degraded": True, "reason": "over_max_bytes", "bytes": n}
    try:
        if os.name == "nt":
            k32 = ctypes.windll.kernel32
            # VirtualLock fails unless the working set can hold the region.
            k32.SetProcessWorkingSetSize(
                k32.GetCurrentProcess(),
                ctypes.c_size_t(n + 8 * 1024 * 1024),
                ctypes.c_size_t(n + 64 * 1024 * 1024),
            )
            ok = bool(k32.VirtualLock(ctypes.c_void_p(addr), ctypes.c_size_t(n)))
            if ok:
                return {"locked": True, "degraded": False, "reason": "VirtualLock", "bytes": n}
            return {"locked": False, "degraded": True, "reason": "VirtualLock_failed", "bytes": n}
        libc = ctypes.CDLL(None)
        rc = int(libc.mlock(ctypes.c_void_p(addr), ctypes.c_size_t(n)))
        if rc == 0:
            return {"locked": True, "degraded": False, "reason": "mlock", "bytes": n}
        return {"locked": False, "degraded": True, "reason": "mlock_failed", "bytes": n}
    except Exception as exc:  # noqa: BLE001 — degrade path
        if not degrade:
            raise
        return {"locked": False, "degraded": True, "reason": f"exception:{exc}", "bytes": n}


def llama_mlock_args(overlay: dict[str, Any]) -> list[str]:
    # X5: llama already ~4.4Gi RSS / ulimit -l ~885MiB. Never inject --mlock.
    _ = overlay
    return []
