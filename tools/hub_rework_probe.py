#!/usr/bin/env python3
"""hub_rework_probe.py — A7 rework: SEGMENT-level hub-dominance metric plus
clip-local / per-segment prototype adaptation, pre-registered on a 120-clip
DISCOVERY set and a 60-clip HELD-OUT set.

Why this tool exists
--------------------
`representation_variants_results.md` measured dominance as the per-clip top-1
mode share over the 16 frames of a clip (0.953).  That metric has two defects:
  (1) it is frame-level, while the product emits ONE meme set per meaning
      segment (`video_meme_segmentation.md`), so the natural unit is the segment;
  (2) it is measured on each variant's own prototype vocabulary.  A larger or
      private vocabulary mechanically lowers max-bin share (K=256's -22.5% is
      mostly this artefact; per-clip prototypes would drive it to 1/k by
      construction).
This tool fixes both:
  * the metric is evaluated on js_p75 MEANING SEGMENTS (segmentation of the
    meme distribution, as in `video_meme_segmentation.md`), and
  * every variant's segment top-1 is mapped back to the SHARED 16-prototype
    reference vocabulary before the mode share is taken ("common-vocabulary
    dominance").  Private vocabularies cannot win by construction.

Modes (run in this order)
-------------------------
  --mode baseline : baseline dominance ladder only (discovery set, no variants).
  --mode prereg   : select the 60 held-out clips (paths only, no model use) and
                    write the pre-registration JSON.  MUST run before any run.
  --mode run      : evaluate every pre-registered candidate on both sets
                    (default --data legacy, i.e. the caches the earlier docs used).
  --mode reextract: rebuild both caches with ffmpeg `-vsync 0` and write the
                    duplicate-frame audit.  The legacy caches were decoded
                    without that flag, so ffmpeg's CFR output re-duplicated each
                    selected frame ~step times: T=16 trajectories held a mean of
                    4.0 distinct images (74.8% duplicates).  The corrected caches
                    hold 15.8.  Then `--mode run --data corrected` is the
                    decisive replication of the SAME pre-registered test.

Data
----
  discovery : build/tmp/video_meme_seg/live128_T16.npz  (120 HMDB51 clips, T=16)
  held-out  : 60 disjoint HMDB51 clips, same 44 classes, extracted with the same
              ONNX concept encoder as the discovery cache (deterministic
              class-stratified selection, seed 20261121), cached to
              build/tmp/video_meme_seg/live128_T16_heldout60.npz

No product code, no build, no git.  Deterministic (fixed seeds, sorted file
lists); re-running --mode run reproduces the JSON byte-for-byte except the
timestamp and timings.

Run (vision venv has onnxruntime + imageio_ffmpeg):
  runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\hub_rework_probe.py --mode baseline
  runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\hub_rework_probe.py --mode prereg
  runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\hub_rework_probe.py --mode run
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEG_DIR = os.path.join(ROOT, "build", "tmp", "video_meme_seg")
DISCOVERY_CACHE = os.path.join(SEG_DIR, "live128_T16.npz")
HELDOUT_CACHE = os.path.join(SEG_DIR, "live128_T16_heldout60.npz")
CORR_DISCOVERY_CACHE = os.path.join(SEG_DIR, "live128_T16_corrected.npz")
CORR_HELDOUT_CACHE = os.path.join(SEG_DIR, "live128_T16_heldout60_corrected.npz")
SELECTION_PATH = os.path.join(SEG_DIR, "hub_rework_heldout_selection.json")
PREREG_PATH = os.path.join(SEG_DIR, "hub_rework_prereg.json")
RESULTS_PATH = os.path.join(SEG_DIR, "hub_rework_results.json")
RESULTS_CORRECTED_PATH = os.path.join(SEG_DIR, "hub_rework_results_corrected.json")
DUPLICATE_AUDIT_PATH = os.path.join(SEG_DIR, "hub_rework_duplicate_audit.json")

SEED = 20261121
K_GLOBAL = 16          # shared reference vocabulary / baseline prototypes
TAU = 0.10             # baseline temperature
BOOT = 2000            # paired bootstrap resamples
FRAMES = 16

spec = importlib.util.spec_from_file_location(
    "seg", os.path.join(ROOT, "tools", "video_meme_segmentation.py"))
seg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seg)


def log(m):
    print("[hub] " + m, flush=True)


# ------------------------------------------------------------------ numeric
def unit(x, axis=-1):
    return x / np.maximum(np.linalg.norm(x, axis=axis, keepdims=True), 1e-8)


def kmeans_seeded(x, k, seed, iters=50):
    """Copy of video_meme_segmentation.kmeans with an explicit seed.

    With seed == SEED and k == K_GLOBAL it reproduces seg.kmeans exactly, so the
    baseline stays comparable with representation_variants_results.md (0.953).
    """
    rng = np.random.RandomState(seed)
    x = unit(x)
    idx = rng.choice(len(x), size=min(k, len(x)), replace=False)
    c = x[idx].copy()
    lab = np.zeros(len(x), np.int64)
    for _ in range(iters):
        sims = x @ c.T
        new = np.argmax(sims, axis=1)
        if np.array_equal(new, lab):
            break
        lab = new
        for j in range(len(c)):
            m = lab == j
            if m.any():
                c[j] = unit(x[m].mean(axis=0))
    return c


def softmax_dist(u, protos, tau):
    """u (T,D) unit rows -> (T,V) softmax(cos/tau) distribution."""
    z = (u @ protos.T) / tau
    z -= z.max(axis=1, keepdims=True)
    p = np.exp(z)
    p /= p.sum(axis=1, keepdims=True)
    return p


def map_to_common(protos, G):
    """Map each prototype to its nearest shared reference prototype id."""
    return np.argmax(unit(protos) @ unit(G).T, axis=1).astype(np.int64)


def fps_protos(u, k):
    """Deterministic farthest-point sampling of k frame vectors (seed = frame 0)."""
    k = min(k, len(u))
    sel = [0]
    while len(sel) < k:
        sims = u @ u[sel].T
        best = sims.max(axis=1)
        best[sel] = -np.inf
        sel.append(int(np.argmax(best)))
    return u[sel].copy()


def segments(P, pct=75):
    return seg.seg_js(P, pct)


def js(p, q):
    return seg.js(p, q)


def share_of_mode(ids):
    """(fraction of entries on the modal id, modal id); ids is 1-D int."""
    ids = np.asarray(ids, np.int64)
    if ids.size == 0:
        return 0.0, -1
    vals, counts = np.unique(ids, return_counts=True)
    j = int(np.argmax(counts))
    return float(counts[j]) / ids.size, int(vals[j])


# ------------------------------------------------------------------ per clip
def eval_clip(P, segs, mapping, n_common):
    """All segment-level metrics for one clip.

    P        : (T,V) frame distributions over the variant's own vocabulary
    segs     : meaning segments (lists of frame indices)
    mapping  : (V,) -> shared reference id for each variant prototype
    n_common : size of the shared reference vocabulary (K_GLOBAL)
    """
    T, V = P.shape
    k = len(segs)
    tops = np.argmax(P, axis=1)                       # native frame top-1
    frame_common = mapping[tops]                      # common-vocab frame top-1

    seg_means = np.stack([P[s].mean(axis=0) for s in segs])
    seg_tops = np.argmax(seg_means, axis=1)           # native segment top-1
    seg_common = mapping[seg_tops]                    # common-vocab segment top-1

    dom_seg_common, modal_common = share_of_mode(seg_common)
    dom_seg_native, _ = share_of_mode(seg_tops)
    dom_frame_common, _ = share_of_mode(frame_common)
    dom_frame_native, _ = share_of_mode(tops)

    # boundary / interior JS
    inner = [js(P[s[j]], P[s[j + 1]])
             for s in segs for j in range(len(s) - 1)]
    bnd = [js(P[segs[j][-1]], P[segs[j + 1][0]]) for j in range(k - 1)]

    # within-segment top-3 Jaccard (same definition as the segmentation doc)
    top3 = np.argsort(-P, axis=1)[:, :3]
    jac = [seg.jacc(top3[s[j]], top3[s[j + 1]])
           for s in segs for j in range(len(s) - 1)]

    return {
        "segments": k,
        "dom_seg_common": dom_seg_common,
        "dom_seg_native": dom_seg_native,
        "dom_frame_common": dom_frame_common,
        "dom_frame_native": dom_frame_native,
        "modal_common_id": modal_common,
        "coverage_common": len(np.unique(seg_common)) / max(1, k),
        "coverage_native": len(np.unique(seg_tops)) / max(1, k),
        "seg_mass": float(np.mean(seg_means.max(axis=1))),
        "inner": inner,
        "boundary": bnd,
        "inner_mean": float(np.mean(inner)) if inner else 0.0,
        "boundary_mean": float(np.mean(bnd)) if bnd else 0.0,
        "within_top3_jaccard": float(np.mean(jac)) if jac else None,
        "n_common": int(n_common),
    }


# ------------------------------------------------------------------ variants
VARIANTS = {
    # name -> spec.  Order matters only for printing.
    "P1_clip_local_k5_tau0.10": {
        "kind": "clip_local_kmeans", "k": 5, "tau": 0.10,
        "role": "primary",
        "desc": "per-clip k-means (K=5) on the clip's own L2-normalised frames; "
                "tau=0.10; segment top-1 mapped to shared K=16 reference ids",
    },
    "P2_clip_local_fps5_tau0.10": {
        "kind": "clip_local_fps", "k": 5, "tau": 0.10,
        "role": "replication",
        "desc": "deterministic farthest-point sampling of 5 frame vectors as the "
                "clip-local vocabulary (no k-means init/training)",
    },
    "P3_per_segment_proto_tau0.10": {
        "kind": "per_segment", "k": None, "tau": 0.10,
        "role": "secondary_hypothesis",
        "desc": "one prototype per meaning segment (mean of the segment's frames; "
                "segments fixed by the baseline js_p75 segmentation); frames are "
                "distributed over the clip's k segment prototypes; top-1 mapped "
                "to shared K=16 reference ids",
    },
}


# ------------------------------------------------------------------ aggregate
def _mean(vals):
    vals = [v for v in vals if v is not None]
    return float(np.mean(vals)) if vals else None


def aggregate(per):
    n = len(per)
    inner_total = float(sum(sum(d["inner"]) for d in per))
    bnd_total = float(sum(sum(d["boundary"]) for d in per))
    n_inner = int(sum(len(d["inner"]) for d in per))
    n_bnd = int(sum(len(d["boundary"]) for d in per))
    legacy = []
    for d in per:
        im = d["inner_mean"]
        if im > 1e-12:
            legacy.append(d["boundary_mean"] / im)
    agg = {
        "n_clips": n,
        "dominance_seg_common": _mean([d["dom_seg_common"] for d in per]),
        "dominance_seg_native": _mean([d["dom_seg_native"] for d in per]),
        "dominance_frame_common": _mean([d["dom_frame_common"] for d in per]),
        "dominance_frame_native": _mean([d["dom_frame_native"] for d in per]),
        "segments": _mean([d["segments"] for d in per]),
        "coverage_common": _mean([d["coverage_common"] for d in per]),
        "coverage_native": _mean([d["coverage_native"] for d in per]),
        "seg_mass": _mean([d["seg_mass"] for d in per]),
        "inner_js_mean_frame": inner_total / max(1, n_inner),
        "boundary_js_mean_frame": bnd_total / max(1, n_bnd),
        "inner_js_total": inner_total,
        "boundary_js_total": bnd_total,
        "boundary_inner_ratio_pooled": (bnd_total / inner_total) if inner_total > 1e-15 else None,
        "boundary_inner_ratio_legacy_mean": _mean(legacy),
        "boundary_inner_ratio_legacy_median": float(np.median(legacy)) if legacy else None,
        "legacy_n_clips": len(legacy),
        "within_top3_jaccard": _mean([d["within_top3_jaccard"] for d in per]),
        "modal_ids": [d["modal_common_id"] for d in per],
    }
    # descriptive: is the per-clip modal reference id the same across clips?
    share, mid = share_of_mode(agg["modal_ids"])
    agg["modal_id_across_clips_share"] = share
    agg["modal_id_across_clips"] = mid
    return agg


def paired_bootstrap(base_vals, var_vals, n_boot=BOOT, seed=SEED):
    base_vals = np.asarray(base_vals, np.float64)
    var_vals = np.asarray(var_vals, np.float64)
    n = len(base_vals)
    rng = np.random.RandomState(seed)
    vals = np.empty(n_boot, np.float64)
    for b in range(n_boot):
        idx = rng.randint(0, n, n)
        mb = base_vals[idx].mean()
        mv = var_vals[idx].mean()
        vals[b] = (mb - mv) / mb if mb > 0 else 0.0
    point = (base_vals.mean() - var_vals.mean()) / base_vals.mean()
    return float(point), float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def compare(base_agg, base_per, var_agg, var_per):
    b = np.array([d["dom_seg_common"] for d in base_per], np.float64)
    v = np.array([d["dom_seg_common"] for d in var_per], np.float64)
    point, lo, hi = paired_bootstrap(b, v)
    bi_p = var_agg["boundary_inner_ratio_pooled"]
    bi_b = base_agg["boundary_inner_ratio_pooled"]
    bi_pooled_ratio = (bi_p / bi_b) if (bi_p is not None and bi_b not in (None, 0)) else None
    bi_l = var_agg["boundary_inner_ratio_legacy_mean"]
    bi_bl = base_agg["boundary_inner_ratio_legacy_mean"]
    bi_legacy_ratio = (bi_l / bi_bl) if (bi_l is not None and bi_bl not in (None, 0)) else None
    seg_ratio = (var_agg["segments"] / base_agg["segments"]
                 if base_agg["segments"] else None)
    improvement = float(np.mean(v < b - 1e-12))
    worse = float(np.mean(v > b + 1e-12))
    tie = 1.0 - improvement - worse
    return {
        "dominance_base": float(b.mean()),
        "dominance_variant": float(v.mean()),
        "dominance_delta": float(b.mean() - v.mean()),
        "dominance_drop_rel": point,
        "bootstrap_ci_low": lo,
        "bootstrap_ci_high": hi,
        "clips_improved_fraction": improvement,
        "clips_worse_fraction": worse,
        "clips_tied_fraction": tie,
        "bi_pooled_variant": bi_p,
        "bi_pooled_base": bi_b,
        "bi_pooled_ratio": bi_pooled_ratio,
        "bi_legacy_variant": bi_l,
        "bi_legacy_base": bi_bl,
        "bi_legacy_ratio": bi_legacy_ratio,
        "segments_base": base_agg["segments"],
        "segments_variant": var_agg["segments"],
        "segments_ratio": seg_ratio,
    }


GATES = {
    "dominance_drop_rel_min": 0.20,
    "bootstrap_ci_low_min": 0.20,
    "bi_ratio_min": 0.90,
    "clips_improved_fraction_min": 0.70,
    "segments_ratio_range": [0.5, 1.5],
    "inner_positive_required": True,
    "sets_required": ["discovery", "heldout"],
}


def gate(cmp, base_agg, var_agg):
    g = {
        "drop_point_ok": bool(cmp["dominance_drop_rel"] >= GATES["dominance_drop_rel_min"]),
        "drop_ci_ok": bool(cmp["bootstrap_ci_low"] >= GATES["bootstrap_ci_low_min"]),
        "bi_pooled_ok": bool(cmp["bi_pooled_ratio"] is not None
                             and cmp["bi_pooled_ratio"] >= GATES["bi_ratio_min"]),
        "bi_legacy_ok": bool(cmp["bi_legacy_ratio"] is not None
                             and cmp["bi_legacy_ratio"] >= GATES["bi_ratio_min"]),
        "improvement_ok": bool(cmp["clips_improved_fraction"]
                               >= GATES["clips_improved_fraction_min"]),
        "segments_sane": bool(cmp["segments_ratio"] is not None
                              and 0.5 <= cmp["segments_ratio"] <= 1.5),
        "inner_positive": bool(var_agg["inner_js_total"] > 0.0),
    }
    g["pass_set"] = all(g.values())
    return g


# ------------------------------------------------------------------ diagnostics
def diagnostics(traj, labels, G):
    """POST-HOC descriptive diagnostics (NOT part of the pre-registered gates).

    Purpose: locate the hub.  If frames inside a clip are near-collinear, and the
    per-clip modal reference id is essentially a function of the action class,
    then "one meme dominates every frame" is the expected behaviour of a
    single-action 2-second HMDB clip, not a prototype-choice defect.
    """
    N, T, D = traj.shape
    u = unit(traj)
    within_pair, to_mean = [], []
    for i in range(N):
        S = u[i] @ u[i].T
        iu = np.triu_indices(T, 1)
        within_pair.append(float(S[iu].mean()))
        to_mean.append(float((u[i] @ unit(traj[i].mean(axis=0))).mean()))
    P = softmax_dist(u.reshape(-1, D), G, TAU).reshape(N, T, -1)
    modal, n_seg = [], []
    for i in range(N):
        segs = segments(P[i], 75)
        means = np.stack([P[i][s].mean(axis=0) for s in segs])
        modal.append(int(np.argmax(means.mean(axis=0))))
        n_seg.append(len(segs))
    modal = np.asarray(modal)
    # class -> majority modal id; purity = fraction of clips matching it
    classes = sorted(set(labels))
    majority = {}
    for c in classes:
        ids = modal[[i for i, l in enumerate(labels) if l == c]]
        vals, counts = np.unique(ids, return_counts=True)
        majority[c] = int(vals[int(np.argmax(counts))])
    purity = float(np.mean([modal[i] == majority[labels[i]] for i in range(N)]))
    # P1 clip-local prototypes: how close are they to the clip's own hub direction?
    loc_cos = []
    for i in range(N):
        protos = kmeans_seeded(u[i], 5, SEED + i)
        m = unit(traj[i].mean(axis=0))
        loc_cos.append((protos @ m).astype(np.float64))
    loc_cos = np.concatenate(loc_cos)
    vals, counts = np.unique(modal, return_counts=True)
    j = int(np.argmax(counts))
    return {
        "post_hoc": True,
        "note": "descriptive only; nothing here changes the pre-registered gates",
        "within_clip_pairwise_cosine_mean": float(np.mean(within_pair)),
        "within_clip_cosine_to_clip_mean_mean": float(np.mean(to_mean)),
        "clip_modal_id_class_purity": purity,
        "n_classes": len(classes),
        "distinct_modal_ids": int(len(vals)),
        "most_common_modal_id": int(vals[j]),
        "most_common_modal_id_share": float(counts[j]) / N,
        "P1_local_proto_cosine_to_clip_mean": {
            "mean": float(loc_cos.mean()),
            "p05": float(np.percentile(loc_cos, 5)),
            "min": float(loc_cos.min()),
        },
        "segments_mean": float(np.mean(n_seg)),
        "duplicate_audit": duplicate_audit(traj),
    }


def duplicate_audit(traj):
    """Count exact duplicate frames per clip (cosine == 1 to float precision).

    This exists because the legacy T=16 caches were extracted without
    `-vsync 0`: ffmpeg re-duplicated the selected frames to constant frame rate,
    so most "16-frame" trajectories contain only ~4-6 distinct images.  The
    audit makes that visible and is the reason a corrected-extraction rerun is
    reported next to the legacy run.
    """
    N, T, D = traj.shape
    u = unit(traj)
    uniq, consec = [], []
    for i in range(N):
        seen = []
        for j in range(T):
            if not any(float(np.abs(u[i, j] - s).max()) < 1e-7 for s in seen):
                seen.append(u[i, j])
        uniq.append(len(seen))
        c = (u[i, 1:] * u[i, :-1]).sum(axis=1)
        consec.append(float(np.mean(c > 1 - 1e-7)))
    uniq = np.asarray(uniq)
    hist = {int(k): int(v) for k, v in zip(*np.unique(uniq, return_counts=True))}
    return {
        "unique_frames_per_clip_mean": float(uniq.mean()),
        "unique_frames_per_clip_median": int(np.median(uniq)),
        "unique_frames_per_clip_min": int(uniq.min()),
        "unique_frames_per_clip_max": int(uniq.max()),
        "duplicate_frame_fraction": float(1.0 - uniq.mean() / T),
        "consecutive_frame_duplicate_rate": float(np.mean(consec)),
        "unique_count_histogram": hist,
        "interpretation": "low unique counts mean the T-frame trajectory is "
                          "mostly repeated images; dominance over such a "
                          "trajectory is inflated and segmentation is cut from "
                          "duplicate runs",
    }


# ------------------------------------------------------------------ data
def load_discovery(path=DISCOVERY_CACHE):
    z = np.load(path, allow_pickle=True)
    traj = z["live128"].astype(np.float32)
    labels = [str(x) for x in z["labels"]]
    paths = [str(x) for x in z["paths"]]
    if traj.ndim != 3 or traj.shape[1] != FRAMES:
        raise SystemExit("unexpected discovery cache shape %s" % (traj.shape,))
    return traj, labels, paths


def _decode_frames_fixed(ff, path, n_frames, res=224):
    """Copy of seg.decode_frames with `-vsync 0` (a.k.a. passthrough).

    Without it, ffmpeg's default constant-frame-rate output re-duplicates each
    `select`-ed frame ~step times, so a "16-frame" clip ends up with only
    ~16/step distinct images (measured: ~4).  This is a tooling bug, not a
    property of the data, and it inflated the hub dominance metric.
    """
    r = subprocess.run([ff, "-hide_banner", "-i", path], capture_output=True,
                       text=True, errors="replace", timeout=30)
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", r.stderr or "")
    f = re.search(r"(\d+(?:\.\d+)?) fps", r.stderr or "")
    dur = (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))) if m else 2.0
    fps = float(f.group(1)) if f else 25.0
    step = max(1, int(round(max(1.0, dur * fps) / n_frames)))
    vf = "select='not(mod(n\\,%d))',scale=%d:%d" % (step, res, res)
    buf = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-i", path,
                          "-vf", vf, "-frames:v", str(n_frames), "-vsync", "0",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
                         capture_output=True, timeout=120).stdout or b""
    size = res * res * 3
    got = len(buf) // size
    if got == 0:
        raise RuntimeError("no frames: %s" % path)
    fr = np.frombuffer(buf[:got * size], np.uint8).reshape(got, res, res, 3)
    if got < n_frames:
        fr = np.concatenate([fr, np.repeat(fr[-1:], n_frames - got, axis=0)], 0)
    return fr[:n_frames]


def extract_live128_fixed(clips, n_frames, cache_path):
    """Same ONNX encoder/preprocessing as seg.extract_live128, but decodes with
    `-vsync 0` so each selected frame is emitted once."""
    want = [p for _, p in clips]
    if os.path.isfile(cache_path):
        z = np.load(cache_path, allow_pickle=True)
        got = [str(x) for x in z["paths"]]
        if got == want and z["live128"].shape == (len(clips), n_frames, 128):
            log("using cached corrected live128 %s" % (z["live128"].shape,))
            return z["live128"].astype(np.float32), got
        log("corrected cache mismatch -> re-extracting")
        os.remove(cache_path)
    import onnxruntime as ort
    so = ort.SessionOptions()
    so.intra_op_num_threads = 16
    so.log_severity_level = 3
    enc = ort.InferenceSession(seg.ENC, so, providers=["CPUExecutionProvider"])
    ff = seg.ffmpeg_exe()
    mean = np.array([0.485, 0.456, 0.406], np.float32).reshape(3, 1, 1)
    std = np.array([0.229, 0.224, 0.225], np.float32).reshape(3, 1, 1)
    out = np.zeros((len(clips), n_frames, 128), np.float32)
    labels, paths = [], []
    t0 = time.time()
    for k, (cls, path) in enumerate(clips):
        frames = _decode_frames_fixed(ff, path, n_frames, res=224)
        for j in range(n_frames):
            x = frames[j].astype(np.float32) / 255.0
            x = np.transpose(x, (2, 0, 1))
            x = (x - mean) / std
            out[k, j] = np.asarray(enc.run(["concept"], {"pixel_values": x[None]})[0],
                                   np.float32).reshape(-1)
        labels.append(cls)
        paths.append(path)
        if (k + 1) % 20 == 0:
            log("  corrected extract %d/%d (%.1fs)" % (k + 1, len(clips), time.time() - t0))
    np.savez_compressed(cache_path, live128=out, labels=np.array(labels),
                        paths=np.array(paths), clips=len(clips), frame_mode="vsync0")
    log("extracted %s %s in %.1fs" % (cache_path, out.shape, time.time() - t0))
    return out, np.array(paths)


def ensure_discovery_corrected(labels, paths):
    if os.path.isfile(CORR_DISCOVERY_CACHE):
        z = np.load(CORR_DISCOVERY_CACHE, allow_pickle=True)
        got = [str(x) for x in z["paths"]]
        if got == list(paths) and z["live128"].shape == (len(paths), FRAMES, 128):
            log("using cached corrected discovery %s" % (z["live128"].shape,))
            return z["live128"].astype(np.float32), list(labels), got
        os.remove(CORR_DISCOVERY_CACHE)
    traj, got = extract_live128_fixed(list(zip(labels, paths)), FRAMES,
                                      CORR_DISCOVERY_CACHE)
    if [str(x) for x in got] != list(paths):
        raise SystemExit("corrected discovery path order mismatch")
    return traj.astype(np.float32), list(labels), [str(x) for x in got]


def select_heldout(labels, paths, n=60, seed=SEED):
    """Class-stratified, disjoint held-out selection.

    Rule (pre-registered): for each class present in the discovery set, quota =
    half of that class's discovery count (largest-remainder rounding); candidates
    are all *other* video files in the same class directory; a class-seeded RNG
    picks the quota.  Deterministic on sorted file lists.
    """
    disc = set(paths)
    classes = sorted(set(labels))
    counts = {c: labels.count(c) for c in classes}
    by_class, quota = {}, {}
    base = {c: counts[c] // 2 for c in classes}
    frac = {c: counts[c] / 2.0 - base[c] for c in classes}
    need = n - sum(base.values())
    odd = [c for c in classes if frac[c] > 1e-9]
    rng = np.random.RandomState(seed)
    rng.shuffle(odd)
    extra = set(odd[:need])
    for c in classes:
        d = os.path.dirname(next(p for p, l in zip(paths, labels) if l == c))
        cand = sorted(glob.glob(os.path.join(d, "*.avi")))
        cand = [p for p in cand if p not in disc]
        if len(cand) < base[c] + (1 if c in extra else 0):
            raise SystemExit("class %s has only %d extra clips" % (c, len(cand)))
        by_class[c] = cand
        quota[c] = base[c] + (1 if c in extra else 0)
    if sum(quota.values()) != n:
        raise SystemExit("quota sum %d != %d" % (sum(quota.values()), n))
    chosen = []
    for ci, c in enumerate(classes):
        r = np.random.RandomState(seed + 1013 * (ci + 1))
        idx = r.permutation(len(by_class[c]))[:quota[c]]
        for j in idx:
            chosen.append((c, by_class[c][int(j)]))
    chosen.sort()
    rel = [os.path.relpath(p, ROOT).replace("\\", "/") for _, p in chosen]
    h = hashlib.sha256("\n".join(rel).encode("utf-8")).hexdigest()
    return {
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "seed": seed,
        "n": n,
        "rule": "class-stratified half of discovery class counts (largest "
                "remainder), disjoint video files, class-seeded permutation",
        "sha256": h,
        "class_hist": {c: int(quota[c]) for c in classes},
        "clips": [{"class": c, "path": r, "abs": p}
                  for (c, p), r in zip(chosen, rel)],
    }


def ensure_heldout(selection, cache_path=HELDOUT_CACHE, corrected=False):
    clips = [(c["class"], c["abs"]) for c in selection["clips"]]
    want = [c["abs"] for c in selection["clips"]]
    if os.path.isfile(cache_path):
        z = np.load(cache_path, allow_pickle=True)
        got = [str(x) for x in z["paths"]]
        if got == want and z["live128"].shape == (len(want), FRAMES, 128):
            log("using cached held-out live128 %s%s" % (
                z["live128"].shape, " (corrected)" if corrected else ""))
            return z["live128"].astype(np.float32), got
        log("held-out cache mismatch -> re-extracting")
        os.remove(cache_path)
    if corrected:
        traj, paths = extract_live128_fixed(clips, FRAMES, cache_path)
        got = [str(x) for x in paths]
    else:
        traj, _, paths = seg.extract_live128(clips, FRAMES, cache_path)
        got = [str(x) for x in paths]
    if got != want:
        raise SystemExit("held-out extraction path order mismatch")
    return traj.astype(np.float32), got


def mode_reextract():
    """Build corrected (true 16-frame) caches and write the duplicate audit."""
    t0 = time.time()
    _prereg, sel = load_prereg()
    legacy, labels, paths = load_discovery(DISCOVERY_CACHE)
    log("legacy discovery %s, unique/clip mean %.2f" % (
        legacy.shape, duplicate_audit(legacy)["unique_frames_per_clip_mean"]))
    corr, _, _ = ensure_discovery_corrected(labels, paths)
    lh = np.load(HELDOUT_CACHE, allow_pickle=True)["live128"].astype(np.float32)
    ch, _ = ensure_heldout(sel, CORR_HELDOUT_CACHE, corrected=True)
    audit = {
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "why": "legacy caches were extracted without `-vsync 0`; ffmpeg CFR "
               "output duplicated each selected frame ~step times, so T=16 "
               "trajectories hold only ~4-6 distinct images.  The corrected "
               "extractor only adds the ffmpeg passthrough flag.",
        "legacy": {"discovery": duplicate_audit(legacy),
                   "heldout": duplicate_audit(lh)},
        "corrected": {"discovery": duplicate_audit(corr),
                      "heldout": duplicate_audit(ch)},
        "seconds": round(time.time() - t0, 1),
    }
    with open(DUPLICATE_AUDIT_PATH, "w", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)
    for mode in ("legacy", "corrected"):
        for s in ("discovery", "heldout"):
            a = audit[mode][s]
            log("%s %s: unique/clip %.2f (min %d max %d), duplicate fraction %.3f"
                % (mode, s, a["unique_frames_per_clip_mean"],
                   a["unique_frames_per_clip_min"], a["unique_frames_per_clip_max"],
                   a["duplicate_frame_fraction"]))
    log("wrote %s" % DUPLICATE_AUDIT_PATH)
    return audit


# ------------------------------------------------------------------ modes
def build_global(traj):
    return kmeans_seeded(traj.reshape(-1, traj.shape[-1]), K_GLOBAL, SEED)


def baseline_ladder(traj, G):
    """Show what aggregation alone does to dominance (no representation change)."""
    N, T, D = traj.shape
    P = [softmax_dist(unit(traj[i]), G, TAU) for i in range(N)]
    rows = []
    for name, segs_fn in (
            ("frame_T16", lambda p: [[t] for t in range(len(p))]),
            ("fixed_window_w2", lambda p: seg.seg_fixed(len(p), 2)),
            ("fixed_window_w4", lambda p: seg.seg_fixed(len(p), 4)),
            ("meaning_segments_js_p75", lambda p: segments(p, 75)),
    ):
        per = [eval_clip(P[i], segs_fn(P[i]), np.arange(K_GLOBAL), K_GLOBAL)
               for i in range(N)]
        agg = aggregate(per)
        rows.append({
            "unit": name,
            "dominance_seg_common": agg["dominance_seg_common"],
            "dominance_seg_native": agg["dominance_seg_native"],
            "segments": agg["segments"],
            "coverage_common": agg["coverage_common"],
            "seg_mass": agg["seg_mass"],
            "bi_pooled": agg["boundary_inner_ratio_pooled"],
            "inner_js_mean_frame": agg["inner_js_mean_frame"],
        })
    return rows


def mode_baseline():
    t0 = time.time()
    traj, labels, paths = load_discovery()
    G = build_global(traj)
    rows = baseline_ladder(traj, G)
    print("\n== baseline dominance ladder (discovery %d clips, global K=16, tau=0.10) ==" % len(traj))
    print("| unit | segments | dom_seg_common | dom_seg_native | coverage | mass | B/I pooled |")
    print("|---|---|---|---|---|---|---|")
    for r in rows:
        print("| %s | %.2f | %.3f | %.3f | %.3f | %.3f | %s |" % (
            r["unit"], r["segments"], r["dominance_seg_common"],
            r["dominance_seg_native"], r["coverage_common"], r["seg_mass"],
            "n/a" if r["bi_pooled"] is None else "%.1f" % r["bi_pooled"]))
    out = {"n_clips": int(len(traj)), "frames": int(traj.shape[1]),
           "K_global": K_GLOBAL, "tau": TAU, "ladder": rows,
           "seconds": round(time.time() - t0, 1)}
    p = os.path.join(SEG_DIR, "hub_rework_baseline_ladder.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    log("wrote %s (%.1fs)" % (p, time.time() - t0))
    return out


def mode_prereg():
    traj, labels, paths = load_discovery()
    sel = select_heldout(labels, paths)
    with open(SELECTION_PATH, "w", encoding="utf-8") as f:
        json.dump(sel, f, ensure_ascii=False, indent=2)
    prereg = {
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "task": "A7 rework: segment-level hub dominance + clip-local / "
                "per-segment prototypes, discovery+held-out, pre-registered",
        "rules": ["tools-only", "no product source change", "no build", "no git"],
        "data": {
            "discovery": {
                "cache": os.path.relpath(DISCOVERY_CACHE, ROOT),
                "n_clips": int(traj.shape[0]), "frames": int(traj.shape[1]),
                "classes": len(set(labels)),
                "note": "live128 concept trajectory (ONNX additive_jepa), the "
                        "same 120 HMDB51 clips as representation_variants_results.md",
            },
            "heldout": {
                "n_clips": sel["n"], "frames": FRAMES,
                "selection_file": os.path.relpath(SELECTION_PATH, ROOT),
                "selection_sha256": sel["sha256"],
                "selection_rule": sel["rule"],
                "seed": sel["seed"],
                "extraction": "same ONNX encoder/preprocessing as discovery "
                              "(seg.extract_live128), cached to "
                              "build/tmp/video_meme_seg/live128_T16_heldout60.npz",
                "note": "global prototypes are fit on DISCOVERY frames only; "
                        "held-out clips are only ever transformed",
            },
        },
        "metric": {
            "segmentation": "js_p75 meaning segmentation (video_meme_segmentation.py: "
                            "boundary where JS(P_t,P_t+1) >= p75 of gaps and > 0); "
                            "variant P except P3 uses baseline-P segments",
            "segment_distribution": "P_bar_s = mean_t P_t over t in segment s",
            "segment_top1": "argmax_v P_bar_s(v) in the variant's own vocabulary",
            "common_vocabulary": "every variant prototype is mapped to its nearest "
                                 "of the 16 shared reference prototypes (cosine, fit "
                                 "on discovery); segment top-1 is then the mapped id",
            "primary_dominance": "per clip: max over shared ids of (#segments whose "
                                 "mapped top-1 is that id) / (#segments), averaged "
                                 "over clips -> dominance_seg_common",
            "secondary": ["dominance_seg_native (own vocabulary; structurally "
                          "gameable by private/larger vocabularies)",
                          "dominance_frame_common (frame-level, continuity with 0.953)",
                          "coverage_common = distinct mapped top-1 / segments",
                          "seg_mass = mean over segments of max_v P_bar_s(v)"],
            "bi": "boundary JS / interior JS, both pooled (sum/sum) and legacy "
                  "per-clip mean-of-ratios (reported; outlier-sensitive)",
            "rationale_common_vocab": "K=256's -22.5% in the old report is partly a "
                                      "bin-granularity artefact (max share over 256 "
                                      "bins); private per-clip vocabularies would "
                                      "drive the native metric to ~1/k by "
                                      "construction.  Mapping every variant to the "
                                      "same 16 reference ids makes the comparison "
                                      "meaningful and cannot be won by construction.",
        },
        "candidates": VARIANTS,
        "controls": {
            "C0_private_per_frame": {
                "kind": "private_per_frame", "k": None, "tau": 0.10,
                "role": "control",
                "desc": "each frame is its own prototype (K=T=16): native dominance "
                        "= 1/16 by construction; demonstrates the degeneracy the "
                        "common-vocabulary gate protects against; NOT a candidate",
            },
        },
        "reference": {
            "R1_global_k256_tau0.05": {
                "role": "reference (not a candidate; the marginal PASS the Lead "
                        "rejected)",
                "desc": "global K=256 prototypes, tau=0.05, mapped to the same 16 "
                        "reference ids for dominance",
            },
        },
        "bootstrap": {"resamples": BOOT, "seed": SEED,
                      "unit": "clip (paired: same resampled clips for baseline and "
                              "variant)",
                      "statistic": "relative drop of mean dominance_seg_common",
                      "ci": "percentile 2.5% / 97.5%"},
        "gates": GATES,
        "decision_rule": {
            "primary_candidate": "P1_clip_local_k5_tau0.10",
            "replication_candidate": "P2_clip_local_fps5_tau0.10",
            "secondary_hypothesis": "P3_per_segment_proto_tau0.10",
            "pass": "for a given set: dominance drop point >=20% AND bootstrap CI "
                    "low >=20% AND B/I pooled ratio >=0.90 AND B/I legacy ratio "
                    ">=0.90 AND improved-clip fraction >=70% AND segment-count "
                    "ratio in [0.5,1.5] AND inner JS > 0",
            "overall_PASS": "P1 passes BOTH discovery and held-out.",
            "overall_PARTIAL_UNSTABLE": "P1 fails but P2 (same hypothesis, different "
                                        "fitting method) passes both sets -> the "
                                        "effect is fitting-method dependent, not "
                                        "adopted.",
            "overall_PARTIAL_SEGMENT_ONLY": "P1/P2 fail but P3 passes both sets -> "
                                            "only the per-segment product reduces "
                                            "dominance; clip-local adaptation does not.",
            "overall_NO_PASS": "no candidate passes both sets -> representation "
                               "layer cannot fix the hub; next hypothesis goes to "
                               "content/graph side (A9) or the metric is wrong.",
        },
        "falsification": "If a candidate reduces dominance but its bootstrap CI low "
                         "<20% on either set, or B/I drops >10%, or <70% of clips "
                         "improve, the hypothesis 'global prototypes are the hub "
                         "source' is rejected for that candidate.",
        "note": "This file is written BEFORE any variant is evaluated; --mode run "
                "records its sha256 and refuses to run without it.",
    }
    with open(PREREG_PATH, "w", encoding="utf-8") as f:
        json.dump(prereg, f, ensure_ascii=False, indent=2)
    h = hashlib.sha256(open(PREREG_PATH, "rb").read()).hexdigest()
    log("wrote %s (sha256 %s)" % (PREREG_PATH, h[:16]))
    log("wrote %s (selection sha256 %s, n=%d)" % (
        SELECTION_PATH, sel["sha256"][:16], sel["n"]))
    return prereg


def load_prereg():
    if not os.path.isfile(PREREG_PATH):
        raise SystemExit("pre-registration missing: run --mode prereg first (%s)"
                         % PREREG_PATH)
    p = json.load(open(PREREG_PATH, encoding="utf-8"))
    if not os.path.isfile(SELECTION_PATH):
        raise SystemExit("held-out selection missing: %s" % SELECTION_PATH)
    sel = json.load(open(SELECTION_PATH, encoding="utf-8"))
    if sel["sha256"] != p["data"]["heldout"]["selection_sha256"]:
        raise SystemExit("held-out selection changed after pre-registration")
    return p, sel


def mode_run(data="legacy"):
    t0 = time.time()
    prereg, sel = load_prereg()
    prereg_sha = hashlib.sha256(open(PREREG_PATH, "rb").read()).hexdigest()
    if data == "corrected":
        _legacy, labels, paths = load_discovery(DISCOVERY_CACHE)
        disc, dlabels, dpaths = ensure_discovery_corrected(labels, paths)
        held, hpaths = ensure_heldout(sel, CORR_HELDOUT_CACHE, corrected=True)
        out_path = RESULTS_CORRECTED_PATH
    else:
        disc, dlabels, dpaths = load_discovery(DISCOVERY_CACHE)
        held, hpaths = ensure_heldout(sel)
        out_path = RESULTS_PATH
    log("data=%s discovery %s" % (data, disc.shape))
    log("data=%s held-out %s" % (data, held.shape))

    G = build_global(disc)                        # discovery-only vocabulary
    assert G.shape == (K_GLOBAL, disc.shape[-1])
    ref_k256 = kmeans_seeded(disc.reshape(-1, disc.shape[-1]), 256, SEED)  # discovery only

    sets = {"discovery": (disc, dlabels, dpaths),
            "heldout": (held, [c["class"] for c in sel["clips"]], hpaths)}

    all_out = {"created": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "data_mode": data,
               "data_audit": {s: duplicate_audit(t[0]) for s, t in sets.items()},
               "prereg_sha256": prereg_sha,
               "gates": GATES,
               "sets": {}, "variants": {}}

    for set_name, (traj, labels, paths) in sets.items():
        log("== %s: %d clips ==" % (set_name, len(traj)))
        base_P = [softmax_dist(unit(traj[i]), G, TAU) for i in range(len(traj))]
        base_agg = aggregate([eval_clip(
            base_P[i], segments(base_P[i], 75), np.arange(K_GLOBAL), K_GLOBAL)
            for i in range(len(traj))])
        base_per = [eval_clip(base_P[i], segments(base_P[i], 75),
                              np.arange(K_GLOBAL), K_GLOBAL)
                    for i in range(len(traj))]
        ladder = baseline_ladder(traj, G)
        all_out["sets"][set_name] = {
            "n_clips": int(len(traj)),
            "classes": len(set(labels)),
            "baseline_ladder": ladder,
            "baseline": base_agg,
        }

        ev, specs = build_and_eval_variants(traj, G, base_P, ref_k256)
        all_out.setdefault("diagnostics", {})[set_name] = diagnostics(traj, labels, G)
        for name in list(ev.keys()):
            agg, per = ev[name]
            if name == "V0_global_k16_tau0.10":
                cmp = compare(base_agg, base_per, base_agg, base_per)
                cmp["dominance_drop_rel"] = 0.0
                cmp["bootstrap_ci_low"] = 0.0
                cmp["bootstrap_ci_high"] = 0.0
                g = gate(cmp, base_agg, agg)
            else:
                cmp = compare(base_agg, base_per, agg, per)
                g = gate(cmp, base_agg, agg)
            rec = {"spec": specs.get(name, {}), "aggregate": agg,
                   "vs_baseline": cmp, "gates": g}
            all_out["variants"].setdefault(name, {})[set_name] = rec
            log("  %-30s dom=%s drop=%+.1f%% CI[%+.1f%%,%+.1f%%] imp=%.2f "
                "BIp=%s BIl=%s seg=%.2f pass=%s" % (
                    name,
                    "%.3f" % agg["dominance_seg_common"],
                    100 * cmp["dominance_drop_rel"],
                    100 * cmp["bootstrap_ci_low"],
                    100 * cmp["bootstrap_ci_high"],
                    cmp["clips_improved_fraction"],
                    "n/a" if cmp["bi_pooled_ratio"] is None else "%.2f" % cmp["bi_pooled_ratio"],
                    "n/a" if cmp["bi_legacy_ratio"] is None else "%.2f" % cmp["bi_legacy_ratio"],
                    agg["segments"], g["pass_set"]))

    all_out["verdict"] = make_verdict(all_out)
    all_out["seconds"] = round(time.time() - t0, 1)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(all_out, f, ensure_ascii=False, indent=2)
    log("wrote %s (%.1fs)" % (out_path, time.time() - t0))
    print_verdict(all_out)
    return all_out


def build_and_eval_variants(traj, G, base_P, ref_k256):
    """All variants + control + reference, sharing one code path.

    ref_k256 is fit on the DISCOVERY frames only (no held-out leakage), so the
    reference row is a genuine out-of-sample transformation on held-out.
    """
    N = traj.shape[0]
    ev, specs = {}, {}

    def run(name, spec, protos_global=None):
        per = []
        for i in range(N):
            x = traj[i]
            u = unit(x)
            kind = spec["kind"]
            if kind == "global":
                protos = G
                mapping = np.arange(len(protos), dtype=np.int64)
                P = softmax_dist(u, protos, spec["tau"])
                segs = segments(P, 75)
            elif kind == "global_alt":
                protos = protos_global
                mapping = map_to_common(protos, G)
                P = softmax_dist(u, protos, spec["tau"])
                segs = segments(P, 75)
            elif kind == "clip_local_kmeans":
                protos = kmeans_seeded(u, spec["k"], SEED + i)
                mapping = map_to_common(protos, G)
                P = softmax_dist(u, protos, spec["tau"])
                segs = segments(P, 75)
            elif kind == "clip_local_fps":
                protos = fps_protos(u, spec["k"])
                mapping = map_to_common(protos, G)
                P = softmax_dist(u, protos, spec["tau"])
                segs = segments(P, 75)
            elif kind == "per_segment":
                segs = segments(base_P[i], 75)
                protos = np.stack([unit(x[s].mean(axis=0)) for s in segs])
                mapping = map_to_common(protos, G)
                P = softmax_dist(u, protos, spec["tau"])
            elif kind == "private_per_frame":
                protos = unit(u).copy()
                mapping = map_to_common(protos, G)
                P = softmax_dist(u, protos, spec["tau"])
                segs = segments(P, 75)
            else:
                raise ValueError(kind)
            per.append(eval_clip(P, segs, mapping, G.shape[0]))
        ev[name] = (aggregate(per), per)
        specs[name] = spec

    run("V0_global_k16_tau0.10", {
        "kind": "global", "tau": TAU, "role": "baseline",
        "desc": "global K=16 protos fit on discovery frames, tau=0.10",
    })
    for name, s in VARIANTS.items():
        run(name, s)
    run("C0_private_per_frame", {
        "kind": "private_per_frame", "tau": TAU, "role": "control",
        "desc": "every frame is its own prototype (K=T=16); native dominance "
                "= 1/16 by construction; NOT a candidate",
    })
    # reference: the rejected marginal PASS, mapped to the same reference ids
    run("R1_global_k256_tau0.05", {
        "kind": "global_alt", "tau": 0.05, "role": "reference",
        "desc": "global K=256, tau=0.05 (the Lead-rejected marginal PASS); fit on "
                "discovery frames, mapped to the shared K=16 ids",
    }, protos_global=ref_k256)
    return ev, specs


# ------------------------------------------------------------------ verdict
def make_verdict(out):
    def both(name):
        d = out["variants"].get(name, {})
        return (d.get("discovery", {}).get("gates", {}).get("pass_set", False)
                and d.get("heldout", {}).get("gates", {}).get("pass_set", False))

    p1, p2, p3 = (both("P1_clip_local_k5_tau0.10"),
                  both("P2_clip_local_fps5_tau0.10"),
                  both("P3_per_segment_proto_tau0.10"))
    if p1:
        overall = "PASS"
    elif p2:
        overall = "PARTIAL_UNSTABLE"
    elif p3:
        overall = "PARTIAL_SEGMENT_ONLY"
    else:
        overall = "NO_PASS"
    return {
        "P1_clip_local_k5": "PASS_BOTH" if p1 else "FAIL",
        "P2_clip_local_fps5": "PASS_BOTH" if p2 else "FAIL",
        "P3_per_segment_proto": "PASS_BOTH" if p3 else "FAIL",
        "overall": overall,
        "meaning": {
            "PASS": "primary clip-local candidate passes both sets",
            "PARTIAL_UNSTABLE": "primary fails; FPS replicate passes -> "
                                "effect depends on the fitting method, not adopted",
            "PARTIAL_SEGMENT_ONLY": "clip-local fails; per-segment product passes -> "
                                    "only the segment-level product reduces dominance",
            "NO_PASS": "no candidate passes both sets; representation layer cannot "
                       "fix the hub under the pre-registered gates",
        }[overall],
    }


def print_verdict(out):
    print("\n== verdict ==")
    for k, v in out["verdict"].items():
        if k != "meaning":
            print("  %-28s %s" % (k, v))
    print("  overall: %s (%s)" % (out["verdict"]["overall"],
                                  out["verdict"]["meaning"]))
    print("\n== per-set primary metric (dominance_seg_common) ==")
    print("| variant | set | dom | drop | CI low | imp | B/I pool | B/I legacy | segs | pass |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for name, d in out["variants"].items():
        for set_name in ("discovery", "heldout"):
            r = d.get(set_name)
            if not r:
                continue
            c = r["vs_baseline"]
            print("| %s | %s | %.3f | %+.1f%% | %+.1f%% | %.2f | %s | %s | %.2f | %s |" % (
                name, set_name, c["dominance_variant"],
                100 * c["dominance_drop_rel"], 100 * c["bootstrap_ci_low"],
                c["clips_improved_fraction"],
                "n/a" if c["bi_pooled_ratio"] is None else "%.2f" % c["bi_pooled_ratio"],
                "n/a" if c["bi_legacy_ratio"] is None else "%.2f" % c["bi_legacy_ratio"],
                c["segments_variant"], r["gates"]["pass_set"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["baseline", "prereg", "reextract", "run"],
                    required=True)
    ap.add_argument("--data", choices=["legacy", "corrected"], default="legacy",
                    help="which cache --mode run reads (default legacy, the "
                         "caches the earlier docs used)")
    args = ap.parse_args()
    os.makedirs(SEG_DIR, exist_ok=True)
    if args.mode == "baseline":
        mode_baseline()
    elif args.mode == "prereg":
        mode_prereg()
    elif args.mode == "reextract":
        mode_reextract()
    else:
        mode_run(args.data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
