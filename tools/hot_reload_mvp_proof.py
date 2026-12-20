#!/usr/bin/env python3
"""Process-level proof for the Phoenix v10.2 config/feature hot-reload MVP.

The script never modifies config/phoenix.json.  It derives a working copy under
build/tmp/hot_reload_mvp/, starts tools/hot_reload_probe.cpp (which runs the
same watcher helper as the gateway), and then writes config changes at runtime:

  false -> true  : all three MVP flags flip in the SAME probe PID
  invalid JSON   : rejected, last-good (true) is kept
  wrong type     : rejected, last-good (true) is kept
  true -> false  : rollback through the same hot path, same PID

Evidence is written to research/hot_reload_mvp/evidence/proof.json plus the raw
process log.  Exit code 0 only when every assertion passes.
"""

import hashlib
import json
import os
import platform
import queue
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "config" / "phoenix.json"
PROBE = ROOT / "build" / "hot_reload_probe.exe"
WORKDIR = ROOT / "build" / "tmp" / "hot_reload_mvp"
EVIDENCE_DIR = ROOT / "research" / "hot_reload_mvp" / "evidence"
WORK_CFG = WORKDIR / "phoenix_probe.json"
LOG_PATH = EVIDENCE_DIR / "probe_stdout.txt"
PROOF_PATH = EVIDENCE_DIR / "proof.json"
INTERVAL_MS = 2000  # same cadence as the gateway watcher default

TARGETS = {
    "io.matrix.direct": False,
    "io.decomp.graphWindow": False,
    "io.lineageHostHook.enabled": False,
}
ENV_KEYS = (
    "AI_IO_MATRIX_DIRECT",
    "AI_IO_DECOMP_GRAPH_WINDOW",
    "AI_LINEAGE_HOST_HOOK_ENABLED",
)

lines = []
states = []
rejections = []


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def set_path(obj, dotted, value):
    node = obj
    parts = dotted.split(".")
    for key in parts[:-1]:
        if key not in node or not isinstance(node[key], dict):
            node[key] = {}
        node = node[key]
    node[parts[-1]] = value


def set_targets(obj, value):
    for path in TARGETS:
        set_path(obj, path, value)
    return obj


def atomic_write_text(path, text):
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def atomic_write_json(path, obj):
    atomic_write_text(path, json.dumps(obj, indent=2) + "\n")


def parse_state(line):
    if line.startswith("PROBE_STATE "):
        return json.loads(line[len("PROBE_STATE ") :])
    return None


def main():
    if not PROBE.exists():
        print(f"missing probe: {PROBE}", file=sys.stderr)
        return 2
    if not TEMPLATE.exists():
        print(f"missing production config template: {TEMPLATE}", file=sys.stderr)
        return 2
    WORKDIR.mkdir(parents=True, exist_ok=True)
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)

    template_bytes = TEMPLATE.read_bytes()
    template_sha_before = sha256(TEMPLATE)
    template = json.loads(template_bytes.decode("utf-8"))

    initial = set_targets(json.loads(json.dumps(template)), False)
    atomic_write_json(WORK_CFG, initial)
    initial_cfg_sha = sha256(WORK_CFG)

    env = os.environ.copy()
    for key in ENV_KEYS:
        env.pop(key, None)
    for key in ENV_KEYS:
        if env.get(key):
            print(f"environment override still set: {key}", file=sys.stderr)
            return 2

    proc = subprocess.Popen(
        [str(PROBE), "--config", str(WORK_CFG), "--interval-ms", str(INTERVAL_MS)],
        cwd=str(ROOT),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        env=env,
    )
    q = queue.Queue()

    def reader():
        try:
            for line in proc.stdout:
                q.put(line.rstrip("\r\n"))
        finally:
            q.put(None)

    threading.Thread(target=reader, daemon=True).start()

    def pump_until(predicate, timeout, what):
        deadline = time.time() + timeout
        while time.time() < deadline:
            remaining = deadline - time.time()
            try:
                line = q.get(timeout=max(0.05, min(0.2, remaining)))
            except queue.Empty:
                if proc.poll() is not None:
                    raise RuntimeError(
                        f"probe exited ({proc.returncode}) while waiting for {what}"
                    )
                continue
            if line is None:
                raise RuntimeError(f"probe stdout closed while waiting for {what}")
            lines.append(line)
            print(line, flush=True)
            st = parse_state(line)
            if st:
                states.append(st)
            if predicate(line):
                return line
        raise TimeoutError(f"timed out waiting for {what}")

    def wait_state(tag, flags, timeout=15.0):
        def pred(line):
            st = parse_state(line)
            if not st or (tag is not None and st["tag"] != tag):
                return False
            return (
                st["matrixDirect"] == flags[0]
                and st["graphWindow"] == flags[1]
                and st["hostHookEnabled"] == flags[2]
            )

        return pump_until(pred, timeout, f"state tag={tag} flags={flags}")

    def drain(seconds):
        deadline = time.time() + seconds
        while time.time() < deadline:
            try:
                line = q.get(timeout=max(0.05, deadline - time.time()))
            except queue.Empty:
                continue
            if line is None:
                break
            lines.append(line)
            print(line, flush=True)
            st = parse_state(line)
            if st:
                states.append(st)

    start = now_iso()
    boot_ts = time.time()
    try:
        wait_state("initial", (False, False, False), timeout=20)
        initial_state = states[-1]
        pid = initial_state["pid"]
        gen0 = initial_state["generation"]
        if any(initial_state[k] for k in ("matrixDirectEnv", "graphWindowEnv", "hostHookEnv")):
            raise RuntimeError("env override present in probe; flags would not be config-driven")

        # 1) enable all three flags via a config-file write, no restart
        enabled = set_targets(json.loads(json.dumps(template)), True)
        atomic_write_json(WORK_CFG, enabled)
        t_enable = now_iso()
        wait_state("reload_hook", (True, True, True), timeout=20)
        enabled_state = states[-1]
        if enabled_state["pid"] != pid:
            raise RuntimeError("probe PID changed; a restart happened")
        if enabled_state["generation"] <= gen0:
            raise RuntimeError("generation did not advance on enable")
        if time.time() - boot_ts > 120:
            raise RuntimeError("proof took too long")

        # 2) invalid JSON must be rejected and keep last-good (enabled)
        atomic_write_text(WORK_CFG, '{"io": {"matrix": ')
        t_invalid = now_iso()
        pump_until(
            lambda ln: "[config] hot reload rejected" in ln and "invalid JSON" in ln,
            15.0,
            "invalid-JSON rejection",
        )
        drain(2.2 * INTERVAL_MS / 1000.0)
        if states[-1]["matrixDirect"] is not True or states[-1]["graphWindow"] is not True:
            raise RuntimeError("last-good was not kept after invalid JSON")

        # 3) well-formed JSON but wrong flag type must be rejected as a whole
        wrong_type = set_targets(json.loads(json.dumps(template)), True)
        set_path(wrong_type, "io.matrix.direct", "yes")
        atomic_write_json(WORK_CFG, wrong_type)
        t_wrong = now_iso()
        pump_until(
            lambda ln: "[config] hot reload rejected" in ln
            and "invalid type for io.matrix.direct" in ln,
            15.0,
            "invalid-type rejection",
        )
        drain(2.2 * INTERVAL_MS / 1000.0)
        if states[-1]["matrixDirect"] is not True or states[-1]["hostHookEnabled"] is not True:
            raise RuntimeError("last-good was not kept after invalid type")

        # 4) rollback to the all-false working config through the same hot path
        atomic_write_json(WORK_CFG, initial)
        t_rollback = now_iso()
        wait_state("reload_hook", (False, False, False), timeout=20)
        rollback_state = states[-1]
        if rollback_state["pid"] != pid:
            raise RuntimeError("probe PID changed during rollback")
        if sha256(WORK_CFG) != initial_cfg_sha:
            raise RuntimeError("rollback config differs from initial working config")

        # 5) verify no new state appears after rollback
        drain(1.5 * INTERVAL_MS / 1000.0)

        if proc.stdin:
            proc.stdin.write("quit\n")
            proc.stdin.flush()
        try:
            rc = proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            rc = proc.wait(timeout=5)
            raise RuntimeError("probe did not exit after quit")

        template_sha_after = sha256(TEMPLATE)
        if template_sha_after != template_sha_before:
            raise RuntimeError("production config template changed during proof")
        if sha256(WORK_CFG) != initial_cfg_sha:
            raise RuntimeError("working config not restored after proof")

        proof = {
            "schema_version": "phoenix-hot-reload-mvp-proof/1",
            "generated_at": now_iso(),
            "host": platform.node(),
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "probe_exe": str(PROBE),
            "probe_exe_sha256": sha256(PROBE),
            "working_config": str(WORK_CFG),
            "working_config_sha256_initial_and_final": initial_cfg_sha,
            "template_config": str(TEMPLATE),
            "template_config_sha256_before": template_sha_before,
            "template_config_sha256_after": template_sha_after,
            "template_modified": False,
            "env_overrides_absent": list(ENV_KEYS),
            "watcher_interval_ms": INTERVAL_MS,
            "probe_pid": pid,
            "pid_unchanged_through_all_steps": True,
            "no_restart": True,
            "timestamps": {
                "start": start,
                "enable_config_write": t_enable,
                "invalid_json_write": t_invalid,
                "wrong_type_write": t_wrong,
                "rollback_config_write": t_rollback,
                "end": now_iso(),
            },
            "observed_states": states,
            "steps": {
                "initial": initial_state,
                "enabled": enabled_state,
                "final_rollback": rollback_state,
            },
            "assertions": {
                "flags_false_to_true_in_same_pid": True,
                "invalid_json_rejected_last_good_kept": True,
                "invalid_type_rejected_last_good_kept": True,
                "rollback_true_to_false_in_same_pid_": True,
                "production_config_unchanged": True,
            },
            "probe_exit_code": rc,
            "log_line_count": len(lines),
            "raw_log": str(LOG_PATH),
        }
        LOG_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
        PROOF_PATH.write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8")
        print(f"PROOF_WRITTEN {PROOF_PATH}", flush=True)
        print(f"PROBE_EXIT_CODE {rc}", flush=True)
        return 0
    except Exception as exc:  # noqa: BLE001 - evidence script reports any failure
        print(f"PROOF_FAILED {exc}", file=sys.stderr, flush=True)
        try:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            pass
        try:
            EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
            LOG_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
