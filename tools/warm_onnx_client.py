#!/usr/bin/env python3
"""Warm ONNX client - the ServerClient seam adapter.

`WarmOnnxClient.run()` returns the same dict shape as the shipped one-shot
`phoenix::io::runLocalOnnx` / `tools/local_onnx_runner.py`:
    {ok, provider, floats, runMs, sessionLoadMs}
The difference is transport: it POSTs the tensor to a PERSISTENT warm encoder
(`tools/warm_onnx_service.py`) instead of spawning a Python process per call.
The one-shot runner stays as the fallback.

The CLI mirrors tools/local_onnx_runner.py's arguments so it can be used as a
drop-in during a controlled activation:

  python tools/warm_onnx_client.py \
      --model runtime_store/models/additive_jepa/vision_encoder/best.onnx \
      --input /tmp/in.tensor --input-name pixel_values --input-shape 1x3x224x224 \
      --output /tmp/out.tensor --output-name concept --output-shape 1x128x1x1

With --keep-service (default) the service survives the client process, so the
second call is warm.  `--stop-service` terminates a service this call started.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

import numpy as np

TOOLS = os.path.dirname(os.path.abspath(__file__))
SERVICE = os.path.join(TOOLS, "warm_onnx_service.py")
ROOT = os.path.dirname(TOOLS)


def parse_shape(s):
    return tuple(int(x) for x in s.split("x"))


class WarmOnnxClient:
    def __init__(self, model, host="127.0.0.1", port=5118, python=None,
                 auto_start=True, threads=16, startup_timeout=40.0,
                 log_path=None):
        self.model = os.path.abspath(model) if model else ""
        self.host = host
        self.port = int(port)
        self.python = python or sys.executable
        self.auto_start = auto_start
        self.threads = int(threads)
        self.startup_timeout = startup_timeout
        self.log_path = log_path or os.path.join(
            ROOT, "build", "tmp", "warm_onnx_service.log")
        self.proc = None
        self.started_here = False

    # ------------------------------------------------------------- transport
    def base(self):
        return "http://%s:%d" % (self.host, self.port)

    def health(self, timeout=1.0):
        try:
            with urllib.request.urlopen(self.base() + "/health",
                                        timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            return None

    def ensure(self):
        h = self.health()
        if h and h.get("ok"):
            return h
        if not self.auto_start:
            raise RuntimeError("warm encoder service is not running on %s"
                               % self.base())
        os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
        log = open(self.log_path, "ab")
        cmd = [self.python, SERVICE, "--port", str(self.port),
               "--threads", str(self.threads), "--model", self.model]
        self.proc = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=log,
                                     stdin=subprocess.DEVNULL,
                                     creationflags=0x00000008)  # DETACHED_PROCESS
        self.started_here = True
        deadline = time.time() + self.startup_timeout
        while time.time() < deadline:
            h = self.health(timeout=2.0)
            if h and h.get("ok"):
                return h
            if self.proc.poll() is not None:
                raise RuntimeError("warm encoder service exited rc=%s (log %s)"
                                   % (self.proc.returncode, self.log_path))
            time.sleep(0.2)
        raise RuntimeError("warm encoder service did not become healthy in %.1fs"
                           % self.startup_timeout)

    def stop(self):
        h = self.health(timeout=0.5)
        if not h:
            return False
        pid = h.get("pid")
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(pid), "/F"],
                               capture_output=True, timeout=10)
            else:
                os.kill(int(pid), 15)
        except Exception:
            return False
        return True

    # ------------------------------------------------------------------ run
    def run(self, input_name, input_shape, input_floats, output_name, output_shape,
            model=None):
        self.ensure()
        floats = np.ascontiguousarray(np.asarray(input_floats, np.float32))
        req = {
            "model": os.path.abspath(model) if model else self.model,
            "input_name": input_name,
            "input_shape": [int(x) for x in input_shape],
            "input_b64": base64.b64encode(floats.tobytes()).decode("ascii"),
            "output_name": output_name,
            "output_shape": [int(x) for x in output_shape],
        }
        data = json.dumps(req).encode("utf-8")
        t0 = time.perf_counter()
        try:
            rq = urllib.request.Request(self.base() + "/encode", data=data,
                                        headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(rq, timeout=180) as r:
                out = json.loads(r.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": "warm transport failed: %s" % exc}
        out["transportMs"] = round((time.perf_counter() - t0) * 1000.0, 3)
        return out

    def close(self, terminate=False):
        if terminate:
            self.stop()


def _write_floats(path, arr):
    np.asarray(arr, np.float32).tofile(path)


def main():
    ap = argparse.ArgumentParser(description="Warm ONNX runner (drop-in)")
    ap.add_argument("--model", required=True)
    ap.add_argument("--input", required=True)
    ap.add_argument("--input-name", default="")
    ap.add_argument("--input-shape", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--output-name", default="")
    ap.add_argument("--output-shape", required=True)
    ap.add_argument("--port", type=int, default=5118)
    ap.add_argument("--threads", type=int, default=16)
    ap.add_argument("--keep-service", action="store_true", default=True)
    ap.add_argument("--stop-service", action="store_true")
    args = ap.parse_args()

    arr = np.fromfile(args.input, dtype=np.float32)
    client = WarmOnnxClient(args.model, port=args.port, threads=args.threads)
    try:
        r = client.run(args.input_name or "pixel_values",
                       parse_shape(args.input_shape), arr,
                       args.output_name or "concept",
                       parse_shape(args.output_shape))
        if r.get("ok"):
            _write_floats(args.output, r["floats"])
            r = {"ok": True, "provider": r.get("provider"),
                 "inputShape": list(parse_shape(args.input_shape)),
                 "outputShape": list(parse_shape(args.output_shape)),
                 "outputName": args.output_name or "concept",
                 "runMs": r.get("runMs"), "sessionLoadMs": r.get("sessionLoadMs"),
                 "transportMs": r.get("transportMs"), "warm": True}
        print(json.dumps(r))
        return 0 if r.get("ok") else 1
    finally:
        if args.stop_service:
            client.close(terminate=True)


if __name__ == "__main__":
    sys.exit(main())
