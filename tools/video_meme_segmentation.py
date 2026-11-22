#!/usr/bin/env python3
"""video_meme_segmentation.py - prototype for TABLE-OF-MEANING video segmentation.

Unit of segmentation = meaning segment, NOT fixed frame:
  a segment S is a maximal run of frames whose (proxy) meme distribution is stable;
  boundaries are where the distribution changes the most (JS divergence);
  each segment yields ONE FrameMemeSet (proxy here: one histogram / top-k meme set).

Data (local, already on disk):
  * cached LLaVA 4096-d frame means from build/tmp/l2_signal/l2_shard_*.npz
    (120 HMDB51 clips x 4 frames; frame_means [N,T,4096] + live128 [N,T,128])
  * re-extracted live 128-d concept trajectory at T=16 frames for the SAME clips
    (ONNX additive_jepa vision encoder, CPU) -> longer trajectory for segmentation

Meme proxy (explicitly a proxy; real FrameMemeSet needs the producer, see doc):
  vocabulary = K prototype vectors (k-means over all frame embeddings)
  frame meme distribution = softmax(cosine(frame, prototype)/tau)
  frame meme set = top-k prototypes with weights
  (same construction applied to 4096-d matrix means and to 128-d live concept;
   the comparison IS the experiment: does the 4096 matrix trajectory segment
   better than the 128-d view?)

FRAME EXTRACTION FIX (2026-11, mandatory)
-----------------------------------------
`decode_frames` is the single shared ffmpeg extractor for every T=8/T=16 cache.
It must pass `-vsync 0` (output option, a.k.a. passthrough) so that each frame
selected by the `select` filter is emitted ONCE.  Without it ffmpeg's default
constant-frame-rate muxing re-duplicates each selected frame ~`step` times before
`-frames:v` truncates the stream; the legacy T=16 HMDB caches therefore held only
4.03/4.33 distinct images per 16-frame clip (74.8%/72.9% duplicate frames) even
though the clip has 16 distinct samples.  That artifact inflated the published
segmentation B/I (147x) and hub dominance (0.946).  `extract_live128` now:
  * stamps every cache with `frame_mode="vsync0"`,
  * archives (never silently reuses) a legacy cache that lacks the stamp,
  * runs `audit_duplicates` and refuses to save a cache whose duplicate-frame
    fraction exceeds MAX_DUP_FRACTION (5%),
so the omission cannot silently return.

Methods compared:
  fixed-frame   : every frame is a segment (T segments)
  fixed-window  : non-overlapping windows of w frames (T/w segments)
  js-threshold  : boundary where JS(p_t, p_t+1) > percentile 75/90 of gaps
  top-change    : boundary where argmax prototype changes
  binseg-L2     : greedy binary segmentation on the embedding trajectory
                  (cost = within-segment SSE; split while gain > penalty)

Metrics (per clip, then mean/sd):
  segment count; boundary/interior JS ratio; within-segment top-k Jaccard;
  cross-segment distinct top-1; prediction gain G = 1 - JS(next, segment_mean) /
  JS(next, previous_frame); segment-transition top-1 accuracy vs chance.

Run (vision venv has onnxruntime + imageio_ffmpeg):
  runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\video_meme_segmentation.py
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
L2_DIR = os.path.join(ROOT, "build", "tmp", "l2_signal")
ENC = os.path.join(ROOT, "runtime_store", "models", "additive_jepa", "vision_encoder", "best.onnx")
OUT = os.path.join(ROOT, "build", "tmp", "video_meme_seg")
TAU = 0.10
SEED = 20261121
FRAME_MODE = "vsync0"          # extractor stamp stored in every corrected cache
MAX_DUP_FRACTION = 0.05        # fail extraction above this duplicate-frame rate


def log(m):
    print("[seg] " + m, flush=True)


# ------------------------------------------------------------------ extraction
def ffmpeg_exe():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def decode_frames(ff, path, n_frames, res=224):
    """Decode `n_frames` evenly-spaced frames from `path`.

    The `-vsync 0` output option is REQUIRED: the `select` filter only keeps one
    frame every `step` frames, but without passthrough ffmpeg re-duplicates each
    kept frame `step` times while muxing to constant frame rate.  `-frames:v`
    then truncates that padded stream, so a "16-frame" trajectory silently held
    ~16/step distinct images (measured: 4.0 of 16).  Do not remove the flag, and
    do not move it before the output (`pipe:1`) - it is an output option.
    (`-fps_mode passthrough` is the newer spelling of the same setting; this
    tool keeps `-vsync 0` because the caches/evidence were built with it.)
    """
    import re
    r = subprocess.run([ff, "-hide_banner", "-i", path], capture_output=True, text=True,
                       errors="replace", timeout=30)
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", r.stderr or "")
    f = re.search(r"(\d+(?:\.\d+)?) fps", r.stderr or "")
    dur = (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))) if m else 2.0
    fps = float(f.group(1)) if f else 25.0
    step = max(1, int(round(max(1.0, dur * fps) / n_frames)))
    vf = "select='not(mod(n\\,%d))',scale=%d:%d" % (step, res, res)
    buf = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-i", path, "-vf", vf,
                          "-frames:v", str(n_frames), "-vsync", "0",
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


def audit_duplicates(traj):
    """Count exact duplicate frames per clip (single source of truth).

    A duplicate is a frame whose L2-normalised 128-d concept vector is identical
    (max abs difference < 1e-7) to an earlier frame in the same clip.  This is
    the regression guard for the ffmpeg `-vsync 0` bug: a healthy T=16 cache has
    ~15.8 unique frames; a CFR-duplicated cache has ~4.
    """
    traj = np.asarray(traj, np.float32)
    N, T, D = traj.shape
    u = traj / np.maximum(np.linalg.norm(traj, axis=-1, keepdims=True), 1e-8)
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
    frac = float(1.0 - uniq.mean() / T)
    return {
        "unique_frames_per_clip_mean": float(uniq.mean()),
        "unique_frames_per_clip_median": int(np.median(uniq)),
        "unique_frames_per_clip_min": int(uniq.min()),
        "unique_frames_per_clip_max": int(uniq.max()),
        "duplicate_frame_fraction": frac,
        "consecutive_frame_duplicate_rate": float(np.mean(consec)),
        "unique_count_histogram": hist,
        "gate_max_duplicate_fraction": MAX_DUP_FRACTION,
        "gate_ok": bool(frac <= MAX_DUP_FRACTION),
        "interpretation": "low unique counts mean the T-frame trajectory is "
                          "mostly repeated images; dominance over such a "
                          "trajectory is inflated and segmentation is cut from "
                          "duplicate runs",
    }


def assert_no_duplicate_regression(traj, where=""):
    """Fail loudly if an extraction/cache carries more than MAX_DUP_FRACTION.

    This is what makes the `-vsync 0` fix non-silent: a regression (flag dropped,
    legacy cache reused, different ffmpeg semantics) raises instead of quietly
    publishing a 74.8%-duplicate cache again.
    """
    a = audit_duplicates(traj)
    if not a["gate_ok"]:
        raise RuntimeError(
            "duplicate-frame gate FAILED%s: %.1f%% duplicate frames (unique/clip "
            "mean %.2f, gate %.0f%%).  The ffmpeg extractor is missing `-vsync 0` "
            "or a legacy cache was reused." % (
                (" for " + where) if where else "",
                100.0 * a["duplicate_frame_fraction"],
                a["unique_frames_per_clip_mean"], 100.0 * MAX_DUP_FRACTION))
    return a


def _cache_is_corrected(z):
    if "frame_mode" not in z:
        return False
    try:
        return str(z["frame_mode"]) == FRAME_MODE
    except Exception:
        return False


def _archive_legacy_cache(path):
    """Move a legacy (un-stamped) cache aside; never reuse or silently overwrite it."""
    base = path[:-4] if path.endswith(".npz") else path
    dst = base + ".legacy.npz"
    n = 1
    while os.path.exists(dst):
        dst = base + ".legacy.%d.npz" % n
        n += 1
    os.replace(path, dst)
    log("ARCHIVED legacy cache %s -> %s (re-extracting with -vsync 0)" % (path, dst))
    return dst


def extract_live128(clips, n_frames, cache_path):
    """Extract/reuse a corrected (true n_frames distinct) live128 cache.

    Cache policy (the regression guard):
      * reuse only a cache stamped `frame_mode="vsync0"` whose clip paths/shape
        match the requested clips;
      * a legacy cache (no stamp) is ARCHIVED to `<name>.legacy.npz` and the
        data is re-extracted - it is never silently reused;
      * after extraction `audit_duplicates` must pass MAX_DUP_FRACTION or the
        save is refused, so dropping `-vsync 0` fails loudly.
    """
    want = [p for _, p in clips]
    if os.path.isfile(cache_path):
        z = np.load(cache_path, allow_pickle=True)
        got = [str(x) for x in z["paths"]]
        same = (got == want and z["live128"].shape == (len(clips), n_frames, 128))
        if same and _cache_is_corrected(z):
            audit = assert_no_duplicate_regression(z["live128"], cache_path)
            log("using cached live128 %s %s (unique/clip %.2f)"
                % (cache_path, z["live128"].shape,
                   audit["unique_frames_per_clip_mean"]))
            return z["live128"], z["labels"], z["paths"]
        if same and not _cache_is_corrected(z):
            _archive_legacy_cache(cache_path)
        elif not same:
            log("cache mismatch %s -> re-extracting" % cache_path)

    import onnxruntime as ort
    so = ort.SessionOptions()
    so.intra_op_num_threads = 16
    so.log_severity_level = 3
    enc = ort.InferenceSession(ENC, so, providers=["CPUExecutionProvider"])
    ff = ffmpeg_exe()
    mean = np.array([0.485, 0.456, 0.406], np.float32).reshape(3, 1, 1)
    std = np.array([0.229, 0.224, 0.225], np.float32).reshape(3, 1, 1)
    out = np.zeros((len(clips), n_frames, 128), np.float32)
    labels, paths = [], []
    t0 = time.time()
    for k, (cls, path) in enumerate(clips):
        frames = decode_frames(ff, path, n_frames, res=224)
        for j in range(n_frames):
            x = frames[j].astype(np.float32) / 255.0
            x = np.transpose(x, (2, 0, 1))
            x = (x - mean) / std
            out[k, j] = np.asarray(enc.run(["concept"], {"pixel_values": x[None]})[0],
                                   np.float32).reshape(-1)
        labels.append(cls)
        paths.append(path)
        if (k + 1) % 20 == 0:
            log("  extract %d/%d (%.1fs)" % (k + 1, len(clips), time.time() - t0))
    audit = assert_no_duplicate_regression(out, "fresh extraction")
    np.savez_compressed(cache_path, live128=out, labels=np.array(labels),
                        paths=np.array(paths), clips=len(clips),
                        frame_mode=FRAME_MODE,
                        dup_audit=json.dumps(audit))
    log("extracted %s %s in %.1fs (unique/clip %.2f, dup fraction %.3f)"
        % (cache_path, out.shape, time.time() - t0,
           audit["unique_frames_per_clip_mean"],
           audit["duplicate_frame_fraction"]))
    return out, np.array(labels), np.array(paths)


def verify_extractor(path, n_frames, res=224):
    """Independent self-check: prove `-vsync 0` is present and effective.

    Decodes the same clip twice (with passthrough and explicitly WITHOUT it) and
    asserts that the fixed path yields (almost) all-distinct frames while the
    un-fixed path reproduces the legacy duplication.  Run with `--self-check`.
    """
    ff = ffmpeg_exe()
    import re
    r = subprocess.run([ff, "-hide_banner", "-i", path], capture_output=True, text=True,
                       errors="replace", timeout=30)
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", r.stderr or "")
    f = re.search(r"(\d+(?:\.\d+)?) fps", r.stderr or "")
    dur = (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))) if m else 2.0
    fps = float(f.group(1)) if f else 25.0
    step = max(1, int(round(max(1.0, dur * fps) / n_frames)))
    vf = "select='not(mod(n\\,%d))',scale=%d:%d" % (step, res, res)

    def dec(extra):
        cmd = ([ff, "-hide_banner", "-loglevel", "error", "-i", path, "-vf", vf,
                "-frames:v", str(n_frames)] + extra +
               ["-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"])
        buf = subprocess.run(cmd, capture_output=True, timeout=120).stdout or b""
        size = res * res * 3
        got = len(buf) // size
        if got == 0:
            raise RuntimeError("no frames: %s" % path)
        fr = np.frombuffer(buf[:got * size], np.uint8).reshape(got, res, res, 3)
        if got < n_frames:
            fr = np.concatenate([fr, np.repeat(fr[-1:], n_frames - got, axis=0)], 0)
        return fr[:n_frames]

    fixed = dec(["-vsync", "0"])
    legacy = dec([])
    fixed_unique = len({tuple(x) for x in fixed.reshape(n_frames, -1)})
    legacy_unique = len({tuple(x) for x in legacy.reshape(n_frames, -1)})
    ok = fixed_unique >= max(1, int(0.9 * n_frames))
    out = {
        "clip": path, "step": step, "n_frames": n_frames,
        "fixed_unique_frames": fixed_unique,
        "legacy_unique_frames": legacy_unique,
        "fixed_duplicate_fraction": 1.0 - fixed_unique / n_frames,
        "legacy_duplicate_fraction": 1.0 - legacy_unique / n_frames,
        "pass": bool(ok),
        "note": "fixed path must have -vsync 0; legacy path is decoded WITHOUT it "
                "to reproduce the original bug",
    }
    log("self-check: fixed unique=%d/%d, legacy unique=%d/%d -> %s"
        % (fixed_unique, n_frames, legacy_unique, n_frames, "PASS" if ok else "FAIL"))
    if not ok:
        raise RuntimeError("extractor self-check FAILED: -vsync 0 not effective")
    return out


# ------------------------------------------------------------------ vocab/memes
def kmeans(x, k, iters=40):
    rng = np.random.RandomState(SEED)
    x = x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-8)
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
                c[j] = x[m].mean(axis=0)
                c[j] /= max(1e-8, np.linalg.norm(c[j]))
    return c


def frame_meme_dists(traj, k=16):
    """traj: (T,D) -> (T,K) soft distributions + top-k sets."""
    flat = traj / np.maximum(np.linalg.norm(traj, axis=1, keepdims=True), 1e-8)
    protos = kmeans(flat, k)
    sims = flat @ protos.T
    z = sims / TAU
    z = z - z.max(axis=1, keepdims=True)
    p = np.exp(z)
    p /= p.sum(axis=1, keepdims=True)
    top = np.argsort(-p, axis=1)[:, :3]
    return p, top, protos


def js(p, q):
    p = np.asarray(p, float); q = np.asarray(q, float)
    p = p / max(1e-12, p.sum()); q = q / max(1e-12, q.sum())
    m = 0.5 * (p + q)
    def kl(a, b):
        mask = a > 0
        return float(np.sum(a[mask] * np.log(a[mask] / np.maximum(b[mask], 1e-12))))
    return 0.5 * kl(p, m) + 0.5 * kl(q, m)


def jacc(a, b):
    sa, sb = set(a.tolist()), set(b.tolist())
    return len(sa & sb) / max(1, len(sa | sb))


# ------------------------------------------------------------------ methods
def seg_fixed(T, w=1):
    return [list(range(i, min(T, i + w))) for i in range(0, T, w)]


def seg_js(p, pct=75):
    T = len(p)
    gaps = np.array([js(p[t], p[t + 1]) for t in range(T - 1)])
    if T <= 2:
        return [list(range(T))]
    thr = np.percentile(gaps, pct) if np.any(gaps > 0) else np.inf
    segs, start = [], 0
    for t in range(T - 1):
        if gaps[t] >= thr and gaps[t] > 0:
            segs.append(list(range(start, t + 1)))
            start = t + 1
    segs.append(list(range(start, T)))
    return [s for s in segs if s]


def seg_top_change(top):
    segs, start = [], 0
    for t in range(1, len(top)):
        if top[t, 0] != top[start, 0]:
            segs.append(list(range(start, t)))
            start = t
    segs.append(list(range(start, len(top))))
    return [s for s in segs if s]


def seg_binseg(traj, max_segments=6, beta=1.0):
    x = traj / np.maximum(np.linalg.norm(traj, axis=1, keepdims=True), 1e-8)
    T, D = x.shape
    def cost(a, b):  # SSE of x[a:b]
        if b - a <= 1:
            return 0.0
        seg = x[a:b]
        return float(np.sum((seg - seg.mean(axis=0)) ** 2))
    segs = [(0, T)]
    while len(segs) < max_segments:
        best = None
        for i, (a, b) in enumerate(segs):
            if b - a < 2:
                continue
            base = cost(a, b)
            for m in range(a + 1, b):
                gain = base - cost(a, m) - cost(m, b)
                pen = beta * D * np.log(max(2, b - a)) * 1e-3
                if gain > pen and (best is None or gain > best[0]):
                    best = (gain, i, m)
        if best is None:
            break
        _, i, m = best
        a, b = segs[i]
        segs[i:i + 1] = [(a, m), (m, b)]
    return [list(range(a, b)) for a, b in segs]


# ------------------------------------------------------------------ metrics
def eval_segments(segs, p, top):
    T = len(p)
    inner_js, bnd_js = [], []
    for s in segs:
        for j in range(len(s) - 1):
            inner_js.append(js(p[s[j]], p[s[j + 1]]))
    for a, b in zip(segs, segs[1:]):
        bnd_js.append(js(p[a[-1]], p[b[0]]))
    inner = float(np.mean(inner_js)) if inner_js else 0.0
    bnd = float(np.mean(bnd_js)) if bnd_js else 0.0
    # within-segment top-k Jaccard (pairwise consecutive)
    jac = []
    for s in segs:
        for j in range(len(s) - 1):
            jac.append(jacc(top[s[j]], top[s[j + 1]]))
    within_jac = float(np.mean(jac)) if jac else 0.0
    # cross-segment distinct top-1
    tops = [int(top[s[0], 0]) for s in segs]
    distinct = len(set(tops)) / max(1, len(tops))
    # prediction gain: predict next frame dist from segment mean vs previous frame
    seg_mean = {}
    for i, s in enumerate(segs):
        seg_mean[i] = p[s].mean(axis=0)
    e_seg, e_prev = [], []
    seg_of = {}
    for i, s in enumerate(segs):
        for t in s:
            seg_of[t] = i
    for t in range(T - 1):
        prev_i = seg_of[t + 1] if t + 1 in seg_of else seg_of[t]
        # use the segment state of the PREVIOUS frame's segment only if it is the
        # same segment as t+1? To avoid look-ahead, use seg_of[t] (past info).
        e_seg.append(js(p[t + 1], seg_mean[seg_of[t]]))
        e_prev.append(js(p[t + 1], p[t]))
    G = 1.0 - (float(np.mean(e_seg)) / max(1e-12, float(np.mean(e_prev))))
    # transition predictability: next segment top-1 vs chance
    hit = 0; n = 0
    for a, b in zip(segs, segs[1:]):
        n += 1
        hit += 1 if int(top[a[0], 0]) == int(top[b[0], 0]) else 0
    trans_acc = hit / n if n else None
    return {"segments": len(segs), "inner_js": inner, "boundary_js": bnd,
            "boundary_inner_ratio": (bnd / inner) if inner > 1e-12 else None,
            "within_top3_jaccard": within_jac, "cross_distinct_top1": distinct,
            "prediction_gain_G": G, "next_segment_top1_acc": trans_acc}


def eval_traj(traj, k=16):
    p, top, _ = frame_meme_dists(traj, k=k)
    T = len(traj)
    out = {}
    for name, segs in [
        ("fixed_frame", seg_fixed(T, 1)),
        ("fixed_window4", seg_fixed(T, 4)),
        ("js_p75", seg_js(p, 75)),
        ("js_p90", seg_js(p, 90)),
        ("top_change", seg_top_change(top)),
        ("binseg_l2", seg_binseg(traj)),
    ]:
        out[name] = eval_segments(segs, p, top)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", type=int, default=16)
    ap.add_argument("--clips", type=int, default=120)
    ap.add_argument("--out-dir", default=OUT)
    ap.add_argument("--force-extract", action="store_true")
    ap.add_argument("--self-check", action="store_true",
                    help="verify the shared ffmpeg extractor really emits distinct "
                         "frames with -vsync 0 (writes extractor_selfcheck.json)")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)

    # --- cached 4096 matrix means (T=4) ---
    shards = []
    for f in sorted(glob.glob(os.path.join(L2_DIR, "l2_shard_*.npz"))):
        z = np.load(f, allow_pickle=True)
        shards.append((z["frame_means"], z["live128"], z["labels"], z["paths"]))
    fm = np.concatenate([s[0] for s in shards], 0)      # (N,4,4096)
    l128_4 = np.concatenate([s[1] for s in shards], 0)  # (N,4,128)
    labels4 = np.concatenate([s[2] for s in shards], 0)
    paths4 = np.concatenate([s[3] for s in shards], 0)
    order = np.random.RandomState(SEED).permutation(len(fm))[: args.clips]
    fm, l128_4, labels4, paths4 = fm[order], l128_4[order], labels4[order], paths4[order]
    clips = [(str(l), str(p)) for l, p in zip(labels4, paths4)]
    log("cached matrix: %s (T=%d), clips=%d" % (fm.shape, fm.shape[1], len(clips)))

    if args.self_check:
        rep = verify_extractor(clips[0][1], args.frames)
        p = os.path.join(args.out_dir, "extractor_selfcheck.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=2)
        log("wrote %s" % p)
        return 0

    # --- longer live128 trajectory for the SAME clips ---
    # NOTE: corrected cache name; a legacy `live128_T16.npz` is never reused.
    cache = os.path.join(args.out_dir, "live128_T%d_vsync0.npz" % args.frames)
    if args.force_extract and os.path.isfile(cache):
        os.remove(cache)
    live, _, _ = extract_live128(clips, args.frames, cache)
    log("live128 T=%d %s" % (args.frames, live.shape))

    results = {"created": time.strftime("%Y-%m-%dT%H:%M:%S"), "clips": len(clips),
               "frames_live": args.frames, "frames_matrix": fm.shape[1],
               "k_prototypes": 16, "tau": TAU,
               "fixed_frame_baseline": {
                   "source": "doc/v10.1/video_training.md / build/tmp/l2_signal/l2_metrics.json",
                   "matrix4096_identity_cos": 1.0,
                   "matrix4096_rollout_cos": 0.99185,
                   "matrix4096_improvement_over_identity": -0.00815,
                   "live128_identity_cos": 1.0,
                   "live128_rollout_cos": 0.98195,
                   "live128_improvement_over_identity": -0.01805,
                   "note": "fixed-frame 1-step rollout does not beat identity (cos<=1.0)",
               },
               "runs": {}}

    # primary: live128 T=16
    per_clip = {}
    for i in range(len(clips)):
        per_clip[i] = eval_traj(live[i], k=16)
    results["runs"]["live128_T16"] = aggregate(per_clip)
    # secondary: matrix4096 T=4 and live128 T=4
    for name, arr in (("matrix4096_T4", fm), ("live128_T4", l128_4)):
        pc = {i: eval_traj(arr[i], k=16) for i in range(len(clips))}
        results["runs"][name] = aggregate(pc)

    # success criteria (pre-registered; live128 T16 primary)
    crit = success_criteria(results["runs"]["live128_T16"])
    results["success_criteria"] = crit
    results["verdict"] = "PASS" if all(v["pass"] for v in crit.values()) else "FAIL/PARTIAL"

    with open(os.path.join(args.out_dir, "segmentation_results.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    write_md(results, os.path.join(args.out_dir, "segmentation_table.md"))
    print_table(results)
    log("wrote %s" % os.path.join(args.out_dir, "segmentation_results.json"))
    return 0


def aggregate(per_clip):
    methods = list(per_clip[0].keys())
    out = {}
    for m in methods:
        agg = {}
        for key in per_clip[0][m].keys():
            vals = [per_clip[i][m][key] for i in per_clip
                    if per_clip[i][m].get(key) is not None]
            agg[key] = {"mean": float(np.mean(vals)) if vals else None,
                        "sd": float(np.std(vals)) if vals else None,
                        "n": len(vals)}
        out[m] = agg
    return out


def success_criteria(run):
    def g(m, k):
        v = run[m][k]["mean"]
        return v
    js = "js_p75"
    return {
        "segments_compressed": {"value": g(js, "segments"), "threshold": "<= T/3 (5.3 of 16)",
                                 "pass": g(js, "segments") <= 16 / 3},
        "boundary_inner_ratio": {"value": g(js, "boundary_inner_ratio"), "threshold": ">= 2.0",
                                  "pass": (g(js, "boundary_inner_ratio") or 0) >= 2.0},
        "within_top3_jaccard": {"value": g(js, "within_top3_jaccard"), "threshold": ">= 0.60",
                                 "pass": (g(js, "within_top3_jaccard") or 0) >= 0.60},
        "cross_distinct_top1": {"value": g(js, "cross_distinct_top1"), "threshold": ">= 0.70",
                                 "pass": (g(js, "cross_distinct_top1") or 0) >= 0.70},
        "prediction_gain_G": {"value": g(js, "prediction_gain_G"), "threshold": ">= +0.10",
                               "pass": (g(js, "prediction_gain_G") or -1) >= 0.10},
    }


def print_table(res):
    print("\n== per-method (live128 T=16, mean over %d clips) ==" % res["clips"])
    hdr = ("method", "segs", "innerJS", "boundJS", "B/I", "top3Jac", "distinctTop1", "predGain", "transAcc")
    print("| " + " | ".join(hdr) + " |")
    print("|" + "---|" * len(hdr))
    run = res["runs"]["live128_T16"]
    for m, agg in run.items():
        def f(k, p=3):
            v = agg[k]["mean"]
            return "n/a" if v is None else round(v, p)
        print("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            m, f("segments", 1), f("inner_js", 4), f("boundary_js", 4),
            f("boundary_inner_ratio", 2), f("within_top3_jaccard", 3),
            f("cross_distinct_top1", 2), f("prediction_gain_G", 3),
            f("next_segment_top1_acc", 3)))


def write_md(res, path):
    lines = ["# Video meaning-segmentation prototype results", "",
             "clips=%d, live128 T=%d, matrix4096 T=%d, K=%d, tau=%.2f, seed=%d"
             % (res["clips"], res["frames_live"], res["frames_matrix"],
                res["k_prototypes"], res["tau"], SEED), ""]
    for run_name, run in res["runs"].items():
        lines += ["## %s" % run_name, "",
                  "| method | segments | inner JS | boundary JS | B/I | top3 Jaccard | distinct top1 | pred gain G | next-seg acc |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for m, agg in run.items():
            def f(k, p=3):
                v = agg[k]["mean"]
                return "n/a" if v is None else round(v, p)
            lines.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                m, f("segments", 1), f("inner_js", 4), f("boundary_js", 4),
                f("boundary_inner_ratio", 2), f("within_top3_jaccard", 3),
                f("cross_distinct_top1", 2), f("prediction_gain_G", 3),
                f("next_segment_top1_acc", 3)))
        lines.append("")
    lines += ["## success criteria (live128 T16, js_p75)", ""]
    for k, v in res["success_criteria"].items():
        lines.append("- %s: value=%s threshold=%s -> **%s**"
                     % (k, v["value"], v["threshold"], "PASS" if v["pass"] else "FAIL"))
    lines.append("")
    lines.append("verdict: **%s**" % res["verdict"])
    open(path, "w", encoding="utf-8").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    sys.exit(main())
