#!/usr/bin/env python3
"""video_representation_probe.py — representation-layer variants A/B/C/D for the
"one top meme dominates every frame" problem (dominance 0.953), same 120 HMDB
clips, same acceptance: dominance down >=20% AND B/I not down >10%.

A. PER-CLIP NORMALIZATION
   A1 causal running mean (exclusive): x'_t = normalize(x_t - mean(x_0..x_{t-1}))
   A2 clip mean:                      x'_t = normalize(x_t - mean(x_0..x_{T-1}))
   then rebuild GLOBAL prototypes (K=16) on the transformed frames, tau=0.1.
B. PROTOTYPE COUNT K = 64, 256 (global prototypes, raw frames, tau=0.1).
C. TEMPERATURE tau in {0.05,0.15,0.5} with the best K selected from B
   (lowest dominance among K whose B/I ratio >=0.9; else lowest dominance).
D. 4096 MATRIX vs live128, same clips: LLaVA 576x4096 frame means at T=8 for
   40 clips (pre-extracted) vs live128 T=8 on the SAME clips, K=16/tau=0.1.

Everything deterministic (fixed seeds in imported module/kmeans). No product
code, no build.
Run: runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\video_representation_probe.py
"""

import glob
import importlib.util
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEG = os.path.join(ROOT, "build", "tmp", "video_meme_seg")
CACHE = os.path.join(SEG, "live128_T16.npz")
MATRIX_DIR = os.path.join(SEG, "matrix_T8_40")
OUT = os.path.join(SEG, "representation_results.json")

spec = importlib.util.spec_from_file_location(
    "seg", os.path.join(ROOT, "tools", "video_meme_segmentation.py"))
seg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seg)

TAU = 0.10
K = 16


# ------------------------------------------------------------------ helpers
def protos(feats, k):
    flat = feats.reshape(-1, feats.shape[-1])
    return seg.kmeans(flat, k)


def dists(feats, protos_, tau):
    N, T, D = feats.shape
    x = feats.reshape(-1, D)
    x = x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-8)
    z = (x @ protos_.T) / tau
    z -= z.max(axis=1, keepdims=True)
    p = np.exp(z)
    p /= p.sum(axis=1, keepdims=True)
    return p.reshape(N, T, -1)


def dominance(P):
    tops = np.argmax(P, axis=-1)                     # (N,T)
    per_clip = [max(np.bincount(tops[i], minlength=P.shape[-1])) / P.shape[1]
                for i in range(P.shape[0])]
    flat = tops.reshape(-1)
    glob = np.bincount(flat, minlength=P.shape[-1]).max() / max(1, len(flat))
    return float(np.mean(per_clip)), float(glob)


def eval_P(P):
    rows = []
    for i in range(P.shape[0]):
        tops = np.argsort(-P[i], axis=1)[:, :3]
        segs = seg.seg_js(P[i], 75)
        rows.append(seg.eval_segments(segs, P[i], tops))
    agg = {}
    for key in rows[0]:
        vals = [r[key] for r in rows if r.get(key) is not None]
        agg[key] = {"mean": float(np.mean(vals)) if vals else None,
                    "sd": float(np.std(vals)) if vals else None}
    counts = np.asarray([r["segments"] for r in rows], float)
    agg["count_stats"] = {"mean": float(counts.mean()), "var": float(counts.var())}
    return agg, rows


def measure(feats, k, tau):
    p = dists(feats, protos(feats, k), tau)
    dom_c, dom_g = dominance(p)
    agg, _ = eval_P(p)
    return {
        "K": k, "tau": tau,
        "dominance_clip": dom_c, "dominance_global": dom_g,
        "segments": agg["segments"]["mean"],
        "boundary_inner_ratio": agg["boundary_inner_ratio"]["mean"],
        "within_top3_jaccard": agg["within_top3_jaccard"]["mean"],
        "prediction_gain_G": agg["prediction_gain_G"]["mean"],
        "segments_var": agg["count_stats"]["var"],
    }


def acceptance(v, base):
    drop = (base["dominance_clip"] - v["dominance_clip"]) / max(1e-9, base["dominance_clip"])
    bi = v["boundary_inner_ratio"] or 0.0
    bbi = base["boundary_inner_ratio"] or 0.0
    ratio = bi / bbi if bbi else None
    return {"dominance_drop_rel": drop, "dominance_ok": bool(drop >= 0.20),
            "bi_ratio": ratio, "bi_ok": bool(ratio is not None and ratio >= 0.90),
            "pass": bool(drop >= 0.20 and ratio is not None and ratio >= 0.90)}


def causal_running_normalize(feats):
    """x'_t = normalize(x_t - mean(x_0..x_{t-1})); t=0 is normalize(x_0).
    Removes the per-clip static component without using future frames."""
    N, T, D = feats.shape
    out = np.zeros((N, T, D), np.float32)
    for i in range(N):
        run = np.zeros(D, np.float64)
        for t in range(T):
            v = feats[i, t].astype(np.float64)
            if t > 0:
                v = v - run / t
            n = np.linalg.norm(v)
            out[i, t] = (v / max(1e-8, n)).astype(np.float32)
            run += feats[i, t]
    return out


def clip_mean_normalize(feats):
    m = feats.mean(axis=1, keepdims=True)
    v = feats - m
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(1e-8, n)


# ------------------------------------------------------------------ main
def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--matrix-dir", default=MATRIX_DIR,
                    help="dir holding l2_shard_0.npz (use the -vsync 0 corrected dir "
                         "to re-test variant D after the duplicate-frame audit)")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--d-live-out", default=os.path.join(SEG, "live128_T8_matrix40.npz"))
    ap.add_argument("--only-d", action="store_true",
                    help="run only variant D (matrix4096 vs live128, same clips)")
    args = ap.parse_args(argv)
    matrix_dir = args.matrix_dir

    z = np.load(CACHE, allow_pickle=True)
    traj = z["live128"].astype(np.float32)
    N, T, D = traj.shape
    print("[rep] live128 T=%d clips=%d" % (T, N))

    base = measure(traj, K, TAU)
    print("[rep] baseline K=%d tau=%.2f: dom_clip=%.3f dom_global=%.3f segs=%.2f "
          "B/I=%.1f jac=%.3f G=%.4f" % (
              K, TAU, base["dominance_clip"], base["dominance_global"],
              base["segments"], base["boundary_inner_ratio"] or 0,
              base["within_top3_jaccard"], base["prediction_gain_G"]))
    out = {"n_clips": N, "frames": T, "baseline": base,
           "matrixDir": matrix_dir,
           "acceptance_rule": "dominance_clip drop>=20% AND B/I ratio>=0.90",
           "A": {}, "B": {}, "C": {}, "D": {}}
    if args.only_d:
        return _variant_d(matrix_dir, args, out)

    # ---- A per-clip normalization ----

    # ---- A per-clip normalization ----
    for name, feat in (("A1_causal_running_mean", causal_running_normalize(traj)),
                       ("A2_clip_mean", clip_mean_normalize(traj))):
        v = measure(feat, K, TAU)
        v["acceptance"] = acceptance(v, base)
        out["A"][name] = v
        print("[A] %-24s dom_clip=%.3f (drop %+.1f%%) B/I=%.1f (ratio %.2f) "
              "jac=%.3f G=%.4f pass=%s" % (
                  name, v["dominance_clip"],
                  -100 * v["acceptance"]["dominance_drop_rel"],
                  v["boundary_inner_ratio"] or 0,
                  v["acceptance"]["bi_ratio"] or 0,
                  v["within_top3_jaccard"], v["prediction_gain_G"],
                  v["acceptance"]["pass"]))

    # ---- B prototype count ----
    for k in (64, 256):
        v = measure(traj, k, TAU)
        v["acceptance"] = acceptance(v, base)
        out["B"]["K=%d" % k] = v
        print("[B] K=%-4d dom_clip=%.3f (drop %+.1f%%) B/I=%.1f (ratio %.2f) "
              "jac=%.3f G=%.4f pass=%s" % (
                  k, v["dominance_clip"], -100 * v["acceptance"]["dominance_drop_rel"],
                  v["boundary_inner_ratio"] or 0, v["acceptance"]["bi_ratio"] or 0,
                  v["within_top3_jaccard"], v["prediction_gain_G"],
                  v["acceptance"]["pass"]))

    # best K from B: lowest dominance among ratio>=0.9, else lowest dominance
    ok = [k for k, v in out["B"].items() if v["acceptance"]["bi_ok"]]
    pool = ok if ok else list(out["B"])
    best_key = min(pool, key=lambda k: out["B"][k]["dominance_clip"])
    best_k = int(best_key.split("=")[1])
    out["best_K_from_B"] = best_k
    print("[B] best K -> %d (%s)" % (best_k, "B/I ok pool" if ok else "fallback lowest dom"))

    # ---- C temperature with best K ----
    for tau in (0.05, 0.15, 0.50):
        v = measure(traj, best_k, tau)
        v["acceptance"] = acceptance(v, base)
        out["C"]["K=%d|tau=%.2f" % (best_k, tau)] = v
        print("[C] K=%-4d tau=%.2f dom_clip=%.3f (drop %+.1f%%) B/I=%.1f (ratio %.2f) "
              "jac=%.3f G=%.4f pass=%s" % (
                  best_k, tau, v["dominance_clip"],
                  -100 * v["acceptance"]["dominance_drop_rel"],
                  v["boundary_inner_ratio"] or 0, v["acceptance"]["bi_ratio"] or 0,
                  v["within_top3_jaccard"], v["prediction_gain_G"],
                  v["acceptance"]["pass"]))

    # ---- D matrix4096 vs live128 (only if extraction finished) ----
    return _variant_d(matrix_dir, args, out)


def _variant_d(matrix_dir, args, out):
    shard = os.path.join(matrix_dir, "l2_shard_0.npz")
    if os.path.isfile(shard):
        zz = np.load(shard, allow_pickle=True)
        fm = zz["frame_means"].astype(np.float32)          # (n,T,4096)
        paths = zz["paths"]
        labels = zz["labels"] if "labels" in zz.files else np.array([""] * len(paths))
        clips = [(str(l), str(p)) for l, p in zip(labels, paths)]
        print("[D] matrix T=%d clips=%d -> extracting same-clip live128 T=%d" % (
            fm.shape[1], fm.shape[0], fm.shape[1]))
        live8, _, _ = seg.extract_live128(
            clips, fm.shape[1], args.d_live_out)
        v_live = measure(live8, K, TAU)
        v_mat = measure(fm, K, TAU)
        v_mat["acceptance_vs_live128_same_clips"] = acceptance(v_mat, v_live)
        out["D"] = {"clips": int(fm.shape[0]), "frames": int(fm.shape[1]),
                    "matrixShard": os.path.relpath(shard, ROOT),
                    "live128": v_live, "matrix4096": v_mat}
        print("[D] live128 T=%d: dom_clip=%.3f B/I=%.1f jac=%.3f G=%.4f" % (
            fm.shape[1], v_live["dominance_clip"],
            v_live["boundary_inner_ratio"] or 0,
            v_live["within_top3_jaccard"], v_live["prediction_gain_G"]))
        print("[D] matrix4096: dom_clip=%.3f (drop %+.1f%%) B/I=%.1f (ratio %.2f) "
              "jac=%.3f G=%.4f pass=%s" % (
                  v_mat["dominance_clip"],
                  -100 * v_mat["acceptance_vs_live128_same_clips"]["dominance_drop_rel"],
                  v_mat["boundary_inner_ratio"] or 0,
                  v_mat["acceptance_vs_live128_same_clips"]["bi_ratio"] or 0,
                  v_mat["within_top3_jaccard"], v_mat["prediction_gain_G"],
                  v_mat["acceptance_vs_live128_same_clips"]["pass"]))
    else:
        out["D"] = {"skipped": "matrix extraction not finished: %s" % shard}
        print("[D] skipped (no %s)" % shard)

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("\nwrote", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
