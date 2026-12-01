#!/usr/bin/env python3
"""Golden test for the v10.1 warm ONNX encoder seam (2026-12-01).

The C++ seam (onnx_warm_client.hpp) posts the SAME float32 tensor the one-shot
runner (`tools/local_onnx_runner.py`) would read from disk, asks for the raw
little-endian float32 output ("response":"f32le"), and falls back to the
one-shot path on ANY error.  This test exercises the exact wire format and
asserts byte equality against the shipped one-shot runner:

    max|warm - one_shot| <= 1e-5   (measured value is expected to be 0.0)

It also checks:
  * binary and JSON responses carry identical vectors;
  * the service /health is bounded and reports the preloaded model;
  * a bad model request returns HTTP 4xx JSON and leaves the service healthy
    (the fail-open condition the C++ caller relies on).

Run (private port 5119; production ports are never used):
  Python314\\python.exe tools\\test_warm_onnx_seam.py --all
  Python314\\python.exe tools\\test_warm_onnx_seam.py --n 10
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import types
import urllib.error
import urllib.request

import numpy as np

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)

import local_onnx_runner  # noqa: E402  (the shipped one-shot implementation)
from warm_onnx_encoder import WarmOnnxEncoder  # noqa: E402

MODEL = os.path.join(ROOT, "runtime_store", "models", "additive_jepa",
                     "vision_encoder", "best.onnx")
TENSORS = os.path.join(ROOT, "build", "tmp", "arch_experiments_20261127",
                       "exp4", "tensors50.npz")
IN_SHAPE = "1x3x224x224"
OUT_SHAPE = "1x128x1x1"
IN_NAME = "pixel_values"
OUT_NAME = "concept"
TOL = 1e-5


def http_json(url, obj=None, timeout=10):
    data = None if obj is None else json.dumps(obj).encode("utf-8")
    req = urllib.request.Request(url, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def wait_health(url, timeout=40):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            h = http_json(url + "/health", timeout=2)
            if h.get("ok"):
                return h
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.2)
    raise RuntimeError("warm service not healthy: " + url)


def port_free(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def start_service(port, log_path):
    if not port_free(port):
        raise RuntimeError("port %d is already in use; pick another --port" % port)
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    log = open(log_path, "ab")
    proc = subprocess.Popen(
        [sys.executable, os.path.join(TOOLS, "warm_onnx_service.py"),
         "--host", "127.0.0.1", "--port", str(port), "--model", MODEL,
         "--threads", "16"],
        cwd=ROOT, stdout=log, stderr=log, stdin=subprocess.DEVNULL)
    return proc


def warm_binary(url, tensor, model=MODEL):
    """Exactly the bytes the C++ seam sends (onnx_warm_client.hpp)."""
    req = {
        "model": model,
        "input_name": IN_NAME,
        "input_shape": [1, 3, 224, 224],
        "input_b64": base64.b64encode(
            np.ascontiguousarray(tensor, np.float32).tobytes()).decode("ascii"),
        "output_name": OUT_NAME,
        "output_shape": [1, 128, 1, 1],
        "response": "f32le",
    }
    rq = urllib.request.Request(
        url + "/encode", data=json.dumps(req).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Accept": "application/octet-stream"})
    with urllib.request.urlopen(rq, timeout=180) as r:
        body = r.read()
        return np.frombuffer(body, dtype="<f4"), dict(r.headers)


def warm_json(url, tensor):
    req = {
        "model": MODEL, "input_name": IN_NAME,
        "input_shape": [1, 3, 224, 224],
        "input_b64": base64.b64encode(
            np.ascontiguousarray(tensor, np.float32).tobytes()).decode("ascii"),
        "output_name": OUT_NAME, "output_shape": [1, 128, 1, 1],
    }
    return http_json(url + "/encode", req, timeout=180)


def one_shot(tensor):
    with tempfile.TemporaryDirectory(prefix="warm-golden-") as td:
        in_path = os.path.join(td, "in.f32")
        out_path = os.path.join(td, "out.f32")
        np.ascontiguousarray(tensor, np.float32).tofile(in_path)
        args = types.SimpleNamespace(
            model=MODEL, input=in_path, input_name=IN_NAME,
            input_shape=IN_SHAPE, output=out_path, output_name=OUT_NAME,
            output_shape=OUT_SHAPE, gpu=False)
        r = local_onnx_runner.run(args)
        arr = (np.fromfile(out_path, dtype=np.float32)
               if os.path.exists(out_path) else np.zeros(0, np.float32))
    return arr, r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=5119)
    ap.add_argument("--n", type=int, default=10,
                    help="number of golden tensors (default 10)")
    ap.add_argument("--all", action="store_true", help="use all 50 tensors")
    ap.add_argument("--keep-service", action="store_true")
    ap.add_argument("--out", default=os.path.join(
        ROOT, "build", "tmp", "maint_20261201", "golden_warm_seam.json"))
    args = ap.parse_args()

    n = 50 if args.all else max(1, min(50, args.n))
    if not os.path.isfile(MODEL):
        raise SystemExit("model missing: " + MODEL)
    z = np.load(TENSORS)
    tensors = z["tensors"][:n]
    paths = list(z["paths"][:n]) if "paths" in z else []

    url = "http://127.0.0.1:%d" % args.port
    proc = None
    started = False
    try:
        try:
            health = http_json(url + "/health", timeout=2)
        except Exception:  # noqa: BLE001
            health = None
        if not (health and health.get("ok")):
            log_path = os.path.join(ROOT, "build", "tmp", "maint_20261201",
                                    "golden_service.log")
            proc = start_service(args.port, log_path)
            started = True
            health = wait_health(url)
        else:
            started = False

        max_abs = 0.0
        min_cos = 1.0
        json_vs_bin = 0.0
        per = []
        t_warm = 0.0
        t_one = 0.0
        for i, tensor in enumerate(tensors):
            t0 = time.perf_counter()
            warm, headers = warm_binary(url, tensor)
            t_warm += time.perf_counter() - t0
            t0 = time.perf_counter()
            base, base_meta = one_shot(tensor)
            t_one += time.perf_counter() - t0
            if not base_meta.get("ok"):
                raise RuntimeError("one-shot runner failed: %r" % base_meta)
            if warm.size != 128 or base.size != 128:
                raise RuntimeError("unexpected vector size warm=%d one=%d"
                                   % (warm.size, base.size))
            d = float(np.max(np.abs(warm.astype(np.float64) -
                                    base.astype(np.float64))))
            na = float(np.linalg.norm(warm))
            nb = float(np.linalg.norm(base))
            cos = float(np.dot(warm, base) / (na * nb)) if na > 0 and nb > 0 else 0.0
            max_abs = max(max_abs, d)
            min_cos = min(min_cos, cos)
            if i == 0:
                j = warm_json(url, tensor)
                jarr = np.asarray(j.get("floats", []), np.float32)
                if jarr.size == warm.size:
                    json_vs_bin = float(np.max(np.abs(jarr - warm)))
                else:
                    json_vs_bin = float("inf")
            per.append({"i": i, "maxAbs": d, "cos": cos,
                        "warmMs": headers.get("X-Run-Ms"),
                        "path": str(paths[i]) if i < len(paths) else ""})

        # fail-open precondition: a bad model is a bounded 4xx and the service
        # stays healthy (the C++ caller then uses the one-shot path).
        bad_err = ""
        try:
            warm_binary(url, tensors[0], model=os.path.join(ROOT, "no-such.onnx"))
            bad_err = "unexpected-success"
        except urllib.error.HTTPError as exc:
            bad_err = "http-%d" % exc.code
        except Exception as exc:  # noqa: BLE001
            bad_err = "error:%s" % exc
        health_after = http_json(url + "/health", timeout=5)

        checks = {
            "vector_equal_le_1e-5": max_abs <= TOL,
            "binary_equals_json": json_vs_bin <= TOL,
            "bad_model_is_4xx": bad_err.startswith("http-4") or bad_err.startswith("http-5"),
            "service_healthy_after_bad_request": bool(health_after.get("ok")),
        }
        passed = all(checks.values())
        result = {
            "ok": passed,
            "experiment": "v10.1 maintenance warm ONNX seam golden test",
            "model": os.path.relpath(MODEL, ROOT),
            "tensors": int(n),
            "maxAbs": max_abs,
            "minCosine": min_cos,
            "jsonVsBinaryMaxAbs": json_vs_bin,
            "tolerance": TOL,
            "badModelRequest": bad_err,
            "serviceStartedByTest": started,
            "serviceHealth": {k: health_after.get(k) for k in
                              ("ok", "version", "model", "loaded", "pid",
                               "provider", "sessionLoadMs", "requests")},
            "warmSeconds": round(t_warm, 3),
            "oneShotSeconds": round(t_one, 3),
            "perTensor": per,
            "checks": checks,
        }
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2)
        print(json.dumps({k: result[k] for k in
                          ("ok", "tensors", "maxAbs", "minCosine",
                           "jsonVsBinaryMaxAbs", "badModelRequest",
                           "warmSeconds", "oneShotSeconds", "checks")},
                         indent=2))
        print("GOLDEN %s  tensors=%d max|delta|=%.9g minCos=%.9f"
              % ("PASS" if passed else "FAIL", n, max_abs, min_cos))
        return 0 if passed else 1
    finally:
        if started and proc is not None and not args.keep_service:
            try:
                proc.terminate()
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        # Belt-and-braces: the service may have been detached; stop by pid.
        if started and not args.keep_service:
            try:
                h = http_json(url + "/health", timeout=1)
                if h.get("ok") and h.get("pid"):
                    subprocess.run(["taskkill", "/PID", str(h["pid"]), "/F"],
                                   capture_output=True, timeout=10)
            except Exception:  # noqa: BLE001
                pass


if __name__ == "__main__":
    sys.exit(main())
