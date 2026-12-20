#!/usr/bin/env python3
"""Independent B evaluation for a ShortGoal code-bridge candidate.

This is the missing automatic B hook: it takes a candidate build evidence JSON
produced by run_shortgoal_bridge.py, asks the bridge shim's pinned model
(deepseek-v4.1-flash-1214, the same pin as A/agent) to choose between the
candidate change and the unchanged baseline in a blind, order-controlled
pairwise protocol, and writes `B_EVALUATION` evidence that adopt_elite.py
already knows how to consume.

No production path is read or written.  Provider calls are real HTTP calls to
the configured shim; a provider error is recorded as an error (never as KEEP).
Tests point --shim-url at a local mock server.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = "deepseek-v4.1-flash-1214"
PRODUCTION_ROOT = Path(r"E:\079\v6.0Alixander")


def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8", "replace")).hexdigest()


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8", errors="replace"))


def write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _is_under(p: Path, root: Path) -> bool:
    try:
        Path(p).resolve().relative_to(Path(root).resolve())
        return True
    except Exception:
        return False


def sha256_file(path: Path | None) -> str | None:
    if not path or not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _as_int(value, default=0):
    try:
        return int(value)
    except Exception:
        return default


def health_ok(base_url: str, timeout: float = 2.0) -> bool:
    health = base_url.rstrip("/")
    if health.endswith("/v1"):
        health = health[:-3]
    try:
        with urllib.request.urlopen(health + "/health", timeout=timeout) as r:
            j = json.loads(r.read().decode("utf-8", "replace"))
        return isinstance(j, dict) and j.get("shim") == "shortgoal-bridge"
    except Exception:
        return False


def ensure_shim(base_url: str, root: Path | None, port: int):
    """Return a Popen we started, or None if a shim is already healthy."""
    if health_ok(base_url):
        return None
    if root is None:
        return None
    shim = Path(root) / "harness" / "bridge_shim.py"
    if not shim.is_file():
        return None
    env = dict(os.environ)
    env.setdefault("BRIDGE_ROOT", str(root))
    env.setdefault("BRIDGE_EVIDENCE_DIR", str(Path(root) / "evidence"))
    creation = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.Popen(
            [sys.executable, str(shim), "--port", str(port)],
            cwd=str(root), env=env, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, creationflags=creation)
    except Exception:
        return None
    deadline = time.time() + 20
    while time.time() < deadline:
        if health_ok(base_url):
            return proc
        if proc.poll() is not None:
            return None
        time.sleep(0.3)
    try:
        proc.terminate()
    except Exception:
        pass
    return None


def parse_choice(content: str):
    if not content:
        return None
    try:
        j = json.loads(content)
        c = str(j.get("choice", "")).strip().upper()
        if c in ("A", "B"):
            return c
    except Exception:
        pass
    m = re.search(r'"choice"\s*:\s*"([AB])"', content, re.IGNORECASE)
    if m:
        return m.group(1).upper()
    m = re.search(r'\b(?:choice|answer)\s*[:=]\s*([AB])\b', content, re.IGNORECASE)
    if m:
        return m.group(1).upper()
    return None


def build_messages(goal: str, head: str, option_a: str, option_b: str):
    system = (
        "You are an independent B evaluator for a small code change. "
        "Two anonymous options are shown for the same goal. Choose the option "
        "that better satisfies the goal using only the code evidence given. "
        "Order is randomized; do not assume A or B is preferable. "
        "Reply with JSON only, for example {\"choice\":\"A\"}.")
    user = (
        f"Goal: {goal}\n"
        f"Source head: {head}\n\n"
        f"Option A:\n{option_a}\n\n"
        f"Option B:\n{option_b}\n\n"
        "Which option better satisfies the goal? Reply with JSON only: "
        "{\"choice\":\"A\"} or {\"choice\":\"B\"}.")
    return [{"role": "system", "content": system},
            {"role": "user", "content": user}]


def call_model_with_raw(base_url: str, messages, timeout: float):
    """Return (parsed JSON, full raw response text).

    The raw text is persisted by run_b_eval so an adoption decision can be
    audited against what the shim actually returned, not just the fields we
    happened to parse.
    """
    body = {
        "model": MODEL,
        "messages": messages,
        "max_tokens": 64,
        "temperature": 0.0,
        "stream": False,
    }
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer local"},
        method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
    return json.loads(raw), raw


def call_model(base_url: str, messages, timeout: float):
    return call_model_with_raw(base_url, messages, timeout)[0]


def run_b_eval(build_path: Path, out_path: Path, *, shim_url: str, pairs: int,
               seed: int, timeout: float, run_dir: Path | None,
               shim_log: Path | None, root: Path | None, shim_port: int,
               run_id: str | None = None, workers: int = 4):
    out_path = out_path.resolve()
    build = load_json(build_path)
    if build.get("kind") != "code_bridge_candidate_build":
        raise SystemExit("not code_bridge_candidate_build evidence: " + str(build_path))
    exe = Path(str(build.get("exe", "")))
    workspace = Path(str(build.get("workspace", "")))
    if not os.environ.get("BRIDGE_ALLOW_PRODUCTION") == "1":
        if _is_under(exe, PRODUCTION_ROOT) or (str(build.get("workspace")) and
                                                _is_under(workspace, PRODUCTION_ROOT)):
            raise SystemExit("refusing production path in B evidence: " + str(build_path))
        if root is not None and _is_under(Path(root), PRODUCTION_ROOT):
            raise SystemExit("refusing production root: " + str(root))
        if _is_under(out_path, PRODUCTION_ROOT):
            raise SystemExit("refusing production output path: " + str(out_path))

    if not run_id:
        run_id = str(build.get("run_id") or out_path.parent.name)

    # Fail closed BEFORE spending provider calls if the candidate evidence is
    # internally inconsistent.  These reasons are exported in the B result and
    # are also rechecked by adopt_elite.py.
    preflight = []
    if not build.get("ok") or _as_int(build.get("rc", 1), 1) != 0:
        preflight.append("BUILD_NOT_OK")
    if not exe.is_file():
        preflight.append("BUILD_EXE_MISSING")
    elif build.get("exe_sha256") != sha256_file(exe):
        preflight.append("BUILD_EXE_HASH_MISMATCH")
    if build.get("run_id") and str(build.get("run_id")) != str(run_id):
        preflight.append("BUILD_RUN_ID_MISMATCH")

    goal = str(build.get("goal", ""))
    head = str(build.get("source_head", ""))
    patch_path = Path(str(build.get("edit_patch") or ""))
    patch = ""
    if patch_path.is_file():
        patch = patch_path.read_text(encoding="utf-8", errors="replace")
    if not patch.strip():
        preflight.append("CANDIDATE_PATCH_MISSING")
    candidate_text = (
        "Candidate change (full build passed; exe sha256 "
        f"{build.get('exe_sha256')}):\n" + (patch[:6000] or "(no patch text available)"))
    baseline_text = "Baseline: no change; keep the current code unchanged."

    started = time.strftime("%Y-%m-%dT%H:%M:%S")
    rng = random.Random(seed)
    # Balanced order control: equal candidate-first and baseline-first pairs.
    orders = ["candidate_first"] * (pairs // 2) + \
             ["baseline_first"] * (pairs - pairs // 2)
    rng.shuffle(orders)

    lock_path = (run_dir / "a_agent.lock") if run_dir else None
    a_lock_before = bool(lock_path and lock_path.exists())
    log_path = shim_log
    log_lines_before = None
    if log_path and log_path.is_file():
        log_lines_before = len(log_path.read_text(encoding="utf-8", errors="replace").splitlines())

    records = []
    raw_records = []
    provider_errors = 0
    model_violations = 0
    valid = 0
    candidate_wins = 0
    workers = max(1, min(int(workers or 1), max(1, pairs)))
    started_shim = ensure_shim(shim_url, root, shim_port)

    def run_pair(i, order):
        if order == "candidate_first":
            option_a, option_b = candidate_text, baseline_text
            cand_pos = "A"
        else:
            option_a, option_b = baseline_text, candidate_text
            cand_pos = "B"
        msgs = build_messages(goal, head, option_a, option_b)
        prompt_sha = sha256_text(json.dumps(msgs, ensure_ascii=False))
        rec = {"pair": i + 1, "order": order, "candidate_position": cand_pos,
               "prompt_sha256": prompt_sha, "ok": False}
        raw_rec = {"pair": i + 1, "order": order, "candidate_position": cand_pos,
                   "endpoint": shim_url.rstrip("/") + "/chat/completions",
                   "model_requested": MODEL, "prompt_sha256": prompt_sha,
                   "raw_response": None}
        provider_error = model_violation = valid_pair = candidate_win = False
        try:
            resp, raw = call_model_with_raw(shim_url, msgs, timeout)
            raw_rec["raw_response"] = raw
            ch0 = (resp.get("choices") or [{}])[0]
            content = str((ch0.get("message") or {}).get("content") or "")
            model = str(resp.get("model") or "")
            rec["response_model"] = model
            rec["response_content"] = content[:500]
            if model != MODEL:
                model_violation = True
                rec["error"] = "model_violation"
            else:
                choice = parse_choice(content)
                rec["choice"] = choice
                if choice is None:
                    rec["error"] = "unparseable_choice"
                else:
                    rec["ok"] = True
                    valid_pair = True
                    candidate_win = (choice == cand_pos)
                    rec["candidate_win"] = candidate_win
        except Exception as exc:  # provider/network/timeout failure is evidence
            provider_error = True
            rec["error"] = f"{type(exc).__name__}: {exc}"
            raw_rec["error"] = rec["error"]
        return rec, raw_rec, provider_error, model_violation, valid_pair, candidate_win

    try:
        if preflight:
            raw_records.append({"pair": 0, "phase": "preflight",
                                "error": "preflight rejected before provider calls",
                                "preflight_reasons": preflight})
        else:
            # The pairs are independent blind samples.  Running them in
            # parallel keeps the same balanced order protocol and evidence
            # shape while removing N-1 provider round-trip latencies.  The
            # shim call log is checked only after every worker has joined, so
            # the no-A-calls-during-B invariant is unchanged.
            if workers == 1:
                pair_results = [run_pair(i, order)
                                for i, order in enumerate(orders)]
            else:
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    pair_results = list(pool.map(
                        lambda item: run_pair(*item), enumerate(orders)))
            for rec, raw_rec, provider_error, model_violation, valid_pair, \
                    candidate_win in pair_results:
                if provider_error:
                    provider_errors += 1
                if model_violation:
                    model_violations += 1
                if valid_pair:
                    valid += 1
                if candidate_win:
                    candidate_wins += 1
                records.append(rec)
                raw_records.append(raw_rec)
    finally:
        if started_shim is not None:
            try:
                started_shim.terminate()
                started_shim.wait(timeout=5)
            except Exception:
                try:
                    started_shim.kill()
                except Exception:
                    pass

    a_lock_after = bool(lock_path and lock_path.exists())
    log_observed = bool(log_path and log_path.is_file())
    log_lines_after = None
    log_delta = None
    log_delta_ok = False
    if log_observed:
        log_lines_after = len(log_path.read_text(encoding="utf-8", errors="replace").splitlines())
        if log_lines_before is None:
            log_delta = log_lines_after
        else:
            log_delta = log_lines_after - log_lines_before
        # Every shim call during the B window must be one of our B calls, and
        # the call log must actually have been observed with exactly one line
        # per B pair.  A missing/unwritable/partial log is NOT treated as
        # "no A calls".
        log_delta_ok = (log_delta == pairs)

    no_a_calls = (not a_lock_before) and (not a_lock_after) and log_observed and log_delta_ok
    no_provider_error = provider_errors == 0
    no_model_violation = model_violations == 0
    passed = bool(
        not preflight
        and pairs >= 4 and valid >= pairs and valid >= 4
        and no_provider_error and no_model_violation and no_a_calls
        and candidate_wins * 2 > valid)
    verdict = "KEEP" if passed else "REJECT"

    pairs_evidence = out_path.parent / (out_path.stem + "_pairs.jsonl")
    raw_evidence = out_path.parent / (out_path.stem + "_raw.jsonl")
    pairs_evidence.parent.mkdir(parents=True, exist_ok=True)
    with pairs_evidence.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    with raw_evidence.open("w", encoding="utf-8") as fh:
        for rec in raw_records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    evidence_files = [str(pairs_evidence), str(raw_evidence)]
    evidence_manifest = [{
        "path": str(p),
        "sha256": sha256_file(p),
        "bytes": p.stat().st_size,
    } for p in (pairs_evidence, raw_evidence)]

    result = {
        "kind": "B_EVALUATION",
        "evaluated": started,
        "finished": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "run_id": str(run_id),
        "build_evidence_sha256": sha256_file(build_path),
        "model": MODEL,
        "model_pin": MODEL,
        "shim_url": shim_url,
        "goal": goal,
        "target_pairs": pairs,
        "pair_workers": workers,
        "valid_pairs": valid,
        "candidate_wins": candidate_wins,
        "baseline_wins": valid - candidate_wins,
        "order_control": len(set(orders)) > 1,
        "no_a_calls_during_b": no_a_calls,
        "a_agent_lock_absent": (not a_lock_before) and (not a_lock_after),
        "shim_log_observed": log_observed,
        "shim_log_delta": log_delta,
        "no_provider_error": no_provider_error,
        "provider_errors": provider_errors,
        "no_model_violation": no_model_violation,
        "model_violations": model_violations,
        "preflight_reasons": preflight,
        "passed": passed,
        "verdict": verdict,
        "candidate_build_sha256": build.get("exe_sha256"),
        "evidence_files": evidence_files,
        "evidence_manifest": evidence_manifest,
        "pairs": records,
        "production_merge": False,
    }
    write_json(out_path, result)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--root", default=str(ROOT))
    # Default to a lane-private port so a healthy shim owned by another
    # tree (e.g. production on 8097) is not silently reused.  --shim-url is
    # derived from --shim-port unless explicitly provided.
    ap.add_argument("--shim-url", default="")
    ap.add_argument("--shim-port", type=int, default=8197)
    ap.add_argument("--pairs", type=int, default=4)
    ap.add_argument("--workers", type=int, default=4,
                    help="max independent B pairs in flight (1 = serial)")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--run-dir", default="")
    ap.add_argument("--run-id", default="")
    ap.add_argument("--shim-log", default="")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    run_dir = Path(a.run_dir).resolve() if a.run_dir else out.parent
    root = Path(a.root).resolve() if a.root else None
    if not os.environ.get("BRIDGE_ALLOW_PRODUCTION") == "1":
        for p in (out, run_dir):
            if _is_under(p, PRODUCTION_ROOT):
                raise SystemExit("refusing production path: " + str(p))
        if root is not None and _is_under(root, PRODUCTION_ROOT):
            raise SystemExit("refusing production root: " + str(root))
    shim_url = a.shim_url or os.environ.get("BRIDGE_SHIM_URL") or \
        f"http://127.0.0.1:{a.shim_port}/v1"
    if a.shim_log:
        shim_log = Path(a.shim_log)
    else:
        # bridge_shim.py writes to $BRIDGE_EVIDENCE_DIR/shim_calls.jsonl
        # (root/evidence by default), not into the run dir.
        ev = os.environ.get("BRIDGE_EVIDENCE_DIR")
        shim_log = (Path(ev) if ev else (root / "evidence")) / "shim_calls.jsonl"
    seed = a.seed if a.seed is not None else int(time.time_ns() % (2 ** 31))
    res = run_b_eval(
        Path(a.build), out, shim_url=shim_url, pairs=a.pairs, seed=seed,
        timeout=a.timeout, run_dir=run_dir,
        shim_log=shim_log, root=root, shim_port=a.shim_port,
        run_id=a.run_id or None, workers=a.workers)
    print(json.dumps({k: res[k] for k in (
        "kind", "run_id", "model", "target_pairs", "valid_pairs", "candidate_wins",
        "order_control", "no_a_calls_during_b", "no_provider_error",
        "no_model_violation", "passed", "verdict")}, ensure_ascii=False),
        flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
