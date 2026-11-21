#!/usr/bin/env python3
"""本机器官消融（host_ablation.ps1 启动）。

固定：1 个 llama-server + 1 个 phoenix_main。条件串行。
CPU：llama -t / -tb = 逻辑核-2（16 核就是 14，不再用 -t 6）。
llama 固定 --parallel 1 --ctx-size 4096。双进程会把窗口切成 2048，
prompt ~1607 时出现 llama_decode ret=1 /phx/generate 500。

不编译、不安装。不 curl llama /health。不按镜像名杀进程。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
PHOENIX = TOOLS.parent
REPO = PHOENIX.parent
sys.path.insert(0, str(TOOLS))
import field_dual_run as fdr  # noqa: E402

DEFAULT_GOAL = PHOENIX / "test" / "intelligence" / "questionPrompt.txt"
PHOENIX_EXE = PHOENIX / "phoenix_main.exe"
LLAMA_EXE = (
    PHOENIX / "outsides" / "llamacpp" / "build-gcc" / "bin" / "llama-server.exe"
)
LLAMA_MODEL = (
    PHOENIX
    / "GGUF_models"
    / "blobs"
    / "sha256-667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29"
)
PHOENIX_JSON = PHOENIX / "config" / "phoenix.json"
STORE_ROOT = PHOENIX / "runtime_store" / "ablation_host"
JSON_BAK = STORE_ROOT / "phoenix.json.ablation.bak"
LOCK_FILE = STORE_ROOT / "ablation.lock"
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

CONDITIONS: dict[str, dict] = {
    "baseline": {
        "title": "全器官开（对照）",
        "expect": "协议应能持续生成；内容质量仍取决于 8B 先验，不是 PASS。",
        "json": {},
        "assign": {
            "includeGnnSummary": True,
            "painGainPerSec": 0.01,
            "maxPain": 1.0,
            "pressureMode": "asymptotic",
        },
        "disable_gnn_module": False,
    },
    "no_grounding": {
        "title": "关 grounding（pluginOffers + pluginSearchWeb）",
        "expect": "无搜索/工具报名：自信错事实、目标漂移。",
        "json": {
            "mission.pluginOffers": False,
            "mission.pluginSearchWeb": False,
        },
        "assign": {
            "includeGnnSummary": True,
            "painGainPerSec": 0.01,
            "maxPain": 1.0,
            "pressureMode": "asymptotic",
        },
        "disable_gnn_module": False,
    },
    "no_gnn": {
        "title": "关概念图摘要 / 大纲 / GNN 模块",
        "expect": "结构重复、缺章/重章。unitPipeline 仍可能种图 unit。",
        "json": {
            "mission.includeGnnSummary": False,
            "mission.outlineEnabled": False,
            "main.inference.gnnEnabled": False,
        },
        "assign": {
            "includeGnnSummary": False,
            "painGainPerSec": 0.01,
            "maxPain": 1.0,
            "pressureMode": "asymptotic",
        },
        "disable_gnn_module": True,
        "caveat": "不是把图从 unit 管道锯掉。",
    },
    "no_pressure": {
        "title": "关目标压力（maxPain=0 且 linear gain=0）",
        "expect": "无紧迫排序。asymptotic 不读 painGainPerSec，必须 maxPain=0。",
        "json": {
            "mission.painGainPerSec": 0.0,
            "mission.maxPain": 0.0,
            "mission.pressureMode": "linear",
        },
        "assign": {
            "includeGnnSummary": True,
            "painGainPerSec": 0.0,
            "maxPain": 0.0,
            "pressureMode": "linear",
        },
        "disable_gnn_module": False,
    },
}

SKIPPED = {
    "no_gate": "inferMinDeliverableChars 会把门槛抬回 1200/6000，assign 传不了这项。",
    "no_memory": "appendRecalledMemory 无关闭开关。",
    "no_file_io": "workspace 文件操作无关闭开关。",
    "no_scoping": "context tag / sandbox 无关闭开关。",
}

WHY = """\
单进程消融（排除双开 OOM / 窗口对切）
====================================
只跑 1 个 llama-server + 1 个 phoenix_main。条件一个接一个。
llama: --parallel 1 --ctx-size 4096，线程 = 逻辑核-2（吃满 CPU，不是 -t 6）。
上一轮双开把 slot 切成 2048，prompt 1607 后 llama_decode=1，/phx/generate 500。
这不是 competence PASS。旧监视 verdict=PASS 不算。
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def set_dot(obj: dict, path: str, value) -> None:
    keys = path.split(".")
    cur = obj
    for k in keys[:-1]:
        if k not in cur or not isinstance(cur[k], dict):
            raise KeyError(f"missing json object at {k} ({path})")
        cur = cur[k]
    cur[keys[-1]] = value


def tcp_open(host: str, port: int, timeout: float = 0.8) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect((host, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def host_resources() -> dict:
    logical = os.cpu_count() or 4
    total_mb = 0
    free_mb = 0
    if os.name == "nt":
        try:
            import ctypes

            class M(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            m = M()
            m.dwLength = ctypes.sizeof(M)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                total_mb = int(m.ullTotalPhys / (1024 * 1024))
                free_mb = int(m.ullAvailPhys / (1024 * 1024))
        except Exception:
            pass
    return {"logical": logical, "total_mb": total_mb, "free_mb": free_mb}


def _ps(cmd: str) -> str:
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command", cmd],
        capture_output=True,
        text=True,
        errors="replace",
    )
    return (r.stdout or "").strip()


def listen_pid(port: int) -> int | None:
    if os.name != "nt":
        return None
    s = _ps(
        f"(Get-NetTCPConnection -LocalPort {int(port)} -State Listen "
        f"-ErrorAction SilentlyContinue | Select-Object -First 1).OwningProcess"
    )
    return int(s) if s.isdigit() else None


def win_cmd(pid: int) -> str:
    if pid <= 0:
        return ""
    return _ps(
        f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"
    )


def kill_pid(pid: int) -> None:
    if pid <= 0:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/F", "/T"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    else:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass


def our_llama_cmd(cmdline: str) -> bool:
    return bool(cmdline) and LLAMA_MODEL.name in cmdline and "llama-server" in cmdline.lower()


def _llama_flags_match(cmdline: str, parallel: int, threads: int) -> bool:
    pr = re.search(r"--parallel\s+(\d+)", cmdline)
    th = re.search(r"(?:^|\s)-t\s+(\d+)", cmdline)
    ctx = re.search(r"--ctx-size\s+(\d+)", cmdline)
    if not pr or not th:
        return False
    if int(pr.group(1)) != parallel or int(th.group(1)) != threads:
        return False
    if ctx and int(ctx.group(1)) != 4096:
        return False
    return True


def plan_threads(logical: int, override: int) -> int:
    if override > 0:
        return max(1, override)
    return max(4, logical - 2)


def _phoenix_rel(path: Path) -> str:
    path = path.resolve()
    try:
        return "./" + path.relative_to(PHOENIX.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def log_has(path: Path, needle: str) -> bool:
    if not path.is_file():
        return False
    try:
        return needle in path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def tally_log(path: Path) -> dict[str, int]:
    keys = (
        "file-edit",
        "llm-error",
        "[llm-error]",
        "REFUSED",
        "auto-complete",
        "search",
        "drop no-file-edit",
        "llama_decode",
    )
    counts = {k: 0 for k in keys}
    if not path.is_file():
        return counts
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return counts
    for k in keys:
        counts[k] = text.count(k)
    return counts


def phoenix_ready(base: str, token: str) -> bool:
    r = fdr.http_json("GET", f"{base}/api/system/status", timeout=5.0)
    if r.get("ok", True) is not False and "error" not in r:
        return True
    r = fdr.http_json("GET", f"{base}/api/health", token=token, timeout=5.0)
    return r.get("ok", True) is not False and "error" not in r


class JsonGuard:
    def __init__(self) -> None:
        self.active = False
        self.orig_sha = ""

    def restore_leftover(self) -> bool:
        if not JSON_BAK.is_file():
            return False
        shutil.copy2(JSON_BAK, PHOENIX_JSON)
        JSON_BAK.unlink(missing_ok=True)
        print(f"[json] restored leftover backup -> {PHOENIX_JSON}", flush=True)
        return True

    def begin(self) -> None:
        STORE_ROOT.mkdir(parents=True, exist_ok=True)
        self.restore_leftover()
        shutil.copy2(PHOENIX_JSON, JSON_BAK)
        self.orig_sha = sha256_file(JSON_BAK)
        self.active = True

    def apply(self, patches: dict[str, object]) -> None:
        if not self.active:
            raise RuntimeError("JsonGuard.begin() first")
        shutil.copy2(JSON_BAK, PHOENIX_JSON)
        data = json.loads(PHOENIX_JSON.read_text(encoding="utf-8"))
        for path, value in patches.items():
            set_dot(data, path, value)
        PHOENIX_JSON.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def restore(self) -> None:
        if not self.active:
            return
        if JSON_BAK.is_file():
            shutil.copy2(JSON_BAK, PHOENIX_JSON)
            JSON_BAK.unlink(missing_ok=True)
        self.active = False
        print("[json] phoenix.json restored", flush=True)


class Runner:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.guard = JsonGuard()
        self.llama_proc: subprocess.Popen | None = None
        self.phoenix_proc: subprocess.Popen | None = None
        self.started_llama = False
        self.run_dir = Path(args.run_dir) if args.run_dir else None

    def cleanup(self, stop_llama: bool = False) -> None:
        self.stop_phoenix()
        self.guard.restore()
        if stop_llama and self.started_llama:
            self.stop_llama()

    def stop_phoenix(self) -> None:
        proc = self.phoenix_proc
        self.phoenix_proc = None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                kill_pid(proc.pid)
        time.sleep(1)

    def stop_llama(self) -> None:
        proc = self.llama_proc
        self.llama_proc = None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                kill_pid(proc.pid)

    def start_llama(self, log: Path, threads: int) -> None:
        port = int(self.args.llama_port)
        if tcp_open("127.0.0.1", port):
            pid = listen_pid(port) or 0
            cmd = win_cmd(pid)
            if our_llama_cmd(cmd) and not _llama_flags_match(cmd, 1, threads):
                print(
                    f"[llama] leftover ours on :{port} — restart "
                    f"-t {threads} --parallel 1 --ctx-size 4096",
                    flush=True,
                )
                kill_pid(pid)
                time.sleep(2)
            elif tcp_open("127.0.0.1", port):
                print(f"[llama] reuse :{port} as-is", flush=True)
                return
        cmd = [
            str(LLAMA_EXE),
            "-m",
            str(LLAMA_MODEL),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--ctx-size",
            "4096",
            "--parallel",
            "1",
            "-t",
            str(threads),
            "-tb",
            str(threads),
        ]
        print("[llama] start " + " ".join(cmd), flush=True)
        kw: dict = {
            "cwd": str(PHOENIX),
            "stdout": log.open("w", encoding="utf-8"),
            "stderr": subprocess.STDOUT,
        }
        if os.name == "nt":
            kw["creationflags"] = CREATE_NO_WINDOW
        self.llama_proc = subprocess.Popen(cmd, **kw)
        self.started_llama = True
        deadline = time.time() + self.args.llama_wait_sec
        while time.time() < deadline:
            if self.llama_proc.poll() is not None:
                raise RuntimeError(
                    f"llama-server exited {self.llama_proc.returncode}; see {log}"
                )
            if tcp_open("127.0.0.1", port):
                print(
                    f"[llama] TCP :{port} up (not /health) -t {threads} parallel=1 ctx=4096",
                    flush=True,
                )
                return
            time.sleep(2)
        raise TimeoutError(f"llama :{port} not up; see {log}")

    def phoenix_env(self, disable_gnn: bool) -> dict[str, str]:
        env = os.environ.copy()
        env.update(
            {
                "AI_AUTH_ENABLED": "false",
                "AI_HTTP_LOG": "true",
                "AI_LOG_MODE": "info",
                "AI_BASE_DIR": str(PHOENIX / "runtime_store"),
                "AI_GATEWAY_HOST": "127.0.0.1",
                "CONTROLLER_PORT": str(self.args.phoenix_port),
                "AI_COUNT": "1",
                "AI_GROUP_COUNT": "1",
                "AI_SINGLE_PROC": "true",
                "AI_FRONTEND_ENABLED": "false",
                "AI_TRANSFORMER_MODE": "llamacpp",
                "AI_INFERENCE_ENABLED": "true",
                "AI_USING_OLLAMA": "false",
                "AI_LLAMACPP_BASE_URL": f"http://127.0.0.1:{self.args.llama_port}",
                "AI_LLAMACPP_TIMEOUT_MS": "5400000",
                "AI_TINYLLAMA_ENABLED": "false",
                "AI_ENABLE_COGNITION_AUTONOMY": "true",
                "AI_AGI_ENABLED": "true",
                "AI_MISSION_ENABLED": "true",
                "AI_DISABLE_GNN_MODULE": "true" if disable_gnn else "false",
            }
        )
        return env

    def start_phoenix(self, log: Path, disable_gnn: bool) -> None:
        self.stop_phoenix()
        log.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            str(PHOENIX_EXE),
            "--transformer-mode=llamacpp",
            f"--llamacpp-base-url=http://127.0.0.1:{self.args.llama_port}",
            "--llamacpp-timeout-ms=5400000",
            "--gateway-host=127.0.0.1",
            f"--port={self.args.phoenix_port}",
            "--frontend-enabled=false",
            "--http-log=true",
            "--using-ollama=false",
            f"--disable-gnn-module={'true' if disable_gnn else 'false'}",
        ]
        print("[phoenix] start " + " ".join(cmd), flush=True)
        kw: dict = {
            "cwd": str(PHOENIX),
            "env": self.phoenix_env(disable_gnn),
            "stdout": log.open("w", encoding="utf-8"),
            "stderr": subprocess.STDOUT,
        }
        if os.name == "nt":
            kw["creationflags"] = CREATE_NO_WINDOW
        self.phoenix_proc = subprocess.Popen(cmd, **kw)
        base = f"http://127.0.0.1:{self.args.phoenix_port}"
        deadline = time.time() + self.args.phoenix_wait_sec
        while time.time() < deadline:
            if self.phoenix_proc.poll() is not None:
                raise RuntimeError(
                    f"phoenix_main exited {self.phoenix_proc.returncode}; see {log}"
                )
            if log_has(log, "Listening for requests") or phoenix_ready(
                base, self.args.token
            ):
                print("[phoenix] gateway ready (one process, 5080)", flush=True)
                return
            time.sleep(2)
        raise TimeoutError(f"phoenix :{self.args.phoenix_port} not ready; see {log}")

    def assign(self, cond: str, spec: dict, goal: str) -> dict:
        hours = max(1.0, float(self.args.hours_per))
        payload = {
            "id": f"ablation-{cond}",
            "goal": goal,
            "ctxSize": int(self.args.ctx),
            "contextPack": "full_and_summary",
            "maxReplicas": 0,
            "maxReplicaDepth": 0,
            "deadlineSec": int(hours * 3600 + 3600),
        }
        payload.update(spec["assign"])
        return fdr.http_json(
            "POST",
            f"http://127.0.0.1:{self.args.phoenix_port}/api/mission/assign",
            payload,
            token=self.args.token,
            timeout=300.0,
        )

    def _dead_reason(self) -> str | None:
        if self.llama_proc is not None and self.llama_proc.poll() is not None:
            return f"llama-server exited {self.llama_proc.returncode}"
        if self.phoenix_proc is not None and self.phoenix_proc.poll() is not None:
            return f"phoenix_main exited {self.phoenix_proc.returncode}"
        if not tcp_open("127.0.0.1", int(self.args.llama_port)):
            return f"llama TCP :{self.args.llama_port} closed"
        return None

    def watch(self, cond: str, cond_dir: Path) -> dict:
        base = f"http://127.0.0.1:{self.args.phoenix_port}"
        log = cond_dir / "poll.jsonl"
        deadline = time.time() + float(self.args.hours_per) * 3600.0
        snap_every = max(60, int(self.args.poll_min * 60))
        health_every = 30
        last_chars = -1
        stall = 0
        last: dict = {}
        next_snap = 0.0
        stop_ticks = int(self.args.stop_ticks)
        while time.time() < deadline:
            reason = self._dead_reason()
            if reason:
                last = {
                    "t": utc_now(),
                    "event": "crash",
                    "condition": cond,
                    "reason": reason,
                }
                print(f"[{cond}] CRASH {reason}", flush=True)
                fdr.append_jsonl(log, last)
                break
            now = time.time()
            if now >= next_snap:
                snap = fdr.snapshot(base, self.args.token)
                chars = int(snap.get("deliverable_chars") or 0)
                if last_chars >= 0 and chars == last_chars:
                    stall += 1
                else:
                    stall = 0
                last_chars = chars
                snap["event"] = "poll"
                snap["condition"] = cond
                snap["stall_polls"] = stall
                print(
                    f"[{cond}] {snap['t']} ticks={snap.get('tick_count')} "
                    f"deliv={chars} pressure={snap.get('pressure')} stall={stall}",
                    flush=True,
                )
                fdr.append_jsonl(log, snap)
                last = snap
                ticks = snap.get("tick_count")
                if stop_ticks > 0 and isinstance(ticks, int) and ticks >= stop_ticks:
                    print(f"[{cond}] stop-ticks={stop_ticks} reached", flush=True)
                    break
                next_snap = now + snap_every
            remain = deadline - time.time()
            if remain <= 0:
                break
            time.sleep(min(health_every, remain))
        return last

    def finish_condition(self, cond: str, spec: dict, cond_dir: Path, last: dict) -> dict:
        copied = cond_dir / "deliverable.md"
        for cand in (
            cond_dir / "ws" / f"ablation-{cond}" / "deliverable.md",
            Path(spec.get("_ws") or "") / f"ablation-{cond}" / "deliverable.md",
        ):
            if cand.is_file():
                shutil.copy2(cand, copied)
                break
        body = ""
        if copied.is_file():
            body = copied.read_text(encoding="utf-8", errors="replace")
        row = {
            "condition": cond,
            "title": spec["title"],
            "expect": spec["expect"],
            "caveat": spec.get("caveat"),
            "t": utc_now(),
            "last_poll": last,
            "crashed": last.get("event") == "crash",
            "crash_reason": last.get("reason"),
            "deliverable_chars": len(body),
            "deliverable_head": body[:240],
            "deliverable_tail": body[-240:] if body else "",
            "log_tally": tally_log(cond_dir / "phoenix.log"),
            "llama_tally": tally_log(self.run_dir / "llama-server.log")
            if self.run_dir
            else {},
        }
        (cond_dir / "result.json").write_text(
            json.dumps(row, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return row

    def run(self, goal: str) -> int:
        STORE_ROOT.mkdir(parents=True, exist_ok=True)
        if LOCK_FILE.is_file():
            print(f"lock exists: {LOCK_FILE} (delete if stale)", file=sys.stderr)
            return 3
        names = [c.strip() for c in self.args.conditions.split(",") if c.strip()]
        for n in names:
            if n not in CONDITIONS:
                print(f"unknown condition {n}", file=sys.stderr)
                return 2
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.run_dir = self.run_dir or (STORE_ROOT / f"run_{stamp}")
        self.run_dir.mkdir(parents=True, exist_ok=True)
        LOCK_FILE.write_text(str(self.run_dir), encoding="utf-8")

        res = host_resources()
        threads = plan_threads(res["logical"], int(self.args.llama_threads))
        print(
            f"single-process  logical={res['logical']} -t {threads}  "
            f"ram={res['free_mb']}/{res['total_mb']}MB  "
            f"llama --parallel 1 --ctx-size 4096",
            flush=True,
        )
        print(WHY, flush=True)
        (self.run_dir / "manifest.json").write_text(
            json.dumps(
                {
                    "t": utc_now(),
                    "run_dir": str(self.run_dir),
                    "goal_chars": len(goal),
                    "hours_per": self.args.hours_per,
                    "conditions": names,
                    "threads": threads,
                    "parallel_workers": 1,
                    "llama_parallel": 1,
                    "ctx_size": 4096,
                    "resources": res,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

        results: list[dict] = []
        try:
            self.guard.begin()
            self.start_llama(self.run_dir / "llama-server.log", threads)
            for name in names:
                spec = dict(CONDITIONS[name])
                cond_dir = self.run_dir / name
                cond_dir.mkdir(parents=True, exist_ok=True)
                ws_dir = cond_dir / "ws"
                spec["_ws"] = str(ws_dir)
                patches = {
                    "mission.workspaceDir": _phoenix_rel(ws_dir),
                    "mission.experiencePath": _phoenix_rel(cond_dir / "experience.json"),
                    "crossContextMemory.path": _phoenix_rel(cond_dir / "ccm.json"),
                    "main.inference.llamaCppBaseUrl": (
                        f"http://127.0.0.1:{self.args.llama_port}"
                    ),
                    "main.inference.tinyllamaEnabled": False,
                    "main.inference.llamaCppTimeoutMs": 5400000,
                }
                patches.update(spec["json"])
                print(f"\n===== {name}: {spec['title']} =====", flush=True)
                self.guard.apply(patches)
                self.start_phoenix(cond_dir / "phoenix.log", spec["disable_gnn_module"])
                ar = self.assign(name, spec, goal)
                mid = ((ar.get("result") or {}).get("mission") or {}).get("id", "?")
                print(f"[{name}] assigned {mid} ok={ar.get('ok', True)}", flush=True)
                fdr.append_jsonl(
                    cond_dir / "events.jsonl",
                    {"t": utc_now(), "event": "assign", "resp": ar},
                )
                if ar.get("ok") is False:
                    results.append({"condition": name, "error": ar})
                    self.stop_phoenix()
                    continue
                lr = fdr.start_loop(
                    f"http://127.0.0.1:{self.args.phoenix_port}",
                    self.args.token,
                )
                fdr.append_jsonl(
                    cond_dir / "events.jsonl",
                    {"t": utc_now(), "event": "start_loop", "resp": lr},
                )
                last = self.watch(name, cond_dir)
                try:
                    fdr.http_json(
                        "POST",
                        f"http://127.0.0.1:{self.args.phoenix_port}/api/cognition/autonomy/loop",
                        {"action": "stop"},
                        token=self.args.token,
                        timeout=8.0,
                    )
                except Exception:
                    pass
                self.stop_phoenix()
                results.append(self.finish_condition(name, spec, cond_dir, last))
                if last.get("event") == "crash":
                    print(
                        f"[{name}] stop remaining conditions after crash: {last.get('reason')}",
                        flush=True,
                    )
                    break
            write_summary(self.run_dir, results)
        finally:
            self.cleanup(stop_llama=bool(self.args.stop_llama))
            LOCK_FILE.unlink(missing_ok=True)
        print(f"done. summary={self.run_dir / 'summary.txt'}", flush=True)
        return 0


def write_summary(run_dir: Path, results: list[dict]) -> None:
    (run_dir / "results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    lines = [
        "host ablation summary (single llama + single phoenix; not a PASS)",
        f"run_dir={run_dir}",
        f"t={utc_now()}",
        "",
    ]
    for r in results:
        last = r.get("last_poll") or {}
        tally = r.get("log_tally") or {}
        lines.append(f"## {r.get('condition')}")
        lines.append(f"title: {r.get('title')}")
        if r.get("crashed"):
            lines.append(f"CRASH: {r.get('crash_reason')}")
        if r.get("error"):
            lines.append(f"ERROR: {r['error']}")
        lines.append(
            f"ticks={last.get('tick_count')} deliv={r.get('deliverable_chars')} "
            f"pressure={last.get('pressure')}"
        )
        lines.append(
            f"log: file-edit={tally.get('file-edit')} llm-error={tally.get('llm-error')}"
        )
        head = (r.get("deliverable_head") or "").replace("\n", " ")
        lines.append(f"head: {head[:200]}")
        lines.append("")
    text = "\n".join(lines) + "\n"
    (run_dir / "summary.txt").write_text(text, encoding="utf-8")
    print(text, flush=True)


def latest_run() -> Path | None:
    if not STORE_ROOT.is_dir():
        return None
    runs = sorted(
        [p for p in STORE_ROOT.iterdir() if p.is_dir() and p.name.startswith("run_")],
        key=lambda p: p.name,
    )
    return runs[-1] if runs else None


def cmd_check() -> int:
    JsonGuard().restore_leftover()
    print(WHY)
    ok = True
    res = host_resources()
    threads = plan_threads(res["logical"], 0)
    print(
        f"CPU logical={res['logical']} -> llama -t {threads} -tb {threads}  "
        f"RAM {res['free_mb']}/{res['total_mb']}MB"
    )
    print("workers=1  llama --parallel 1 --ctx-size 4096")
    llama_up = tcp_open("127.0.0.1", 8082)
    if llama_up:
        pid = listen_pid(8082)
        cmd = win_cmd(pid or 0)
        print(f"llama :8082 pid={pid} ours={our_llama_cmd(cmd)}")
        print(f"  cmd={cmd}")
        if our_llama_cmd(cmd) and not _llama_flags_match(cmd, 1, threads):
            print(f"  --run will restart leftover llama to -t {threads} --parallel 1")
    for label, path in (
        ("phoenix_main", PHOENIX_EXE),
        ("llama-server", LLAMA_EXE),
        ("8B GGUF", LLAMA_MODEL),
        ("goal", DEFAULT_GOAL),
        ("phoenix.json", PHOENIX_JSON),
    ):
        if path.is_file():
            print(f"OK   {label}: {path.stat().st_size} bytes")
        else:
            print(f"MISS {label}: {path}")
            ok = False
    print(
        f"TCP 5080={'open' if tcp_open('127.0.0.1', 5080) else 'closed'}  "
        f"8082={'open' if llama_up else 'closed'}"
    )
    print("runnable:", ", ".join(CONDITIONS))
    return 0 if ok else 2


def cmd_summarize(run_dir: Path | None) -> int:
    d = run_dir or latest_run()
    if d is None or not d.is_dir():
        print("no run dir", file=sys.stderr)
        return 2
    rp = d / "results.json"
    if rp.is_file():
        write_summary(d, json.loads(rp.read_text(encoding="utf-8")))
        return 0
    results = []
    for name in CONDITIONS:
        p = d / name / "result.json"
        if p.is_file():
            results.append(json.loads(p.read_text(encoding="utf-8")))
    if not results:
        print(f"no results in {d}", file=sys.stderr)
        return 2
    write_summary(d, results)
    return 0


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--why", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--summarize", action="store_true")
    ap.add_argument("--hours-per", type=float, default=2.0)
    ap.add_argument("--poll-min", type=float, default=20.0)
    ap.add_argument("--stop-ticks", type=int, default=0)
    ap.add_argument(
        "--conditions",
        default="baseline,no_grounding,no_gnn,no_pressure",
    )
    ap.add_argument("--goal-file", default=str(DEFAULT_GOAL))
    ap.add_argument("--token", default="local-rdk-debug")
    ap.add_argument("--ctx", type=int, default=4096)
    ap.add_argument("--phoenix-port", type=int, default=5080)
    ap.add_argument("--llama-port", type=int, default=8082)
    ap.add_argument("--llama-threads", type=int, default=0, help="0=auto logical-2")
    ap.add_argument(
        "--max-workers",
        type=int,
        default=1,
        help="ignored; always 1 phoenix + 1 llama",
    )
    ap.add_argument("--llama-wait-sec", type=int, default=900)
    ap.add_argument("--phoenix-wait-sec", type=int, default=600)
    ap.add_argument("--run-dir", default="")
    ap.add_argument("--stop-llama", action="store_true")
    args = ap.parse_args()
    if not any([args.check, args.why, args.list, args.summarize, args.run]):
        args.run = True
    if int(args.max_workers) > 1:
        print(
            f"[plan] --max-workers {args.max_workers} ignored; "
            "single phoenix + single llama only",
            flush=True,
        )
    return args


def main() -> int:
    args = parse_args()
    if args.why:
        print(WHY)
        if not (args.check or args.run or args.list or args.summarize):
            return 0
    if args.list:
        for k, v in CONDITIONS.items():
            print(f"{k}: {v['title']}")
        if not (args.check or args.run or args.summarize):
            return 0
    if args.check and not args.run:
        return cmd_check()
    if args.check:
        cmd_check()
    if args.summarize and not args.run:
        return cmd_summarize(Path(args.run_dir) if args.run_dir else None)
    goal_path = Path(args.goal_file)
    if not goal_path.is_file():
        print(f"missing goal: {goal_path}", file=sys.stderr)
        return 2
    goal = goal_path.read_text(encoding="utf-8").strip()
    runner = Runner(args)

    def _sig(_signum, _frame):
        print("\n[signal] stop phoenix, restore json", flush=True)
        runner.cleanup(stop_llama=bool(args.stop_llama))
        LOCK_FILE.unlink(missing_ok=True)
        raise SystemExit(130)

    signal.signal(signal.SIGINT, _sig)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _sig)
    return runner.run(goal)


if __name__ == "__main__":
    raise SystemExit(main())
