#!/usr/bin/env python3
"""Lightweight HTTP surrogate for remote image/audio model endpoints.

Used by the deployment-matrix gtest to exercise `Remote` placements without
an external server.  The C++ RemoteModelClient sends a JSON POST to the root
URL with `modality`, `decode`, `mimeType`, and base64 payload or concept vector.

This server loads the same `best.onnx` files used by the C++ local runtime:
  - runtime_store/models/additive_jepa/vision_encoder/best.onnx
  - runtime_store/models/additive_jepa/vision_decoder/best.onnx
  - runtime_store/models/additive_jepa/speech_encoder/best.onnx
  - runtime_store/models/additive_jepa/speech_decoder/best.onnx
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent


def load_sessions() -> Dict[str, Any]:
    import onnxruntime as ort
    providers = ["CPUExecutionProvider"]
    out: Dict[str, Any] = {}
    for name, sub in [
        ("vision_encoder", "vision_encoder"),
        ("vision_decoder", "vision_decoder"),
        ("speech_encoder", "speech_encoder"),
        ("speech_decoder", "speech_decoder"),
    ]:
        p = ROOT / "runtime_store" / "models" / "additive_jepa" / sub / "best.onnx"
        if not p.is_file():
            raise FileNotFoundError(f"missing {p}")
        sess = ort.InferenceSession(str(p), providers=providers)
        out[name] = sess
    return out


def encode_b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def decode_b64(s: str) -> bytes:
    return base64.b64decode(s, validate=True)


def handle_request(payload: Dict[str, Any], sessions: Dict[str, Any]) -> Dict[str, Any]:
    modality = payload.get("modality", "")
    is_decode = payload.get("decode", False)
    mime = payload.get("mimeType", "")

    if modality == "image":
        if is_decode:
            concept = payload.get("conceptVector", [])
            if not concept:
                return {"ok": False, "error": "empty conceptVector"}
            arr = np.array(concept, dtype=np.float32).reshape(1, 128, 1, 1)
            sess = sessions["vision_decoder"]
            out = sess.run(None, {sess.get_inputs()[0].name: arr})[0]
            img = out[0].transpose(1, 2, 0)  # CHW -> HWC
            img = np.clip(img, 0, 1)
            img = (img * 255).astype(np.uint8)
            pil_img = Image.fromarray(img)
            png_buf = io.BytesIO()
            pil_img.save(png_buf, format="PNG")
            return {"ok": True, "payloadBase64": encode_b64(png_buf.getvalue())}
        else:
            raw = decode_b64(payload.get("payloadBase64", ""))
            width = payload.get("width", 224)
            height = payload.get("height", 224)
            mime = payload.get("mimeType", "image/png")
            try:
                if mime == "image/raw" or mime == "image/bgr" or mime == "image/rgb":
                    if len(raw) < width * height * 3:
                        return {"ok": False, "error": f"raw image too small: {len(raw)}"}
                    arr = np.frombuffer(raw, dtype=np.uint8)[:width * height * 3].reshape((height, width, 3)).astype(np.float32) / 255.0
                    if mime == "image/bgr":
                        arr = arr[:, :, ::-1]
                    arr = arr.transpose(2, 0, 1)[None, ...]
                else:
                    img = Image.open(io.BytesIO(raw)).convert("RGB")
                    img = img.resize((width, height))
                    arr = np.array(img).astype(np.float32) / 255.0
                    arr = arr.transpose(2, 0, 1)[None, ...]  # HWC -> NCHW
            except Exception as e:
                return {"ok": False, "error": f"decode image failed: {e}"}
            sess = sessions["vision_encoder"]
            out = sess.run(None, {sess.get_inputs()[0].name: arr})[0]
            embedding = out.flatten().tolist()
            return {"ok": True, "embedding": embedding}

    elif modality == "audio":
        if is_decode:
            concept = payload.get("conceptVector", [])
            if not concept:
                return {"ok": False, "error": "empty conceptVector"}
            arr = np.array(concept, dtype=np.float32).reshape(1, 128, 1, 1)
            sess = sessions["speech_decoder"]
            out = sess.run(None, {sess.get_inputs()[0].name: arr})[0]
            pcm = (out[0].flatten()[:16000] + 1.0) * 127.5
            pcm = np.clip(pcm, 0, 255).astype(np.uint8)
            if mime == "audio/wav":
                header = build_wav_header(len(pcm), 16000)
                data = header + pcm.tobytes()
            else:
                data = pcm.tobytes()
            return {"ok": True, "payloadBase64": encode_b64(data)}
        else:
            raw = decode_b64(payload.get("payloadBase64", ""))
            sample_rate = payload.get("sampleRate", 16000)
            if mime == "audio/wav" and raw[:4] == b"RIFF":
                raw = raw[44:]
            samples = np.frombuffer(raw, dtype=np.uint8).astype(np.float32) / 127.5 - 1.0
            if len(samples) < 16000:
                samples = np.pad(samples, (0, 16000 - len(samples)))
            else:
                samples = samples[:16000]
            arr = samples.reshape(1, 1, 1, 16000).astype(np.float32)
            sess = sessions["speech_encoder"]
            out = sess.run(None, {sess.get_inputs()[0].name: arr})[0]
            embedding = out.flatten().tolist()
            return {"ok": True, "embedding": embedding}

    return {"ok": False, "error": f"unknown modality {modality}"}


def build_wav_header(data_size: int, sample_rate: int, channels: int = 1, bits: int = 8) -> bytes:
    import struct
    byte_rate = sample_rate * channels * bits // 8
    block_align = channels * bits // 8
    header = struct.pack(
        "<4sI4s4sIHHIHH4sI",
        b"RIFF",
        36 + data_size,
        b"WAVE",
        b"fmt ",
        16,
        1,
        channels,
        sample_rate,
        byte_rate,
        block_align,
        bits,
        b"data",
        data_size,
    )
    return header


class Handler:
    def __init__(self, sessions: Dict[str, Any]):
        self.sessions = sessions

    def __call__(self, environ, start_response):
        try:
            content_length = int(environ.get("CONTENT_LENGTH", 0))
            body = environ["wsgi.input"].read(content_length).decode("utf-8")
            payload = json.loads(body)
            result = handle_request(payload, self.sessions)
            data = json.dumps(result).encode("utf-8")
            start_response("200 OK", [("Content-Type", "application/json"), ("Content-Length", str(len(data)))])
            return [data]
        except Exception as e:
            err = json.dumps({"ok": False, "error": f"server error: {e}"}).encode("utf-8")
            start_response("500 Internal Server Error", [("Content-Type", "application/json"), ("Content-Length", str(len(err)))])
            return [err]


def main() -> int:
    import wsgiref.simple_server as wss
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=18080)
    p.add_argument("--host", default="127.0.0.1")
    args = p.parse_args()

    sessions = load_sessions()
    print(f"[remote-test-server] listening on http://{args.host}:{args.port}")
    server = wss.make_server(args.host, args.port, Handler(sessions))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("[remote-test-server] stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
