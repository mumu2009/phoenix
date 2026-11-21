#!/usr/bin/env python3
"""Load runtime_opt overlay flags from config/phoenix.json (safe defaults)."""

from __future__ import annotations

import os
from typing import Any

# RDK X5 192.168.0.107: 6.9Gi RAM, llama ~4.4Gi RSS + ~1.15Gi swap,
# ulimit -l ~885MiB, VmLck=0, 8082=127.0.0.1 --parallel 1.
MLOCK_HARD_CAP_BYTES = 64 * 1024 * 1024
MLOCK_DEFAULT_HOT_BYTES = 4 * 1024 * 1024
BOARD_CAP_NOTE = (
    "RDK X5 192.168.0.107: 6.9Gi RAM, llama ~4.4Gi RSS + ~1.15Gi swap, "
    "ulimit -l ~885MiB, VmLck=0, 8082=127.0.0.1 --parallel 1. "
    "mlock hot cap <=64MiB (never --mlock live llama). "
    "cgroup v2 needs sudo; write fail -> oom_score_adj only."
)


def clamp_mlock_bytes(want: Any) -> int:
    try:
        n = int(want or 0)
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        n = MLOCK_DEFAULT_HOT_BYTES
    return min(n, MLOCK_HARD_CAP_BYTES)


def host_platform() -> str:
    return "windows" if os.name == "nt" else "linux"


def parse_tri(val: Any, default: str = "auto") -> str:
    if val is True or val == 1:
        return "on"
    if val is False or val == 0:
        return "off"
    if val is None:
        return default
    text = str(val).strip().lower()
    if text in ("on", "true", "1", "yes"):
        return "on"
    if text in ("off", "false", "0", "no"):
        return "off"
    return "auto"


def resolve_tri(val: Any, auto_on: bool) -> bool:
    tri = parse_tri(val)
    if tri == "on":
        return True
    if tri == "off":
        return False
    return bool(auto_on)


def load_overlay(root: dict[str, Any]) -> dict[str, Any]:
    raw = root.get("runtime_opt") if isinstance(root.get("runtime_opt"), dict) else {}
    profile = str(raw.get("profile") or "auto")
    plat = host_platform()
    pg = raw.get("process_guard") if isinstance(raw.get("process_guard"), dict) else {}
    ml = raw.get("mlock") if isinstance(raw.get("mlock"), dict) else {}
    spec = raw.get("speculative") if isinstance(raw.get("speculative"), dict) else {}
    wd = raw.get("watchdog") if isinstance(raw.get("watchdog"), dict) else {}
    rt = raw.get("model_router") if isinstance(raw.get("model_router"), dict) else {}
    shm = raw.get("shm_ipc") if isinstance(raw.get("shm_ipc"), dict) else {}
    hooks = raw.get("hooks") if isinstance(raw.get("hooks"), dict) else {}
    llama_server = root.get("llama_server") if isinstance(root.get("llama_server"), dict) else {}
    parallel = int(llama_server.get("parallel") or 1)

    pg_auto = True
    ml_auto = plat == "linux"
    shm_auto = True
    if profile == "safe":
        pg_auto = False
        ml_auto = False
        shm_auto = False
    elif profile == "linux_rdk":
        pg_auto = True
        ml_auto = True
        shm_auto = True

    enabled = bool(raw.get("enabled", True))
    flags = {
        "enabled": enabled,
        "profile": profile,
        "platform": plat,
        "process_guard": enabled and resolve_tri(pg.get("enabled", "auto"), pg_auto),
        "mlock": enabled and resolve_tri(ml.get("enabled", "auto"), ml_auto),
        "speculative": enabled and bool(spec.get("enabled")) and bool(spec.get("draftModel")),
        "watchdog": enabled and bool(wd.get("enabled", True)),
        "model_router": enabled and bool(rt.get("enabled")),
        "shm_ipc": enabled and resolve_tri(shm.get("enabled", "auto"), shm_auto),
        "survivability": enabled and resolve_tri((raw.get("survivability") or {}).get("enabled", "auto"), True),
        "kairos": enabled and resolve_tri((raw.get("kairos") or {}).get("enabled", "auto"), plat == "linux" or profile == "linux_rdk"),
        "will_gate": enabled and bool((raw.get("will_gate") or {}).get("enabled", True)),
        "hivemind": enabled and resolve_tri((raw.get("hivemind") or {}).get("enabled", "auto"), True),
        "valence_bias": enabled and bool((raw.get("valence_bias") or {}).get("enabled", False)),
        "scope_cache": enabled and resolve_tri((raw.get("scope_cache") or {}).get("enabled", "auto"), True),
        "exomem": enabled and resolve_tri((raw.get("exomem") or {}).get("enabled", "auto"), shm_auto),
        "security_agg": enabled and bool((raw.get("security_agg") or {}).get("enabled", True)),
        "host_tune": enabled and resolve_tri((raw.get("host_tune") or {}).get("enabled", "auto"), plat == "linux" or profile == "linux_rdk"),
    }
    if profile == "safe":
        flags["kairos"] = False
        flags["host_tune"] = False
        flags["valence_bias"] = False
    oom = pg.get("oomScoreAdj") if isinstance(pg.get("oomScoreAdj"), dict) else {}
    organs = rt.get("organBackends") if isinstance(rt.get("organBackends"), dict) else {}
    return {
        "raw": raw,
        "flags": flags,
        "parallel": parallel,
        "boardCapNote": str(raw.get("boardCapNote") or BOARD_CAP_NOTE),
        "process_guard": {
            "windowsJobObject": bool(pg.get("windowsJobObject", True)),
            "linuxCgroupV2": bool(pg.get("linuxCgroupV2", True)),
            "cgroupRequireRoot": bool(pg.get("cgroupRequireRoot", True)),
            "cgroupDegradeToOom": bool(pg.get("cgroupDegradeToOom", True)),
            "killTreeOnClose": bool(pg.get("killTreeOnClose", False)),
            "neverScoreLlamaAsExpendable": bool(pg.get("neverScoreLlamaAsExpendable", True)),
            "oom": {
                "llama": int(oom.get("llama", -200)),
                "gateway": int(oom.get("gateway", 300)),
                "frontend": int(oom.get("frontend", 400)),
                "helper": int(oom.get("helper", 500)),
            },
        },
        "mlock": {
            "degradeOnFail": bool(ml.get("degradeOnFail", True)),
            "maxBytes": clamp_mlock_bytes(ml.get("maxBytes") or MLOCK_DEFAULT_HOT_BYTES),
            "hardCapBytes": MLOCK_HARD_CAP_BYTES,
            "llamaServerFlag": False,
        },
        "speculative": {
            "enabled": bool(spec.get("enabled", False)),
            "draftModel": str(spec.get("draftModel") or ""),
            "draftMax": int(spec.get("draftMax") or 4),
            "draftMin": int(spec.get("draftMin") or 2),
            "draftPMin": float(spec.get("draftPMin") or 0.6),
            "forbidSecondServerWhenParallel1": bool(
                spec.get("forbidSecondServerWhenParallel1", True)
            ),
            "neverRestartLiveLlama": bool(spec.get("neverRestartLiveLlama", True)),
        },
        "watchdog": {
            "restartDeadGateway": bool(wd.get("restartDeadGateway", True)),
            "restartDeadFrontend": bool(wd.get("restartDeadFrontend", True)),
            "leaveLlamaIfAlive": bool(wd.get("leaveLlamaIfAlive", True)),
            "neverKillLlama": bool(wd.get("neverKillLlama", True)),
            "neverCurlLlamaHealth": bool(wd.get("neverCurlLlamaHealth", True)),
            "neverLanProbeLlama": bool(wd.get("neverLanProbeLlama", True)),
            "rssFuseGatewayOnly": bool(wd.get("rssFuseGatewayOnly", True)),
        },
        "model_router": {
            "infoOnly": bool(rt.get("infoOnly", True)),
            "neverDualSlot": bool(rt.get("neverDualSlot", True)),
            "longTaskChars": int(rt.get("longTaskChars") or 4000),
            "organs": {
                "caption": str(organs.get("caption") or "tinyllama"),
                "summary": str(organs.get("summary") or "tinyllama"),
                "mission": str(organs.get("mission") or "llama"),
                "chat": str(organs.get("chat") or "auto"),
            },
        },
        "shm_ipc": {
            "name": str(shm.get("name") or "phoenix_runtime_opt"),
            "bytes": int(shm.get("bytes") or 65536),
            "fallback": str(shm.get("fallback") or "file"),
        },
        "hooks": {
            "reuseSecurityPlugin": bool(hooks.get("reuseSecurityPlugin", True)),
            "noUncontrolledEvolution": bool(hooks.get("noUncontrolledEvolution", True)),
            "dannLinkIfPresent": bool(hooks.get("dannLinkIfPresent", True)),
        },
        "survivability": raw.get("survivability") if isinstance(raw.get("survivability"), dict) else {
            "diskFreeLowPct": 10,
            "swapHighPct": 70,
            "swapCriticalPct": 85,
            "maxInFlightFloor": 1,
            "neverTouchLlama": True,
        },
        "kairos": raw.get("kairos") if isinstance(raw.get("kairos"), dict) else {},
        "hivemind": raw.get("hivemind") if isinstance(raw.get("hivemind"), dict) else {"neverDualSlot": True},
        "valence_bias": raw.get("valence_bias") if isinstance(raw.get("valence_bias"), dict) else {"enabled": False},
        "scope_cache": raw.get("scope_cache") if isinstance(raw.get("scope_cache"), dict) else {},
        "exomem": raw.get("exomem") if isinstance(raw.get("exomem"), dict) else {},
        "host_tune": raw.get("host_tune") if isinstance(raw.get("host_tune"), dict) else {"neverTuneLlama": True},
    }
