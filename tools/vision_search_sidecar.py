#!/usr/bin/env python3
"""Isolated vision-search sidecar - warm encoder behind the ServerClient seam.

This is the T4.1 experiment frontend.  It is a STANDALONE process on a private
port (default 127.0.0.1:5117) that mirrors the shipped `/vision/analyze` and
`/vision/search` contracts, but routes every encode through a PERSISTENT warm
encoder (`tools/warm_onnx_service.py`) instead of spawning
`tools/local_onnx_runner.py` per image.  Production `:5096`/`:5081` is never
contacted and no production flag is touched.

Response fields that production returns are preserved (`ok`, `embeddingDim`,
`queryMs`, `index.buildMs`, `results[].score`, ...).  The image-side
preprocessing is the client-side half of the ServerClient seam (PIL, documented
ImageNet eval policy); the C++ host keeps its cv2 preprocessing unchanged.

Run:
  <vision-python> tools/vision_search_sidecar.py \
      --port 5117 --encoder-port 5118 \
      --model runtime_store/models/additive_jepa/vision_encoder/best.onnx
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS)
from warm_onnx_client import WarmOnnxClient  # noqa: E402
from warm_onnx_encoder import (WarmOnnxEncoder, l2_normalize,  # noqa: E402
                               DEFAULT_RES)

ROOT = os.path.dirname(TOOLS)
IMG_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp")


def decode_image_body(obj):
    """Return (bytes, mime) from {imagePath} or {imageBase64}."""
    if isinstance(obj.get("imageBase64"), str) and obj["imageBase64"]:
        b64 = obj["imageBase64"]
        mime = "image/png"
        if b64.startswith("data:"):
            head, _, b64 = b64.partition(",")
            if ";" in head:
                mime = head[5:head.index(";")]
        return base64.b64decode(b64), mime
    if isinstance(obj.get("imagePath"), str) and obj["imagePath"]:
        p = obj["imagePath"]
        with open(p, "rb") as fh:
            return fh.read(), "image/jpeg"
    raise ValueError("missing imagePath or imageBase64")


class SearchIndex:
    def __init__(self):
        self.lock = threading.Lock()
        self.key = None
        self.source = None
        self.ids = []
        self.labels = []
        self.paths = []
        self.vecs = []
        self.dim = 0
        self.skipped = 0
        self.built_ms = 0
        self.builds = 0


def image_files(gallery, max_gallery=512):
    out = []
    for dirpath, _dirnames, filenames in os.walk(gallery):
        for fn in filenames:
            if fn.lower().endswith(IMG_EXTS):
                out.append(os.path.join(dirpath, fn))
    out.sort()
    return out[:max_gallery]


def make_handler(ctx):
    client = ctx["client"]
    model = ctx["model"]
    index = ctx["index"]
    in_shape = [1, 3, DEFAULT_RES, DEFAULT_RES]
    out_shape = [1, 128, 1, 1]

    def encode_tensor(vec):
        r = client.run("pixel_values", in_shape, vec,
                       "concept", out_shape)
        if not r.get("ok"):
            return None, r
        return np.asarray(r["floats"], np.float32), r

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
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
                h = client.health()
                self._send(200, {"ok": True, "frontend": "vision-search-sidecar",
                                 "pid": os.getpid(), "model": model,
                                 "encoder": h, "index": {
                                     "key": index.key, "count": len(index.vecs)}})
                return
            self._send(404, {"ok": False, "error": "not found"})

        def do_POST(self):  # noqa: N802
            path = self.path.split("?")[0]
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception as exc:  # noqa: BLE001
                self._send(400, {"ok": False, "error": "bad json: %s" % exc})
                return

            if path == "/vision/analyze":
                try:
                    data, mime = decode_image_body(body)
                    vec = WarmOnnxEncoder.preprocess_image_bytes(data)
                except Exception as exc:  # noqa: BLE001
                    self._send(400, {"ok": False, "error": str(exc)})
                    return
                t0 = time.perf_counter()
                emb, r = encode_tensor(vec)
                qms = (time.perf_counter() - t0) * 1000.0
                if emb is None:
                    self._send(500, {"ok": False, "error": r.get("error")})
                    return
                emb = l2_normalize(emb)
                self._send(200, {
                    "ok": True, "model": os.path.basename(model),
                    "architecture": "additive_jepa",
                    "backend": "warm-encoder",
                    "embeddingDim": int(emb.size),
                    "embedding": [float(x) for x in emb],
                    "queryMs": round(qms, 2),
                    "transportMs": r.get("transportMs"),
                    "runMs": r.get("runMs"),
                    "sessionLoadMs": r.get("sessionLoadMs"),
                })
                return

            if path != "/vision/search":
                self._send(404, {"ok": False, "error": "not found"})
                return

            try:
                gallery = body.get("galleryDir") or ""
                if not gallery or not os.path.isdir(gallery):
                    self._send(400, {"ok": False, "error": "missing/invalid galleryDir"})
                    return
                topk = max(1, min(32, int(body.get("topK", 8))))
                rebuild = bool(body.get("rebuild", False))
                dump = bool(body.get("dump", False))
                qdata, _qmime = decode_image_body(body)
                qvec = WarmOnnxEncoder.preprocess_image_bytes(qdata)
            except Exception as exc:  # noqa: BLE001
                self._send(400, {"ok": False, "error": str(exc)})
                return

            with index.lock:
                files = image_files(gallery)
                newest = max((os.path.getmtime(f) for f in files), default=0)
                key = "%s|%d|%d" % (os.path.abspath(gallery), len(files), int(newest))
                cache_hit = (not rebuild) and index.key == key and bool(index.vecs)
                t_build = time.perf_counter()
                if not cache_hit:
                    index.key = key
                    index.source = gallery
                    index.ids, index.labels, index.paths, index.vecs = [], [], [], []
                    index.dim, index.skipped = 0, 0
                    for f in files:
                        try:
                            with open(f, "rb") as fh:
                                tensor = WarmOnnxEncoder.preprocess_image_bytes(fh.read())
                        except Exception:  # noqa: BLE001
                            index.skipped += 1
                            continue
                        emb, r = encode_tensor(tensor)
                        if emb is None:
                            index.skipped += 1
                            continue
                        if index.dim == 0:
                            index.dim = int(emb.size)
                        if int(emb.size) != index.dim:
                            index.skipped += 1
                            continue
                        index.ids.append(os.path.splitext(os.path.basename(f))[0])
                        index.labels.append(os.path.basename(os.path.dirname(f)))
                        index.paths.append(f)
                        index.vecs.append(l2_normalize(emb))
                    index.build_ms = (time.perf_counter() - t_build) * 1000.0
                    index.builds += 1
                build_ms = 0.0 if cache_hit else index.build_ms

                t_q = time.perf_counter()
                qemb, qr = encode_tensor(qvec)
                if qemb is None:
                    self._send(500, {"ok": False, "error": qr.get("error")})
                    return
                qemb = l2_normalize(qemb)
                scores = np.asarray(index.vecs, np.float32) @ qemb
                order = np.argsort(-scores)[:topk]
                results = [{
                    "id": index.ids[int(i)],
                    "label": index.labels[int(i)],
                    "path": index.paths[int(i)],
                    "score": float(scores[int(i)]),
                } for i in order]
                query_ms = (time.perf_counter() - t_q) * 1000.0

                out = {
                    "ok": True, "enabled": True,
                    "model": os.path.basename(model),
                    "architecture": "additive_jepa",
                    "backend": "warm-encoder",
                    "embeddingDim": int(qemb.size),
                    "queryMs": round(query_ms, 2),
                    "index": {
                        "source": gallery, "count": len(index.vecs),
                        "files": len(files), "skipped": index.skipped,
                        "dim": index.dim, "cacheHit": cache_hit,
                        "buildMs": round(build_ms, 2),
                        "builtMs": int(time.time() * 1000),
                    },
                    "results": results,
                }
                if dump:
                    out["dump"] = {
                        "ids": index.ids, "labels": index.labels,
                        "paths": index.paths,
                        "vectors": [[float(x) for x in v] for v in index.vecs],
                    }
                self._send(200, out)

    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=5117)
    ap.add_argument("--encoder-port", type=int, default=5118)
    ap.add_argument("--model", required=True)
    ap.add_argument("--threads", type=int, default=16)
    ap.add_argument("--python", default=sys.executable)
    args = ap.parse_args()

    model = os.path.abspath(args.model)
    if not os.path.isfile(model):
        raise SystemExit("model not found: " + model)
    client = WarmOnnxClient(model, port=args.encoder_port,
                            python=args.python, threads=args.threads)
    h = client.ensure()
    index = SearchIndex()
    httpd = ThreadingHTTPServer(("127.0.0.1", args.port),
                                make_handler({"client": client, "model": model,
                                              "index": index}))
    print(json.dumps({"ok": True, "ready": True,
                      "frontend": "vision-search-sidecar",
                      "pid": os.getpid(), "port": args.port,
                      "encoder": h}), flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
