#!/usr/bin/env python3
"""Amplifiers: survivability, kairos, will, hivemind, valence, scope cache, host tune."""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path
from typing import Any


def host_pressure(root: str | None = None) -> dict[str, Any]:
    disk_free = 100
    swap_used = 0
    try:
        usage = shutil.disk_usage(root or ("C:\\" if os.name == "nt" else "/"))
        if usage.total:
            disk_free = int(100 * usage.free / usage.total)
    except OSError:
        disk_free = 100
    if os.name != "nt":
        mem = Path("/proc/meminfo")
        if mem.is_file():
            vals: dict[str, int] = {}
            for line in mem.read_text(encoding="utf-8", errors="replace").splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[1].isdigit():
                    vals[parts[0].rstrip(":")] = int(parts[1])
            total = vals.get("SwapTotal", 0)
            free = vals.get("SwapFree", 0)
            if total > 0:
                swap_used = int(100 * (total - free) / total)
    return {"diskFreePct": disk_free, "swapUsedPct": swap_used}


def plan_survive(press: dict[str, Any], overlay: dict[str, Any], default_inflight: int = 1) -> dict[str, Any]:
    cfg = overlay.get("survivability") or {}
    disk_low = int(cfg.get("diskFreeLowPct") or 10)
    swap_hi = int(cfg.get("swapHighPct") or 70)
    swap_crit = int(cfg.get("swapCriticalPct") or 85)
    floor = int(cfg.get("maxInFlightFloor") or 1)
    disk = int(press.get("diskFreePct") or 100)
    swap = int(press.get("swapUsedPct") or 0)
    out = {
        "maxInFlight": max(1, default_inflight),
        "skipHeavyHelpers": False,
        "restartGatewayOnly": True,
        "leaveLlama": True,
        "cleanupChildTree": True,
        "diskTight": disk <= disk_low,
        "swapHigh": swap >= swap_hi,
        "reason": "nominal",
    }
    if not overlay.get("flags", {}).get("survivability", True):
        out["reason"] = "survivability_off"
        return out
    if out["diskTight"] or swap >= swap_crit:
        out["maxInFlight"] = floor
        out["skipHeavyHelpers"] = True
        out["reason"] = "disk_low_serialize" if out["diskTight"] else "swap_critical_serialize"
        return out
    if out["swapHigh"]:
        out["maxInFlight"] = floor
        out["skipHeavyHelpers"] = True
        out["reason"] = "swap_high_drop_helpers"
    return out


def plan_tick(deadline_remain_sec: int, pressure01: float, disk_tight: bool, overlay: dict[str, Any]) -> dict[str, Any]:
    cfg = overlay.get("kairos") or {}
    mn = int(cfg.get("minTickMs") or 200)
    mx = int(cfg.get("maxTickMs") or 5000)
    heavy = float(cfg.get("heavySkipPressure") or 0.85)
    p = min(1.0, max(0.0, float(pressure01)))
    delay = mn + int((mx - mn) * p)
    if 0 <= deadline_remain_sec < 30:
        delay = mn
    skip = disk_tight or p >= heavy or (0 <= deadline_remain_sec < 20)
    reason = "nominal"
    if skip and 0 <= deadline_remain_sec < 20:
        reason = "deadline_near_skip_heavy"
    elif disk_tight:
        reason = "disk_tight_skip_heavy"
    elif p >= heavy:
        reason = "pressure_skip_heavy"
    return {"delayMs": delay, "skipHeavy": skip, "skipOrganFanout": skip, "reason": reason}


def will_decide(action: str, target: str = "") -> dict[str, str]:
    blob = f"{action} {target}".lower()
    if any(x in blob for x in ("construct", "deploy", "weapon")):
        return {"verdict": "deny", "reason": "deny_security_weapon"}
    if any(x in blob for x in ("uncontrolled", "evolve_genome", "autoevolve")):
        return {"verdict": "deny", "reason": "deny_uncontrolled_evolution"}
    if any(x in blob for x in ("llama-draft", "second_server", "second-slot")):
        return {"verdict": "deny", "reason": "deny_second_llama_slot"}
    if any(x in blob for x in ("/health", "curl_health", "llama_health")):
        return {"verdict": "deny", "reason": "deny_llama_health"}
    if any(x in blob for x in ("2678077", "6477259", "9374278", "dirty_mission")):
        return {"verdict": "deny", "reason": "deny_dirty_mission"}
    return {"verdict": "allow", "reason": "allow"}


def plan_orchestra(jobs: list[str], overlay: dict[str, Any] | None = None) -> dict[str, Any]:
    never = True
    if overlay:
        never = bool((overlay.get("hivemind") or {}).get("neverDualSlot", True))
    serial = []
    saw_llama = False
    llama_names = {"mission", "llama", "deliberate", "completion"}
    for name in jobs:
        uses = name in llama_names
        if uses and saw_llama and never:
            continue
        if uses:
            saw_llama = True
        serial.append({"name": name, "usesLlamaSlot": uses})
    return {
        "serial": serial,
        "dualSlot": False,
        "cancellable": True,
        "reason": "serial_one_llama_slot" if saw_llama else "serial_helpers_only",
    }


def organ_cache_key(scope: str, name: str, inp: str) -> str:
    h = hashlib.fnv1_64(inp.encode()) if hasattr(hashlib, "fnv1_64") else hashlib.sha1(inp.encode()).hexdigest()[:16]
    return f"{scope}|{name}|{h}"


def sample_bias(valence: float, arousal: float, base_temp: float = 0.35, base_top_p: float = 0.9,
                enabled: bool = True, max_temp: float = 0.15) -> dict[str, Any]:
    if not enabled:
        return {"temperatureDelta": 0.0, "suggestedTemperature": base_temp, "suggestedTopP": base_top_p, "reason": "valence_bias_off"}
    v = max(-1.0, min(1.0, float(valence)))
    a = max(-1.0, min(1.0, float(arousal)))
    td = max(-max_temp, min(max_temp, a * max_temp - v * max_temp * 0.35))
    return {
        "temperatureDelta": td,
        "suggestedTemperature": max(0.05, min(1.2, base_temp + td)),
        "suggestedTopP": max(0.5, min(1.0, base_top_p + a * 0.05)),
        "reason": "pad_sample_hint",
    }


def scope_cache_key(scope: str, query: str) -> str:
    return f"{scope}#{hashlib.sha1(query.encode()).hexdigest()[:16]}"


def encode_frame(kind: str, scope: str, payload: str) -> str:
    return f"{kind}\t{scope}\t{payload}"


def decode_frame(raw: str) -> dict[str, str] | None:
    parts = raw.split("\t", 2)
    if len(parts) != 3 or not parts[0]:
        return None
    return {"kind": parts[0], "scope": parts[1], "payload": parts[2]}


def aggregate_alerts(items: list[dict[str, Any]], cap: int = 32) -> dict[str, Any]:
    n = min(len(items), cap)
    worst = 0
    kind = ""
    for i in range(n):
        sev = int(items[i].get("severity") or 1)
        if sev > worst:
            worst = sev
            kind = str(items[i].get("kind") or "")
    return {
        "count": n,
        "maxSeverity": worst,
        "worstKind": kind,
        "blockRecommend": worst >= 3,
        "reason": "reuse_security_block" if worst >= 3 else "reuse_security_observe",
    }


def plan_host_tune(role: str, nproc: int, hugepage: bool, scope: str, prefix: str) -> dict[str, Any]:
    key = f"{scope}:{hashlib.sha1(prefix.encode()).hexdigest()[:16]}"
    if role in ("llama", "inference"):
        return {"nice": 0, "setAffinity": False, "threadCap": 4, "promptCacheKey": key, "reason": "never_tune_llama"}
    return {
        "nice": 10 if role == "helper" else 5,
        "setAffinity": nproc >= 4,
        "threadCap": 4,
        "hugepageDegrade": not hugepage,
        "promptCacheKey": key,
        "reason": "gateway_or_helper_tune",
    }


def hugepage_available() -> bool:
    p = Path("/sys/kernel/mm/transparent_hugepage/enabled")
    if not p.is_file():
        return False
    text = p.read_text(encoding="utf-8", errors="replace")
    return "[always]" in text or "[madvise]" in text
