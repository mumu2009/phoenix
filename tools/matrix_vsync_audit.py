#!/usr/bin/env python3
"""matrix_vsync_audit.py - the 4096-d LLaVA matrix path's `-vsync 0` audit.

WHY
---
`tools/video_meme_segmentation.py::decode_frames` was found to omit ffmpeg's
`-vsync 0`, so every "T-frame" video cache silently held ~T/step DISTINCT images
(128-d segmentation PASS invalidated: 74.8% duplicate frames,
`doc/v10.1/video_segmentation_corrected.md`).  The 4096-d matrix extractor
(`tools/llava_signal_matrix.py::decode_clip_frames`) is a SEPARATE private copy
of the same command and had the same omission until this audit.  Everything
downstream of `matrix_T8_40` therefore has to be re-checked:

  * duplicate frame fraction per clip (exact and cos > 0.9999)
  * the frame-transition redundancy statistic (adjacent-meme JS < 1e-3)
  * whether the unit-row / media-seed rows change materially (cos to old rows)
  * the A4 projector training pairs (`live128` vs `frame_means`)

SUBCOMMANDS
-----------
  audit     duplicate table for every cached 4096 matrix npz on disk
  physics   decode the same clips with/without `-vsync 0`, prove which command
            produced the cache (pixel-unique counts + LLaVA row match), then
            encode the corrected frames of those clips
  reextract 40 clips x 8 frames re-extracted WITH `-vsync 0`
            -> build/tmp/video_meme_seg/matrix_T8_40_vsync0/l2_shard_0.npz
  compare   old vs corrected rows: duplicate fraction, transition redundancy,
            per-row cosine to the old rows, unit-row (A1 media seed) simulation
  all       physics -> reextract -> audit -> compare, then write the JSON+MD

Everything is CPU-only, read-only w.r.t. product code; caches are written under
build/tmp/video_meme_seg/ (gitignored).

Run (the vision venv has torch/transformers/safetensors/onnxruntime):
  runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\matrix_vsync_audit.py all
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEG = os.path.join(ROOT, "build", "tmp", "video_meme_seg")
OLD_M40 = os.path.join(SEG, "matrix_T8_40", "l2_shard_0.npz")
NEW_DIR = os.path.join(SEG, "matrix_T8_40_vsync0")
NEW_M40 = os.path.join(NEW_DIR, "l2_shard_0.npz")
OUT_JSON = os.path.join(SEG, "matrix_vsync_audit.json")
COMPARE_JSON = os.path.join(SEG, "matrix_vsync_compare.json")
PHYS_JSON = os.path.join(SEG, "matrix_vsync_physics.json")

DUP_COS = 0.9999
TAU = 0.10
K_PROTO = 16
SEED = 20261121
FRAME_N = 8


def log(m):
    print("[mvsync] " + m, flush=True)


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def l2n(x, eps=1e-8):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), eps)


# ---------------------------------------------------------------- duplicate audit
def dup_audit(traj, cos_thr=DUP_COS):
    """Per-clip duplicate frames for a (N,T,D) trajectory.

    A frame is a duplicate when it repeats an earlier frame in the same clip:
      exact  : max|u_j - u_i| < 1e-7 on the L2-normalised vectors
               (identical decoded pixels -> identical encoder output)
      near   : cosine(u_j, u_i) > cos_thr
    The headline fraction uses the near-duplicate rule (per the audit request);
    the exact count is reported too because it is the unit-test-grade signal.
    """
    traj = np.asarray(traj, np.float32)
    N, T, _ = traj.shape
    u = l2n(traj)
    rows = []
    uniq_cos, uniq_exact, consec = [], [], []
    for i in range(N):
        keep = []
        for j in range(T):
            sims = [float(np.dot(u[i, j], u[i, k])) for k in keep]
            if not any(s > cos_thr for s in sims):
                keep.append(j)
        uniq_cos.append(len(keep))
        seen = []
        for j in range(T):
            if not any(float(np.abs(u[i, j] - s).max()) < 1e-7 for s in seen):
                seen.append(u[i, j])
        uniq_exact.append(len(seen))
        c = (u[i, 1:] * u[i, :-1]).sum(axis=1)
        consec.append(float(np.mean(c > cos_thr)))
        rows.append({"clip": i, "unique_frames_cos": len(keep), "unique_frames_exact": len(seen),
                     "duplicate_fraction_cos": round(1.0 - len(keep) / T, 4),
                     "duplicate_fraction_exact": round(1.0 - len(seen) / T, 4),
                     "consecutive_dup_rate": round(consec[-1], 4),
                     "max_cos_to_prev_frame": round(float(np.max(c)), 6)})
    uniq_cos = np.asarray(uniq_cos)
    uniq_exact = np.asarray(uniq_exact)
    hist = {int(k): int(v) for k, v in zip(*np.unique(uniq_cos, return_counts=True))}
    return {
        "clips": int(N), "frames": int(T), "cos_threshold": cos_thr,
        "unique_frames_per_clip_mean": float(uniq_cos.mean()),
        "unique_frames_per_clip_exact_mean": float(uniq_exact.mean()),
        "unique_frames_per_clip_min": int(uniq_cos.min()),
        "unique_frames_per_clip_max": int(uniq_cos.max()),
        "duplicate_frame_fraction": float(1.0 - uniq_cos.mean() / T),
        "duplicate_frame_fraction_exact": float(1.0 - uniq_exact.mean() / T),
        "consecutive_frame_duplicate_rate": float(np.mean(consec)),
        "unique_count_histogram": hist,
        "per_clip": rows,
    }


# ------------------------------------------------------------- transition stat
def kmeans(x, k, seed=SEED, iters=40):
    rng = np.random.RandomState(seed)
    x = l2n(x)
    c = x[rng.choice(len(x), size=min(k, len(x)), replace=False)].copy()
    lab = np.zeros(len(x), np.int64)
    for _ in range(iters):
        new = np.argmax(x @ c.T, axis=1)
        if np.array_equal(new, lab):
            break
        lab = new
        for j in range(len(c)):
            m = lab == j
            if m.any():
                c[j] = x[m].mean(axis=0)
                c[j] /= max(1e-8, np.linalg.norm(c[j]))
    return c


def js(p, q):
    p = np.asarray(p, float); q = np.asarray(q, float)
    p = p / max(1e-12, p.sum()); q = q / max(1e-12, q.sum())
    m = 0.5 * (p + q)

    def kl(a, b):
        nz = a > 0
        return float(np.sum(a[nz] * np.log(a[nz] / np.maximum(b[nz], 1e-12))))

    return 0.5 * kl(p, m) + 0.5 * kl(q, m)


def meme_dists(traj, protos):
    x = l2n(np.asarray(traj, np.float32))
    z = (x @ protos.T) / TAU
    z -= z.max(axis=1, keepdims=True)
    p = np.exp(z)
    return p / p.sum(axis=1, keepdims=True)


def transition_stats(traj, k=K_PROTO):
    """Replicates tools/video_meme_seg_transition.py's redundant-frame statistic.

    Global K prototypes on all frames (L2-normalised), tau=0.1 softmax(cos),
    then fraction of adjacent transitions with JS(p_t, p_t+1) < 1e-3.
    """
    traj = np.asarray(traj, np.float32)
    N, T, _ = traj.shape
    protos = kmeans(traj.reshape(-1, traj.shape[-1]), k)
    P = [meme_dists(traj[i], protos) for i in range(N)]
    gaps, cosn = [], []
    u = l2n(traj)
    for i in range(N):
        for t in range(T - 1):
            gaps.append(js(P[i][t], P[i][t + 1]))
            cosn.append(float(np.dot(u[i, t], u[i, t + 1])))
    gaps = np.asarray(gaps)
    cosn = np.asarray(cosn)
    return {
        "K": k, "tau": TAU, "transitions": int(len(gaps)),
        "redundant_frame_fraction_js_lt_1e_3": float(np.mean(gaps < 1e-3)),
        "mean_js": float(np.mean(gaps)),
        "median_js": float(np.median(gaps)),
        "mean_adjacent_cosine": float(np.mean(cosn)),
        "min_adjacent_cosine": float(np.min(cosn)),
        "nonzero_gap_transitions": int(np.sum(gaps > 0)),
    }


def rel_delta(traj):
    """Adjacent-frame relative L2 change (model-free redundancy number)."""
    x = np.asarray(traj, np.float32)
    d = np.linalg.norm(x[:, 1:] - x[:, :-1], axis=2)
    n = np.maximum(np.linalg.norm(x[:, :-1], axis=2), 1e-8)
    return {"mean_relative_l2_delta": float(np.mean(d / n)),
            "median_relative_l2_delta": float(np.median(d / n))}


# ---------------------------------------------------------------- paths helpers
def load_npz(p):
    z = np.load(p, allow_pickle=True)
    return {k: z[k] for k in z.files}


def encode_frames(enc, frames):
    """frames (T,res,res,3) uint8 -> (T,4096) LLaVA mean-token rows."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import llava_signal_matrix as lm
    from PIL import Image
    ims = [Image.fromarray(f) for f in frames]
    out = lm.matrix_batch(enc.tower, enc.l1, enc.l2, enc.act, enc.processor, ims)
    return out.mean(axis=1)


class Enc:
    """Small wrapper so encode_frames does not need to re-load the tower."""

    def __init__(self, threads=16):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import llava_signal_matrix as lm
        self.tower, self.l1, self.l2, self.act, self.processor, self.meta = lm.load_model(lm.STALE_DEFAULT)
        import torch
        torch.set_num_threads(int(threads))


# ------------------------------------------------------------------- physics
def physics_cmd(n=6):
    """Decode sample clips both ways; prove which command produced the cache.

    For each clip: legacy (no -vsync) and fixed (-vsync 0) pixel-unique counts,
    and (for the first `n` clips) LLaVA rows of the same frames compared with
    the CACHED frame_means rows.  The cache must match the LEGACY frames.
    """
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import llava_signal_matrix as lm
    ff = lm._ffmpeg_exe()
    old = load_npz(OLD_M40)
    paths = [str(p).replace("/", os.sep) for p in old["paths"]]
    enc = Enc()
    picks = list(range(min(n, len(paths))))
    rows = []
    for i in picks:
        p = paths[i]
        steps = []
        legacy = lm.decode_clip_frames(ff, p, FRAME_N, vsync0=False, step_out=steps)
        fixed = lm.decode_clip_frames(ff, p, FRAME_N, vsync0=True)
        lu = len({tuple(f.reshape(-1)) for f in legacy})
        fu = len({tuple(f.reshape(-1)) for f in fixed})
        rec = {"clip": i, "path": p, "step": steps[0], "frames": FRAME_N,
               "legacy_unique_pixels": lu, "fixed_unique_pixels": fu,
               "legacy_duplicate_fraction": round(1.0 - lu / FRAME_N, 4),
               "fixed_duplicate_fraction": round(1.0 - fu / FRAME_N, 4)}
        # row-level provenance: cache row j vs LLaVA(fixed_j) / LLaVA(legacy_j)
        t0 = time.time()
        old_rows = old["frame_means"][i]
        fix_rows = encode_frames(enc, fixed)
        leg_rows = encode_frames(enc, legacy)
        cos_fix = l2n(fix_rows) @ l2n(old_rows).T   # (fixed_j , old_j)
        cos_leg = l2n(leg_rows) @ l2n(old_rows).T
        rec["cos_old_vs_fixed_diag"] = [round(float(cos_fix[j, j]), 6) for j in range(FRAME_N)]
        rec["cos_old_vs_legacy_diag"] = [round(float(cos_leg[j, j]), 6) for j in range(FRAME_N)]
        rec["cos_old_vs_fixed_best"] = [round(float(cos_fix[j].max()), 6) for j in range(FRAME_N)]
        rec["cos_old_vs_legacy_best"] = [round(float(cos_leg[j].max()), 6) for j in range(FRAME_N)]
        rec["old_rows_identity"] = "all old rows == row0: %s" % bool(
            np.allclose(l2n(old_rows), l2n(old_rows)[0], atol=1e-5))
        rec["seconds"] = round(time.time() - t0, 1)
        rows.append(rec)
        log("physics clip %d step=%d legacy_unique=%d fixed_unique=%d "
            "cos(old,legacy)_diag_min=%.4f cos(old,fixed)_diag_min=%.4f"
            % (i, steps[0], lu, fu, min(rec["cos_old_vs_legacy_diag"]),
               min(rec["cos_old_vs_fixed_diag"])))
    # summary: which command explains the cache?
    leg_min = float(np.mean([min(r["cos_old_vs_legacy_diag"]) for r in rows]))
    fix_min = float(np.mean([min(r["cos_old_vs_fixed_diag"]) for r in rows]))
    out = {
        "createdAt": now(), "clips": len(rows),
        "command_legacy": [ff, "-hide_banner", "-loglevel", "error", "-i", "<clip>",
                           "-vf", "select='not(mod(n,step))',scale=336:336",
                           "-frames:v", "8", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
        "command_fixed": [ff, "-hide_banner", "-loglevel", "error", "-i", "<clip>",
                          "-vf", "select='not(mod(n,step))',scale=336:336",
                          "-frames:v", "8", "-vsync", "0",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
        "per_clip": rows,
        "mean_min_cos_old_vs_legacy_diag": round(leg_min, 6),
        "mean_min_cos_old_vs_fixed_diag": round(fix_min, 6),
        "verdict": ("cache matches the LEGACY (no -vsync 0) decode"
                    if leg_min > fix_min and leg_min > 0.999 else
                    "cache matches the FIXED decode" if fix_min > 0.999 else
                    "ambiguous: neither command reproduces the cache rows"),
    }
    with open(PHYS_JSON, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    log("physics: %s (legacy min cos %.6f, fixed min cos %.6f)"
        % (out["verdict"], leg_min, fix_min))
    return out


# ------------------------------------------------------------------ reextract
def reextract(threads=16, frames=FRAME_N, batch=8):
    """Re-extract the SAME 40 clips x 8 frames with `-vsync 0`.

    Mirrors llava_signal_matrix.run_l2_extract exactly except for the decoder
    flag, so old and new differ only in the ffmpeg invocation.
    """
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import llava_signal_matrix as lm
    import torch
    from PIL import Image
    import onnxruntime as ort

    old = load_npz(OLD_M40)
    paths = [str(p).replace("/", os.sep) for p in old["paths"]]
    labels = [str(x) for x in old["labels"]]
    ff = lm._ffmpeg_exe()
    tower, l1, l2, act, processor, meta = lm.load_model(lm.STALE_DEFAULT)
    torch.set_num_threads(int(threads))
    so = ort.SessionOptions(); so.intra_op_num_threads = int(threads); so.log_severity_level = 3
    enc = ort.InferenceSession(os.path.join(
        ROOT, "runtime_store", "models", "additive_jepa", "vision_encoder", "best.onnx"), so,
        providers=["CPUExecutionProvider"])
    mean_in = np.array([0.485, 0.456, 0.406], np.float32).reshape(3, 1, 1)
    std_in = np.array([0.229, 0.224, 0.225], np.float32).reshape(3, 1, 1)
    N = len(paths)
    means = np.zeros((N, frames, 4096), np.float32)
    live = np.zeros((N, frames, 128), np.float32)
    steps = []
    t0 = time.time()
    for k, p in enumerate(paths):
        st = []
        fr = lm.decode_clip_frames(ff, p, frames, vsync0=True, step_out=st)
        steps.append(st[0])
        ims = [Image.fromarray(f) for f in fr]
        mat = lm.matrix_batch(tower, l1, l2, act, processor, ims)
        means[k] = mat.mean(axis=1)
        for j, im in enumerate(ims):
            x = np.asarray(im.resize((224, 224)), np.float32) / 255.0
            x = ((np.transpose(x, (2, 0, 1)) - mean_in) / std_in)[None, ...]
            live[k, j] = np.asarray(enc.run(["concept"], {"pixel_values": x})[0],
                                    np.float32).reshape(-1)
        if (k + 1) % 10 == 0 or k + 1 == N:
            el = time.time() - t0
            log("reextract %d/%d clips (%.0fs, %.2fs/frame)"
                % (k + 1, N, el, el / ((k + 1) * frames)))
    os.makedirs(NEW_DIR, exist_ok=True)
    audit = dup_audit(means)
    stamp = {"duplicate_frame_fraction": audit["duplicate_frame_fraction"],
             "unique_frames_per_clip_mean": audit["unique_frames_per_clip_mean"],
             "unique_count_histogram": audit["unique_count_histogram"]}
    np.savez_compressed(NEW_M40, frame_means=means, live128=live,
                        labels=np.array(labels), paths=np.array(paths),
                        frame_mode=np.array("vsync0"),
                        dup_audit=np.array(json.dumps(stamp)),
                        steps=np.array(steps, np.int32))
    sec = time.time() - t0
    side = {"createdAt": now(), "clips": N, "frames": frames, "frameMode": "vsync0",
            "source": "tools/matrix_vsync_audit.py reextract (llava_signal_matrix with -vsync 0)",
            "seconds": sec, "perFrameSeconds": sec / (N * frames),
            "steps": steps, "dupAudit": {k: audit[k] for k in
                                          ("unique_frames_per_clip_mean",
                                           "duplicate_frame_fraction",
                                           "duplicate_frame_fraction_exact",
                                           "unique_count_histogram")},
            "modelDir": lm.STALE_DEFAULT, "out": os.path.relpath(NEW_M40, ROOT)}
    with open(NEW_M40 + ".json", "w", encoding="utf-8") as fh:
        json.dump(side, fh, indent=2)
    log("reextract -> %s (dup fraction %.4f, %.1fs)" %
        (NEW_M40, audit["duplicate_frame_fraction"], sec))
    return side


# -------------------------------------------------------------------- compare
def unit_row_sim(rows, k=8, pool="gist", dedup_cos=0.99, norm_target=0.55):
    """Mimic the gateway's row path for the A1 media seed.

    rows: (R,4096) -> dedup (first-kept, cos>dedup_cos dropped) -> gist pooling to
    K soft positions -> rescale each to norm_target.  Returns the diagnostics a
    duplicate-degenerate row set would show.
    """
    x = np.asarray(rows, np.float32)
    u = l2n(x)
    kept = []
    for j in range(len(u)):
        if not any(float(np.dot(u[j], u[i])) > dedup_cos for i in kept):
            kept.append(j)
    xd = x[kept]
    # gist pooling (pos0 = mean of all rows, rest = contiguous block means)
    pos = [xd.mean(axis=0)]
    if k > 1 and len(xd) > 1:
        blocks = np.array_split(np.arange(len(xd)), k - 1)
        pos += [xd[b].mean(axis=0) for b in blocks if len(b)]
    pos = np.stack(pos)
    pos = l2n(pos) * norm_target
    pair = l2n(xd) @ l2n(xd).T
    return {
        "rows_in": int(len(x)), "rows_after_dedup": int(len(xd)),
        "dedup_cos": dedup_cos,
        "pooled_positions": int(len(pos)),
        "mean_pairwise_cosine_rows": float((pair.sum() - len(pair)) / max(1, len(pair) ** 2 - len(pair))),
        "max_pairwise_cosine_rows": float(pair.max()),
        "rank_rows": int(np.linalg.matrix_rank(xd)) if len(xd) > 1 else 1,
        "mean_row_norm_raw": float(np.linalg.norm(x, axis=1).mean()),
        "positions_after_pool_mean_cos": float(
            (l2n(pos) @ l2n(pos).T).sum() - len(pos)) / max(1, len(pos) ** 2 - len(pos)),
    }


def compare():
    old = load_npz(OLD_M40)
    if not os.path.exists(NEW_M40):
        raise SystemExit("missing corrected cache %s (run reextract first)" % NEW_M40)
    new = load_npz(NEW_M40)
    oldm = np.asarray(old["frame_means"], np.float32)   # (40,8,4096)
    newm = np.asarray(new["frame_means"], np.float32)
    oldl = np.asarray(old["live128"], np.float32)
    newl = np.asarray(new["live128"], np.float32)
    same_paths = all(str(a).replace("/", os.sep) == str(b).replace("/", os.sep)
                     for a, b in zip(old["paths"], new["paths"]))
    out = {"createdAt": now(), "pathsIdentical": bool(same_paths),
           "shapes": {"old": list(oldm.shape), "new": list(newm.shape)}}
    # ---- duplicates
    out["duplicates_old_matrix4096"] = dup_audit(oldm)
    out["duplicates_new_matrix4096"] = dup_audit(newm)
    out["duplicates_old_live128"] = dup_audit(oldl)
    out["duplicates_new_live128"] = dup_audit(newl)
    # ---- transition redundancy (the 88.7%-family statistic)
    out["transitions_old_matrix4096"] = transition_stats(oldm)
    out["transitions_new_matrix4096"] = transition_stats(newm)
    out["transitions_old_live128"] = transition_stats(oldl)
    out["transitions_new_live128"] = transition_stats(newl)
    out["relative_delta_old_matrix4096"] = rel_delta(oldm)
    out["relative_delta_new_matrix4096"] = rel_delta(newm)
    # ---- materiality: does the row content change?
    N, T, D = oldm.shape
    cos_diag = np.zeros((N, T))
    best = np.zeros((N, T))
    for i in range(N):
        c = l2n(newm[i]) @ l2n(oldm[i]).T         # new_j vs old_j
        cos_diag[i] = np.diag(c)
        best[i] = c.max(axis=1)
    # clip-mean rows (what a pooled clip position sees)
    cm_o = l2n(oldm.mean(axis=1))
    cm_n = l2n(newm.mean(axis=1))
    # 4096-d frame means are dominated by one common direction (A1 doc: raw
    # cosine ~0.97 is reached by predicting the mean), so the honest change
    # metric is the cosine after removing the global mean direction.
    mu_o = oldm.reshape(-1, D).mean(axis=0)
    mu_n = newm.reshape(-1, D).mean(axis=0)
    cen_diag = np.zeros((N, T))
    for i in range(N):
        a = l2n(newm[i] - mu_n)
        b = l2n(oldm[i] - mu_o)
        cen_diag[i] = np.sum(a * b, axis=1)
    out["row_materiality"] = {
        "cos_old_vs_new_row0_mean": float(cos_diag[:, 0].mean()),
        "cos_old_vs_new_diag_mean": float(cos_diag.mean()),
        "cos_old_vs_new_diag_min": float(cos_diag.min()),
        "cos_old_vs_new_best_mean": float(best.mean()),
        "centered_cos_old_vs_new_diag_mean": float(cen_diag.mean()),
        "centered_cos_old_vs_new_diag_min": float(cen_diag.min()),
        "centered_cos_row0_mean": float(cen_diag[:, 0].mean()),
        "centered_cos_dup_rows_mean": float(cen_diag[:, 1:].mean()),
        "cos_old_duplicate_rows_to_row0_mean": float(
            np.mean([float(np.dot(l2n(oldm[i, j]), l2n(oldm[i, 0]))) for i in range(N)
                     for j in range(1, T)])),
        "clip_mean_cosine_mean": float(np.mean(np.sum(cm_o * cm_n, axis=1))),
        "clip_mean_cosine_min": float(np.min(np.sum(cm_o * cm_n, axis=1))),
        "clip_mean_centered_cosine_mean": float(np.mean(np.sum(
            l2n(newm.mean(axis=1) - mu_n) * l2n(oldm.mean(axis=1) - mu_o), axis=1))),
        "per_clip_row0_cosine": [round(float(v), 6) for v in cos_diag[:, 0]],
        "old_norm_mean": float(np.linalg.norm(oldm, axis=2).mean()),
        "new_norm_mean": float(np.linalg.norm(newm, axis=2).mean()),
    }
    # ---- unit rows / A1 media seed (make_a1_seed_matrix takes rows[:64])
    old_rows = oldm.reshape(-1, D)[:64]
    new_rows = newm.reshape(-1, D)[:64]
    out["unit_rows_media_seed_64"] = {
        "old": unit_row_sim(old_rows),
        "new": unit_row_sim(new_rows),
        "note": "rows[:64] = clips 0..7 x 8 frames, exactly what "
                "tools/make_a1_seed_matrix.py feeds the A1 delivery arm",
    }
    # ---- A4 projector pairs: how many effectively independent pairs?
    out["a4_projector_pairs"] = {
        "pairs_total": int(N * T),
        "old_unique_rows_cos_0.9999": int(sum(d["unique_frames_cos"]
                                             for d in out["duplicates_old_matrix4096"]["per_clip"])),
        "new_unique_rows_cos_0.9999": int(sum(d["unique_frames_cos"]
                                             for d in out["duplicates_new_matrix4096"]["per_clip"])),
    }
    with open(COMPARE_JSON, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    log("compare -> %s" % COMPARE_JSON)
    return out


# ----------------------------------------------------------------------- audit
def audit():
    """Duplicate table for every 4096 matrix cache on disk."""
    out = {"createdAt": now(), "caches": []}
    patterns = [os.path.join(SEG, "**", "l2_shard_*.npz"),
                os.path.join(ROOT, "build", "tmp", "l2_signal", "l2_shard_*.npz"),
                os.path.join(ROOT, "build", "tmp", "lnn_fair", "**", "l2_shard_*.npz")]
    seen = set()
    for p in sorted(x for pat in patterns for x in glob.glob(pat, recursive=True)):
        if p in seen:
            continue
        seen.add(p)
        z = load_npz(p)
        if "frame_means" not in z:
            continue
        fm = np.asarray(z["frame_means"], np.float32)
        rec = {"path": os.path.relpath(p, ROOT), "shape": list(fm.shape),
               "frame_mode": str(z.get("frame_mode", "unstamped/legacy-cfr"))}
        if "live128" in z:
            rec["live128"] = dup_audit(np.asarray(z["live128"], np.float32))
        rec["frame_means"] = dup_audit(fm)
        out["caches"].append(rec)
        log("audit %-64s T=%d dup=%.4f (%.2f/%d unique)"
            % (rec["path"], fm.shape[1], rec["frame_means"]["duplicate_frame_fraction"],
               rec["frame_means"]["unique_frames_per_clip_mean"], fm.shape[1]))
    return out


# -------------------------------------------------------------------- recheck
def _baselines(traj, pca_dim=64):
    """Deterministic baselines of tools/lnn_probe.py's (c) protocol."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lnn_probe as lp
    Xtr, Ytr, Xte, Yte, meta = lp.make_transitions(np.asarray(traj, np.float32), pca_dim)
    identity = float(np.mean((Xte - Yte) ** 2))
    mean_pred = np.tile(Ytr.mean(axis=0, keepdims=True), (len(Xte), 1))
    mean_mse = float(np.mean((mean_pred - Yte) ** 2))
    r = lp.Ridge(Xtr, Ytr)
    ridge_pred = r.predict(Xte)
    ridge_mse = float(np.mean((ridge_pred - Yte) ** 2))
    cos = float(np.mean(np.sum(ridge_pred * Yte, axis=1) /
                        (np.linalg.norm(ridge_pred, axis=1) * np.linalg.norm(Yte, axis=1) + 1e-8)))
    return {"pcaDim": pca_dim, "meta": meta, "identity_mse": identity,
            "mean_mse": mean_mse, "ridge_mse": ridge_mse, "ridge_cos": cos}


def recheck(threads=16):
    """Re-run the two 4096-d consumers that depend on frame diversity."""
    import subprocess
    old = load_npz(OLD_M40)
    if not os.path.exists(NEW_M40):
        raise SystemExit("missing corrected cache %s" % NEW_M40)
    new = load_npz(NEW_M40)
    out = {"createdAt": now()}
    # ---- lnn (c): deterministic baselines old vs corrected (cheap, exact) ----
    out["lnn_baselines_old"] = _baselines(old["frame_means"])
    out["lnn_baselines_new"] = _baselines(new["frame_means"])
    # ---- full LNN/GRU comparison on the corrected cache (3 seeds) ----
    py = sys.executable
    tools = os.path.dirname(os.path.abspath(__file__))
    lnn_new = os.path.join(SEG, "lnn_probe_results_vsync0.json")
    try:
        r = subprocess.run([py, os.path.join(tools, "lnn_probe.py"), "--matrix", NEW_M40,
                            "--only", "matrix", "--out", lnn_new],
                           capture_output=True, text=True, timeout=3600)
        out["lnn_full_run"] = {"returncode": r.returncode, "out": lnn_new,
                               "tail": (r.stdout or "").strip().splitlines()[-8:]}
        if os.path.exists(lnn_new):
            with open(lnn_new, encoding="utf-8") as fh:
                d = json.load(fh)["datasets"]["matrix"]
            out["lnn_full_run"]["matrix"] = {
                "explained_var": d["meta"]["explained_var"],
                "models": {k: {"mse": v["mse"], "mse_sd": v.get("mse_sd", 0.0),
                               "cos": v.get("cos", 0.0)} for k, v in d["models"].items()},
                "best_baseline": d["best_baseline"], "best_lnn": d["best_lnn"],
                "supported": d["supported"]}
    except Exception as exc:  # pragma: no cover
        out["lnn_full_run"] = {"error": "%s: %s" % (type(exc).__name__, exc)}
    # ---- representation variant D on the corrected matrix ----
    rep_new = os.path.join(SEG, "representation_results_vsync0.json")
    try:
        r = subprocess.run([py, os.path.join(tools, "video_representation_probe.py"),
                            "--only-d", "--matrix-dir", NEW_DIR,
                            "--out", rep_new,
                            "--d-live-out", os.path.join(SEG, "live128_T8_matrix40_vsync0.npz")],
                           capture_output=True, text=True, timeout=3600)
        out["representation_D"] = {"returncode": r.returncode, "out": rep_new,
                                   "tail": (r.stdout or "").strip().splitlines()[-8:]}
        if os.path.exists(rep_new):
            with open(rep_new, encoding="utf-8") as fh:
                d = json.load(fh)["D"]
            out["representation_D"]["D"] = d
    except Exception as exc:  # pragma: no cover
        out["representation_D"] = {"error": "%s: %s" % (type(exc).__name__, exc)}
    with open(os.path.join(SEG, "matrix_vsync_recheck.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    log("recheck -> matrix_vsync_recheck.json")
    return out


def extra_stats():
    """Numbers the doc quotes that are not in `compare`: JS quantiles, order
    invariance of duplicated rows, and the A4 re-fit if it has been run."""
    out = {"createdAt": now()}
    old = load_npz(OLD_M40)
    new = load_npz(NEW_M40) if os.path.exists(NEW_M40) else None
    trajs = {"old_matrix4096": old["frame_means"],
             "old_live128": old["live128"]}
    if new is not None:
        trajs["new_matrix4096"] = new["frame_means"]
        trajs["new_live128"] = new["live128"]
    jsq = {}
    for name, traj in trajs.items():
        traj = np.asarray(traj, np.float32)
        N, T, _ = traj.shape
        prot = kmeans(traj.reshape(-1, traj.shape[-1]), K_PROTO)
        P = [meme_dists(traj[i], prot) for i in range(N)]
        g = np.array([js(P[i][t], P[i][t + 1]) for i in range(N) for t in range(T - 1)])
        jsq[name] = {
            "transitions": int(len(g)),
            "quantiles": {str(p): float(np.percentile(g, p)) for p in (10, 25, 50, 75, 90, 95, 100)},
            "fraction_lt_1e_5": float(np.mean(g < 1e-5)),
            "fraction_lt_1e_4": float(np.mean(g < 1e-4)),
            "fraction_lt_1e_3": float(np.mean(g < 1e-3)),
        }
    out["js_quantiles"] = jsq

    def order_invariance(traj, n=None):
        traj = np.asarray(traj, np.float32)
        if n:
            traj = traj[:n]
        N, T, _ = traj.shape
        inv = int(sum(bool(np.allclose(traj[i][::-1], traj[i], atol=0)) for i in range(N)))
        eq0 = int(sum(int(np.sum(np.all(traj[i] == traj[i, 0], axis=1))) for i in range(N)))
        return {"clips": int(N), "reversal_invariant_clips": inv,
                "rows_exactly_equal_to_row0": eq0, "rows_total": int(N * T)}

    oi = {"old_matrix4096": order_invariance(old["frame_means"]),
          "old_a1_seed_clips0_7": order_invariance(old["frame_means"], 8)}
    if new is not None:
        oi["new_matrix4096"] = order_invariance(new["frame_means"])
        oi["new_a1_seed_clips0_7"] = order_invariance(new["frame_means"], 8)
    out["order_invariance"] = oi
    proj = os.path.join(SEG, "unit_proj_128_4096_vsync0.json")
    if os.path.exists(proj):
        with open(proj, encoding="utf-8") as fh:
            d = json.load(fh)
        b = d["best"]
        out["a4_projector_refit_corrected"] = {
            "lambda": d["lambda"], "cv_row_cosine": b["cv_row_cosine_mean"],
            "cv_centered_cosine": b["cv_centered_cosine_mean"],
            "cv_residual_r2": b["cv_residual_r2_mean"],
            "cv_clip_cosine": b["cv_clip_cosine_mean"],
            "shuffled_row_cosine": b["shuffled_row_cosine"],
            "informative": d["informative"], "pairs": d["pairs"],
            "sourceNpz": d.get("sourceNpz")}
    return out


def collect():
    """Re-assemble the full audit JSON from the on-disk stage artifacts (fast)."""
    out = {"createdAt": now(), "commandLine": {
        "legacy_llava_signal_matrix": "ffmpeg -hide_banner -loglevel error -i <clip> "
                                      "-vf select='not(mod(n,step))',scale=336:336 "
                                      "-frames:v 8 -f rawvideo -pix_fmt rgb24 pipe:1",
        "fixed": "ffmpeg -hide_banner -loglevel error -i <clip> "
                 "-vf select='not(mod(n,step))',scale=336:336 -frames:v 8 -vsync 0 "
                 "-f rawvideo -pix_fmt rgb24 pipe:1"}}
    if os.path.exists(PHYS_JSON):
        with open(PHYS_JSON, encoding="utf-8") as fh:
            out["physics"] = json.load(fh)
    side = NEW_M40 + ".json"
    if os.path.exists(side):
        with open(side, encoding="utf-8") as fh:
            out["reextract"] = json.load(fh)
    out["audit"] = audit()
    out["compare"] = compare()
    out["extra_stats"] = extra_stats()
    rec = os.path.join(SEG, "matrix_vsync_recheck.json")
    if os.path.exists(rec):
        with open(rec, encoding="utf-8") as fh:
            out["recheck"] = json.load(fh)
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    log("collect -> %s" % OUT_JSON)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["audit", "physics", "reextract", "compare",
                                    "recheck", "collect", "all"])
    ap.add_argument("--threads", type=int, default=16)
    ap.add_argument("--physics-clips", type=int, default=6)
    ap.add_argument("--skip-recheck", action="store_true",
                    help="skip the (slow) lnn/representation re-runs in `all`")
    args = ap.parse_args(argv)
    t0 = time.time()
    result = {"createdAt": now(), "commandLine": {
        "legacy_llava_signal_matrix": "ffmpeg -hide_banner -loglevel error -i <clip> "
                                      "-vf select='not(mod(n,step))',scale=336:336 "
                                      "-frames:v 8 -f rawvideo -pix_fmt rgb24 pipe:1",
        "fixed": "ffmpeg -hide_banner -loglevel error -i <clip> "
                 "-vf select='not(mod(n,step))',scale=336:336 -frames:v 8 -vsync 0 "
                 "-f rawvideo -pix_fmt rgb24 pipe:1"}}
    if args.cmd == "collect":
        collect()
        return 0
    if args.cmd in ("physics", "all"):
        result["physics"] = physics_cmd(args.physics_clips)
    if args.cmd in ("reextract", "all"):
        result["reextract"] = reextract(args.threads)
    if args.cmd in ("audit", "all"):
        result["audit"] = audit()
    if args.cmd in ("compare", "all"):
        result["compare"] = compare()
    if args.cmd == "all":
        result["extra_stats"] = extra_stats()
    if args.cmd == "recheck" or (args.cmd == "all" and not args.skip_recheck):
        result["recheck"] = recheck(args.threads)
    result["elapsedSeconds"] = round(time.time() - t0, 1)
    if args.cmd == "all":
        with open(OUT_JSON, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2)
        log("full audit -> %s (%.0fs)" % (OUT_JSON, time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
