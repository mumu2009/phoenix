#!/usr/bin/env python3
"""Bridge to llama-server same-process draft. Never spawn a second :8082 slot server."""

from __future__ import annotations

from typing import Any


def url_looks_like_llama_health(url: str) -> bool:
    return "/health" in (url or "").lower()


def plan_speculative(
    overlay: dict[str, Any],
    *,
    parallel: int | None = None,
    llama_already_running: bool = False,
    want_standalone_draft_server: bool = False,
) -> dict[str, Any]:
    spec = overlay.get("speculative") or {}
    par = int(parallel if parallel is not None else overlay.get("parallel") or 1)
    if want_standalone_draft_server and spec.get("forbidSecondServerWhenParallel1", True) and par <= 1:
        return {
            "enabled": False,
            "spawnSecondServer": False,
            "refuse": True,
            "reason": "parallel_1_forbids_second_slot_server",
            "sameProcessArgs": [],
        }
    if want_standalone_draft_server:
        return {
            "enabled": False,
            "spawnSecondServer": False,
            "refuse": True,
            "reason": "draft_must_share_llama_server_process",
            "sameProcessArgs": [],
        }
    if not spec.get("enabled"):
        return {
            "enabled": False,
            "spawnSecondServer": False,
            "refuse": False,
            "reason": "speculative_off",
            "sameProcessArgs": [],
        }
    draft = str(spec.get("draftModel") or "")
    if not draft:
        return {
            "enabled": False,
            "spawnSecondServer": False,
            "refuse": True,
            "reason": "draft_model_empty_degrade",
            "sameProcessArgs": [],
        }
    if llama_already_running and spec.get("neverRestartLiveLlama", True):
        return {
            "enabled": False,
            "spawnSecondServer": False,
            "refuse": False,
            "reason": "llama_alive_leave_no_reflag",
            "sameProcessArgs": [],
        }
    mx, mn, p = clamp_draft(spec)
    args = [
        "--model-draft",
        draft,
        "--draft-max",
        str(mx),
        "--draft-min",
        str(mn),
        "--draft-p-min",
        str(p),
    ]
    return {
        "enabled": True,
        "spawnSecondServer": False,
        "refuse": False,
        "reason": "llama_server_same_process_draft",
        "sameProcessArgs": args,
        "requestFields": ["speculative.n_max", "speculative.n_min", "speculative.p_min"],
        "request": request_speculative(spec),
    }


def clamp_draft(spec: dict[str, Any]) -> tuple[int, int, float]:
    mx = int(spec.get("draftMax") or 4)
    mx = 1 if mx < 1 else (16 if mx > 16 else mx)
    mn = int(spec.get("draftMin") or 2)
    mn = 1 if mn < 1 else mn
    if mn > mx:
        mn = mx
    p = float(spec.get("draftPMin") or 0.6)
    p = 0.1 if p < 0.1 else (0.95 if p > 0.95 else p)
    return mx, mn, p


def request_speculative(spec: dict[str, Any]) -> dict[str, Any]:
    mx, mn, p = clamp_draft(spec)
    return {"speculative.n_max": mx, "speculative.n_min": mn, "speculative.p_min": p}


def merge_llama_cmd(base_cmd: str, extra: list[str]) -> str:
    if not extra:
        return base_cmd
    return (base_cmd.rstrip() + " " + " ".join(extra)).strip()
