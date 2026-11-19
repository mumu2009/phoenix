#!/usr/bin/env python3
"""io_channel_probe.py — measure how many independent "information channels"
one frame carries, on data already on disk (theory task: multi-meme frames).

WHY
---
The user's premise: an audio/image frame is a HIGH-DIMENSIONAL representation
that contains MORE THAN ONE meme's worth of information, so squeezing it into
one label destroys concurrency.  This tool turns that premise into numbers:

  * audio  : FSC (speaker / intent-action / transcript) + MUSAN (environment)
  * image  : cached LLaVA 576x4096 frame matrices (object class / brightness / scene)
  * video  : HMDB51 clips (action/motion / scene / brightness)

Method (no labels used for factorisation):
  1. build a frame representation (MFCC frame matrix for audio; pooled patch
     matrix for LLaVA; static+motion frame stats for video)
  2. PCA + parallel analysis (permuted null)  -> effective dimensions k_pca
  3. FastICA on whitened PCA                       -> independent components
  4. AMI(IC, axis) matrix + permutation-null threshold + Hungarian matching
     -> number of interpretable, independent channels k_channels
  5. per-frame concurrent activation density (|z|>2 across matched ICs)
     -> "one frame = how many memes" (rho)
  6. entropy accounting: bits/frame from PCA@95% vs bits of the meme set
     -> the measurable "entropy gap" the output path must compensate

Run with the venv that has numpy+sklearn+cv2 (no onnxruntime needed):
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\io_channel_probe.py
Outputs JSON + markdown under build/tmp/io_channel_probe/.
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import random
import sys
import time
import wave

import numpy as np
from sklearn.decomposition import PCA, FastICA
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_mutual_info_score as ami
from sklearn.preprocessing import StandardScaler
from scipy.optimize import linear_sum_assignment

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUTDIR = os.path.join(ROOT, "build", "tmp", "io_channel_probe")
SEED = 20261119
rng = np.random.default_rng(SEED)
np.random.seed(SEED)
random.seed(SEED)


def log(msg: str) -> None:
    print(msg, flush=True)


# ---------------------------------------------------------------------------
# audio: MFCC frame matrix + fixed-length frame vector
# ---------------------------------------------------------------------------

def mel_filterbank(sr=16000, n_fft=512, n_mels=26, fmin=60, fmax=7800):
    def hz2mel(f):
        return 2595.0 * np.log10(1.0 + f / 700.0)

    def mel2hz(m):
        return 700.0 * (10.0 ** (m / 2595.0) - 1.0)

    mels = np.linspace(hz2mel(fmin), hz2mel(fmax), n_mels + 2)
    hz = mel2hz(mels)
    bins = np.floor((n_fft + 1) * hz / sr).astype(int)
    fb = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for i in range(n_mels):
        lo, mid, hi = bins[i], bins[i + 1], bins[i + 2]
        if mid == lo:
            mid = lo + 1
        if hi == mid:
            hi = mid + 1
        fb[i, lo:mid] = np.linspace(0, 1, mid - lo, endpoint=False)
        fb[i, mid:hi] = np.linspace(1, 0, hi - mid, endpoint=False)
    return fb


_FB = None


def mfcc_frames(signal: np.ndarray, sr=16000, win=400, hop=160, n_mels=26, n_ceps=13):
    global _FB
    if _FB is None:
        _FB = mel_filterbank(sr=sr, n_fft=512, n_mels=n_mels)
    if len(signal) < win:
        signal = np.pad(signal, (0, win - len(signal)))
    sig = np.append(signal[0], signal[1:] - 0.97 * signal[:-1])
    n = 1 + max(0, (len(sig) - win) // hop)
    idx = np.arange(win)[None, :] + hop * np.arange(n)[:, None]
    frames = sig[idx] * np.hamming(win)[None, :]
    spec = np.abs(np.fft.rfft(frames, 512)) ** 2
    logmel = np.log(spec @ _FB.T + 1e-8)
    # DCT-II
    k = np.arange(n_ceps)[:, None]
    m = np.arange(n_mels)[None, :]
    dct = np.cos(np.pi * k * (2 * m + 1) / (2 * n_mels)) * np.sqrt(2.0 / n_mels)
    ceps = logmel @ dct.T
    # spectral shape features per frame
    freqs = np.fft.rfftfreq(512, 1.0 / sr)
    mag = np.sqrt(spec + 1e-12)
    total = mag.sum(axis=1) + 1e-9
    centroid = (mag * freqs[None, :]).sum(axis=1) / total
    rolloff = np.array([freqs[np.searchsorted(np.cumsum(m), 0.85 * m[-1] + 1e-9)]
                        for m in mag])
    bandwidth = np.sqrt(((mag * (freqs[None, :] - centroid[:, None]) ** 2).sum(axis=1)) / total)
    flux = np.r_[0.0, np.sqrt((np.diff(mag, axis=0) ** 2).mean(axis=1))]
    zcr = ((frames[:, 1:] * frames[:, :-1]) < 0).mean(axis=1)
    energy = np.log((frames ** 2).mean(axis=1) + 1e-9)
    per_frame = np.column_stack([ceps, centroid, bandwidth, rolloff, flux, zcr, energy])
    return per_frame.astype(np.float32)


def aggregate_frames(frames: np.ndarray) -> np.ndarray:
    mean = frames.mean(axis=0)
    std = frames.std(axis=0)
    d = np.diff(frames, axis=0) if len(frames) > 1 else np.zeros((1, frames.shape[1]))
    return np.concatenate([mean, std, np.abs(d).mean(axis=0)]).astype(np.float32)


def read_wav(path: str, target_sr=16000, max_seconds=1.6):
    with wave.open(path, "rb") as w:
        sr = w.getframerate()
        nch = w.getnchannels()
        sw = w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if sw == 2:
        x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sw == 1:
        x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if nch > 1:
        x = x.reshape(-1, nch).mean(axis=1)
    if sr != target_sr:
        # cheap resample (linear)
        n = int(len(x) * target_sr / sr)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
    return x[: int(target_sr * max_seconds)]


def audio_features(path: str):
    x = read_wav(path)
    frames = mfcc_frames(x)
    vec = aggregate_frames(frames)
    return vec, frames


def build_audio_sets(n_fsc=700, n_musan=450):
    base = os.path.join(ROOT, "runtime_store", "datasets", "audio",
                        "fluent_speech_commands", "extracted",
                        "fluent_speech_commands_dataset")
    rows = list(csv.DictReader(open(os.path.join(base, "data", "train_data.csv"),
                                    encoding="utf-8-sig")))
    # stratify: 70 speakers x 10 files, spread over actions
    by_spk = {}
    for r in rows:
        by_spk.setdefault(r["speakerId"], []).append(r)
    speakers = sorted(by_spk)[:70]
    pick = []
    for spk in speakers:
        rr = by_spk[spk]
        rng.shuffle(rr)
        pick.extend(rr[: max(1, n_fsc // len(speakers))])
    pick = pick[:n_fsc]
    X, y_spk, y_act, y_txt = [], [], [], []
    t0 = time.time()
    for i, r in enumerate(pick):
        p = os.path.join(base, r["path"])
        if not os.path.isfile(p):
            continue
        try:
            v, _ = audio_features(p)
        except Exception:
            continue
        X.append(v)
        y_spk.append(r["speakerId"])
        y_act.append(r["action"])
        y_txt.append(r["transcription"])
        if (i + 1) % 100 == 0:
            log("  fsc %d/%d (%.0fs)" % (i + 1, len(pick), time.time() - t0))
    # MUSAN
    mus_root = os.path.join(ROOT, "runtime_store", "datasets", "musan_extracted", "musan")
    mus = glob.glob(os.path.join(mus_root, "*", "*", "*.wav")) + \
          glob.glob(os.path.join(mus_root, "*", "*", "*", "*.wav"))
    rng.shuffle(mus)
    MX, y_fam, y_sub = [], [], []
    for i, p in enumerate(mus[: n_musan * 2]):
        if len(MX) >= n_musan:
            break
        try:
            v, _ = audio_features(p)
        except Exception:
            continue
        rel = os.path.relpath(p, mus_root).split(os.sep)
        MX.append(v)
        y_fam.append(rel[0])
        y_sub.append("/".join(rel[1:2]) if len(rel) > 2 else rel[0])
        if (i + 1) % 100 == 0:
            log("  musan %d (%.0fs)" % (len(MX), time.time() - t0))
    return (np.asarray(X, np.float32), y_spk, y_act, y_txt), \
           (np.asarray(MX, np.float32), y_fam, y_sub)


# ---------------------------------------------------------------------------
# image: pooled LLaVA 576x4096 frame matrices (memmap) + pixel stats
# ---------------------------------------------------------------------------

def build_image_set(n_classes=25, per_class=16):
    cache = os.path.join(ROOT, "runtime_store", "models", "large_vision_encoder",
                        "llava_features_more.npy")
    paths = json.load(open(os.path.join(ROOT, "runtime_store", "models",
                                        "large_vision_encoder", "llava_more_paths.json")))
    by_cls = {}
    for i, p in enumerate(paths):
        fn = os.path.basename(p)                      # e.g. n03014705_338.JPEG
        cls = fn.split("_")[0] if fn.startswith("n") else os.path.basename(os.path.dirname(p))
        by_cls.setdefault(cls, []).append(i)
    classes = [c for c in sorted(by_cls) if len(by_cls[c]) >= per_class]
    classes = sorted(classes, key=lambda c: (-len(by_cls[c]), c))[:n_classes]
    f = np.load(cache, mmap_mode="r")
    X, y_cls = [], []
    t0 = time.time()
    for ci, c in enumerate(classes):
        idxs = by_cls[c][:per_class]
        for j in idxs:
            m = np.asarray(f[j], dtype=np.float32)          # 576x4096
            pool = m.mean(axis=0)                            # 4096
            norms = np.linalg.norm(m, axis=1)                # patch norms
            # 24x24 grid statistics of patch norms (spatial layout channel)
            g = norms.reshape(24, 24)
            border = np.concatenate([g[0, :], g[-1, :], g[:, 0], g[:, -1], g[1:-1, 1:-1].ravel()[:0]])
            center = g[8:16, 8:16]
            layout = np.array([border.mean(), border.std(), center.mean(), center.std(),
                               norms.mean(), norms.std(), np.percentile(norms, 90)],
                              dtype=np.float32)
            X.append(np.concatenate([pool / (np.linalg.norm(pool) + 1e-6), layout]))
            y_cls.append(c)
        log("  image class %d/%d (%.0fs)" % (ci + 1, len(classes), time.time() - t0))
    X = np.asarray(X, np.float32)
    # brightness from pixel cache if available
    pix_path = os.path.join(ROOT, "runtime_store", "models", "large_vision_encoder",
                            "llava_images_more.npy")
    bright = None
    try:
        pix = np.load(pix_path, mmap_mode="r")
        sel = [j for c in classes for j in by_cls[c][:per_class]]
        p = np.asarray(pix[sel[: len(X)]], dtype=np.float32)
        if p.ndim == 4 and p.shape[-1] in (1, 3):
            bright = p.mean(axis=(-1, -2, -3)) if p.shape[-1] == 3 else p.mean(axis=(-1, -2))
        elif p.ndim == 4:
            bright = p.mean(axis=(1, 2, 3))
    except Exception as exc:
        log("  image pixel cache unavailable: %s" % exc)
    if bright is not None:
        bright = np.asarray(bright).ravel()[: len(X)]
        bright = bright[np.isfinite(bright)]
    return X, y_cls, bright


# ---------------------------------------------------------------------------
# video: HMDB51 frames via cv2, static + motion features
# ---------------------------------------------------------------------------

def build_video_set(n_classes=40, per_class=3, frames_per_clip=5):
    import cv2
    clips = glob.glob(os.path.join(ROOT, "runtime_store", "datasets", "video",
                                   "hmdb51", "*", "*.avi"))
    by_cls = {}
    for p in clips:
        by_cls.setdefault(os.path.basename(os.path.dirname(p)), []).append(p)
    classes = sorted(by_cls)[:n_classes]
    X, y_cls, y_motion = [], [], []
    t0 = time.time()
    for ci, c in enumerate(classes):
        for p in by_cls[c][:per_class]:
            cap = cv2.VideoCapture(p)
            n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            if n <= 1:
                cap.release()
                continue
            fr = []
            for k in range(frames_per_clip):
                cap.set(cv2.CAP_PROP_POS_FRAMES, int((n - 1) * k / (frames_per_clip - 1)))
                ok, img = cap.read()
                if not ok:
                    continue
                img = cv2.resize(img, (8, 8))
                gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
                fr.append(gray.ravel())
            cap.release()
            if len(fr) < 2:
                continue
            fr = np.asarray(fr, np.float32)
            static = fr.mean(axis=0)                       # 64
            diff = np.abs(np.diff(fr, axis=0))             # (T-1, 64)
            motion = diff.mean(axis=0)                     # 64 (motion grid)
            mscal = np.array([diff.mean(), diff.std(), diff.max(),
                              np.linalg.norm(diff, axis=1).mean()], np.float32)
            X.append(np.concatenate([static, motion, mscal]))
            y_cls.append(c)
            y_motion.append("high" if motion[0] > 0.06 else ("mid" if motion[0] > 0.03 else "low"))
        log("  video class %d/%d (%.0fs)" % (ci + 1, len(classes), time.time() - t0))
    return np.asarray(X, np.float32), y_cls, y_motion


# ---------------------------------------------------------------------------
# factor analysis + channel counting
# ---------------------------------------------------------------------------

def parallel_analysis(X, n_iter=25):
    Xc = StandardScaler().fit_transform(X)
    p = PCA().fit(Xc)
    ev = p.explained_variance_
    null = []
    for _ in range(n_iter):
        Xp = np.column_stack([rng.permutation(Xc[:, j]) for j in range(Xc.shape[1])])
        null.append(np.sort(PCA().fit(Xp).explained_variance_)[::-1])
    thr = np.percentile(np.asarray(null), 95, axis=0)
    k = int(np.sum(ev > thr))
    return ev, thr, k


def ica_factors(X, n_components=16):
    Xc = StandardScaler().fit_transform(X)
    pca = PCA(n_components=min(64, Xc.shape[0] - 1, Xc.shape[1]), whiten=True,
              random_state=SEED)
    Z = pca.fit_transform(Xc)
    ica = FastICA(n_components=min(n_components, Z.shape[1]), random_state=SEED,
                  max_iter=800, tol=1e-3)
    S = ica.fit_transform(Z)
    # orientation/stability: normalize each IC to unit std
    S = (S - S.mean(axis=0)) / (S.std(axis=0) + 1e-9)
    return S, pca


def perm_null_ami(labels, n_iter=40):
    rng2 = np.random.RandomState(SEED)
    vals = []
    lab = np.asarray(labels)
    for _ in range(n_iter):
        vals.append(ami(lab, rng2.permutation(lab)))
    return float(np.percentile(vals, 95))


def discretize_ic(x, bins=8):
    """Quantile-bin a continuous IC so AMI is well-defined."""
    q = np.quantile(x, np.linspace(0, 1, bins + 1)[1:-1])
    return np.digitize(x, q)


def match_channels(S, axes, threshold=0.01):
    """AMI matrix (ICs x axes), permutation-null per axis, Hungarian match."""
    out = {}
    A = []
    thr = []
    Sd = np.column_stack([discretize_ic(S[:, i]) for i in range(S.shape[1])])
    for name, labels in axes:
        lab = np.asarray(labels)
        row = [ami(Sd[:, i], lab) for i in range(Sd.shape[1])]
        A.append(row)
        thr.append(max(threshold, perm_null_ami(lab)))
    A = np.asarray(A).T  # ICs x axes
    thr = np.asarray(thr)
    score = A - thr[None, :]
    ri, ci = linear_sum_assignment(-score)
    matched = []
    for r, c in zip(ri, ci):
        if score[r, c] > 0:
            matched.append({"ic": int(r), "axis": axes[c][0], "ami": float(A[r, c]),
                            "null95": float(thr[c])})
    per_axis = {}
    for name, _ in axes:
        best = max((A[i, j] for j, (n, _) in enumerate(axes) if n == name for i in range(A.shape[0])), default=0.0)
        per_axis[name] = float(best)
    return A, thr, matched, per_axis


def activation_density(S, matched, z=1.0):
    """Expected number of simultaneously-active matched memes per frame,
    plus the fraction of frames with >=2 active memes (concurrency)."""
    if not matched:
        return 0.0, 0.0
    cols = [m["ic"] for m in matched]
    act = (np.abs(S[:, cols]) > z)
    return float(act.sum(axis=1).mean()), float((act.sum(axis=1) >= 2).mean())


def entropy_accounting(X, S, axes):
    """bits/frame at 95% PCA variance vs bits of the empirical meme-set code."""
    Xc = StandardScaler().fit_transform(X)
    p = PCA().fit(Xc)
    cum = np.cumsum(p.explained_variance_ratio_)
    k95 = int(np.searchsorted(cum, 0.95) + 1)
    frame_bits = k95 * 8.0
    # meme-set entropy upper bound: joint label entropy (if labels available)
    bits = 0.0
    detail = {}
    for name, labels in axes:
        lab = np.asarray(labels)
        _, counts = np.unique(lab, return_counts=True)
        prob = counts / counts.sum()
        h = float(-(prob * np.log2(prob)).sum())
        detail[name] = {"classes": int(len(counts)), "H_bits": round(h, 2)}
        bits += h
    # Gaussian differential entropy of the retained PCA coefficients (bits)
    ev = p.explained_variance_[:k95]
    gauss_bits = float(np.sum(0.5 * np.log2(2 * np.pi * np.e * np.maximum(ev, 1e-18))))
    return {"k95": k95, "frame_bits_pca95": frame_bits,
            "frame_bits_gauss": round(gauss_bits, 1),
            "meme_set_bits_upper": round(bits, 2), "axes": detail,
            "gap_ratio": round(frame_bits / bits, 2) if bits > 0 else None}


def analyse_modality(name, X, axes):
    log("== %s: X=%s ==" % (name, X.shape))
    ev, thr, k_pca = parallel_analysis(X)
    S, _ = ica_factors(X, n_components=16)
    A, thr_axis, matched, per_axis = match_channels(S, axes)
    dens, multi_frac = activation_density(S, matched)
    ent = entropy_accounting(X, S, axes)
    res = {
        "n_samples": int(X.shape[0]),
        "n_features": int(X.shape[1]),
        "parallel_analysis_k": k_pca,
        "eigenvalues_top10": [round(float(v), 4) for v in ev[:10]],
        "null95_top10": [round(float(v), 4) for v in thr[:10]],
        "n_ica": int(S.shape[1]),
        "ami_matrix": {axes[i][0]: [round(float(A[j, i]), 4) for j in range(A.shape[0])]
                       for i in range(len(axes))},
        "axis_null95": {axes[i][0]: round(float(thr_axis[i]), 4) for i in range(len(axes))},
        "matched": matched,
        "k_channels": len(matched),
        "per_axis_best_ami": per_axis,
        "activation_density": round(dens, 2),
        "multi_meme_frame_fraction": round(multi_frac, 2),
        "entropy": ent,
    }
    log("   k_pca=%d  k_channels=%d  density=%.2f (>=2 active: %.2f)  matched=%s"
        % (k_pca, len(matched), dens, multi_frac,
           [(m["axis"], round(m["ami"], 3)) for m in matched]))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--skip-video", action="store_true")
    ap.add_argument("--out", default=OUTDIR)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    report = {"seed": SEED, "created": time.strftime("%Y-%m-%dT%H:%M:%S"), "modalities": {}}

    # ---- audio ----
    log("== building FSC + MUSAN features ==")
    (Xa, y_spk, y_act, y_txt), (Xm, y_fam, y_sub) = build_audio_sets(
        n_fsc=250 if args.quick else 700, n_musan=150 if args.quick else 450)
    report["modalities"]["audio_fsc"] = analyse_modality(
        "audio_fsc", Xa,
        [("speaker", y_spk), ("intent_action", y_act), ("transcript", y_txt)])
    report["modalities"]["audio_musan"] = analyse_modality(
        "audio_musan", Xm, [("environment_family", y_fam)])   # subfamily is nested; not a 2nd channel

    # ---- image ----
    log("== building LLaVA image features ==")
    Xi, y_cls, bright = build_image_set(n_classes=15 if args.quick else 25,
                                        per_class=12 if args.quick else 16)
    img_axes = [("object_class", y_cls)]
    if bright is not None and len(bright) == len(y_cls):
        q = np.quantile(bright, [0.33, 0.66])
        img_axes.append(("brightness_bin", [int(v > q[0]) + int(v > q[1]) for v in bright]))
        # scene/background pseudo-label: KMeans on the layout block of X
        layout = Xi[:, -7:]
        scene = KMeans(n_clusters=4, random_state=SEED, n_init=10).fit_predict(
            StandardScaler().fit_transform(layout))
        img_axes.append(("scene_layout_cluster", scene))
    report["modalities"]["image_llava"] = analyse_modality("image_llava", Xi, img_axes)
    if len(img_axes) >= 2:
        pairs = {}
        for i in range(len(img_axes)):
            for j in range(i + 1, len(img_axes)):
                a, b = img_axes[i], img_axes[j]
                if len(a[1]) == len(b[1]):
                    pairs["%s~%s" % (a[0], b[0])] = round(float(ami(a[1], b[1])), 4)
        report["modalities"]["image_llava"]["axis_independence_ami"] = pairs

    # ---- video ----
    if not args.skip_video:
        try:
            log("== building HMDB51 features ==")
            Xv, y_vact, y_motion = build_video_set(
                n_classes=25 if args.quick else 40,
                per_class=2 if args.quick else 3)
            vox = [("action", y_vact), ("motion_bin", y_motion)]
            scene_v = KMeans(n_clusters=4, random_state=SEED, n_init=10).fit_predict(
                StandardScaler().fit_transform(Xv[:, :64]))
            vox.append(("scene_cluster", scene_v))
            report["modalities"]["video_hmdb51"] = analyse_modality("video_hmdb51", Xv, vox)
            report["modalities"]["video_hmdb51"]["axis_independence_ami"] = {
                "action~scene_cluster": round(float(ami(y_vact, scene_v)), 4)}
        except Exception as exc:  # noqa: BLE001
            report["modalities"]["video_hmdb51"] = {"error": "%s: %s" % (type(exc).__name__, exc)}

    # ---- summary ----
    summary = {}
    for name, r in report["modalities"].items():
        if "error" in r:
            summary[name] = r
            continue
        summary[name] = {
            "k_pca": r["parallel_analysis_k"],
            "k_channels": r["k_channels"],
            "density": r["activation_density"],
            "multi_meme_frame_fraction": r["multi_meme_frame_fraction"],
            "bits_frame_pca95": r["entropy"]["frame_bits_pca95"],
            "bits_frame_gauss": r["entropy"].get("frame_bits_gauss"),
            "bits_meme_upper": r["entropy"]["meme_set_bits_upper"],
            "gap_ratio": r["entropy"]["gap_ratio"],
            "matched": [(m["axis"], round(m["ami"], 3)) for m in r["matched"]],
        }
    report["summary"] = summary
    out_json = os.path.join(args.out, "io_channel_probe.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    # markdown table
    lines = ["| modality | n | k_pca | k_channels | matched channels (AMI) | density(frame) | multi>=2 | bits/frame(PCA95) | bits/meme-set | gap |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for name, s in summary.items():
        if "error" in s:
            lines.append("| %s | — | — | — | ERROR %s | — | — | — | — |" % (name, s["error"]))
            continue
        matched = ", ".join("%s=%.3f" % (a, b) for a, b in s["matched"]) or "—"
        lines.append("| %s | %d | %d | %d | %s | %.2f | %.2f | %.0f | %.1f | %s |" % (
            name, report["modalities"][name]["n_samples"], s["k_pca"], s["k_channels"],
            matched, s["density"], s["multi_meme_frame_fraction"],
            s["bits_frame_pca95"], s["bits_meme_upper"], s["gap_ratio"]))
    md = "# IO channel probe results\n\n" + "\n".join(lines) + "\n"
    out_md = os.path.join(args.out, "io_channel_probe.md")
    open(out_md, "w", encoding="utf-8").write(md)
    log("")
    log(md)
    log("JSON: " + out_json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
