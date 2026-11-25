#!/usr/bin/env python3
"""io_image_head_metrics.py - wired image-head read-out on the io_training eval set.

The measured claim of doc/v10.1/io_training.md §5.1 (cosine 1-NN top-1 0.3210 ->
0.3785, +5.75 pp) is re-derived here with the PRODUCTION head code: the raw
128-d encoder feature caches of run 20261117_2220 are streamed through
tools/io_image_head_eval.cpp (which includes io_image_head.hpp, the same header
video_model.cpp uses), and only the read-out (cosine 1-NN/5-NN + closed-form
ridge probe) stays the reference implementation from tools/io_train_head.py.

Inputs (read-only):
  runtime_store/models/io_train/20261117_2220/image/features_image.npz.{train,held}.npz
  (x = RAW 128-d ONNX encoder output, y = 200 Tiny-ImageNet classes)
  the head contract given by --contract (default: the deployed
  io_train2/20261117_2330 a_linear128 deploy contract)

Outputs (under --work-dir, default build/tmp/iohead5/eval):
  *.f32 feature matrices, eval_report.json, eval_stdout.json
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CACHE = os.path.join(ROOT, "runtime_store/models/io_train/20261117_2220/image")
DEFAULT_CONTRACT = os.path.join(
    ROOT, "runtime_store/models/io_train2/20261117_2330/image/"
          "head_a_linear128_deploy.contract.json")


def log(msg):
    print("[io-head-metrics] %s" % msg, flush=True)


def load_reader():
    """tools/io_train_head.py's metric definitions (single source of truth)."""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import io_train_head as T  # noqa: E402
    return T


def export_npz(npz_path, x_path, y_path):
    z = np.load(npz_path)
    x = np.asarray(z["x"], np.float32)
    y = np.asarray(z["y"], np.int64)
    x.tofile(x_path)
    y.astype(np.int32).tofile(y_path)
    return x, y


def run_eval(exe, contract, in_path, out_path, json_path):
    cmd = [exe, "--contract", contract, "--in", in_path, "--out", out_path,
           "--out-json", json_path]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit("eval tool failed (%d): %s\n%s" % (p.returncode, p.stdout, p.stderr))
    return json.loads(p.stdout)


def numpy_head(x, w, b):
    return (np.asarray(x, np.float32) @ w.T + b).astype(np.float32)


def numpy_head_from_contract(contract, contract_dir, x):
    """Reference forward pass for both shipped head types.

    linear: y = x @ W.T + b from the raw .f32 weightFile.
    mlp   : y = relu(x @ W1.T + b1) @ W2.T + b2 from the numpy .npz
            (W1/b1/W2/b2), exactly the tensors io_image_head.hpp reads.
    """
    wf = os.path.join(contract_dir, contract["weightFile"])
    if contract.get("type", "linear") == "mlp":
        z = np.load(wf)
        W1 = np.asarray(z["W1"], np.float32)
        b1 = np.asarray(z["b1"], np.float32)
        W2 = np.asarray(z["W2"], np.float32)
        b2 = np.asarray(z["b2"], np.float32)
        x = np.asarray(x, np.float32)
        return (np.maximum(0.0, x @ W1.T + b1) @ W2.T + b2).astype(np.float32)
    raw = open(wf, "rb").read()
    a = np.frombuffer(raw, dtype="<f4")
    ind, outd = contract["inDim"], contract["outDim"]
    w = a[: ind * outd].reshape(outd, ind)
    b = a[ind * outd: ind * outd + outd]
    return numpy_head(x, w, b)


def loo_hits(z, y, k=5):
    """Closed-set leave-one-out 1-NN/top-5: gallery == queries, self masked."""
    z = np.asarray(z, np.float32)
    n = np.linalg.norm(z, axis=1, keepdims=True)
    z = z / np.maximum(n, 1e-12)
    s = z @ z.T
    np.fill_diagonal(s, -np.inf)
    order = np.argsort(-s, axis=1)
    hit1 = y[order[:, 0]] == y
    hit5 = (y[order[:, :k]] == y[:, None]).any(axis=1)
    return hit1, hit5


def loo_metrics(z, y):
    hit1, hit5 = loo_hits(z, y, k=5)
    return {"loo_top1": float(hit1.mean()), "loo_top5": float(hit5.mean())}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--contract", default=DEFAULT_CONTRACT)
    ap.add_argument("--cache-dir", default=DEFAULT_CACHE)
    ap.add_argument("--eval-bin", default=os.path.join(ROOT, "build/tmp/iohead5/io_image_head_eval.exe"))
    ap.add_argument("--work-dir", default=os.path.join(ROOT, "build/tmp/iohead5/eval"))
    ap.add_argument("--label", default="deploy_a_linear128")
    args = ap.parse_args(argv)
    args.work_dir = os.path.abspath(args.work_dir)
    os.makedirs(args.work_dir, exist_ok=True)

    T = load_reader()
    tr = os.path.join(args.cache_dir, "features_image.npz.train.npz")
    he = os.path.join(args.cache_dir, "features_image.npz.held.npz")
    x_tr, y_tr = export_npz(tr, os.path.join(args.work_dir, "train_raw.f32"),
                            os.path.join(args.work_dir, "train_y.i32"))
    x_te, y_te = export_npz(he, os.path.join(args.work_dir, "held_raw.f32"),
                            os.path.join(args.work_dir, "held_y.i32"))
    log("cache train=%s held=%s classes=%d" % (x_tr.shape, x_te.shape, int(y_tr.max()) + 1))

    head_json = run_eval(args.eval_bin, args.contract,
                         os.path.join(args.work_dir, "train_raw.f32"),
                         os.path.join(args.work_dir, "train_head.f32"),
                         os.path.join(args.work_dir, "train_head.json"))
    run_eval(args.eval_bin, args.contract,
             os.path.join(args.work_dir, "held_raw.f32"),
             os.path.join(args.work_dir, "held_head.f32"),
             os.path.join(args.work_dir, "held_head.json"))
    h_tr = np.fromfile(os.path.join(args.work_dir, "train_head.f32"), dtype="<f4").reshape(-1, 128)
    h_te = np.fromfile(os.path.join(args.work_dir, "held_head.f32"), dtype="<f4").reshape(-1, 128)
    log("C++ head rows train=%s held=%s meanNorm=%.6f" %
        (h_tr.shape, h_te.shape, head_json["meanOutputNorm"]))

    contract = json.load(open(args.contract, encoding="utf-8"))
    contract_dir = os.path.dirname(os.path.abspath(args.contract))
    np_tr = numpy_head_from_contract(contract, contract_dir, x_tr)
    np_te = numpy_head_from_contract(contract, contract_dir, x_te)
    # The contract declares normalize=true, so both the C++ tool and the
    # reference read-out L2-normalise the head output.  Parity is therefore
    # checked in the normalised space the runtime actually returns.
    parity = float(np.max(np.abs(T.l2_normalize(np_tr) - h_tr)))

    base = T.evaluate(T.l2_normalize(x_tr), y_tr, T.l2_normalize(x_te), y_te)
    wired = T.evaluate(T.l2_normalize(h_tr), y_tr, T.l2_normalize(h_te), y_te)
    numpy_ref = T.evaluate(T.l2_normalize(np_tr), y_tr, T.l2_normalize(np_te), y_te)

    delta = {k: float(wired[k] - base[k]) for k in ("knn_top1", "knn_top5", "linear_probe_acc",
                                                    "linear_probe_mse")}
    # v10.1 MLP loader: the gate metric is the closed-set LOO on the 2,000 held
    # rows (image_head_training_v2.md §1), reported alongside the earlier
    # train-gallery read-out above.
    base_loo = loo_metrics(T.l2_normalize(x_te), y_te)
    wired_loo = loo_metrics(T.l2_normalize(h_te), y_te)
    numpy_loo = loo_metrics(T.l2_normalize(np_te), y_te)
    report = {
        "protocol": "io_train/20261117_2220 fixed file-disjoint split (doc/v10.1/io_training.md §5.1)",
        "contract": args.contract,
        "headType": contract.get("type", "linear"),
        "contractFormat": head_json.get("contractFormat"),
        "weightSha256": head_json.get("weightSha256"),
        "normalize": head_json.get("appliedNormalize"),
        "cache": {"train": tr, "held": he,
                  "trainSamples": int(len(y_tr)), "heldSamples": int(len(y_te)),
                  "classes": int(y_tr.max()) + 1, "encoderDim": int(x_tr.shape[1])},
        "cpp_head": {"rowsTrain": int(h_tr.shape[0]), "rowsHeld": int(h_te.shape[0]),
                     "meanOutputNorm": head_json["meanOutputNorm"],
                     "firstRowFingerprint": head_json["firstRowFingerprint"],
                     "maxAbsDiffVsNumpy": parity},
        "arms": {"baseline_normalize": base,
                 "wired_cpp_head": wired,
                 "numpy_reference_head": numpy_ref},
        "delta_wired_vs_baseline": delta,
        "delta_numpy_vs_baseline": {k: float(numpy_ref[k] - base[k])
                                    for k in ("knn_top1", "knn_top5",
                                              "linear_probe_acc", "linear_probe_mse")},
        "loo": {"protocol": "closed-set LOO over the 2,000 held rows, self masked (gate)",
                "baseline_normalize": base_loo,
                "wired_cpp_head": wired_loo,
                "numpy_reference_head": numpy_loo,
                "delta_wired_vs_baseline_pp": {
                    "loo_top1": float(100.0 * (wired_loo["loo_top1"] - base_loo["loo_top1"])),
                    "loo_top5": float(100.0 * (wired_loo["loo_top5"] - base_loo["loo_top5"]))}},
    }
    out = os.path.join(args.work_dir, "eval_report.json")
    json.dump(report, open(out, "w", encoding="utf-8"), indent=2)
    log("baseline   %s" % json.dumps(base, sort_keys=True))
    log("wired head %s" % json.dumps(wired, sort_keys=True))
    log("numpy ref  %s" % json.dumps(numpy_ref, sort_keys=True))
    log("delta      %s" % json.dumps(delta, sort_keys=True))
    log("LOO baseline %s" % json.dumps(base_loo, sort_keys=True))
    log("LOO wired    %s" % json.dumps(wired_loo, sort_keys=True))
    log("LOO delta    %s" % json.dumps(report["loo"]["delta_wired_vs_baseline_pp"], sort_keys=True))
    log("max|C++-numpy| = %.9g" % parity)
    log("wrote %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
