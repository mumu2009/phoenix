#!/usr/bin/env python3
"""cgroup v2 / oom_score_adj and Windows Job Object grouping. Degrade, never kill llama."""

from __future__ import annotations

import ctypes
import os
import subprocess
from pathlib import Path
from typing import Any

_JOBS: dict[str, int] = {}


def role_is_llama(role: str) -> bool:
    return role in ("llama", "inference")


def oom_score_for_role(role: str, overlay: dict[str, Any]) -> int:
    oom = overlay.get("process_guard", {}).get("oom", {})
    if role_is_llama(role):
        if overlay.get("process_guard", {}).get("neverScoreLlamaAsExpendable", True):
            return int(oom.get("llama", -200))
        return int(oom.get("helper", 500))
    if role == "gateway":
        return int(oom.get("gateway", 300))
    if role == "frontend":
        return int(oom.get("frontend", 400))
    return int(oom.get("helper", 500))


def plan_guard(role: str, overlay: dict[str, Any]) -> dict[str, Any]:
    flags = overlay.get("flags") or {}
    plat = overlay.get("platform") or ("windows" if os.name == "nt" else "linux")
    if not flags.get("process_guard"):
        return {"role": role, "skip": True, "reason": "process_guard_off"}
    llama = role_is_llama(role)
    return {
        "role": role,
        "skip": False,
        "oomScoreAdj": oom_score_for_role(role, overlay),
        "useJobObject": plat == "windows" and not llama,
        "useCgroupV2": plat == "linux" and not llama,
        "killTreeOnClose": (not llama)
        and bool(overlay.get("process_guard", {}).get("killTreeOnClose")),
        "mayCleanupTree": not llama,
        "cgroupDegradeToOom": bool(overlay.get("process_guard", {}).get("cgroupDegradeToOom", True)),
        "reason": "llama_protect_score_only" if llama else "child_group",
    }


def _write_text(path: Path, text: str) -> bool:
    try:
        path.write_text(text, encoding="utf-8")
        return True
    except OSError:
        return False


def apply_oom_score_adj(pid: int, score: int) -> bool:
    if os.name == "nt" or pid <= 0:
        return False
    return _write_text(Path(f"/proc/{pid}/oom_score_adj"), str(int(score)))


def _sudo_write(path: Path, text: str) -> bool:
    try:
        proc = subprocess.run(
            ["sudo", "-n", "tee", str(path)],
            input=text.encode("utf-8"),
            capture_output=True,
            check=False,
        )
        return proc.returncode == 0
    except OSError:
        return False


def apply_cgroup_v2(role: str, pid: int) -> bool:
    if os.name == "nt" or pid <= 0 or role_is_llama(role):
        return False
    root = Path("/sys/fs/cgroup")
    if not (root / "cgroup.controllers").is_file():
        return False
    cg = root / "phoenix.runtime_opt" / role
    try:
        cg.mkdir(parents=True, exist_ok=True)
    except OSError:
        try:
            subprocess.run(
                ["sudo", "-n", "mkdir", "-p", str(cg)],
                capture_output=True,
                check=False,
            )
        except OSError:
            return False
    target = cg / "cgroup.procs"
    if _write_text(target, str(pid)):
        return True
    return _sudo_write(target, str(pid) + "\n")


def _create_windows_job(kill_on_close: bool) -> int:
    k32 = ctypes.windll.kernel32
    job = k32.CreateJobObjectW(None, None)
    if not job:
        return 0
    if not kill_on_close:
        return int(job)
    JobObjectExtendedLimitInformation = 9
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", ctypes.c_uint),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", ctypes.c_uint),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", ctypes.c_uint),
            ("SchedulingClass", ctypes.c_uint),
        ]

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [("c", ctypes.c_ulonglong) for _ in range(6)]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    ok = k32.SetInformationJobObject(
        job,
        JobObjectExtendedLimitInformation,
        ctypes.byref(info),
        ctypes.sizeof(info),
    )
    if not ok:
        k32.CloseHandle(job)
        return 0
    return int(job)


def attach_windows_job(role: str, pid: int, kill_on_close: bool) -> bool:
    if os.name != "nt" or pid <= 0 or role_is_llama(role):
        return False
    job = _JOBS.get(role) or _create_windows_job(kill_on_close)
    if not job:
        return False
    _JOBS[role] = job
    PROCESS_SET_QUOTA = 0x0100
    PROCESS_TERMINATE = 0x0001
    PROCESS_DUP_HANDLE = 0x0040
    access = PROCESS_SET_QUOTA | PROCESS_TERMINATE | PROCESS_DUP_HANDLE
    handle = ctypes.windll.kernel32.OpenProcess(access, 0, pid)
    if not handle:
        return False
    try:
        return bool(ctypes.windll.kernel32.AssignProcessToJobObject(job, handle))
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def attach_child(role: str, pid: int, overlay: dict[str, Any]) -> dict[str, Any]:
    plan = plan_guard(role, overlay)
    if plan.get("skip") or pid <= 0:
        return {**plan, "applied": False, "degraded": True}
    applied = []
    cgroup_status = "skipped"
    if apply_oom_score_adj(pid, int(plan["oomScoreAdj"])):
        applied.append("oom_score_adj")
    if plan.get("useCgroupV2"):
        if apply_cgroup_v2(role, pid):
            applied.append("cgroup_v2")
            cgroup_status = "ok"
        elif plan.get("cgroupDegradeToOom", True):
            cgroup_status = "degraded_oom_only"
        else:
            cgroup_status = "failed"
    elif role_is_llama(role):
        cgroup_status = "skipped_llama"
    if plan.get("useJobObject"):
        if attach_windows_job(role, pid, bool(plan.get("killTreeOnClose"))):
            applied.append("job_object")
    return {
        **plan,
        "applied": applied,
        "cgroupStatus": cgroup_status,
        "degraded": not applied or cgroup_status == "degraded_oom_only",
    }


def cleanup_tree(role: str, pid: int) -> None:
    if role_is_llama(role) or pid <= 0:
        return
    if os.name == "nt":
        return
    cg = Path("/sys/fs/cgroup/phoenix.runtime_opt") / role / "cgroup.kill"
    if cg.is_file():
        _write_text(cg, "1")
        return
    try:
        os.killpg(pid, 15)
    except OSError:
        try:
            os.kill(pid, 15)
        except OSError:
            return
