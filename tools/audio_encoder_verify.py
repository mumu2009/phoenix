#!/usr/bin/env python3
"""audio_encoder_verify.py - independent verification of the FSC student encoder(s).

Runs in the ORT environment (runtime_store/venvs/vision-cu111):
  1. loads the exported student ONNX and the frozen in-house encoder,
  2. computes like-for-like metrics on the official FSC test split (3 793 utterances,
     10 unseen speakers) for three protocols:
       - gate: train=centre crop, test=3-crop mean (same as the head round),
       - runtime-like first-1s: what audio_model.cpp actually feeds (first 16 000 samples),
       - centre-1s: centre crop,
  3. compares ONNX-vs-torch metrics for the exported seed,
  4. reports single-sample ONNX latency.

Usage:  python tools/audio_encoder_verify.py --run runtime_store/models/audio_encoder/<ts>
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
FROZEN = "runtime_store/models/additive_jepa/speech_encoder/best.onnx"
RUN_DEFAULT = "runtime_store/models/audio_encoder/fscenc_20261118"


def session(path):
    so = ort.SessionOptions()
    so.intra_op_num_threads = 16
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    s = ort.InferenceSession(path, so, providers=["CPUExecutionProvider"])
    return s, s.get_inputs()[0].name, s.get_outputs()[0].name


def batches(items, sess, in_name, out_name, batch=256):
    out = []
    buf = np.zeros((batch, 1, 1, E.SAMPLES), np.float32)
    n = 0
    for w in items:
        buf[n, 0, 0, :] = w
        n += 1
        if n == batch:
            out.append(np.asarray(sess.run([out_name], {in_name: buf[:n]})[0], np.float32).reshape(n, -1))
            n = 0
    if n:
        out.append(np.asarray(sess.run([out_name], {in_name: buf[:n]})[0], np.float32).reshape(n, -1))
    return np.concatenate(out, 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=RUN_DEFAULT)
    args = ap.parse_args()
    run = args.run
    ds = os.path.join(ROOT, DATASET)
    labels, _ = E.load_fsc(ds)
    rows, _cols = E.read_fsc_csvs(E.find_fsc_root(ds))
    items = {s: [r for r in rows[s] if r["label_str"] in labels] for s in ("train", "test")}
    l2i = {l: i for i, l in enumerate(labels)}
    y_tr = np.array([l2i[r["label_str"]] for r in items["train"]], np.int64)
    y_te = np.array([l2i[r["label_str"]] for r in items["test"]], np.int64)
    print("[verify] loading waveforms ...")
    x_tr = []
    for r in items["train"]:
        x_tr.append(E.center_crop(E.read_wav_any(r["path"])))
    x_te, x_te_first, x_te_centre = [], [], []
    for r in items["test"]:
        a = E.read_wav_any(r["path"])
        x_te.append(E.three_crops(a))
        x_te_first.append(a[:E.SAMPLES] if a.size > E.SAMPLES else E.center_crop(a))
        x_te_centre.append(E.center_crop(a))
    print("[verify] train=%d test=%d" % (len(x_tr), len(x_te)))

    frozen_sess, fi, fo = session(os.path.join(ROOT, FROZEN))
    stud_sess, si, so_ = session(os.path.join(ROOT, run, "best.onnx"))
    print("[verify] frozen io:", frozen_sess.get_inputs()[0].shape, frozen_sess.get_outputs()[0].shape)
    print("[verify] student io:", stud_sess.get_inputs()[0].shape, stud_sess.get_outputs()[0].shape)

    out = {"run": run, "frozen": FROZEN,
           "protocols": {
               "gate": "train=centre 1 s, test=3-crop mean (head-round protocol)",
               "runtime_like_first_1s": "train=centre, test=first 16 000 samples (what audio_model.cpp feeds)",
               "centre_1s": "train=centre, test=centre 1 s"}}
    f_tr = batches(x_tr, frozen_sess, fi, fo)
    s_tr = batches(x_tr, stud_sess, si, so_)

    def metrics(tr, te):
        m = E.knn_metrics(tr, y_tr, te, y_te)
        m.update(E.ridge_probe(tr, y_tr, te, y_te))
        return {k: float(v) for k, v in m.items()}

    res = {}
    t0 = time.time()
    f_te_c = batches([w for triple in x_te for w in triple], frozen_sess, fi, fo)
    f_te = f_te_c.reshape(len(x_te), 3, -1).mean(1)
    res["frozen_gate"] = metrics(f_tr, f_te)
    s_te_c = batches([w for triple in x_te for w in triple], stud_sess, si, so_)
    s_te = s_te_c.reshape(len(x_te), 3, -1).mean(1)
    res["student_gate"] = metrics(s_tr, s_te)
    print("[verify] gate (%.0fs)" % (time.time() - t0))
    for tag, xt, sess, inn, outn in (("first_1s", x_te_first, frozen_sess, fi, fo),
                                     ("first_1s", x_te_first, stud_sess, si, so_),
                                     ("centre_1s", x_te_centre, frozen_sess, fi, fo),
                                     ("centre_1s", x_te_centre, stud_sess, si, so_)):
        who = "frozen" if sess is frozen_sess else "student"
        key = who + "_" + tag
        if key in res:
            continue
        te = batches(xt, sess, inn, outn)
        res[key] = metrics(s_tr if who == "student" else f_tr, te)
        print("[verify]", key, {k: round(v, 4) for k, v in res[key].items()})
    out["metrics"] = res

    manifest = json.load(open(os.path.join(ROOT, run, "manifest.json"), encoding="utf-8"))
    runs = {r["seed"]: r for r in manifest["seeds_runs"]}
    best = max(runs.values(), key=lambda r: r["knn_top1"])
    out["exported_seed"] = best["seed"]
    out["torch_metrics_exported_seed"] = {k: best[k] for k in
                                          ("knn_top1", "knn_top5", "linear_probe_acc")}
    out["onnx_vs_torch_delta"] = {k: res["student_gate"][k] - best[k] for k in
                                  ("knn_top1", "knn_top5", "linear_probe_acc")}
    out["gate_pass_same_protocol"] = all(res["student_gate"][k] > res["frozen_gate"][k]
                                        for k in ("knn_top1", "knn_top5", "linear_probe_acc"))

    x1 = np.zeros((1, 1, 1, E.SAMPLES), np.float32)
    stud_sess.run([so_], {si: x1})
    ts = []
    for _ in range(20):
        t0 = time.time()
        stud_sess.run([so_], {si: x1})
        ts.append((time.time() - t0) * 1e3)
    out["latency_ms"] = {"mean": float(np.mean(ts)), "p95": float(np.percentile(ts, 95))}
    print("[verify] student latency %.2f ms (p95 %.2f)" %
          (out["latency_ms"]["mean"], out["latency_ms"]["p95"]))
    out["gate_same_protocol"] = out.pop("gate_pass_same_protocol")
    path = os.path.join(ROOT, run, "onnx_verification.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print("[verify] gate PASS:", out["gate_same_protocol"], "| wrote", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
