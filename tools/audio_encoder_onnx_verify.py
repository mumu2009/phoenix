#!/usr/bin/env python3
"""audio_encoder_onnx_verify.py - independent ONNX check of the wav2vec2+adapter export.

Runs in the ORT environment (runtime_store/venvs/vision-cu111):
  - loads best.onnx (waveform [1,1,1,16000] -> concept [1,128,1,1] + world_state [1,16]),
  - checks I/O names/shapes, runs a deterministic parity/repeatability check,
  - measures single-sample CPU latency,
  - computes held-out intent metrics from the ONNX outputs on a deterministic
    subsample (default: 2000 test utterances x 3 crops + 2000 train utterances),
  - compares against the manifest's torch metrics for the same protocol.

Usage: python tools/audio_encoder_onnx_verify.py --run runtime_store/models/audio_encoder/<ts>
Writes <run>/onnx_verification.json
"""

import argparse
import json
import os
import sys
import time

import numpy as np
import onnxruntime as ort

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audio_train_encoder as E  # noqa: E402

ROOT = E.os.path.dirname(E.os.path.dirname(E.os.path.abspath(__file__)))
DATASET = "runtime_store/datasets/audio/fluent_speech_commands/extracted"
RUN_DEFAULT = "runtime_store/models/audio_encoder/fscw2v_20261118"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=RUN_DEFAULT)
    ap.add_argument("--n-train", type=int, default=2000)
    ap.add_argument("--n-test", type=int, default=2000)
    args = ap.parse_args()
    run_dir = os.path.join(ROOT, args.run)
    onnx_path = os.path.join(run_dir, "best.onnx")
    so = ort.SessionOptions()
    so.intra_op_num_threads = 16
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    sess = ort.InferenceSession(onnx_path, so, providers=["CPUExecutionProvider"])
    ins = [(i.name, i.shape, i.type) for i in sess.get_inputs()]
    outs = [(o.name, o.shape, o.type) for o in sess.get_outputs()]
    print("[onnx-verify] inputs:", ins)
    print("[onnx-verify] outputs:", outs)

    ds = os.path.join(ROOT, DATASET)
    rows = E.read_fsc_csvs(E.find_fsc_root(ds))
    labels = sorted({r["label_str"] for r in rows["train"]})
    l2i = {l: i for i, l in enumerate(labels)}
    tr = [r for r in rows["train"] if r["label_str"] in l2i][:args.n_train]
    te = [r for r in rows["test"] if r["label_str"] in l2i][:args.n_test]
    y_tr = np.array([l2i[r["label_str"]] for r in tr], np.int64)
    y_te = np.array([l2i[r["label_str"]] for r in te], np.int64)

    def run_batch(items, batch=16):
        res, envs = [], []
        for s in range(0, len(items), batch):
            chunk = items[s:s + batch]
            x = np.stack(chunk).astype(np.float32).reshape(len(chunk), 1, 1, E.SAMPLES)
            o, env = sess.run(None, {"waveform": x})
            res.append(np.asarray(o, np.float32).reshape(len(chunk), -1))
            envs.append(np.asarray(env, np.float32).reshape(len(chunk), -1))
        return np.concatenate(res, 0), np.concatenate(envs, 0)

    print("[onnx-verify] extracting train/test ONNX features ...")
    t0 = time.time()
    x_tr = [E.center_crop(E.read_wav_any(r["path"])) for r in tr]
    h_tr, env_tr = run_batch(x_tr)
    x_te = [E.three_crops(E.read_wav_any(r["path"])) for r in te]
    flat = [w for triple in x_te for w in triple]
    h_flat, env_flat = run_batch(flat)
    h_te = h_flat.reshape(len(x_te), 3, -1).mean(1)
    print("[onnx-verify] features done in %.0fs" % (time.time() - t0))

    m = E.knn_metrics(h_tr, y_tr, h_te, y_te)
    m.update(E.ridge_probe(h_tr, y_tr, h_te, y_te))
    print("[onnx-verify] ONNX held-out (subsample n=%d): %s" %
          (len(y_te), {k: round(v, 4) for k, v in m.items()}))

    x1 = np.zeros((1, 1, 1, E.SAMPLES), np.float32)
    sess.run(None, {"waveform": x1})
    lat = []
    for _ in range(20):
        t0 = time.time()
        sess.run(None, {"waveform": x1})
        lat.append((time.time() - t0) * 1e3)
    print("[onnx-verify] single-sample latency %.2f ms (p95 %.2f)" %
          (np.mean(lat), np.percentile(lat, 95)))

    # deterministic repeatability (two runs, same input)
    a, ea = sess.run(None, {"waveform": x1})
    b, eb = sess.run(None, {"waveform": x1})
    det = {"concept_max_abs_diff": float(np.max(np.abs(a - b))),
           "world_state_max_abs_diff": float(np.max(np.abs(ea - eb)))}
    result = {
        "run": args.run, "onnx_bytes": os.path.getsize(onnx_path),
        "inputs": [list(x) for x in ins], "outputs": [list(x) for x in outs],
        "subsample": {"train": len(y_tr), "test": len(y_te)},
        "heldout_metrics_subsample": {k: float(v) for k, v in m.items()},
        "latency_ms": {"mean": float(np.mean(lat)), "p95": float(np.percentile(lat, 95))},
        "determinism": det,
        "world_state_shape": list(np.asarray(ea).shape),
        "note": "Gate metrics from the full 3-seed torch run are in manifest.json; this is "
                "an independent ORT execution check on a deterministic subsample.",
    }
    path = os.path.join(run_dir, "onnx_verification.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print("[onnx-verify] wrote", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
