#!/usr/bin/env python3
"""Train the A4 width bridge: 128-d concept rows -> 4096-d hidden rows.

A1/A4 gap: text missions only produce 128-d memeSet rows
(``memeSetToUnitQuery(..., io.decomp.unitQueryDim=128)``).  The gateway drops
them (``poolPayloadUnitRows`` width check) because the patched llama-server
only consumes rows of exactly ``n_embd`` floats.  This script fits the linear
projector ``P: R^128 -> R^4096`` from the only paired data we have:

  build/tmp/video_meme_seg/matrix_T8_40/l2_shard_0.npz
      live128     (40, 8, 128)    per-frame 128-d concept vector
      frame_means (40, 8, 4096)   per-frame mean of the patched server's
                                  hidden rows (the space context_units live in)

Ridge regression (closed form), clip-grouped 5-fold CV.  The reported metrics
are honest: with 320 pairs for 524,288 parameters the map is *underdetermined*;
held-out cosine says how much of the 128-d view is linearly recoverable in the
hidden space.  The shipped artifact is only the plumbing that lets the width
check pass; quality remains an A2/A4 experiment.

Outputs (paths are CLI options):
  <out>.f32   binary: magic "PHXPROJ1", int32 inDim, int32 outDim,
              outDim*inDim float32 row-major (outDim rows x inDim cols),
              outDim float32 bias
  <out>.json  training metadata + CV metrics (tracked in doc/)

Usage:
  python tools/train_unit_projector.py \
      --live build/tmp/video_meme_seg/matrix_T8_40/l2_shard_0.npz \
      --out config/io/unit_proj_128_4096
"""
import argparse
import hashlib
import json
import os
import struct

import numpy as np


def cosine_rows(pred, true, eps=1e-8):
    p = pred / (np.linalg.norm(pred, axis=1, keepdims=True) + eps)
    t = true / (np.linalg.norm(true, axis=1, keepdims=True) + eps)
    return float(np.mean(np.sum(p * t, axis=1)))


def centered_cosine(pred, true, eps=1e-8):
    """Cosine after removing the *true* global mean direction.

    The 4096-d frame means are dominated by one common direction, so raw
    cosine ~0.97 is already reached by predicting the global mean.  The
    honest signal metric is the cosine of the residual off that mean.
    """
    tm = true.mean(axis=0, keepdims=True)
    return cosine_rows(pred - tm, true - tm, eps)


def residual_r2(pred, true):
    tm = true.mean(axis=0, keepdims=True)
    pc = pred - tm
    tc = true - tm
    ss_res = float(np.sum((pc - tc) ** 2))
    ss_tot = float(np.sum(tc ** 2))
    return 1.0 - ss_res / (ss_tot + 1e-12)


def fit_ridge(x, y, lam):
    """Closed-form ridge with intercept. x: (n,in) y: (n,out)."""
    xm = x.mean(axis=0)
    ym = y.mean(axis=0)
    xc = x - xm
    yc = y - ym
    a = xc.T @ xc + lam * np.eye(x.shape[1], dtype=np.float64)
    b = xc.T @ yc
    w = np.linalg.solve(a, b)              # (in, out)
    bias = ym - xm @ w
    return w, bias


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", required=True,
                    help="npz containing live128 (N,T,128) and frame_means (N,T,4096)")
    ap.add_argument("--out", required=True, help="output prefix (no extension)")
    ap.add_argument("--lambdas", default="0.01,0.1,1,10,100,1000")
    ap.add_argument("--folds", type=int, default=5)
    args = ap.parse_args()

    z = np.load(args.live, allow_pickle=True)
    x = np.asarray(z["live128"], dtype=np.float64)
    y = np.asarray(z["frame_means"], dtype=np.float64)
    if x.ndim != 3 or y.ndim != 3:
        raise SystemExit("expected live128 (N,T,D) and frame_means (N,T,D2)")
    clips, frames, in_dim = x.shape
    out_dim = y.shape[2]
    labels = z["labels"] if "labels" in z.files else np.array([""] * clips)
    paths = z["paths"] if "paths" in z.files else np.array([""] * clips)

    xf = x.reshape(clips * frames, in_dim)
    yf = y.reshape(clips * frames, out_dim)
    # per-feature standardisation is folded into P afterwards
    xs = xf.std(axis=0)
    xs[xs < 1e-8] = 1.0
    xz = xf / xs

    rng = np.random.default_rng(20261121)
    clip_idx = np.repeat(np.arange(clips), frames)
    order = rng.permutation(clips)
    folds = np.array_split(order, args.folds)
    lambdas = [float(v) for v in args.lambdas.split(",")]

    results = []
    for lam in lambdas:
        fold_cos, fold_clip_cos, fold_norm_ratio = [], [], []
        fold_ccos, fold_r2 = [], []
        for f in range(args.folds):
            test_clips = folds[f]
            test = np.isin(clip_idx, test_clips)
            train = ~test
            w, bias = fit_ridge(xz[train], yf[train], lam)
            pred = xz[test] @ w + bias
            fold_cos.append(cosine_rows(pred, yf[test]))
            fold_ccos.append(centered_cosine(pred, yf[test]))
            fold_r2.append(residual_r2(pred, yf[test]))
            # clip-mean (what a pooled soft position actually sees)
            pc = pred.reshape(-1, frames, out_dim).mean(axis=1)
            tc = yf[test].reshape(-1, frames, out_dim).mean(axis=1)
            fold_clip_cos.append(cosine_rows(pc, tc))
            fold_norm_ratio.append(
                float(np.mean(np.linalg.norm(pred, axis=1)) /
                      (np.mean(np.linalg.norm(yf[test], axis=1)) + 1e-8)))
        # shuffled control: same map, mismatched frames
        w, bias = fit_ridge(xz, yf, lam)
        pred = xz @ w + bias
        perm = rng.permutation(len(yf))
        shuffled = cosine_rows(pred[perm], yf)
        results.append({
            "lambda": lam,
            "cv_row_cosine_mean": float(np.mean(fold_cos)),
            "cv_row_cosine_folds": [round(v, 4) for v in fold_cos],
            "cv_centered_cosine_mean": float(np.mean(fold_ccos)),
            "cv_centered_cosine_folds": [round(v, 4) for v in fold_ccos],
            "cv_residual_r2_mean": float(np.mean(fold_r2)),
            "cv_clip_cosine_mean": float(np.mean(fold_clip_cos)),
            "cv_clip_cosine_folds": [round(v, 4) for v in fold_clip_cos],
            "cv_norm_ratio_mean": float(np.mean(fold_norm_ratio)),
            "shuffled_row_cosine": shuffled,
        })

    best = max(results, key=lambda r: r["cv_centered_cosine_mean"])
    lam = best["lambda"]
    w, bias = fit_ridge(xz, yf, lam)
    # fold the per-feature standardisation back into P
    w_raw = w / xs[:, None]                     # (in, out)
    scale = float(np.mean(np.linalg.norm(yf, axis=1)) /
                  (np.mean(np.linalg.norm(xz @ w + bias, axis=1)) + 1e-8))
    w_final = (w_raw * scale).astype(np.float32)
    bias_final = (bias * scale).astype(np.float32)
    # bias must be recomputed in raw-x space: y = (x/xs) @ w + b -> x @ w_raw + b
    pred_final = xf @ w_final.astype(np.float64) + bias_final.astype(np.float64)
    final_cos = cosine_rows(pred_final, yf)
    final_ccos = centered_cosine(pred_final, yf)
    final_r2 = residual_r2(pred_final, yf)
    mean_cos = cosine_rows(np.repeat(yf.mean(axis=0, keepdims=True),
                                     len(yf), axis=0), yf)
    # how much of the target is just the common mean direction?
    common_share = float(np.linalg.norm(yf.mean(axis=0)) /
                         (np.mean(np.linalg.norm(yf, axis=1)) + 1e-8))
    informative = (best["cv_centered_cosine_mean"] >
                   best["shuffled_row_cosine"] * 0.0 + 0.2 and
                   best["cv_residual_r2_mean"] > 0.0)
    # (out,in) row-major, so P @ x
    p = np.ascontiguousarray(w_final.T)          # (out_dim, in_dim)
    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    f32_path = args.out + ".f32"
    with open(f32_path, "wb") as fh:
        fh.write(b"PHXPROJ1")
        fh.write(struct.pack("<ii", in_dim, out_dim))
        fh.write(p.astype("<f4").tobytes())
        fh.write(bias_final.astype("<f4").tobytes())
    sha = hashlib.sha256(open(f32_path, "rb").read()).hexdigest()
    meta = {
        "kind": "unit-projector-128-to-4096",
        "createdAt": "2026-11-21",
        "purpose": "A4 width bridge: 128-d memeSet rows -> n_embd hidden rows",
        "method": "ridge regression, clip-grouped 5-fold CV, per-feature std, "
                  "global norm rescale",
        "inDim": int(in_dim),
        "outDim": int(out_dim),
        "params": int(in_dim * out_dim + out_dim),
        "pairs": int(len(yf)),
        "clips": int(clips),
        "framesPerClip": int(frames),
        "lambda": lam,
        "normScale": round(scale, 6),
        "cv": results,
        "best": best,
        "final_train_row_cosine": round(final_cos, 4),
        "final_train_centered_cosine": round(final_ccos, 4),
        "final_train_residual_r2": round(final_r2, 4),
        "mean_row_cosine": round(mean_cos, 4),
        "commonMeanNormShare": round(common_share, 4),
        "informative": bool(informative),
        "sourceNpz": os.path.abspath(args.live),
        "sourceClasses": sorted(set(str(v) for v in labels)),
        "artifact": {
            "path": os.path.basename(f32_path),
            "bytes": os.path.getsize(f32_path),
            "sha256": sha,
            "layout": "magic PHXPROJ1 | int32 inDim | int32 outDim | "
                      "outDim*inDim f32 row-major (out x in) | outDim f32 bias",
        },
        "honestCaveat": (
            "320 pairs vs 524,288 parameters: the linear map is underdetermined; "
            "CV cosine is a lower bound on what the 128-d view carries, not a "
            "quality claim.  Rows are delivery plumbing until the A2/A4 rig "
            "shows a benefit."),
    }
    with open(args.out + ".json", "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
        fh.write("\n")
    print(json.dumps({k: meta[k] for k in
                      ("inDim", "outDim", "lambda", "final_train_row_cosine",
                       "mean_row_cosine", "artifact")}, indent=2))
    print("best:", json.dumps(best, indent=2))
    print("wrote", f32_path, args.out + ".json")


if __name__ == "__main__":
    main()
