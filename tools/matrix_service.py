#!/usr/bin/env python3
"""matrix_service.py - persistent signal-matrix worker for Phoenix mixed-modal IO.

Loads the LLaVA-1.5-7B vision_tower+projector (and Qwen2-Audio connector on
demand) ONCE and serves matrix requests over a localhost TCP line-JSON
protocol.  This removes the ~12-15 s one-shot model-load cost from every image.

Protocol (one JSON object per line, one response line per request):
  request:
    {"op":"matrix","modality":"image"|"audio","key":"<hex>","mime":"image/jpeg",
     "payload_b64":"<base64 of encoded image / 16k mono wav>",
     "out_f32":"<path>","out_meta":"<path>"}
    {"op":"ping"}
  response:
    {"ok":true,"rows":576,"dim":4096,"sourceRows":576,"elapsedMs":2600}
    {"ok":false,"rows":0,"dim":0,"elapsedMs":..,"error":"..."}
    ping -> {"ok":true,"service":"matrix-service","pid":N,"imageModelLoaded":bool,
             "audioModelLoaded":bool,"jobs":N,"maxConcurrent":N}

The service writes out_f32 (raw little-endian float32 [rows,dim]) and out_meta
(the same JSON schema as tools/matrix_runner.py) so the C++ artifact reader is
unchanged.  The C++ side spawns this process detached on first use, applies a
request timeout, and fails open (with a log) if the service is unavailable.

Bounded concurrency: --max-concurrent (default 1; torch models are not safe to
share) and a bounded wait queue (--max-queue).  Extra requests are answered with
{"ok":false,"error":"busy"} immediately instead of piling up.

Run (the C++ side does this automatically in persistent mode):
  python tools/matrix_service.py --port 8110 --threads 8
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import socket
import socketserver
import struct
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.dirname(os.path.abspath(__file__))

DEFAULT_MODEL_DIR = r"E:\079\v6.0Alixander\runtime_store\models\multimodal_enc\llava-1.5-7b-hf_full"


def log(msg: str) -> None:
    print("[matrix-service] %s" % msg, file=sys.stderr, flush=True)


class MatrixEngine:
    """Lazily loaded, single-instance image+audio matrix extractors."""

    def __init__(self, model_dir: str, threads: int):
        self.model_dir = model_dir
        self.threads = max(1, int(threads))
        self._lock = threading.Lock()
        self._image = None  # (tower, l1, l2, act, processor, meta)
        self._audio = None  # QwenFrontend
        self.image_loaded = False
        self.audio_loaded = False
        self.jobs = 0

    # -- image -------------------------------------------------------------
    def _ensure_image(self):
        if self._image is not None:
            return self._image
        sys.path.insert(0, TOOLS)
        import torch

        import llava_signal_matrix as lm

        t0 = time.time()
        tower, l1, l2, act, processor, meta = lm.load_model(self.model_dir)
        torch.set_num_threads(self.threads)
        self._image = (tower, l1, l2, act, processor, meta)
        self.image_loaded = True
        log("image model loaded in %.2fs (model_dir=%s)" % (time.time() - t0, self.model_dir))
        return self._image

    def _matrix_image(self, payload: bytes):
        import numpy as np
        import llava_signal_matrix as lm
        from PIL import Image
        import io

        tower, l1, l2, act, processor, _meta = self._ensure_image()
        im = Image.open(io.BytesIO(payload)).convert("RGB")
        mat = np.asarray(lm.matrix_batch(tower, l1, l2, act, processor, [im], layer=-2)[0], np.float32)
        return mat, "llava-1.5-7b vision_tower(layer=-2, drop CLS) + multi_modal_projector"

    # -- audio -------------------------------------------------------------
    def _ensure_audio(self):
        if self._audio is not None:
            return self._audio
        sys.path.insert(0, TOOLS)
        import audio_signal_matrix as am

        t0 = time.time()
        self._audio = am.QwenFrontend(threads=self.threads)
        self.audio_loaded = True
        log("audio model loaded in %.2fs" % (time.time() - t0))
        return self._audio

    def _matrix_audio(self, payload: bytes):
        import numpy as np
        import audio_signal_matrix as am
        import wave
        import io

        fe = self._ensure_audio()
        with wave.open(io.BytesIO(payload), "rb") as wf:
            if wf.getnchannels() != 1 or wf.getsampwidth() != 2 or wf.getframerate() != 16000:
                raise ValueError("need 16 kHz mono 16-bit wav")
            wav = np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
        frames = np.asarray(fe.matrix(wav), np.float32)
        return frames, "qwen2-audio encoder+connector, 40 ms frame space"

    # -- dispatch ----------------------------------------------------------
    def matrix(self, req: dict) -> dict:
        started = time.time()
        modality = req.get("modality", "image")
        payload = base64.b64decode(req.get("payload_b64", ""))
        if not payload:
            raise ValueError("empty payload")
        if modality == "audio":
            mat, source = self._matrix_audio(payload)
            source_rows = int(mat.shape[0])
        else:
            mat, source = self._matrix_image(payload)
            source_rows = int(mat.shape[0])
        import numpy as np

        mat = np.ascontiguousarray(mat, dtype="<f4")
        out_f32 = req["out_f32"]
        out_meta = req["out_meta"]
        os.makedirs(os.path.dirname(os.path.abspath(out_f32)) or ".", exist_ok=True)
        os.makedirs(os.path.dirname(os.path.abspath(out_meta)) or ".", exist_ok=True)
        tmp = out_f32 + ".tmp"
        mat.tofile(tmp)
        os.replace(tmp, out_f32)
        meta = {
            "ok": True,
            "modality": modality,
            "rows": int(mat.shape[0]),
            "dim": int(mat.shape[1]),
            "sourceRows": source_rows,
            "source": source,
            "elapsedMs": int(round((time.time() - started) * 1000)),
            "f32Bytes": int(mat.size * 4),
            "error": "",
            "service": "persistent",
            "python": sys.executable,
        }
        with open(out_meta + ".tmp", "w", encoding="utf-8") as f:
            json.dump(meta, f)
        os.replace(out_meta + ".tmp", out_meta)
        self.jobs += 1
        return {
            "ok": True,
            "rows": meta["rows"],
            "dim": meta["dim"],
            "sourceRows": meta["sourceRows"],
            "elapsedMs": meta["elapsedMs"],
        }


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        line = self.rfile.readline(64 * 1024 * 1024)
        if not line:
            return
        engine: MatrixEngine = self.server.engine
        try:
            req = json.loads(line.decode("utf-8"))
        except Exception as exc:
            self._reply({"ok": False, "rows": 0, "dim": 0, "error": "bad-json: %s" % exc})
            return
        if req.get("op") == "ping":
            self._reply({
                "ok": True,
                "service": "matrix-service",
                "pid": os.getpid(),
                "imageModelLoaded": engine.image_loaded,
                "audioModelLoaded": engine.audio_loaded,
                "jobs": engine.jobs,
                "maxConcurrent": self.server.max_concurrent,
            })
            return
        # bounded concurrency + bounded wait queue
        acquired = self.server.sem.acquire(timeout=self.server.queue_wait_s)
        if not acquired:
            self._reply({"ok": False, "rows": 0, "dim": 0, "error": "busy"})
            return
        try:
            resp = engine.matrix(req)
        except Exception as exc:
            resp = {"ok": False, "rows": 0, "dim": 0,
                    "error": "%s: %s" % (type(exc).__name__, exc)}
        finally:
            self.server.sem.release()
        self._reply(resp)

    def _reply(self, obj: dict) -> None:
        try:
            self.wfile.write((json.dumps(obj) + "\n").encode("utf-8"))
            self.wfile.flush()
        except Exception:
            pass


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, addr, engine: MatrixEngine, max_concurrent: int, max_queue: int):
        super().__init__(addr, Handler)
        self.engine = engine
        self.max_concurrent = max(1, int(max_concurrent))
        self.sem = threading.Semaphore(self.max_concurrent)
        # bounded wait queue expressed as a semaphore wait time
        self.queue_wait_s = 0.25 if int(max_queue) <= 0 else max(0.25, float(max_queue) * 0.25)


def main() -> int:
    ap = argparse.ArgumentParser(description="Phoenix persistent matrix service")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8110)
    ap.add_argument("--model-dir", default=os.environ.get("AI_MATRIX_MODEL_DIR", DEFAULT_MODEL_DIR))
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--max-concurrent", type=int, default=1)
    ap.add_argument("--max-queue", type=int, default=2)
    ap.add_argument("--warmup", choices=["image", "audio", "both", "none"], default="none")
    args = ap.parse_args()

    engine = MatrixEngine(args.model_dir, args.threads)
    server = Server((args.host, args.port), engine, args.max_concurrent, args.max_queue)
    log("listening on %s:%d max_concurrent=%d max_queue=%d threads=%d" %
        (args.host, args.port, server.max_concurrent, args.max_queue, args.threads))
    if args.warmup in ("image", "both"):
        try:
            engine._ensure_image()
        except Exception as exc:
            log("warmup image failed: %s" % exc)
    if args.warmup in ("audio", "both"):
        try:
            engine._ensure_audio()
        except Exception as exc:
            log("warmup audio failed: %s" % exc)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
