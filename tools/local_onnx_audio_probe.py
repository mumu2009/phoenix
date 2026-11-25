#!/usr/bin/env python3
"""Bounded readiness probe for the shipped Phoenix audio ONNX autoencoder.

The v10.1 deployment-matrix oracle reported the audio encoder/decoder as
"not ready" on this host because the C++ readiness check only asked
`python -c "import onnxruntime"` and interpreted *printed output* as success.
That import is silent, so the check always failed and the audio ONNX path was
never selected -- even though the shipped `best.onnx` pair runs on CPU.

This probe is the honest replacement: it loads both ONNX sessions and runs one
deterministic 16 000-sample signal through the encoder, a second deterministic
signal to prove the concepts are input-dependent, and the resulting concept
through the decoder.  It prints one JSON object and exits 0 only when the whole
pair loaded and every output was finite.

It is deliberately small and read-only.  The C++ side (local_onnx.cpp) runs it
through `subprocess::run` with a hard 5 s deadline and caches the result once
per process, so `status()` is never allowed to hang on a stalled interpreter.

Example:
    python tools/local_onnx_audio_probe.py \
        --encoder runtime_store/models/additive_jepa/speech_encoder/best.onnx \
        --decoder runtime_store/models/additive_jepa/speech_decoder/best.onnx
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
import time


def _signal(kind: str, n: int = 16000, sr: int = 16000) -> list:
    import numpy as np

    t = np.arange(n, dtype=np.float32) / float(sr)
    if kind == "sine440":
        x = 0.5 * np.sin(2.0 * np.pi * 440.0 * t)
    elif kind == "noise":
        x = np.random.RandomState(7).randn(n).astype(np.float32) * 0.1
    else:  # pragma: no cover - programming error
        raise ValueError(kind)
    return x.reshape(1, 1, 1, n).astype(np.float32)


def _sha(arr) -> str:
    import numpy as np

    return hashlib.sha256(
        np.ascontiguousarray(arr, dtype=np.float32).tobytes()
    ).hexdigest()[:16]


def run(encoder_path: str, decoder_path: str) -> dict:
    started = time.time()
    result = {
        "ok": False,
        "encoderPath": encoder_path,
        "decoderPath": decoder_path,
        "artifactReady": False,
        "encoderFinite": False,
        "decoderFinite": False,
        "distinctConcepts": 0,
        "elapsedMs": 0,
        "error": "",
    }

    if not encoder_path or not os.path.isfile(encoder_path):
        result["error"] = f"audio encoder artifact missing: {encoder_path}"
        return result
    if not decoder_path or not os.path.isfile(decoder_path):
        result["error"] = f"audio decoder artifact missing: {decoder_path}"
        return result
    result["artifactReady"] = True

    try:
        import numpy as np
        import onnxruntime as ort
    except Exception as e:  # pragma: no cover - interpreter without the stack
        result["error"] = f"onnxruntime/numpy not importable: {e}"
        return result

    try:
        so = ort.SessionOptions()
        so.intra_op_num_threads = 2
        so.inter_op_num_threads = 1
        so.log_severity_level = 3
        enc = ort.InferenceSession(encoder_path, so, providers=["CPUExecutionProvider"])
        dec = ort.InferenceSession(decoder_path, so, providers=["CPUExecutionProvider"])
    except Exception as e:
        result["error"] = f"failed to load audio ONNX pair: {e}"
        return result

    try:
        enc_in = enc.get_inputs()[0]
        enc_out = enc.get_outputs()[0]
        dec_in = dec.get_inputs()[0]
        dec_out = dec.get_outputs()[0]

        concepts = []
        hashes = []
        for kind in ("sine440", "noise"):
            x = _signal(kind)
            y = np.asarray(enc.run([enc_out.name], {enc_in.name: x})[0], dtype=np.float32)
            finite = bool(np.isfinite(y).all())
            if not finite:
                result["error"] = f"encoder output non-finite for {kind}"
                return result
            concepts.append(y)
            hashes.append(_sha(y))

        recon = np.asarray(
            dec.run([dec_out.name], {dec_in.name: concepts[0].reshape(1, 128, 1, 1)})[0],
            dtype=np.float32,
        )
        if not np.isfinite(recon).all():
            result["error"] = "decoder output non-finite"
            return result

        result["encoderFinite"] = True
        result["decoderFinite"] = True
        result["distinctConcepts"] = len(set(hashes))
        result["encoderConceptDim"] = int(concepts[0].size)
        result["decoderOutputSize"] = int(recon.size)
        result["ok"] = bool(len(set(hashes)) >= 2 and recon.size > 0)
        if not result["ok"]:
            result["error"] = "encoder concepts are not input-dependent"
    except Exception as e:
        result["error"] = f"audio ONNX inference failed: {e}"
        return result
    finally:
        result["elapsedMs"] = int((time.time() - started) * 1000)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Phoenix audio ONNX readiness probe")
    parser.add_argument("--encoder", required=True)
    parser.add_argument("--decoder", required=True)
    args = parser.parse_args()
    result = run(args.encoder, args.decoder)
    print(json.dumps(result))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
