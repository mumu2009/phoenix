#!/usr/bin/env python3
"""Run the 649-config gtest with remote and BPU fallbacks enabled.

Steps:
  1. Start `tools/remote_model_test_server.py` on 127.0.0.1:18080.
  2. Set VISION_REMOTE_URL / SPEECH_REMOTE_URL so `Remote` placements work.
  3. Run `gtest_runner.exe --gtest_filter=DeploymentMatrixEndToEnd.AllConfigsRunAndReport`.
  4. Stop the server and print the summary.

If gtest is not compiled, it runs `compile_gtest.bat` first.
"""

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def find_free_port(start: int = 18080) -> int:
    for port in range(start, start + 50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                continue
        except OSError:
            return port
    raise RuntimeError("no free port found")


def wait_for_server(port: int, timeout: float = 30.0) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError(f"remote test server did not start on port {port}")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--local", action="store_true",
                   help="Force all 649 configs to local ONNX (fast, ~15 min).")
    p.add_argument("--port", type=int, default=18080)
    args = p.parse_args()

    exe = ROOT / "gtest_runner.exe"
    if not exe.is_file():
        print("[full-check] gtest_runner.exe not found; compiling...")
        rc = subprocess.call([str(ROOT / "compile_gtest.bat")], cwd=ROOT)
        if rc != 0:
            print("[full-check] compile_gtest.bat failed")
            return rc

    env = os.environ.copy()
    if args.local:
        env["PHOENIX_TEST_FORCE_LOCAL"] = "1"

    server = None
    port = args.port
    if not args.local:
        port = find_free_port(start=port)
        url = f"http://127.0.0.1:{port}"
        env["VISION_REMOTE_URL"] = url
        env["SPEECH_REMOTE_URL"] = url
        env["PHOENIX_TEST_REMOTE_URL"] = url

        server_cmd = [sys.executable, str(ROOT / "tools" / "remote_model_test_server.py"), "--port", str(port)]
        print(f"[full-check] starting remote test server on {url}")
        server = subprocess.Popen(server_cmd, cwd=ROOT, env=env)
        try:
            wait_for_server(port)
            print(f"[full-check] server ready; running 649-config gtest...")
        except RuntimeError:
            server.kill()
            raise

    gtest_cmd = [str(exe), "--gtest_filter=DeploymentMatrixEndToEnd.AllConfigsRunAndReport"]
    rc = subprocess.call(gtest_cmd, cwd=ROOT, env=env)

    if server is not None:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()

    # Print a concise summary if the report exists.
    summary_path = ROOT / "build" / "deployment_matrix_endtoend_summary.json"
    report_path = ROOT / "build" / "deployment_matrix_endtoend_report.json"
    if summary_path.is_file():
        with open(summary_path, "r", encoding="utf-8") as f:
            print("\n[full-check] summary:", f.read())
    if report_path.is_file():
        with open(report_path, "r", encoding="utf-8") as f:
            report = json.load(f)
        ok = sum(1 for e in report if e.get("end_to_end_ok", False))
        not_ok = [e["config"] for e in report if not e.get("end_to_end_ok", e.get("ready_for_end_to_end", True))]
        print(f"[full-check] end-to-end ok: {ok}/{len(report)}")
        if not_ok:
            print(f"[full-check] failing configs ({len(not_ok)}): {', '.join(not_ok[:20])}{' ...' if len(not_ok) > 20 else ''}")

    return rc


if __name__ == "__main__":
    sys.exit(main())
