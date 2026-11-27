#!/usr/bin/env python3
"""Warm ONNX encoder service - persistent process behind the ServerClient seam.

Start once (e.g. at gateway boot) and every `/encode` reuses the already-loaded
InferenceSession, so an image costs only preprocessing + `session.run` instead
of a Python interpreter + 54 MB model load per call.

  GET  /health -> {ok, pid, model, loaded, sessionLoadMs, provider, requests}
  POST /encode -> body JSON:
        {model, input_name, input_shape, input_b64, output_name, output_shape}
       input_b64 = base64(little-endian float32 input tensor)
       response  = {ok, provider, floats:[...], runMs, sessionLoadMs}

Only localhost by default.  No production port is used.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from warm_onnx_encoder import WarmOnnxEncoder  # noqa: E402

LOCK = threading.Lock()


def make_handler(encoder, state):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # keep stdout clean
            pass

        def _send(self, code, obj):
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802
            if self.path.split("?")[0] == "/health":
                sess_loaded = bool(encoder._sessions)
                load_ms = max(encoder._load_ms.values()) if encoder._load_ms else None
                provider = None
                if encoder._sessions:
                    provider = next(iter(encoder._sessions.values())).get_providers()[0]
                self._send(200, {
                    "ok": True,
                    "pid": os.getpid(),
                    "model": state.get("model"),
                    "loaded": sess_loaded,
                    "sessionLoadMs": None if load_ms is None else round(load_ms, 2),
                    "provider": provider,
                    "requests": encoder.requests,
                })
                return
            self._send(404, {"ok": False, "error": "not found"})

        def do_POST(self):  # noqa: N802
            if self.path.split("?")[0] != "/encode":
                self._send(404, {"ok": False, "error": "not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                req = json.loads(raw.decode("utf-8"))
                model = req.get("model") or state.get("model")
                if not model:
                    self._send(400, {"ok": False, "error": "no model in request or service"})
                    return
                shape = [int(x) for x in req["input_shape"]]
                in_bytes = base64.b64decode(req["input_b64"])
                floats = np.frombuffer(in_bytes, dtype="<f4")
                with LOCK:
                    r = encoder.run(model, req["input_name"], shape, floats,
                                    req["output_name"],
                                    [int(x) for x in req["output_shape"]])
                if not r.get("ok"):
                    self._send(400, r)
                    return
                self._send(200, r)
            except Exception as exc:  # noqa: BLE001
                self._send(500, {"ok": False, "error": "%s: %s"
                                 % (type(exc).__name__, exc)})

    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="", help="default model path")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5118)
    ap.add_argument("--threads", type=int, default=16)
    ap.add_argument("--no-preload", action="store_true")
    args = ap.parse_args()

    encoder = WarmOnnxEncoder(threads=args.threads)
    state = {"model": os.path.abspath(args.model) if args.model else ""}
    preload = None
    if args.model and not args.no_preload:
        preload = encoder.preload(args.model)

    httpd = ThreadingHTTPServer((args.host, args.port), make_handler(encoder, state))
    out = {"ok": True, "ready": True, "pid": os.getpid(),
           "host": args.host, "port": args.port,
           "model": state["model"], "preload": preload}
    print(json.dumps(out), flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
