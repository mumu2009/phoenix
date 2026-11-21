#!/usr/bin/env python3
"""lnn_fair_data.py - deterministic data builders for the LNN fair evaluation.

Builds the four evaluation datasets used by tools/lnn_fair_bench.py:

  live   D1: N HMDB51 clips x T frames of live 128-d concepts
             (ONNX additive_jepa vision encoder, same deterministic clip
             selection as tools/llava_signal_matrix.py: seed 20261118).
  llava  D2: N HMDB51 clips x T frames of LLaVA 576x4096 frame means
             (built by tools/llava_signal_matrix.py --l2-extract; this tool
             only validates / copies the shard).
  audio  D3: real per-frame Qwen2-Audio matrices [F,4096] from the cached
             audio_signal_matrix artifact (30 FSC wavs x 3 conditions),
             cut into fixed windows; source = wav so windows of one wav never
             straddle a split.
  synth  D4: non-stationary regime-switching generator with irregular dt
             (generated on the fly by the bench; optional export here).

Rules: CPU only, read-only on datasets/models, outputs under build/tmp/lnn_fair.
No production code is imported or touched.

Usage:
  runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\lnn_fair_data.py live --clips 600 --frames 24
  runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\lnn_fair_data.py audio
  runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\lnn_fair_data.py synth
  runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\lnn_fair_data.py summary
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "build", "tmp", "lnn_fair")
CLIPS_ROOT = os.path.join(ROOT, "runtime_store", "datasets", "video", "hmdb51")
AUDIO_CACHE = os.path.join(
    ROOT, "runtime_store", "models", "audio_signal_matrix", "fsc_both_20261119",
    "matrices.pkl.npy")
SELECT_SEED = 20261118  # same as tools/llava_signal_matrix.py


def log(msg):
    print("[fair-data] " + msg, flush=True)


# --------------------------------------------------------------------- video
def select_clips(n):
    """Deterministic HMDB51 clip list, identical to llava_signal_matrix.py."""
    class_dirs = [d for d in sorted(glob.glob(os.path.join(CLIPS_ROOT, "*")))
                  if os.path.isdir(d)]
    clips = []
    for d in class_dirs:
        for f in sorted(glob.glob(os.path.join(d, "*.avi"))):
            clips.append((os.path.basename(d), f))
    rng = np.random.RandomState(SELECT_SEED)
    idx = np.sort(rng.permutation(len(clips))[:n])
    return [clips[i] for i in idx]


def build_live(n_clips, frames):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import video_meme_segmentation as seg

    os.makedirs(OUT_DIR, exist_ok=True)
    clips = select_clips(n_clips)
    out = os.path.join(OUT_DIR, "live128_T%d_%d.npz" % (frames, len(clips)))
    t0 = time.time()
    live, labels, paths = seg.extract_live128(clips, frames, out)
    meta = {"dataset": "D1_video_live128", "clips": len(clips), "frames": frames,
            "shape": list(live.shape), "seconds": time.time() - t0,
            "selection": "hmdb51 sorted glob -> RandomState(20261118).permutation[:n] "
                         "-> sorted indices (same as llava_signal_matrix.py)",
            "encoder": "runtime_store/models/additive_jepa/vision_encoder/best.onnx",
            "out": out}
    json.dump(meta, open(out + ".json", "w", encoding="utf-8"), indent=2)
    log("live -> %s %s (%.1fs)" % (out, live.shape, meta["seconds"]))
    return out


def build_llava():
    shard = os.path.join(OUT_DIR, "matrix_T8_100", "l2_shard_0.npz")
    if not os.path.isfile(shard):
        raise SystemExit("missing %s (run tools/llava_signal_matrix.py --l2-extract "
                         "--clips 100 --frames 8 --out-dir build/tmp/lnn_fair/matrix_T8_100)" % shard)
    z = np.load(shard, allow_pickle=True)
    log("llava shard %s frame_means=%s live128=%s" % (
        shard, z["frame_means"].shape, z["live128"].shape))
    return shard


# --------------------------------------------------------------------- audio
def build_audio(win=16, stride=8, max_sources=None):
    """Window the real Qwen2-Audio per-frame matrices into source-safe sequences."""
    if not os.path.isfile(AUDIO_CACHE):
        raise SystemExit("missing audio matrix cache %s" % AUDIO_CACHE)
    a = np.load(AUDIO_CACHE, allow_pickle=True).item()
    chosen = a["chosen"]
    # unique wav -> source index (all 3 conditions of a wav map to the same source)
    wavs = []
    for rec in chosen:
        w = rec["wav"]
        if w not in wavs:
            wavs.append(w)
    if max_sources:
        wavs = wavs[:max_sources]
    wav_set = set(wavs)
    seqs = []
    sources = []
    conds = []
    texts = []
    speakers = []
    wav_of = {}
    for rec in chosen:
        if rec["wav"] not in wav_set:
            continue
        wav_of.setdefault(rec["wav"], len(wav_of))
    # Only the Qwen frontend is retained: its true 40 ms frame space is the
    # contract; the live frontend has a different frame count/rate for the same
    # wav (66 vs 67 here), so pairing it frame-for-frame would be a fake.
    for cond in ("clean", "noise10", "noise0"):
        qm = a["data"]["qwen"][cond]["mats"]
        spk = a["data"]["qwen"][cond]["speakers"]
        for i in range(len(qm)):
            # the cache stores per-condition lists in the same order as `chosen`
            rec = chosen[i]
            if rec["wav"] not in wav_set:
                continue
            M = np.asarray(qm[i], np.float32)
            F = M.shape[0]
            for s in range(0, max(1, F - win + 1), stride):
                if s + win > F:
                    break
                seqs.append(M[s:s + win])
                sources.append(wav_of[rec["wav"]])
                conds.append(cond)
                texts.append(rec.get("text", ""))
                speakers.append(rec.get("speaker", spk[i] if i < len(spk) else ""))
    out = os.path.join(OUT_DIR, "audio_qwen4096_T%d_win%d.npz" % (win, len(seqs)))
    np.savez_compressed(out, seq=np.stack(seqs).astype(np.float32),
                        source=np.array(sources, np.int32),
                        cond=np.array(conds),
                        text=np.array(texts), speaker=np.array(speakers),
                        wav=np.array(wavs), win=win, stride=stride)
    meta = {"dataset": "D3_audio_qwen4096", "sequences": len(seqs),
            "sources": len(wavs), "win": win, "stride": stride,
            "frame_dim": int(seqs[0].shape[1]), "conditions": ["clean", "noise10", "noise0"],
            "split": "by wav source (all conditions of a wav stay in one split)",
            "provenance": "runtime_store/models/audio_signal_matrix/fsc_both_20261119/"
                          "matrices.pkl.npy (Qwen2-Audio 40ms true frame space)",
            "out": out}
    json.dump(meta, open(out + ".json", "w", encoding="utf-8"), indent=2)
    log("audio -> %s seq=%s sources=%d" % (out, np.stack(seqs).shape, len(wavs)))
    return out


# ------------------------------------------------------------------- synthetic
def synth_sequences(n_seq=2000, T=32, d_obs=128, d_lat=8, n_regimes=4,
                    seed=11, irregular=True, noise=0.05):
    """Non-stationary regime-switching generator with irregular sampling.

    Latent state z (d_lat) follows one of n_regimes linear+nonlinear dynamics;
    regime switches occur at random times (state and regime persist, so the
    hidden state carries information). Observation x = W z + noise (d_obs).
    dt ~ U(0.5, 2.5) when irregular, else 1.0. Dynamics use matrix exponential
    of a stable rotation+decay generator so dt changes the transition.
    Returns (X [n,T,d_obs], dt [n,T], regime [n,T]).
    """
    rng = np.random.RandomState(seed)
    # stable generators: rotation + damping, per regime different frequency/decay
    As = []
    for r in range(n_regimes):
        omega = 0.15 + 0.55 * r / max(1, n_regimes - 1)
        decay = 0.10 + 0.25 * (r % 2)
        A = np.zeros((d_lat, d_lat), np.float64)
        for b in range(0, d_lat, 2):
            A[b:b + 2, b:b + 2] = np.array([[-decay, -omega], [omega, -decay]])
        As.append(A)
    A = np.stack(As).astype(np.float64)  # [R,d,d]
    W = rng.randn(d_obs, d_lat).astype(np.float32) / np.sqrt(d_lat)
    b = rng.randn(n_regimes, d_lat).astype(np.float64) * 0.15
    X = np.zeros((n_seq, T, d_obs), np.float32)
    DT = np.ones((n_seq, T), np.float32)
    REG = np.zeros((n_seq, T), np.int16)
    for i in range(n_seq):
        z = rng.randn(d_lat).astype(np.float64) * 0.5
        r = rng.randint(n_regimes)
        n_switch = rng.randint(2, 5)
        sw = set(np.sort(rng.choice(np.arange(4, T - 2), size=min(n_switch, T - 6),
                                    replace=False)).tolist())
        for t in range(T):
            if t in sw:
                r = int((r + 1 + rng.randint(0, n_regimes - 1)) % n_regimes)
            REG[i, t] = r
            X[i, t] = W @ z.astype(np.float32) + rng.randn(d_obs).astype(np.float32) * noise
            dt = float(rng.uniform(0.5, 2.5)) if irregular else 1.0
            DT[i, t] = dt
            # exact-ish discretisation of dz/dt = A_r z + b_r with Euler substeps
            steps = max(1, int(np.ceil(dt / 0.25)))
            h = dt / steps
            for _ in range(steps):
                z = z + h * (As[r] @ z + b[r] * 0.5)
            z = z + rng.randn(d_lat) * 0.01
        # end
    return X, DT, REG


def build_synth(n_seq=2000, T=32, d_obs=128):
    X, DT, REG = synth_sequences(n_seq=n_seq, T=T, d_obs=d_obs)
    out = os.path.join(OUT_DIR, "synth_regime_T%d_%d.npz" % (T, n_seq))
    np.savez_compressed(out, X=X, dt=DT, regime=REG)
    meta = {"dataset": "D4_synthetic_regime_irregular", "sequences": n_seq, "T": T,
            "d_obs": d_obs, "regimes": 4, "dt": "U(0.5,2.5) per step (irregular)",
            "seed": 11, "out": out,
            "note": "regime switches are latent; state+regime persist, so hidden state "
                    "carries predictive information; target is the next observation"}
    json.dump(meta, open(out + ".json", "w", encoding="utf-8"), indent=2)
    log("synth -> %s X=%s dt=%s" % (out, X.shape, DT.shape))
    return out


def summary():
    for f in sorted(glob.glob(os.path.join(OUT_DIR, "*.npz"))):
        try:
            z = np.load(f, allow_pickle=True)
            print(os.path.basename(f), {k: list(z[k].shape) for k in z.keys()})
        except Exception as e:
            print(os.path.basename(f), "ERR", e)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("live"); p.add_argument("--clips", type=int, default=600)
    p.add_argument("--frames", type=int, default=24)
    p = sub.add_parser("llava")
    p = sub.add_parser("audio"); p.add_argument("--win", type=int, default=16)
    p.add_argument("--stride", type=int, default=8)
    p = sub.add_parser("synth"); p.add_argument("--sequences", type=int, default=2000)
    p.add_argument("--T", type=int, default=32); p.add_argument("--dobs", type=int, default=128)
    sub.add_parser("summary")
    args = ap.parse_args()
    os.makedirs(OUT_DIR, exist_ok=True)
    if args.cmd == "live":
        build_live(args.clips, args.frames)
    elif args.cmd == "llava":
        build_llava()
    elif args.cmd == "audio":
        build_audio(args.win, args.stride)
    elif args.cmd == "synth":
        build_synth(args.sequences, args.T, args.dobs)
    else:
        summary()
    return 0


if __name__ == "__main__":
    sys.exit(main())
