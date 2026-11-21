#!/usr/bin/env python3
"""Info-level backend pick among existing llama/tinyllama/bitnet. Never dual-slot."""

from __future__ import annotations

from typing import Any


def route_task(
    task_chars: int,
    organ: str,
    overlay: dict[str, Any],
    *,
    llama_up: bool = True,
    tiny_up: bool = True,
    bitnet_up: bool = False,
) -> dict[str, Any]:
    cfg = overlay.get("model_router") or {}
    if not overlay.get("flags", {}).get("model_router"):
        return {
            "backend": "llama" if llama_up else "none",
            "reason": "router_off_keep_primary",
            "dualSlot": False,
            "infoOnly": True,
        }
    organs = cfg.get("organs") or {}
    hint = ""
    if organ in organs and organs[organ] != "auto":
        hint = str(organs[organ])
    available = {"llama": llama_up, "tinyllama": tiny_up, "bitnet": bitnet_up}
    if hint in available and available[hint]:
        return {"backend": hint, "reason": "organ_backend", "dualSlot": False, "infoOnly": True}
    long_n = max(1, int(cfg.get("longTaskChars") or 4000))
    if task_chars >= long_n and llama_up:
        return {"backend": "llama", "reason": "long_task_primary", "dualSlot": False, "infoOnly": True}
    if tiny_up and task_chars < long_n:
        return {"backend": "tinyllama", "reason": "short_task_tiny", "dualSlot": False, "infoOnly": True}
    if llama_up:
        return {"backend": "llama", "reason": "fallback_primary", "dualSlot": False, "infoOnly": True}
    if bitnet_up:
        return {"backend": "bitnet", "reason": "fallback_bitnet", "dualSlot": False, "infoOnly": True}
    return {"backend": "none", "reason": "no_backend", "dualSlot": False, "infoOnly": True}
