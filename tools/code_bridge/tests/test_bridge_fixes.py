#!/usr/bin/env python3
"""Tests for the RSI supervisor/code-bridge fixes.

All paths are temp dirs or the lane's own tools/code_bridge tree; no test reads
or writes production (E:\\079\\v6.0Alixander).  The B-evaluation test starts a
local mock shim on 127.0.0.1 (ephemeral port) and exercises the real HTTP code
path in b_eval.py.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
BRIDGE_ROOT = HERE.parent
LANE_ROOT = BRIDGE_ROOT.parents[1]
sys.path.insert(0, str(BRIDGE_ROOT / "harness"))
sys.path.insert(0, str(BRIDGE_ROOT / "tools"))

import adopt_elite  # noqa: E402
import run_shortgoal_bridge as rsb  # noqa: E402

MODEL = "deepseek-v4.1-flash-1214"
SENTINEL = "CANDIDATE_SENTINEL_XYZ"


class MockShim:
    """Minimal OpenAI-compatible shim with switchable failure modes."""

    def __init__(self, log_path: Path | None = None, delay: float = 0.0):
        self.mode = "keep"       # keep | reject | model_violation | provider_error | extra_log
        self.requests = []
        self.log_path = log_path
        self.delay = delay
        self.active = 0
        self.max_active = 0
        self.lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _json(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path.startswith("/health"):
                    return self._json(200, {"status": "ok", "shim": "shortgoal-bridge"})
                return self._json(404, {"error": "not found"})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n).decode("utf-8", "replace") or "{}")
                with outer.lock:
                    outer.requests.append(body)
                    outer.active += 1
                    outer.max_active = max(outer.max_active, outer.active)
                try:
                    if outer.log_path is not None:
                        outer.log_path.parent.mkdir(parents=True, exist_ok=True)
                        with outer.lock:
                            with outer.log_path.open("a", encoding="utf-8") as fh:
                                fh.write(json.dumps({"path": self.path}) + "\n")
                                if outer.mode == "extra_log":
                                    fh.write(json.dumps({"path": "unexpected-extra"}) + "\n")
                    if outer.delay:
                        time.sleep(outer.delay)
                    if outer.mode == "provider_error":
                        return self._json(500, {"error": "mock provider failure"})
                    prompt = "\n".join(str(m.get("content", "")) for m in body.get("messages", []))
                    a_part = prompt.split("Option A:", 1)[-1].split("Option B:", 1)[0]
                    if outer.mode == "model_violation":
                        model = "some-other-model"
                    else:
                        model = MODEL
                    if outer.mode == "reject":
                        choice = "B" if SENTINEL in a_part else "A"
                    else:
                        choice = "A" if SENTINEL in a_part else "B"
                    content = json.dumps({"choice": choice})
                    return self._json(200, {
                        "id": "mock", "object": "chat.completion", "model": model,
                        "choices": [{"index": 0, "message": {
                            "role": "assistant", "content": content},
                            "finish_reason": "stop"}],
                        "usage": {"prompt_tokens": 10, "completion_tokens": 3,
                                  "total_tokens": 13}})
                finally:
                    with outer.lock:
                        outer.active -= 1

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/v1"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def make_build_fixture(d: Path, workspace: Path | None = None, run_id: str = "run"):
    exe = d / "phoenix_main.exe"
    exe.write_bytes(b"fixture-candidate-binary")
    log = d / "build.log"
    log.write_text("fixture build ok\n", encoding="utf-8")
    patch = d / "agent_edit.patch"
    patch.write_text(
        "diff --git a/replica_trace.hpp b/replica_trace.hpp\n"
        f"+// {SENTINEL} exact lround comment\n", encoding="utf-8")
    build = {
        "kind": "code_bridge_candidate_build",
        "ok": True, "rc": 0, "exe": str(exe),
        "exe_sha256": adopt_elite.sha256(exe), "log": str(log),
        "run_id": run_id,
        "goal": "make the comment exact",
        "workspace": str(workspace or d / "workspace"),
        "edit_patch": str(patch),
        "source_head": "deadbeef",
    }
    bp = d / "candidate_build.json"
    bp.write_text(json.dumps(build), encoding="utf-8")
    return bp, build


def make_b_evidence_fixture(d: Path, build: dict, build_path: Path,
                            run_id: str = "run", verdict: str = "KEEP"):
    """Write internally consistent pair/raw evidence + manifest for gate tests."""
    run_dir = d / "run"
    run_dir.mkdir(exist_ok=True)
    pairs = run_dir / "b_evaluation_pairs.jsonl"
    raw = run_dir / "b_evaluation_raw.jsonl"
    pair_rows, raw_rows = [], []
    win = verdict == "KEEP"
    for i in range(4):
        order = "candidate_first" if i % 2 == 0 else "baseline_first"
        pos = "A" if order == "candidate_first" else "B"
        choice = pos if win else ("B" if pos == "A" else "A")
        content = json.dumps({"choice": choice})
        pair_rows.append({
            "pair": i + 1, "order": order, "candidate_position": pos,
            "ok": True, "choice": choice, "candidate_win": win,
            "response_model": MODEL, "response_content": content,
        })
        raw_rows.append({
            "pair": i + 1, "order": order, "candidate_position": pos,
            "raw_response": json.dumps({
                "model": MODEL,
                "choices": [{"message": {"content": content}}],
            }),
        })
    pairs.write_text("".join(json.dumps(r) + "\n" for r in pair_rows), encoding="utf-8")
    raw.write_text("".join(json.dumps(r) + "\n" for r in raw_rows), encoding="utf-8")
    b = {
        "kind": "B_EVALUATION", "model": MODEL, "model_pin": MODEL,
        "run_id": run_id, "target_pairs": 4, "valid_pairs": 4,
        "candidate_wins": 4 if win else 0,
        "order_control": True, "no_a_calls_during_b": True,
        "shim_log_observed": True, "shim_log_delta": 4,
        "no_provider_error": True, "no_model_violation": True,
        "passed": win, "verdict": verdict,
        "candidate_build_sha256": build["exe_sha256"],
        "build_evidence_sha256": adopt_elite.sha256(build_path),
        "evidence_files": [str(pairs), str(raw)],
        "evidence_manifest": [
            {"path": str(p), "sha256": adopt_elite.sha256(p), "bytes": p.stat().st_size}
            for p in (pairs, raw)
        ],
    }
    bpath = run_dir / "b_evaluation.json"
    bpath.write_text(json.dumps(b), encoding="utf-8")
    return bpath, b


class BridgeFixTests(unittest.TestCase):
    def test_paths_are_lane_relative_not_hardcoded(self):
        self.assertEqual(rsb.ROOT, BRIDGE_ROOT.resolve())
        self.assertEqual(rsb.DEFAULT_WS, LANE_ROOT.resolve())
        self.assertEqual(adopt_elite.ROOT, BRIDGE_ROOT.resolve())
        for rel in ("harness/run_shortgoal_bridge.py", "tools/adopt_elite.py",
                    "harness/bridge_shim.py", "harness/shortgoal_agent.py"):
            text = (BRIDGE_ROOT / rel).read_text(encoding="utf-8", errors="replace")
            self.assertNotIn(r"E:\phx_rsi_code_bridge_20261220", text, rel)

    def test_runner_refuses_to_overwrite_existing_run_dir(self):
        with tempfile.TemporaryDirectory(prefix="bridge_test_") as td:
            d = Path(td)
            ws = d / "ws"
            ws.mkdir()
            (ws / "replica_trace.hpp").write_text("// fixture\n", encoding="utf-8")
            root = d / "bridge"
            root.mkdir()
            run_dir = d / "run_existing"
            run_dir.mkdir()
            sentinel = run_dir / "bridge_result.json"
            sentinel.write_text('{"old": true}\n', encoding="utf-8")
            p = subprocess.run(
                [sys.executable, str(BRIDGE_ROOT / "harness" / "run_shortgoal_bridge.py"),
                 "--goal", "x", "--workspace", str(ws), "--root", str(root),
                 "--run-dir", str(run_dir), "--skip-b"],
                capture_output=True, text=True, timeout=60)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("refusing to overwrite existing run artifacts", p.stderr)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), '{"old": true}\n')

    def test_runner_refuses_production_workspace(self):
        with tempfile.TemporaryDirectory(prefix="bridge_test_") as td:
            d = Path(td)
            root = d / "bridge"
            root.mkdir()
            p = subprocess.run(
                [sys.executable, str(BRIDGE_ROOT / "harness" / "run_shortgoal_bridge.py"),
                 "--goal", "x", "--workspace", r"E:\079\v6.0Alixander\phoenix",
                 "--root", str(root), "--run-dir", str(d / "run_new"), "--skip-b"],
                capture_output=True, text=True, timeout=60)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("refusing production path", p.stderr)

    def test_adopt_elite_requires_b_and_accepts_keep(self):
        with tempfile.TemporaryDirectory(prefix="adopt_test_") as td:
            d = Path(td)
            bp, build = make_build_fixture(d)
            no_b = adopt_elite.evaluate(bp, None)
            self.assertFalse(no_b["adopted"])
            self.assertIn("B_EVIDENCE_NOT_RUN", no_b["reasons"])
            bpath, _ = make_b_evidence_fixture(d, build, bp)
            keep = adopt_elite.evaluate(bp, bpath)
            self.assertTrue(keep["adopted"], keep)
            self.assertEqual(keep["status"], "adopted_for_merge_review")
            # a build evidence whose workspace is production must never adopt
            prod_build = dict(build, workspace=r"E:\079\v6.0Alixander\phoenix")
            pp = d / "prod_build.json"
            pp.write_text(json.dumps(prod_build), encoding="utf-8")
            prod_bpath, _ = make_b_evidence_fixture(d, prod_build, pp, run_id="run")
            prod = adopt_elite.evaluate(pp, prod_bpath)
            self.assertFalse(prod["adopted"])
            self.assertIn("BUILD_WORKSPACE_IS_PRODUCTION_PATH", prod["reasons"])

    def _run_b_eval(self, shim: MockShim, d: Path, *, lock: bool = False,
                    pairs: int = 4, seed: int = 7, observe_log: bool = True):
        # b_eval now requires an observed shim call log (fail closed on an
        # unobservable/missing log).  Point the mock shim at root/evidence.
        shim.log_path = (d / "evidence" / "shim_calls.jsonl") if observe_log else None
        bp, build = make_build_fixture(d)
        run_dir = d / "run"
        run_dir.mkdir(exist_ok=True)
        if lock:
            (run_dir / "a_agent.lock").write_text('{"pid":1}', encoding="utf-8")
        out = run_dir / "b_evaluation.json"
        p = subprocess.run(
            [sys.executable, str(BRIDGE_ROOT / "tools" / "b_eval.py"),
             "--build", str(bp), "--out", str(out), "--root", str(d),
             "--shim-url", shim.url, "--run-dir", str(run_dir),
             "--pairs", str(pairs), "--seed", str(seed), "--timeout", "20"],
            capture_output=True, text=True, timeout=90)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return json.loads(out.read_text(encoding="utf-8")), bp

    def test_b_eval_keep_end_to_end_then_adopt(self):
        shim = MockShim()
        try:
            with tempfile.TemporaryDirectory(prefix="b_eval_test_") as td:
                d = Path(td)
                res, bp = self._run_b_eval(shim, d)
                self.assertEqual(res["kind"], "B_EVALUATION")
                self.assertEqual(res["model"], MODEL)
                self.assertEqual(res["model_pin"], MODEL)
                self.assertEqual(res["target_pairs"], 4)
                self.assertEqual(res["valid_pairs"], 4)
                self.assertEqual(res["candidate_wins"], 4)
                self.assertTrue(res["order_control"])
                self.assertTrue(res["no_a_calls_during_b"])
                self.assertTrue(res["no_provider_error"])
                self.assertTrue(res["no_model_violation"])
                self.assertTrue(res["passed"])
                self.assertEqual(res["verdict"], "KEEP")
                self.assertTrue(Path(res["evidence_files"][0]).is_file())
                self.assertEqual(len(shim.requests), 4)
                bpath = d / "run" / "b_evaluation.json"
                dec = adopt_elite.evaluate(bp, bpath)
                self.assertTrue(dec["adopted"], dec)
                self.assertEqual(dec["reasons"], [])
        finally:
            shim.close()

    def test_b_eval_runs_blind_pairs_concurrently(self):
        """Independent B pairs overlap, but evidence stays ordered and gated."""
        shim = MockShim(delay=0.25)
        try:
            with tempfile.TemporaryDirectory(prefix="b_eval_parallel_") as td:
                d = Path(td)
                res, bp = self._run_b_eval(shim, d)
                self.assertEqual(res["verdict"], "KEEP")
                self.assertEqual(res["pair_workers"], 4)
                self.assertEqual(len(shim.requests), 4)
                self.assertGreaterEqual(shim.max_active, 2)
                pair_rows = [json.loads(line) for line in
                             Path(res["evidence_files"][0]).read_text(
                                 encoding="utf-8").splitlines()]
                self.assertEqual([r["pair"] for r in pair_rows], [1, 2, 3, 4])
                self.assertEqual({r["order"] for r in pair_rows},
                                 {"candidate_first", "baseline_first"})
                self.assertEqual(
                    sum(r["candidate_position"] == "A" for r in pair_rows), 2)
                dec = adopt_elite.evaluate(bp, d / "run" / "b_evaluation.json")
                self.assertTrue(dec["adopted"], dec)
        finally:
            shim.close()

    def test_b_eval_rejects_on_lock_model_violation_and_provider_error(self):
        shim = MockShim()
        try:
            with tempfile.TemporaryDirectory(prefix="b_eval_test_") as td:
                d = Path(td)
                # A-agent lock still present -> no_a_calls_during_b false.
                res, bp = self._run_b_eval(shim, d, lock=True)
                self.assertFalse(res["no_a_calls_during_b"])
                self.assertFalse(res["passed"])
                self.assertEqual(res["verdict"], "REJECT")
                self.assertFalse(adopt_elite.evaluate(
                    bp, d / "run" / "b_evaluation.json")["adopted"])

            shim.mode = "model_violation"
            with tempfile.TemporaryDirectory(prefix="b_eval_test_") as td:
                d = Path(td)
                res, bp = self._run_b_eval(shim, d)
                self.assertFalse(res["no_model_violation"])
                self.assertFalse(res["passed"])
                self.assertEqual(res["verdict"], "REJECT")

            shim.mode = "provider_error"
            with tempfile.TemporaryDirectory(prefix="b_eval_test_") as td:
                d = Path(td)
                res, bp = self._run_b_eval(shim, d)
                self.assertFalse(res["no_provider_error"])
                self.assertEqual(res["valid_pairs"], 0)
                self.assertFalse(res["passed"])
                self.assertEqual(res["verdict"], "REJECT")
        finally:
            shim.close()

    def test_runner_auto_b_hook_writes_b_evidence(self):
        """build-only run with a stub compiler: runner must auto-run B and
        record b_evaluation.json (real b_eval.py against the local mock shim)."""
        import shutil
        shim = MockShim()
        try:
            with tempfile.TemporaryDirectory(prefix="runner_b_test_") as td:
                d = Path(td)
                ws = d / "ws"
                ws.mkdir()
                (ws / "replica_trace.hpp").write_text("// fixture\n", encoding="utf-8")
                root = d / "bridge"
                (root / "harness").mkdir(parents=True)
                (root / "tools").mkdir(parents=True)
                log_path = root / "evidence" / "shim_calls.jsonl"
                log_path.parent.mkdir(parents=True)
                log_path.write_text("", encoding="utf-8")
                shim.log_path = log_path
                # stub compiler: emits a candidate binary and exits 0
                (root / "harness" / "build_candidate.py").write_text(
                    "import sys, pathlib\n"
                    "tree = pathlib.Path(sys.argv[sys.argv.index('--tree') + 1])\n"
                    "(tree / 'phoenix_main.exe').write_bytes(b'stub-exe')\n"
                    "print('BUILD OK stub')\n", encoding="utf-8")
                shutil.copy2(BRIDGE_ROOT / "tools" / "b_eval.py",
                             root / "tools" / "b_eval.py")
                # reuse an earlier agent run's edit evidence (real A run happens
                # before this test) so the candidate patch is available to B.
                patch = d / "agent_edit.patch"
                patch.write_text(
                    "diff --git a/replica_trace.hpp b/replica_trace.hpp\n"
                    f"+// {SENTINEL} exact lround comment\n", encoding="utf-8")
                prev = d / "prev_run"
                prev.mkdir()
                (prev / "bridge_result.json").write_text(json.dumps({
                    "agent": {"final": {"edits": [{"path": "replica_trace.hpp"}]}},
                    "edit": {"has_real_edit": True, "patch": str(patch)},
                }), encoding="utf-8")
                run_dir = d / "run"
                p = subprocess.run(
                    [sys.executable, str(BRIDGE_ROOT / "harness" / "run_shortgoal_bridge.py"),
                     "--goal", "make the comment exact", "--workspace", str(ws),
                     "--root", str(root), "--run-dir", str(run_dir),
                     "--reuse-agent-run", str(prev), "--b-seed", "7",
                     "--shim-port", str(shim.port)],
                    capture_output=True, text=True, timeout=120)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                br = json.loads((run_dir / "bridge_result.json").read_text(encoding="utf-8"))
                self.assertEqual(br["status"], "edit_and_build_ok")
                self.assertTrue(br.get("b_evaluation"), br.get("b"))
                b = json.loads(Path(br["b_evaluation"]).read_text(encoding="utf-8"))
                self.assertEqual(b["kind"], "B_EVALUATION")
                self.assertEqual(b["verdict"], "KEEP")
                self.assertEqual(b["candidate_build_sha256"], br["build"]["exe_sha256"])
                self.assertEqual(b["run_id"], "run")
                self.assertEqual(b["build_evidence_sha256"],
                                 adopt_elite.sha256(run_dir / "candidate_build.json"))
                self.assertTrue(b["evidence_files"])
                self.assertEqual(len(b["evidence_manifest"]), 2)
                raw = [Path(p) for p in b["evidence_files"] if p.endswith("_raw.jsonl")][0]
                self.assertTrue(raw.is_file())
                raw_rows = [json.loads(x) for x in raw.read_text(encoding="utf-8").splitlines()]
                self.assertEqual(len(raw_rows), 4)
                self.assertTrue(all(r["raw_response"] for r in raw_rows))
                self.assertTrue(br["b"]["passed"])
                dec = adopt_elite.evaluate(run_dir / "candidate_build.json",
                                           Path(br["b_evaluation"]))
                self.assertTrue(dec["adopted"], dec)
        finally:
            shim.close()

    def test_runner_keeps_owned_shim_alive_for_auto_b(self):
        """One runner-owned shim serves A and B; B must not cold-start another."""
        import shutil
        with tempfile.TemporaryDirectory(prefix="runner_shim_reuse_") as td:
            d = Path(td)
            ws = d / "ws"
            ws.mkdir()
            (ws / "replica_trace.hpp").write_text("// fixture\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=ws, check=True)
            subprocess.run(["git", "add", "replica_trace.hpp"], cwd=ws, check=True)
            subprocess.run(
                ["git", "-c", "user.email=test@example.invalid",
                 "-c", "user.name=test", "commit", "-qm", "init"],
                cwd=ws, check=True)
            root = d / "bridge"
            (root / "harness").mkdir(parents=True)
            (root / "tools").mkdir()
            shutil.copy2(BRIDGE_ROOT / "tools" / "b_eval.py",
                         root / "tools" / "b_eval.py")
            (root / "harness" / "shortgoal_agent.py").write_text(
                "import json, os\n"
                "from pathlib import Path\n"
                "ws = Path(os.environ['BRIDGE_WORKSPACE'])\n"
                "run = Path(os.environ['BRIDGE_RUN_DIR'])\n"
                "p = ws / 'replica_trace.hpp'\n"
                "p.write_text(p.read_text() + "
                "'// CANDIDATE_SENTINEL_XYZ\\n')\n"
                "(run / 'a1_final.json').write_text("
                "json.dumps({'edits': [{'path': 'replica_trace.hpp'}]}))\n",
                encoding="utf-8")
            (root / "harness" / "build_candidate.py").write_text(
                "import sys, pathlib\n"
                "tree = pathlib.Path(sys.argv[sys.argv.index('--tree') + 1])\n"
                "(tree / 'phoenix_main.exe').write_bytes(b'stub-exe')\n"
                "print('BUILD OK stub')\n", encoding="utf-8")
            (root / "harness" / "bridge_shim.py").write_text(
                "import argparse, json, os, threading\n"
                "from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer\n"
                "from pathlib import Path\n"
                "ap = argparse.ArgumentParser(); ap.add_argument('--port', type=int)\n"
                "a = ap.parse_args()\n"
                "ev = Path(os.environ['BRIDGE_EVIDENCE_DIR']); ev.mkdir(parents=True, exist_ok=True)\n"
                "with (ev / 'shim_starts.txt').open('a', encoding='utf-8') as fh:\n"
                "    fh.write(str(os.getpid()) + '\\n')\n"
                "log = ev / 'shim_calls.jsonl'; lock = threading.Lock()\n"
                "class H(BaseHTTPRequestHandler):\n"
                "    protocol_version = 'HTTP/1.1'\n"
                "    def log_message(self, *a): pass\n"
                "    def _json(self, obj):\n"
                "        b = json.dumps(obj).encode(); self.send_response(200)\n"
                "        self.send_header('Content-Type', 'application/json')\n"
                "        self.send_header('Content-Length', str(len(b)))\n"
                "        self.end_headers(); self.wfile.write(b)\n"
                "    def do_GET(self):\n"
                "        self._json({'status': 'ok', 'shim': 'shortgoal-bridge'})\n"
                "    def do_POST(self):\n"
                "        n = int(self.headers.get('Content-Length') or 0)\n"
                "        body = json.loads(self.rfile.read(n) or b'{}')\n"
                "        with lock:\n"
                "            with log.open('a', encoding='utf-8') as fh:\n"
                "                fh.write(json.dumps({'path': self.path}) + '\\n')\n"
                "        prompt = '\\n'.join(str(m.get('content', '')) for m in body.get('messages', []))\n"
                "        a_part = prompt.split('Option A:', 1)[-1].split('Option B:', 1)[0]\n"
                "        choice = 'A' if 'CANDIDATE_SENTINEL_XYZ' in a_part else 'B'\n"
                "        self._json({'model': 'deepseek-v4.1-flash-1214', 'choices': [\n"
                "            {'message': {'content': json.dumps({'choice': choice})}}]})\n"
                "ThreadingHTTPServer(('127.0.0.1', a.port), H).serve_forever()\n",
                encoding="utf-8")
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            sock.close()
            run_dir = d / "run"
            p = subprocess.run(
                [sys.executable, str(BRIDGE_ROOT / "harness" / "run_shortgoal_bridge.py"),
                 "--goal", "make the comment exact", "--workspace", str(ws),
                 "--root", str(root), "--run-dir", str(run_dir),
                 "--shim-port", str(port), "--b-seed", "7"],
                capture_output=True, text=True, timeout=120)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            starts = (root / "evidence" / "shim_starts.txt").read_text(
                encoding="utf-8").splitlines()
            self.assertEqual(len(starts), 1, starts)
            br = json.loads((run_dir / "bridge_result.json").read_text(encoding="utf-8"))
            self.assertEqual(br["shim"]["mode"], "started-by-runner")
            self.assertEqual(br["b"]["verdict"], "KEEP", br.get("b"))
            self.assertEqual(br["b"]["pair_workers"], 4)

    def test_b_eval_derives_url_from_shim_port_and_checks_shim_log(self):
        """Regression: --shim-port must drive the HTTP URL, and the shim call
        log under <root>/evidence/shim_calls.jsonl must be observed (D1/D2)."""
        with tempfile.TemporaryDirectory(prefix="b_eval_d1_") as td:
            d = Path(td)
            root = d / "bridge"
            log_path = root / "evidence" / "shim_calls.jsonl"
            log_path.parent.mkdir(parents=True)
            log_path.write_text("", encoding="utf-8")
            shim = MockShim(log_path=log_path)
            try:
                bp, _ = make_build_fixture(d)
                out = d / "run" / "b_evaluation.json"
                env = {k: v for k, v in os.environ.items()
                       if k != "BRIDGE_SHIM_URL"}
                # no --shim-url: URL must be derived from --shim-port
                p = subprocess.run(
                    [sys.executable, str(BRIDGE_ROOT / "tools" / "b_eval.py"),
                     "--build", str(bp), "--out", str(out), "--root", str(root),
                     "--shim-port", str(shim.port), "--run-dir", str(out.parent),
                     "--pairs", "4", "--seed", "7", "--timeout", "20"],
                    capture_output=True, text=True, timeout=90, env=env)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                res = json.loads(out.read_text(encoding="utf-8"))
                self.assertEqual(res["shim_url"], f"http://127.0.0.1:{shim.port}/v1")
                self.assertEqual(res["verdict"], "KEEP")
                self.assertTrue(res["no_a_calls_during_b"])

                # unexpected extra shim calls during B must be detected
                shim.mode = "extra_log"
                out2 = d / "run2" / "b_evaluation.json"
                p = subprocess.run(
                    [sys.executable, str(BRIDGE_ROOT / "tools" / "b_eval.py"),
                     "--build", str(bp), "--out", str(out2), "--root", str(root),
                     "--shim-port", str(shim.port), "--run-dir", str(out2.parent),
                     "--pairs", "4", "--seed", "7", "--timeout", "20"],
                    capture_output=True, text=True, timeout=90, env=env)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                res2 = json.loads(out2.read_text(encoding="utf-8"))
                self.assertFalse(res2["no_a_calls_during_b"])
                self.assertEqual(res2["verdict"], "REJECT")
            finally:
                shim.close()

    def test_b_eval_reject_verdict_is_not_adopted(self):
        shim = MockShim()
        shim.mode = "reject"
        try:
            with tempfile.TemporaryDirectory(prefix="b_eval_test_") as td:
                d = Path(td)
                res, bp = self._run_b_eval(shim, d)
                self.assertTrue(res["no_provider_error"])
                self.assertTrue(res["no_a_calls_during_b"])
                self.assertEqual(res["candidate_wins"], 0)
                self.assertFalse(res["passed"])
                self.assertEqual(res["verdict"], "REJECT")
                dec = adopt_elite.evaluate(bp, d / "run" / "b_evaluation.json")
                self.assertFalse(dec["adopted"])
                self.assertIn("B_NOT_KEEP", dec["reasons"])
        finally:
            shim.close()


    def test_adopt_rejects_stale_or_tampered_b_evidence(self):
        with tempfile.TemporaryDirectory(prefix="adopt_stale_") as td:
            base = Path(td)
            for case in ("stale_run_id", "missing_raw", "tampered_pairs",
                         "unobserved_log"):
                d = base / case
                d.mkdir()
                bp, build = make_build_fixture(d)
                bpath, b = make_b_evidence_fixture(d, build, bp)
                if case == "stale_run_id":
                    b["run_id"] = "tr-old-run"
                    reasons = ["B_RUN_ID_MISMATCH"]
                    bpath.write_text(json.dumps(b), encoding="utf-8")
                elif case == "unobserved_log":
                    b["shim_log_observed"] = False
                    b["shim_log_delta"] = 0
                    reasons = ["B_SHIM_LOG_NOT_OBSERVED", "B_SHIM_LOG_COUNT_MISMATCH"]
                    bpath.write_text(json.dumps(b), encoding="utf-8")
                elif case == "missing_raw":
                    Path(b["evidence_files"][1]).unlink()
                    reasons = ["B_EVIDENCE_FILE_MISSING"]
                else:
                    pairs = Path(b["evidence_files"][0])
                    pairs.write_text(pairs.read_text(encoding="utf-8") + '{"pair":99}\n',
                                     encoding="utf-8")
                    reasons = ["B_EVIDENCE_HASH_MISMATCH"]
                dec = adopt_elite.evaluate(bp, bpath)
                self.assertFalse(dec["adopted"], (case, dec))
                for reason in reasons:
                    self.assertIn(reason, dec["reasons"], (case, dec["reasons"]))

    def test_b_eval_missing_patch_fails_closed_with_raw_preflight(self):
        shim = MockShim()
        try:
            with tempfile.TemporaryDirectory(prefix="b_preflight_") as td:
                d = Path(td)
                shim.log_path = d / "evidence" / "shim_calls.jsonl"
                bp, build = make_build_fixture(d)
                build["edit_patch"] = str(d / "missing.patch")
                bp.write_text(json.dumps(build), encoding="utf-8")
                out = d / "run" / "b_evaluation.json"
                p = subprocess.run(
                    [sys.executable, str(BRIDGE_ROOT / "tools" / "b_eval.py"),
                     "--build", str(bp), "--out", str(out), "--root", str(d),
                     "--shim-url", shim.url, "--run-dir", str(out.parent),
                     "--pairs", "4", "--seed", "7", "--timeout", "20"],
                    capture_output=True, text=True, timeout=90)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                res = json.loads(out.read_text(encoding="utf-8"))
                self.assertEqual(res["valid_pairs"], 0)
                self.assertFalse(res["passed"])
                self.assertEqual(res["verdict"], "REJECT")
                self.assertIn("CANDIDATE_PATCH_MISSING", res["preflight_reasons"])
                self.assertEqual(len(shim.requests), 0)
                raw = Path(res["evidence_files"][1])
                self.assertTrue(raw.is_file())
                first = json.loads(raw.read_text(encoding="utf-8").splitlines()[0])
                self.assertIn("CANDIDATE_PATCH_MISSING", first["preflight_reasons"])
                self.assertFalse(adopt_elite.evaluate(bp, out)["adopted"])
        finally:
            shim.close()

    def test_b_eval_missing_shim_log_is_not_treated_as_no_a_calls(self):
        shim = MockShim()
        try:
            with tempfile.TemporaryDirectory(prefix="b_log_missing_") as td:
                res, _ = self._run_b_eval(shim, Path(td), observe_log=False)
                self.assertFalse(res["shim_log_observed"])
                self.assertFalse(res["no_a_calls_during_b"])
                self.assertEqual(res["verdict"], "REJECT")
                self.assertFalse(res["passed"])
        finally:
            shim.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
