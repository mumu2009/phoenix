#!/usr/bin/env python3
"""Warm ONNX encoder core - the session-cache half of the v10.1 T4.1 fix.

Why this exists
---------------
The shipped image-search path calls `tools/local_onnx_runner.py` once per
image through `phoenix::io::runLocalOnnx` (video_model.cpp:162 `_popen`;
local_onnx.cpp:564).  Every call pays:
    import numpy + onnxruntime   ~0.785 s
    InferenceSession load        ~0.845 s
    session.run (batch 1)        ~0.095 s
so a 50-image index spends ~94 % of its wall time on per-process fixed cost.

`WarmOnnxEncoder` keeps ONE `InferenceSession` per model path for the lifetime
of a process and exposes the SAME logical API as the one-shot runner:
    run(model, input_name, input_shape, input_floats, output_name, output_shape)
-> {"ok": bool, "provider": str, "floats": list[float], "runMs": ms,
    "sessionLoadMs": ms}

It is the backend of `tools/warm_onnx_service.py` (persistent process) and of
`tools/vision_search_sidecar.py` (isolated frontend).  The one-shot runner is
kept untouched as the fallback; the C++ API and the model/preprocessing are
unchanged, so the only difference is that the per-call fixed cost is paid once.

No production process/port is touched by this module.
"""
from __future__ import annotations

import io
import os
import threading
import time

import numpy as np

try:
    import onnxruntime as ort
except Exception as exc:  # pragma: no cover - import error is reported by callers
    ort = None
    _ORT_ERROR = str(exc)
else:
    _ORT_ERROR = ""

try:
    from PIL import Image
except Exception:  # pragma: no cover
    Image = None

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], np.float32).reshape(3, 1, 1)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], np.float32).reshape(3, 1, 1)
DEFAULT_RES = 224


def _prod(shape):
    n = 1
    for v in shape:
        n *= int(v)
    return n


class WarmOnnxEncoder:
    """One InferenceSession per (model, providers) for the process lifetime."""

    def __init__(self, threads=16, providers=("CPUExecutionProvider",)):
        self.threads = int(threads)
        self.providers = list(providers)
        self._sessions = {}
        self._load_ms = {}
        self._lock = threading.Lock()
        self.requests = 0
        if ort is None:
            raise RuntimeError("onnxruntime not available: " + _ORT_ERROR)

    # -------------------------------------------------------------- session
    def session(self, model):
        key = os.path.abspath(model)
        with self._lock:
            if key in self._sessions:
                return self._sessions[key], self._load_ms[key]
            so = ort.SessionOptions()
            so.intra_op_num_threads = self.threads
            so.log_severity_level = 3
            t0 = time.perf_counter()
            sess = ort.InferenceSession(key, so, providers=self.providers)
            load_ms = (time.perf_counter() - t0) * 1000.0
            self._sessions[key] = sess
            self._load_ms[key] = load_ms
            return sess, load_ms

    def preload(self, model):
        _, load_ms = self.session(model)
        sess, _ = self.session(model)
        return {
            "ok": True,
            "model": os.path.abspath(model),
            "provider": sess.get_providers()[0],
            "sessionLoadMs": round(load_ms, 2),
            "pid": os.getpid(),
        }

    # ---------------------------------------------------------------- run
    def run(self, model, input_name, input_shape, input_floats,
            output_name, output_shape):
        """Drop-in equivalent of local_onnx_runner.run() (in-memory tensors)."""
        sess, load_ms = self.session(model)
        arr = np.asarray(input_floats, np.float32)
        expected_in = _prod(input_shape)
        if arr.size != expected_in:
            return {"ok": False,
                    "error": "input size mismatch: expected %d floats, got %d"
                             % (expected_in, arr.size)}
        arr = arr.reshape(tuple(int(x) for x in input_shape))
        t0 = time.perf_counter()
        try:
            with self._lock:
                outs = sess.run([output_name], {input_name: arr})
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": "inference failed: %s" % exc}
        run_ms = (time.perf_counter() - t0) * 1000.0
        out = np.asarray(outs[0], np.float32)
        expected_out = _prod(output_shape)
        if out.size != expected_out:
            return {"ok": False,
                    "error": "output size mismatch: expected %d floats, got %d"
                             % (expected_out, out.size)}
        self.requests += 1
        return {
            "ok": True,
            "provider": sess.get_providers()[0],
            "floats": out.reshape(-1).tolist(),
            "runMs": round(run_ms, 3),
            "sessionLoadMs": round(load_ms, 3),
        }

    def run_raw(self, model, input_name, input_shape, input_floats,
                output_name, output_shape):
        """Same as run() but returns the output as a numpy float32 array."""
        r = self.run(model, input_name, input_shape, input_floats,
                     output_name, output_shape)
        if r.get("ok"):
            r["array"] = np.asarray(r.pop("floats"), np.float32)
        return r

    def run_array(self, model, input_name, input_shape, input_floats,
                  output_name, output_shape):
        """v10.1 maintenance: same semantics as run(), but the output stays a
        numpy float32 array (no JSON float list).  This is the binary-response
        path used by the C++ seam in onnx_warm_client.hpp, so an image decoder
        output (150,528 floats) costs one raw write instead of a 2 MB list."""
        sess, load_ms = self.session(model)
        arr = np.asarray(input_floats, np.float32)
        expected_in = _prod(input_shape)
        if arr.size != expected_in:
            return {"ok": False,
                    "error": "input size mismatch: expected %d floats, got %d"
                             % (expected_in, arr.size)}
        arr = arr.reshape(tuple(int(x) for x in input_shape))
        t0 = time.perf_counter()
        try:
            with self._lock:
                outs = sess.run([output_name], {input_name: arr})
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": "inference failed: %s" % exc}
        run_ms = (time.perf_counter() - t0) * 1000.0
        out = np.asarray(outs[0], np.float32).reshape(-1)
        expected_out = _prod(output_shape)
        if out.size != expected_out:
            return {"ok": False,
                    "error": "output size mismatch: expected %d floats, got %d"
                             % (expected_out, out.size)}
        self.requests += 1
        return {
            "ok": True,
            "provider": sess.get_providers()[0],
            "array": out,
            "runMs": round(run_ms, 3),
            "sessionLoadMs": round(load_ms, 3),
        }

    # ------------------------------------------------------- image preprocess
    @staticmethod
    def preprocess_image_bytes(data, res=DEFAULT_RES):
        """Client-side preprocessing used by the isolated sidecar.

        The shipped C++ path keeps its own cv2 preprocessing; the ServerClient
        seam is defined as "the model client supplies the tensor", so this is
        the client half.  It matches the documented ImageNet eval policy
        (RGB, resize 224, /255, ImageNet mean/std, CHW).
        """
        if Image is None:
            raise RuntimeError("Pillow not available")
        img = Image.open(io.BytesIO(data)).convert("RGB")
        return WarmOnnxEncoder.preprocess_image(img, res)

    @staticmethod
    def preprocess_image(img, res=DEFAULT_RES):
        from PIL import Image as _Image
        if isinstance(img, _Image.Image):
            if img.size != (res, res):
                img = img.resize((res, res), _Image.BILINEAR)
            x = np.asarray(img, np.float32) / 255.0
        else:
            x = np.asarray(img, np.float32)
            if x.max() > 1.5:
                x = x / 255.0
        if x.ndim == 2:
            x = np.stack([x, x, x], axis=-1)
        x = np.transpose(x, (2, 0, 1))
        x = (x - IMAGENET_MEAN) / IMAGENET_STD
        return np.ascontiguousarray(x, np.float32).reshape(-1)

    @staticmethod
    def preprocess_image_path(path, res=DEFAULT_RES):
        with open(path, "rb") as fh:
            return WarmOnnxEncoder.preprocess_image_bytes(fh.read(), res)


def l2_normalize(v):
    v = np.asarray(v, np.float32)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-12 else v
