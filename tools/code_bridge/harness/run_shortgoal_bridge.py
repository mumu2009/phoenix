#!/usr/bin/env python3
"""One ShortGoal end-to-end: real edit in the full copy -> real build -> evidence.

This is the MVP bridge runner.  After a successful build it automatically runs
the B evaluator (tools/b_eval.py) through the bridge shim and records the
B_EVALUATION path in bridge_result.json; adopt_elite.py makes the actual
adoption decision from build + B evidence.  Nothing is merged into production.

All paths default relative to this lane's bridge root (the parent of harness/),
so tests and isolated copies never touch production or another lane.
"""
from __future__ import annotations

import argparse
import atexit
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# This file lives at <bridge_root>/harness/run_shortgoal_bridge.py.  The lane
# root is two levels above <bridge_root>.
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WS = ROOT.parents[1]
PRODUCTION_ROOT = Path(r"E:\079\v6.0Alixander")


def _is_under(p: Path, root: Path) -> bool:
    try:
        Path(p).resolve().relative_to(Path(root).resolve())
        return True
    except Exception:
        return False


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def git(ws: Path, *args):
    p = subprocess.run(["git", "-C", str(ws), *args], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=180)
    return p.returncode, p.stdout, p.stderr


def stop_shim(proc, fh):
    if proc is not None:
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    if fh is not None:
        try:
            fh.close()
        except Exception:
            pass


def git_reads(ws: Path, *commands):
    """Run independent read-only git queries concurrently, preserving order."""
    with ThreadPoolExecutor(max_workers=len(commands)) as pool:
        futures = [pool.submit(git, ws, *cmd) for cmd in commands]
        return [f.result() for f in futures]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--goal", required=True)
    ap.add_argument("--workspace", default=str(DEFAULT_WS))
    ap.add_argument("--root", default=str(ROOT))
    # Process isolation: 4 below-normal compile jobs by default (build_candidate
    # also enforces below-normal priority).
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--incremental", action="store_true",
                    help="use build_candidate incremental mode instead of --full")
    ap.add_argument("--build-timeout", type=int, default=5400)
    ap.add_argument("--shim-port", type=int, default=8197)
    ap.add_argument("--run-dir", default="")
    ap.add_argument("--build-only", action="store_true")
    ap.add_argument("--reuse-agent-run", default="",
                    help="reuse an existing run's agent/edit evidence and only rebuild")
    ap.add_argument("--skip-b", action="store_true",
                    help="do not run the automatic B evaluation after the build")
    ap.add_argument("--b-pairs", type=int, default=4)
    ap.add_argument("--b-workers", type=int, default=4,
                    help="max independent B pairs in flight (1 = serial)")
    ap.add_argument("--b-seed", type=int, default=None)
    a = ap.parse_args()
    # Cooperative B perf window: do not start an agent/build while another
    # line's performance window is active.  Defer; never kill/suspend it.
    if os.environ.get("BRIDGE_IGNORE_PERF_WINDOW") != "1":
        try:
            from perf_window_lock import status as perf_status, defer_message
            if perf_status().get("active"):
                print(defer_message(), flush=True)
                return 75
        except Exception as exc:
            print(f"perf-window check unavailable: {exc}", flush=True)
    root = Path(a.root).resolve()
    ws = Path(a.workspace).resolve()
    if not os.environ.get("BRIDGE_ALLOW_PRODUCTION") == "1":
        if _is_under(ws, PRODUCTION_ROOT) or _is_under(root, PRODUCTION_ROOT):
            raise SystemExit(
                "refusing production path: workspace={0} root={1} "
                "(set BRIDGE_ALLOW_PRODUCTION=1 only for an explicit production run)"
                .format(ws, root))
    run_dir = Path(a.run_dir).resolve() if a.run_dir else (root / "runs" / (
        "shortgoal_" + time.strftime("%Y%m%d_%H%M%S") + "_pid" + str(os.getpid())))
    if run_dir.exists() and any(run_dir.iterdir()):
        raise SystemExit(
            "refusing to overwrite existing run artifacts: {0} (archive it or pass a new --run-dir)"
            .format(run_dir))
    run_dir.mkdir(parents=True, exist_ok=True)
    # The agent prompt carries a TASK BRIEF.  It must be generated for THIS
    # goal; the shared static brief is stale after the supervisor advances and
    # previously contradicted the active ShortGoal, making the agent search for
    # two different tasks.  Keep a per-run brief next to the run evidence.
    brief = run_dir / "shortgoal_bridge_brief.md"
    brief.write_text(
        "# ShortGoal bridge brief (current run)\n\n"
        f"**ShortGoal:** {a.goal}\n\n"
        "This is the current supervisor SELF-MOD shortGoal list entry. The "
        "workspace is a full physical copy of Phoenix. Apply a real edit for "
        "this ShortGoal. The TASK BRIEF is this same ShortGoal; it is not a "
        "second task. Do not claim a B result.\n",
        encoding="utf-8",
    )
    evidence = root / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    if not ws.is_dir():
        raise SystemExit(f"workspace missing: {ws}")
    if not (ws / "replica_trace.hpp").is_file():
        raise SystemExit("workspace does not look like a Phoenix full copy")

    (_, head, _), (_, before_status, _), (_, before_diff, _) = git_reads(
        ws, ("rev-parse", "HEAD"), ("status", "--porcelain"),
        ("diff", "--name-only"))
    before_files = {ln.strip() for ln in before_diff.splitlines() if ln.strip()}
    shim_started = shim_fh = None
    result = {
        "kind": "shortgoal_code_bridge_mvp",
        "run_id": run_dir.name,
        "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "goal": a.goal,
        "workspace": str(ws),
        "head": head.strip(),
        "workspace_status_before": before_status,
        "workspace_files_already_modified_before_run": sorted(before_files),
        "run_dir": str(run_dir),
        "no_a_side_gates": True,
        "no_a_side_budgets": True,
        "no_8b": True,
        "no_production_restart": True,
        "no_production_merge": True,
    }

    if a.reuse_agent_run:
        prev_dir = Path(a.reuse_agent_run)
        prev = json.loads((prev_dir / "bridge_result.json").read_text(encoding="utf-8"))
        result["agent"] = prev.get("agent", {})
        result["agent"]["reused_from"] = str(prev_dir)
        result["edit"] = prev.get("edit", {})
        result["edit"]["reused_from"] = str(prev_dir)
        if not result["edit"].get("has_real_edit"):
            raise SystemExit("reuse-agent-run has no real edit")
    elif not a.build_only:
        shim_url = f"http://127.0.0.1:{a.shim_port}/v1"
        shim_started = None
        shim_fh = None
        shim_log = run_dir / "shim_stdout.log"
        health = None
        try:
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{a.shim_port}/health", timeout=3) as r:
                health = json.loads(r.read().decode("utf-8", "replace"))
        except Exception:
            health = None
        if not (isinstance(health, dict) and health.get("shim") == "shortgoal-bridge"):
            shim_env = dict(os.environ)
            shim_env["BRIDGE_ROOT"] = str(root)
            shim_env["BRIDGE_EVIDENCE_DIR"] = str(evidence)
            shim_fh = shim_log.open("w", encoding="utf-8", errors="replace")
            shim_started = subprocess.Popen(
                [sys.executable, str(root / "harness" / "bridge_shim.py"),
                 "--port", str(a.shim_port)],
                cwd=str(root), env=shim_env, stdout=shim_fh,
                stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            # Keep this shim alive through the build and the automatic B hook:
            # restarting the same shim for B costs a cold Python start + health
            # poll for no isolation benefit (no A call is in flight after the
            # agent exits, and the build runs in between).  atexit is a safety
            # net for early returns/exceptions; the normal path stops it after
            # B evidence is written.
            atexit.register(stop_shim, shim_started, shim_fh)
            for _ in range(60):
                time.sleep(0.5)
                try:
                    with urllib.request.urlopen(
                            f"http://127.0.0.1:{a.shim_port}/health", timeout=2) as r:
                        h = json.loads(r.read().decode("utf-8", "replace"))
                    if h.get("shim") == "shortgoal-bridge":
                        health = h
                        break
                except Exception:
                    pass
            if not (isinstance(health, dict) and health.get("shim") == "shortgoal-bridge"):
                try:
                    shim_started.terminate()
                except Exception:
                    pass
                if shim_fh:
                    shim_fh.close()
                raise SystemExit("bridge shim failed to become healthy on "
                                 f"127.0.0.1:{a.shim_port}")
        result["shim"] = {
            "url": shim_url,
            "port": a.shim_port,
            "mode": "started-by-runner" if shim_started else "already-running",
            "pid": shim_started.pid if shim_started else None,
            "log": str(shim_log) if shim_started else None,
        }
        env = dict(os.environ)
        env.update({
            "BRIDGE_ROOT": str(root),
            "BRIDGE_WORKSPACE": str(ws),
            "BRIDGE_RUN_DIR": str(run_dir),
            "BRIDGE_GOAL": a.goal,
            "BRIDGE_BRIEF": str(run_dir / "shortgoal_bridge_brief.md"),
            "BRIDGE_SHIM_URL": shim_url,
            "BRIDGE_SHIM_KEY": "local",
        })
        agent = root / "harness" / "shortgoal_agent.py"
        log = run_dir / "agent_stdout.log"
        t0 = time.time()
        a_lock = run_dir / "a_agent.lock"
        a_lock.write_text(json.dumps({"pid": os.getpid(), "started": time.time()}),
                          encoding="utf-8")
        try:
            with log.open("w", encoding="utf-8", errors="replace") as fh:
                p = subprocess.run([sys.executable, str(agent)], cwd=str(root),
                                   env=env, stdout=fh, stderr=subprocess.STDOUT,
                                   timeout=5400)
        finally:
            try:
                a_lock.unlink()
            except OSError:
                pass
        result["agent"] = {
            "cmd": [sys.executable, str(agent)],
            "rc": p.returncode,
            "wall_s": round(time.time() - t0, 1),
            "stdout_log": str(log),
            "final_json": str(run_dir / "a1_final.json"),
            "steps_jsonl": str(run_dir / "a1_steps.jsonl"),
            "usage_jsonl": str(run_dir / "a1_usage.jsonl"),
        }
        if (run_dir / "a1_final.json").exists():
            result["agent"]["final"] = json.loads(
                (run_dir / "a1_final.json").read_text(encoding="utf-8"))

        (_, after_status, _), (_, after_diff_names, _) = git_reads(
            ws, ("status", "--porcelain"), ("diff", "--name-only"))
        after_files = {ln.strip() for ln in after_diff_names.splitlines() if ln.strip()}
        # A file may already be dirty from an earlier bridge run.  The agent's
        # successful edit records, not the changed-file set, are authoritative
        # for deciding whether THIS run produced code output.
        recorded_edits = []
        try:
            fin = (result.get("agent") or {}).get("final") or {}
            recorded_edits = [str(e.get("path")) for e in (fin.get("edits") or [])
                              if isinstance(e, dict) and e.get("path")]
        except Exception:
            recorded_edits = []
        agent_files = sorted(set(after_files - before_files) | set(recorded_edits))
        patch = run_dir / "agent_edit.patch"
        if agent_files:
            (_, diff, _), (_, numstat, _) = git_reads(
                ws, ("diff", "--", *agent_files),
                ("diff", "--numstat", "--", *agent_files))
        else:
            diff = numstat = ""
        patch.write_text(diff, encoding="utf-8")
        added = deleted = 0
        for line in numstat.splitlines():
            parts = line.split("\t")
            if len(parts) == 3:
                try:
                    added += int(parts[0])
                    deleted += int(parts[1])
                except ValueError:
                    pass
        result["edit"] = {
            "files": agent_files,
            "n_files": len(agent_files),
            "added": added,
            "deleted": deleted,
            "patch": str(patch),
            "recorded_edit_paths": sorted(set(recorded_edits)),
            "files_already_dirty_before_run": sorted(
                set(agent_files) & before_files),
            "workspace_status_after": after_status,
            "has_real_edit": bool(recorded_edits) or bool(agent_files and diff.strip()),
        }
        if not result["edit"]["has_real_edit"]:
            result["status"] = "no_code_edit"
            result["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            (run_dir / "bridge_result.json").write_text(
                json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            stop_shim(shim_started, shim_fh)
            print(json.dumps(result, ensure_ascii=False), flush=True)
            return 0
    else:
        _, after_diff_names, _ = git(ws, "diff", "--name-only")
        after_files = {ln.strip() for ln in after_diff_names.splitlines() if ln.strip()}
        agent_files = sorted(after_files - before_files)
        result["edit"] = {"files": agent_files, "n_files": len(agent_files),
                          "has_real_edit": bool(agent_files),
                          "note": "build-only; edit evidence was captured earlier"}

    # Build evidence: replay the full list from compile_sources.txt, not a subset.
    build_log = run_dir / "build.log"
    cmd = [sys.executable, str(root / "harness" / "build_candidate.py"),
           "--tree", str(ws), "--jobs", str(a.jobs)]
    if not a.incremental:
        cmd.append("--full")
    t0 = time.time()
    with build_log.open("w", encoding="utf-8", errors="replace") as fh:
        p = subprocess.run(cmd, cwd=str(ws), stdout=fh,
                           stderr=subprocess.STDOUT, timeout=a.build_timeout)
    exe = ws / "phoenix_main.exe"
    build = {
        "cmd": cmd, "rc": p.returncode, "wall_s": round(time.time() - t0, 1),
        "ok": p.returncode == 0 and exe.is_file(),
        "log": str(build_log), "exe": str(exe),
        "exe_bytes": exe.stat().st_size if exe.is_file() else None,
        "exe_sha256": sha256(exe) if exe.is_file() else None,
        "completed": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    result["build"] = build
    result["status"] = "edit_and_build_ok" if build["ok"] else "build_failed"
    result["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    build_evidence = None
    if build["ok"]:
        build_evidence = run_dir / "candidate_build.json"
        build_evidence.write_text(
            json.dumps({"kind": "code_bridge_candidate_build", **build,
                        "run_id": run_dir.name,
                        "goal": a.goal, "workspace": str(ws),
                        "edit_patch": result["edit"].get("patch"),
                        "source_head": head.strip()}, indent=2,
                       ensure_ascii=False) + "\n", encoding="utf-8")
        result["build_evidence"] = str(build_evidence)

    # Automatic B hook: after a real build, run the independent B evaluator
    # (blind pairwise, pinned model through the bridge shim).  Its evidence
    # path is recorded so adopt_elite.py can decide KEEP/REJECT without a human
    # flag.  A missing/failed B run leaves B_EVIDENCE_NOT_RUN / provider error
    # in the gate - it never turns into an adoption.
    if build_evidence and not a.skip_b:
        b_out = run_dir / "b_evaluation.json"
        b_log = run_dir / "b_eval.log"
        b_cmd = [sys.executable, str(root / "tools" / "b_eval.py"),
                 "--build", str(build_evidence), "--out", str(b_out),
                 "--root", str(root), "--shim-port", str(a.shim_port),
                 "--shim-url", f"http://127.0.0.1:{a.shim_port}/v1",
                 "--run-dir", str(run_dir), "--run-id", run_dir.name,
                 "--pairs", str(a.b_pairs), "--workers", str(a.b_workers)]
        if a.b_seed is not None:
            b_cmd += ["--seed", str(a.b_seed)]
        try:
            with b_log.open("w", encoding="utf-8", errors="replace") as fh:
                bp = subprocess.run(b_cmd, cwd=str(root), stdout=fh,
                                    stderr=subprocess.STDOUT, timeout=900)
            if b_out.is_file():
                bj = json.loads(b_out.read_text(encoding="utf-8", errors="replace"))
                result["b_evaluation"] = str(b_out)
                result["b"] = {
                    "verdict": bj.get("verdict"), "passed": bool(bj.get("passed")),
                    "valid_pairs": bj.get("valid_pairs"),
                    "target_pairs": bj.get("target_pairs"),
                    "pair_workers": bj.get("pair_workers"),
                    "candidate_wins": bj.get("candidate_wins"),
                    "no_provider_error": bj.get("no_provider_error"),
                    "no_a_calls_during_b": bj.get("no_a_calls_during_b"),
                    "no_model_violation": bj.get("no_model_violation"),
                    "rc": bp.returncode, "log": str(b_log),
                }
            else:
                result["b_evaluation"] = None
                result["b"] = {"error": "b_eval produced no evidence",
                               "rc": bp.returncode, "log": str(b_log)}
        except Exception as exc:
            result["b_evaluation"] = None
            result["b"] = {"error": f"{type(exc).__name__}: {exc}",
                           "log": str(b_log)}
        result["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    (run_dir / "bridge_result.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    # Stable MVP copy for the supervisor's adoptElite reader.
    (evidence / "mvp_shortgoal_result.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if build_evidence:
        (evidence / "mvp_candidate_build.json").write_bytes(
            build_evidence.read_bytes())
    stop_shim(shim_started, shim_fh)
    print(json.dumps({"status": result["status"], "edit": result.get("edit"),
                      "build": build, "run_dir": str(run_dir)}, ensure_ascii=False),
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
