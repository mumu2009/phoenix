#!/usr/bin/env python3
"""matrix_runner.py - one-shot signal-matrix producer for Phoenix mixed-modal IO.

Mirrors the tools/local_onnx_runner.py contract (stdout JSON + temp files on
disk) but returns the v10.1 SIGNAL MATRIX instead of a pooled vector:

    image : LLaVA-1.5-7B vision tower + projector -> [576, 4096]
    audio : Qwen2-Audio encoder + connector        -> [F, 4096] @ 40 ms

The validated extractors live in tools/llava_signal_matrix.py and
tools/audio_signal_matrix.py; this script is only a thin, stable CLI wrapper so
the C++ layer (external_mixed_modal_io.cpp) can invoke it asynchronously
(bounded queue + drop-with-log; it must never block a mission tick).

CLI (stable):
  python tools/matrix_runner.py \
      --modality image|audio \
      (--input <encoded image / 16k mono wav file> | --input-b64 <base64 text>) \
      --out-f32 <path>        # raw little-endian float32, C order [rows, dim]
      --out-meta <path>       # JSON {ok, modality, rows, dim, ...} (always written)
      [--max-rows N]          # optional cap on stored rows (0 = all)
      [--threads N] [--model-dir DIR] [--audio-frontend qwen]

Exactly one JSON line is printed to stdout too (same shape as out-meta).
Exit code 0 only when every requested matrix was produced.

Environment notes:
  * image: needs torch + transformers + safetensors + PIL
    (runtime_store/venv_lve_cpu/Scripts/python.exe has them).
  * audio: needs onnxruntime + transformers (WhisperFeatureExtractor)
    (Python314 has onnxruntime; a transformers install in the same env is the
    only extra requirement).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.dirname(os.path.abspath(__file__))


def write_meta(path: str, meta: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)


def subsample_rows(mat, max_rows: int):
    """Deterministic even subsample to at most max_rows rows (0 = keep all)."""
    import numpy as np

    n = int(mat.shape[0])
    if max_rows <= 0 or n <= max_rows:
        return mat
    idx = [int(round(i * (n - 1) / float(max_rows - 1))) for i in range(max_rows)]
    return np.ascontiguousarray(mat[idx])


def run_image(args: dict, input_path: str) -> dict:
    sys.path.insert(0, TOOLS)
    import numpy as np
    from PIL import Image

    import llava_signal_matrix as lm  # noqa: E402  (validated extractor)

    import torch

    model_dir = args["model_dir"] or lm.STALE_DEFAULT
    t0 = time.time()
    tower, l1, l2, act, processor, meta = lm.load_model(model_dir)
    load_s = time.time() - t0
    torch.set_num_threads(int(args["threads"]))
    im = Image.open(input_path).convert("RGB")
    t1 = time.time()
    batch = lm.matrix_batch(tower, l1, l2, act, processor, [im], layer=-2)
    infer_s = time.time() - t1
    mat = np.asarray(batch[0], np.float32)  # [576, 4096]
    source_rows = int(mat.shape[0])
    mat = subsample_rows(mat, int(args["max_rows"]))
    return {
        "ok": True,
        "modality": "image",
        "rows": int(mat.shape[0]),
        "dim": int(mat.shape[1]),
        "sourceRows": source_rows,
        "source": "llava-1.5-7b vision_tower(layer=-2, drop CLS) + multi_modal_projector",
        "modelDir": model_dir,
        "image": im.size,
        "loadSeconds": round(load_s, 3),
        "inferSeconds": round(infer_s, 3),
        "perFrameSeconds": round(infer_s, 3),
        "meta": {k: meta.get(k) for k in ("visionFeatureLayer", "selectStrategy")},
        "matrix": mat,
    }


def run_audio(args: dict, input_path: str) -> dict:
    sys.path.insert(0, TOOLS)
    import numpy as np

    import audio_signal_matrix as am  # noqa: E402  (validated extractor)

    wav = am.read_wav(input_path)  # requires 16 kHz mono 16-bit wav
    t0 = time.time()
    fe = am.QwenFrontend(threads=int(args["threads"]))
    load_s = time.time() - t0
    t1 = time.time()
    frames = np.asarray(fe.matrix(wav), np.float32)  # [F, 4096]
    infer_s = time.time() - t1
    source_rows = int(frames.shape[0])
    frames = subsample_rows(frames, int(args["max_rows"]))
    return {
        "ok": True,
        "modality": "audio",
        "rows": int(frames.shape[0]),
        "dim": int(frames.shape[1]),
        "sourceRows": source_rows,
        "source": "qwen2-audio encoder+connector, 40 ms frame space",
        "frontend": "qwen2_audio",
        "hopMs": int(getattr(fe, "hop_ms", 40)),
        "loadSeconds": round(load_s, 3),
        "inferSeconds": round(infer_s, 3),
        "perFrameSeconds": round(infer_s / max(1, source_rows), 3),
        "wavSamples": int(wav.shape[0]),
        "matrix": frames,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Phoenix signal-matrix runner")
    ap.add_argument("--modality", required=True, choices=["image", "audio"])
    ap.add_argument("--input", default="")
    ap.add_argument("--input-b64", default="")
    ap.add_argument("--out-f32", required=True)
    ap.add_argument("--out-meta", required=True)
    ap.add_argument("--max-rows", type=int, default=0)
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--model-dir", default="")
    ap.add_argument("--audio-frontend", default="qwen")
    args = vars(ap.parse_args())

    import numpy as np

    started = time.time()
    meta = {
        "ok": False,
        "modality": args["modality"],
        "rows": 0,
        "dim": 0,
        "elapsedMs": 0,
        "python": sys.executable,
        "error": "",
    }
    tmp_in = ""
    try:
        input_path = args["input"]
        if not input_path and args["input_b64"]:
            blob = open(args["input_b64"], "rb").read()
            try:
                blob = base64.b64decode(blob)
            except Exception:
                pass
            suffix = ".wav" if args["modality"] == "audio" else ".img"
            fd, tmp_in = tempfile.mkstemp(suffix=suffix, prefix="phx_matrix_")
            os.close(fd)
            with open(tmp_in, "wb") as f:
                f.write(blob)
            input_path = tmp_in
        if not input_path or not os.path.exists(input_path):
            raise FileNotFoundError("input not found: %r" % (input_path,))
        if args["modality"] == "image":
            result = run_image(args, input_path)
        else:
            result = run_audio(args, input_path)
        mat = result.pop("matrix")
        os.makedirs(os.path.dirname(os.path.abspath(args["out_f32"])) or ".", exist_ok=True)
        np.ascontiguousarray(mat, dtype="<f4").tofile(args["out_f32"])
        meta.update(result)
        meta["f32Bytes"] = int(mat.size * 4)
    except Exception as exc:  # fail-open contract: meta always written
        meta["error"] = "%s: %s" % (type(exc).__name__, exc)
    finally:
        if tmp_in:
            try:
                os.unlink(tmp_in)
            except OSError:
                pass
        meta["elapsedMs"] = int(round((time.time() - started) * 1000))
        write_meta(args["out_meta"], meta)
        print(json.dumps({k: meta.get(k) for k in
                          ("ok", "modality", "rows", "dim", "sourceRows",
                           "elapsedMs", "error")}), flush=True)
    return 0 if meta.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
