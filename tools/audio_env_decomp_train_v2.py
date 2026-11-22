#!/usr/bin/env python3
"""audio_env_decomp_train_v2.py - retrain the env-sound decomposer WITH A 4TH
"command_speech" CLASS so the word gate can separate short FSC commands from
music hallucinations (v10.1 defect 2).

Why (doc/v10.1/audio_env_decomp_wiring.md §3.4): the 3-class MUSAN model scored
true FSC command words LOWER on p_speech (mean 0.163) than the words the ASR
hallucinated on music (mean 0.243), so no threshold could keep commands and
drop music.  The speech class had only ever seen MUSAN continuous speech.

What changes -- and what does NOT:
  * classes: speech / command_speech / music / noise (4-way multinomial
    logistic regression, same family as the prototype);
  * data: MUSAN speech/music/noise (SAME file-disjoint split, seed 20261121)
    for the three MUSAN classes + FSC *train* utterances as command_speech;
  * NOT changed (so the C++ port stays valid, bit-for-bit front-end parity):
      640-point Hann frame, 40 ms hop, 32-mel filterbank (60..7800 Hz),
      36 features = 32 log-mels + log-RMS, ZCR, centroid/4000, flatness;
      multinomial logistic regression on 36 standardised features;
      softmax posteriors; p_speech(state[0]) = p(speech) + p(command_speech).
  * output: a NEW version file `env_decomposer.v2.json` / `.v2.f32` in a NEW
    directory.  The prototype's `env_decomposer.v1.json` (env_cpp_20261122) and
    the python run `decomp_20261121/` are never touched.

Evaluation (honest, file-disjoint):
  * MUSAN held-out: the prototype's own 180-file split (7079 frames) -> frame
    accuracy, per-class recall, 4x4 confusion (comparable to 0.6248 / 3 classes);
  * FSC held-out: the official test split (unseen speakers) -> command_speech
    recall on short commands;
  * gating separability: real ASR words (the same local wav2vec2-base-960h the
    prototype used) on FSC command clips vs on MUSAN music clips; per-word
    score = overlap-weighted mean p_speech over the word span, computed with
    the C++ gate's exact span->frame rule; mean difference, normal-approx 95%
    CI, threshold sweep, gate rate.  The C++ probe recomputes all of it.

Usage (from phoenix root, CPU only):
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\audio_env_decomp_train_v2.py
"""

import argparse
import csv
import hashlib
import json
import math
import os
import random
import sys
import time
import wave

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MUSAN = "runtime_store/datasets/musan_extracted/musan"
FSC = ("runtime_store/datasets/audio/fluent_speech_commands/extracted/"
       "fluent_speech_commands_dataset")
PROTOTYPE_NPZ = "runtime_store/models/audio_decomp/decomp_20261121/env_decomposer.npz"
ASR_DIR = "runtime_store/models/audio_encoder/base_wav2vec2_base_960h"
OUT_DIR = "runtime_store/models/audio_decomp/env_cmd4_20261122"

N_FFT = 640
HOP_MS = 40
SAMPLE_RATE = 16000
FEATURE_DIM = 36
STATE_DIM = 8
MEL_BINS = 32
MEME_PREFIX = "meme_env_"
MEME_THRESHOLD = 0.35

MUSAN_CLASSES = ["speech", "music", "noise"]          # MUSAN directory labels
CLASSES = ["speech", "command_speech", "music", "noise"]
CMD_IDX = CLASSES.index("command_speech")

SEED = 20261121
MAX_FILES_PER_CLASS = 300       # prototype's per-MUSAN-class cap
MAX_FRAMES_PER_FILE = 40        # prototype's frame sampling
TRUNCATE_SAMPLES = SAMPLE_RATE * 30
FSC_TRAIN_FILES = 600           # command_speech training utterances (train split)
FSC_EVAL_FILES = 200            # held-out command utterances (official test split)
GATE_FSC_CLIPS = 20             # ASR-worded command clips for the gate test
GATE_MUSIC_CLIPS = 16           # 3 s MUSAN music clips (ASR hallucinations)
GATE_NOISE_CLIPS = 8            # 3 s MUSAN noise clips (expect no words)
CLIP_SECONDS = 3

Z95 = 1.959963984540054


def log(m):
    print("[env-v2] %s" % m, flush=True)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def read_wav(path):
    with wave.open(path, "rb") as wf:
        if wf.getnchannels() != 1 or wf.getsampwidth() != 2 or wf.getframerate() != 16000:
            return None
        return (np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2")
                .astype(np.float32) / 32768.0)


def mel_fb(n_mels=MEL_BINS, n_fft=N_FFT, sr=SAMPLE_RATE, fmin=60.0, fmax=7800.0):
    """Identical to tools/audio_decomp_prototype.py::mel_fb (asserted below)."""
    def hz2mel(f):
        return 2595.0 * np.log10(1.0 + f / 700.0)

    def mel2hz(m):
        return 700.0 * (10.0 ** (m / 2595.0) - 1.0)

    mels = np.linspace(hz2mel(fmin), hz2mel(fmax), n_mels + 2)
    hz = mel2hz(mels)
    bins = np.floor((n_fft + 1) * hz / sr).astype(int)
    fb = np.zeros((n_mels, n_fft // 2 + 1), np.float32)
    for i in range(1, n_mels + 1):
        l, c, r = bins[i - 1], bins[i], bins[i + 1]
        for k in range(l, c):
            fb[i - 1, k] = (k - l) / max(1, c - l)
        for k in range(c, r):
            fb[i - 1, k] = (r - k) / max(1, r - c)
    return fb


MEL = mel_fb()


def frame_features(wav):
    """EXACT prototype front-end: 640-pt Hann, 40 ms hop, 32 log-mels + 4 stats."""
    if wav.size < N_FFT:
        wav = np.pad(wav, (0, N_FFT - wav.size))
    n = wav.size // N_FFT
    frames = wav[:n * N_FFT].reshape(n, N_FFT) * np.hanning(N_FFT)[None, :]
    spec = np.abs(np.fft.rfft(frames, axis=1)) + 1e-8
    mel = np.log(spec @ MEL.T + 1e-6)
    freqs = np.fft.rfftfreq(N_FFT, 1 / 16000.0)
    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
    zcr = np.mean(np.abs(np.diff(np.sign(frames), axis=1)) > 0, axis=1)
    centroid = (spec * freqs).sum(1) / spec.sum(1)
    flatness = np.exp(np.mean(np.log(spec), 1)) / np.mean(spec, 1)
    extra = np.stack([np.log(rms + 1e-6), zcr, centroid / 4000.0, flatness], 1)
    return np.concatenate([mel, extra], 1).astype(np.float32)


def sample_frames(F, take):
    take = min(len(F), take)
    idx = np.linspace(0, len(F) - 1, take).astype(int)
    return F[idx], idx


def frames_from_files(files, max_frames=MAX_FRAMES_PER_FILE):
    """files: [(path, class_idx)]; returns (X, y, used_files, per_file(count,idx))."""
    X, Y, used = [], [], 0
    for p, ci in files:
        a = read_wav(p)
        if a is None:
            continue
        a = a[:TRUNCATE_SAMPLES]
        F = frame_features(a)
        if len(F) == 0:
            continue
        sub, _idx = sample_frames(F, max_frames)
        X.append(sub)
        Y.extend([ci] * len(sub))
        used += 1
    if not X:
        return np.zeros((0, FEATURE_DIM), np.float32), np.zeros((0,), np.int64), 0
    return np.concatenate(X, 0), np.array(Y, np.int64), used


def wav_files(cls):
    d = os.path.join(ROOT, MUSAN, cls)
    fs = []
    for dp, _dn, fns in os.walk(d):
        fs.extend(os.path.join(dp, f) for f in fns if f.lower().endswith(".wav"))
    return fs


def reproduce_musan_split():
    """Same procedure/seed as the prototype -> the SAME 180 held-out files, so
    the 4-class accuracy is comparable with the 3-class 0.6248057635259218."""
    rng = random.Random(SEED)
    files = []
    for mci, cls in enumerate(MUSAN_CLASSES):
        fs = wav_files(cls)
        rng.shuffle(fs)
        for p in fs[:MAX_FILES_PER_CLASS]:
            files.append((p, CLASSES.index(cls)))
    rng.shuffle(files)
    n_train = int(len(files) * 0.8)
    return files[:n_train], files[n_train:]


def fsc_rows(split):
    rows = []
    path = os.path.join(ROOT, FSC, "data", "%s_data.csv" % split)
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        for r in csv.DictReader(f):
            low = {k.lower().strip(): v for k, v in r.items() if k}
            rows.append({"wav": os.path.join(ROOT, FSC, low["path"].replace("\\", "/")),
                         "ref": low.get("transcription", "")})
    return rows


def pick_fsc(split, n, seed):
    rows = fsc_rows(split)
    rng = random.Random(seed)
    rng.shuffle(rows)
    return rows[:n]


def mix(clean, noise_wav, snr_db):
    n = min(clean.size, noise_wav.size)
    c, nz = clean[:n], noise_wav[:n]
    cr = np.sqrt(np.mean(c ** 2) + 1e-12)
    nr = np.sqrt(np.mean(nz ** 2) + 1e-12)
    out = c + nz * (cr / nr) / (10.0 ** (snr_db / 20.0))
    m = np.max(np.abs(out))
    return (out / m if m > 1 else out).astype(np.float32)


def write_wav_pcm16(path, x):
    y = np.clip(x, -1.0, 1.0)
    pcm = np.round(y * 32767.0).astype("<i2")
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(pcm.tobytes())


def predict_proba(model, X):
    Z = (X - model["mean"][None, :]) / model["scale"][None, :]
    logits = Z @ model["coef"].T + model["intercept"][None, :]
    logits = logits - logits.max(1, keepdims=True)
    e = np.exp(logits)
    return e / e.sum(1, keepdims=True)


def confusion(y, pred, k):
    c = np.zeros((k, k), np.int64)
    for t, p in zip(y, pred):
        c[int(t), int(p)] += 1
    return c


def per_class_recall(c):
    out = []
    for i in range(c.shape[0]):
        tot = int(c[i].sum())
        out.append(float(c[i, i]) / tot if tot else None)  # None, not NaN (JSON)
    return out


# --------------------------------------------------------------------------
# ASR (external black box; same local model the prototype used) -> words
# --------------------------------------------------------------------------
class ASR:
    def __init__(self):
        import torch
        from transformers import Wav2Vec2ForCTC, Wav2Vec2CTCTokenizer
        self.torch = torch
        d = os.path.join(ROOT, ASR_DIR)
        self.tok = Wav2Vec2CTCTokenizer.from_pretrained(d)
        self.model = Wav2Vec2ForCTC.from_pretrained(d).eval()
        self.inv = {v: k for k, v in self.tok.get_vocab().items()}
        self.frame_ms = 320 / 16000 * 1000.0

    def transcribe(self, wav):
        x = (wav - wav.mean()) / (wav.std() + 1e-7)
        with self.torch.no_grad():
            logits = self.model(self.torch.from_numpy(x)[None]).logits[0]
            probs = logits.softmax(-1).numpy()
        ids = probs.argmax(-1)
        words, cur, start, confs = [], "", None, []
        prev = -1
        for f, idx in enumerate(ids):
            if idx == prev:
                if cur:
                    confs.append(float(probs[f, idx]))
                continue
            prev = idx
            if idx in (0, 1, 2, 3):
                continue
            ch = self.inv.get(int(idx), "")
            if ch == "|":
                if cur:
                    words.append({"text": cur.upper(),
                                  "start_ms": int(round(start * self.frame_ms)),
                                  "end_ms": int(round(f * self.frame_ms)),
                                  "conf": float(np.mean(confs)) if confs else 0.0})
                    cur, start, confs = "", None, []
                continue
            if start is None:
                start = f
            cur += ch
            confs.append(float(probs[f, idx]))
        if cur:
            words.append({"text": cur.upper(),
                          "start_ms": int(round(start * self.frame_ms)),
                          "end_ms": int(round(len(ids) * self.frame_ms)),
                          "conf": float(np.mean(confs)) if confs else 0.0})
        return words

    def asr_words_v1(self, wav):
        w = self.transcribe(wav)
        return {
            "schema": "phoenix.asr.v1",
            "model": "facebook/wav2vec2-base-960h",
            "role": "external black box",
            "native_frame_ms": self.frame_ms,
            "timestamp_method": "CTC token spans (argmax runs) on 20 ms frames; "
                                "words split on '|'",
            "spanUnits": "ms",
            "words": w,
            "wordCount": len(w),
            "spansPresent": len(w),
        }


# --------------------------------------------------------------------------
# the gate's exact span -> frame rule (audio_env_decomposer.cpp::gateWords)
# --------------------------------------------------------------------------
def merged_speech(probs):
    """state[0] = p(speech) + p(command_speech) -- the gate's signal."""
    return probs[:, 0] + probs[:, 1]


def word_span_score(scores, hop_ms, start_ms, end_ms):
    """Exact replica of gateWords(): overlap-weighted mean over the word span."""
    n = len(scores)
    if n == 0:
        return 0.0
    duration_ms = n * hop_ms
    a, b = int(start_ms), int(end_ms)
    if b <= a:
        b = a + hop_ms
    if a < 0:
        a = 0
    if a >= duration_ms:
        a = duration_ms - hop_ms
    if b > duration_ms:
        b = duration_ms
    i0 = a // hop_ms
    i1 = min(n, (b + hop_ms - 1) // hop_ms)
    if i1 > i0:
        vals = scores[i0:i1]
    else:
        vals = scores[min(i0, n - 1):min(i0, n - 1) + 1]
    return float(np.mean(vals))


def gating_stats(true_scores, music_scores):
    t = np.asarray(true_scores, np.float64)
    m = np.asarray(music_scores, np.float64)
    tm, mm = float(t.mean()), float(m.mean())
    diff = tm - mm
    se = float(np.sqrt(t.var(ddof=1) / len(t) + m.var(ddof=1) / len(m)))
    ci_low, ci_high = diff - Z95 * se, diff + Z95 * se
    # two-sided normal-approx p for diff > 0
    from math import erf, sqrt
    z = diff / se if se > 0 else float("inf")
    p_one_sided = 0.5 * (1.0 - erf(z / sqrt(2.0)))
    sweep = []
    best = None
    for th in [round(0.05 * i, 2) for i in range(1, 20)]:
        kt = float((t >= th).mean())
        km = float((m >= th).mean())
        bal = 0.5 * (kt + (1.0 - km))
        row = {"minSpeech": th, "trueKeptRate": kt, "musicKeptRate": km,
               "musicSuppressedRate": 1.0 - km, "balancedAccuracy": bal,
               "meets70007500": bool(kt >= 0.75 and (1.0 - km) >= 0.75)}
        sweep.append(row)
        if best is None or bal > best["balancedAccuracy"]:
            best = row
    feasible = [r for r in sweep if r["meets70007500"]]
    return {
        "trueWords": int(len(t)), "musicWords": int(len(m)),
        "trueMean": tm, "musicMean": mm, "difference": diff,
        "sentence": "mean p(command_speech)+p(speech) over the word span",
        "ci95Low": ci_low, "ci95High": ci_high,
        "ciMethod": "normal approximation, Welch SE, z=1.959963984540054",
        "welchSE": se, "zScore": z, "pOneSided": p_one_sided,
        "trueMin": float(t.min()), "trueMax": float(t.max()),
        "musicMin": float(m.min()), "musicMax": float(m.max()),
        "sweep": sweep,
        "bestByBalancedAccuracy": best,
        "bestFeasible": feasible[0] if feasible else None,
        "acceptance": {
            "ciLowGtZero": bool(ci_low > 0.0),
            "keepTrueGe75": bool(best is not None and best["trueKeptRate"] >= 0.75),
            "suppressMusicGe75": bool(best is not None and
                                      best["musicSuppressedRate"] >= 0.75),
        },
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=OUT_DIR)
    ap.add_argument("--fsc-train-files", type=int, default=FSC_TRAIN_FILES)
    ap.add_argument("--fsc-eval-files", type=int, default=FSC_EVAL_FILES)
    ap.add_argument("--class-weight", default="none", choices=["none", "balanced"])
    ap.add_argument("--no-asr", action="store_true",
                    help="skip the ASR word clips (training/eval only)")
    args = ap.parse_args(argv)
    t0 = time.time()
    out_dir = os.path.join(ROOT, args.out)
    os.makedirs(out_dir, exist_ok=True)
    log("out dir: %s" % out_dir)

    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    # ---- front-end parity guard: the mel filterbank must be the prototype's
    proto_npz = os.path.join(ROOT, PROTOTYPE_NPZ)
    proto_mel = np.load(proto_npz, allow_pickle=True)["mel_fb"]
    if not np.allclose(proto_mel, MEL, atol=1e-6):
        log("FATAL: mel filterbank differs from the prototype's -> the C++ port "
            "would no longer match")
        return 2
    log("front-end parity: 32-mel filterbank == prototype (640-pt/40 ms unchanged)")

    # ---- MUSAN split (identical to the prototype: same 180 held-out files)
    musan_train, musan_test = reproduce_musan_split()
    log("MUSAN split: %d train / %d held-out files" %
        (len(musan_train), len(musan_test)))

    # ---- FSC command_speech data (train split for training, test split after)
    fsc_train_rows = pick_fsc("train", args.fsc_train_files, seed=20261122)
    fsc_eval_rows = pick_fsc("test", args.fsc_eval_files, seed=20261123)
    fsc_train = [(r["wav"], CMD_IDX) for r in fsc_train_rows]
    fsc_eval = [(r["wav"], CMD_IDX) for r in fsc_eval_rows]
    log("FSC: %d train utterances (official train split) / %d held-out (official "
        "test split, unseen speakers)" % (len(fsc_train), len(fsc_eval)))

    # ---- feature extraction
    Xm, ym, used_m = frames_from_files(musan_train)
    Xc, yc, used_c = frames_from_files(fsc_train, MAX_FRAMES_PER_FILE)
    X = np.concatenate([Xm, Xc], 0)
    y = np.concatenate([ym, yc], 0)
    log("train frames: MUSAN %d from %d files + FSC %d from %d files = %d total" %
        (len(ym), used_m, len(yc), used_c, len(y)))
    for i, c in enumerate(CLASSES):
        log("  class %-15s %6d frames" % (c, int((y == i).sum())))

    # ---- train (multinomial logistic regression = the C++ ported classifier)
    scaler = StandardScaler().fit(X)
    clf = LogisticRegression(max_iter=2000, C=1.0, tol=1e-4,
                             class_weight=(None if args.class_weight == "none"
                                           else args.class_weight))
    clf.fit(scaler.transform(X), y)
    model = {"coef": np.asarray(clf.coef_, np.float32),
             "intercept": np.asarray(clf.intercept_, np.float32),
             "mean": np.asarray(scaler.mean_, np.float32),
             "scale": np.asarray(scaler.scale_, np.float32),
             "classes": list(CLASSES)}
    if model["coef"].shape != (len(CLASSES), FEATURE_DIM):
        log("FATAL: coef shape %s" % (model["coef"].shape,))
        return 2
    log("trained: coef %s intercept %s (class_weight=%s)" %
        (model["coef"].shape, model["intercept"].shape, args.class_weight))

    # ---- held-out MUSAN eval (same 7079 frames as the 3-class number)
    Xte, yte, used_te = frames_from_files(musan_test)
    probs_te = predict_proba(model, Xte)
    pred_te = probs_te.argmax(1)
    acc_te = float((pred_te == yte).mean())
    conf_te = confusion(yte, pred_te, len(CLASSES))
    rec_te = per_class_recall(conf_te)
    log("MUSAN held-out: %d frames / %d files  frame accuracy %.16f  "
        "(3-class prototype 0.6248057635259218, 4-class chance 0.25)" %
        (len(yte), used_te, acc_te))
    log("  per-class recall: " +
        " ".join("%s=%s" % (c, ("n/a" if r is None else "%.4f" % r))
                 for c, r in zip(CLASSES, rec_te)))
    log("  confusion true\\pred: %s" % conf_te.tolist())
    # 3-class-equivalent view: fold speech+command_speech into "speech" so the
    # number is comparable with the prototype's 0.6248057635259218
    fold = np.array([0, 0, 1, 2], np.int64)
    pred3 = fold[pred_te]
    true3 = fold[yte]
    acc3 = float((pred3 == true3).mean())
    conf3 = confusion(true3, pred3, 3)
    log("  merged-3 view (speech+command -> speech): accuracy %.16f  "
        "confusion %s" % (acc3, conf3.tolist()))

    # ---- held-out FSC eval (short commands, unseen speakers)
    Xce, yce, used_ce = frames_from_files(fsc_eval, MAX_FRAMES_PER_FILE)
    probs_ce = predict_proba(model, Xce)
    pred_ce = probs_ce.argmax(1)
    acc_ce = float((pred_ce == yce).mean())
    conf_ce = confusion(yce, pred_ce, len(CLASSES))
    rec_ce = per_class_recall(conf_ce)
    log("FSC held-out (command_speech): %d frames / %d files  accuracy %.16f" %
        (len(yce), used_ce, acc_ce))
    log("  confusion true\\pred: %s" % conf_ce.tolist())
    # merged p_speech (speech + command_speech) on the two held-out sets
    merged_musan = probs_te[:, 0] + probs_te[:, 1]
    merged_fsc = probs_ce[:, 0] + probs_ce[:, 1]
    log("  mean merged p_speech: MUSAN-heldout %.4f  FSC-heldout %.4f" %
        (float(merged_musan.mean()), float(merged_fsc.mean())))

    # ---- export weights: mean[36] | scale[36] | coef[4][36] | intercept[4]
    flat = np.concatenate([model["mean"].astype("<f4"),
                           model["scale"].astype("<f4"),
                           model["coef"].reshape(-1).astype("<f4"),
                           model["intercept"].astype("<f4")])
    f32_path = os.path.join(out_dir, "env_decomposer.v2.f32")
    flat.tofile(f32_path)
    log("wrote %s (%d floats, %d bytes)" %
        (f32_path, flat.size, flat.size * 4))

    np.savez_compressed(os.path.join(out_dir, "env_decomposer.v2.npz"),
                        coef=model["coef"], intercept=model["intercept"],
                        classes=np.array(CLASSES), mean=model["mean"],
                        scale=model["scale"], mel_fb=MEL)

    # reference predictions for the C++ parity check (<1e-3)
    np.asarray(pred_te, np.int8).tofile(os.path.join(out_dir, "musan_heldout_ref_pred.i8"))
    np.ascontiguousarray(probs_te, "<f4").tofile(
        os.path.join(out_dir, "musan_heldout_ref_probs.f32"))
    np.asarray(pred_ce, np.int8).tofile(os.path.join(out_dir, "fsc_heldout_ref_pred.i8"))
    np.ascontiguousarray(probs_ce, "<f4").tofile(
        os.path.join(out_dir, "fsc_heldout_ref_probs.f32"))
    log("wrote reference predictions/probs for both held-out sets")

    # ---- ASR word clips for the gating test
    clips, ref_word_scores = [], []
    gating = None
    if not args.no_asr:
        asr = ASR()
        log("ASR loaded: wav2vec2-base-960h (frame %.0f ms)" % asr.frame_ms)
        clip_dir = os.path.join(out_dir, "gate_clips")
        os.makedirs(clip_dir, exist_ok=True)

        def add_clip(name, group, wav, words_v1, path_rel, label):
            frames = frame_features(wav)
            probs = predict_proba(model, frames)
            scores = merged_speech(probs)
            for w in words_v1["words"]:
                s = word_span_score(scores, HOP_MS, w["start_ms"], w["end_ms"])
                ref_word_scores.append({"clip": name, "group": group,
                                        "word": w["text"],
                                        "start_ms": w["start_ms"],
                                        "end_ms": w["end_ms"],
                                        "score": s})
            clips.append({"name": name, "group": group, "path": path_rel,
                          "label": label, "ref": "", "asrWords": words_v1})
            log("  clip %-22s %-6s frames=%3d words=%2d" %
                (name, group, len(frames), len(words_v1["words"])))

        for i, r in enumerate(fsc_eval_rows[:GATE_FSC_CLIPS]):
            wav = read_wav(r["wav"])
            if wav is None:
                continue
            add_clip("fsc_cmd_%02d" % i, "true", wav, asr.asr_words_v1(wav),
                     os.path.relpath(r["wav"], ROOT).replace("\\", "/"),
                     "command_speech")
        for i, p in enumerate(sorted(wav_files("music"))[:GATE_MUSIC_CLIPS]):
            wav = read_wav(p)
            if wav is None:
                continue
            wav = wav[:SAMPLE_RATE * CLIP_SECONDS]
            rel = os.path.relpath(os.path.join(clip_dir, "music_%02d.wav" % i),
                                  ROOT).replace("\\", "/")
            write_wav_pcm16(os.path.join(ROOT, rel), wav)
            wav16 = read_wav(os.path.join(ROOT, rel))
            add_clip("musan_music_%02d" % i, "music", wav16,
                     asr.asr_words_v1(wav16), rel, "music")
        for i, p in enumerate(sorted(wav_files("noise"))[:GATE_NOISE_CLIPS]):
            wav = read_wav(p)
            if wav is None:
                continue
            wav = wav[:SAMPLE_RATE * CLIP_SECONDS]
            rel = os.path.relpath(os.path.join(clip_dir, "noise_%02d.wav" % i),
                                  ROOT).replace("\\", "/")
            write_wav_pcm16(os.path.join(ROOT, rel), wav)
            wav16 = read_wav(os.path.join(ROOT, rel))
            add_clip("musan_noise_%02d" % i, "noise", wav16,
                     asr.asr_words_v1(wav16), rel, "noise")

        true_scores = [r["score"] for r in ref_word_scores if r["group"] == "true"]
        music_scores = [r["score"] for r in ref_word_scores if r["group"] == "music"]
        noise_words = sum(len(c["asrWords"]["words"]) for c in clips
                          if c["group"] == "noise")
        log("word clips: %d true words / %d music words / %d noise words" %
            (len(true_scores), len(music_scores), noise_words))
        if len(true_scores) >= 2 and len(music_scores) >= 2:
            gating = gating_stats(true_scores, music_scores)
            gating["noiseWords"] = noise_words
            log("gating: trueMean=%.6f musicMean=%.6f diff=%.6f CI=[%.6f,%.6f]" %
                (gating["trueMean"], gating["musicMean"], gating["difference"],
                 gating["ci95Low"], gating["ci95High"]))
            b = gating["bestByBalancedAccuracy"]
            log("gating sweep best th=%.2f trueKept=%.3f musicSuppressed=%.3f "
                "balAcc=%.3f" % (b["minSpeech"], b["trueKeptRate"],
                                 b["musicSuppressedRate"], b["balancedAccuracy"]))
        else:
            log("WARNING: not enough words for the gating test")

    # ---- model contract (same phoenix.audio_env_model.v1 format, 4 classes)
    meta = {
        "format": "phoenix.audio_env_model.v1",
        "contractVersion": "phoenix.audio_env_model.v1/v2-command4",
        "decomposer": "environment_sound",
        "extractorId": "env-audio/1",
        "classes": CLASSES,
        "memePrefix": MEME_PREFIX,
        "memeThreshold": MEME_THRESHOLD,
        "hopMs": HOP_MS,
        "sampleRate": SAMPLE_RATE,
        "nFft": N_FFT,
        "featureDim": FEATURE_DIM,
        "stateDim": STATE_DIM,
        "stateFields": ["p_speech", "p_music", "p_noise", "log_rms", "zcr",
                        "centroid_norm", "spectral_flatness", "max_prob"],
        "stateFieldsNote": "p_speech = p(speech)+p(command_speech) (merged "
                           "speech-ness; the word gate thresholds this channel); "
                           "p_music/p_noise are the named classes' posteriors",
        "classifier": "multinomial logistic regression (sklearn, lbfgs), softmax",
        "weightLayout": "mean[36] | scale[36] | coef[4][36] row-major | intercept[4]",
        "weightFile": "env_decomposer.v2.f32",
        "weightFloats": int(flat.size),
        "weightBytes": int(flat.size * 4),
        "weightSha256": sha256_file(f32_path),
        "sourceNpz": os.path.relpath(os.path.join(out_dir, "env_decomposer.v2.npz"),
                                     ROOT).replace("\\", "/"),
        "sourceNpzSha256": sha256_file(os.path.join(out_dir, "env_decomposer.v2.npz")),
        "training": {
            "tool": "tools/audio_env_decomp_train_v2.py",
            "classes": CLASSES,
            "data": {
                "musan": {"root": MUSAN, "classes": MUSAN_CLASSES,
                          "split": "file-disjoint, seed/procedure of "
                                   "tools/audio_decomp_prototype.py",
                          "trainFiles": used_m, "heldoutFiles": len(musan_test),
                          "maxFilesPerClass": MAX_FILES_PER_CLASS,
                          "maxFramesPerFile": MAX_FRAMES_PER_FILE},
                "commandSpeech": {"root": FSC,
                                  "split": "official train -> training, official "
                                           "test (unseen speakers) -> held-out",
                                  "trainFiles": used_c, "heldoutFiles": used_ce,
                                  "maxFramesPerFile": MAX_FRAMES_PER_FILE},
            },
            "trainFrames": int(len(y)),
            "classFrames": {c: int((y == i).sum()) for i, c in enumerate(CLASSES)},
            "classWeight": args.class_weight,
            "hyper": {"C": 1.0, "max_iter": 2000, "tol": 1e-4, "lbfgs": True},
            "frontEnd": "UNCHANGED: 640-pt Hann frame, 40 ms hop, 32 log-mels "
                        "(60..7800 Hz) + log-RMS/ZCR/centroid/4000/flatness = 36 "
                        "features, StandardScaler",
        },
        "referenceEval": {
            "heldoutFiles": len(musan_test),
            "heldoutFrames": int(len(yte)),
            "frameAccuracy": acc_te,
            "chance": round(1.0 / len(CLASSES), 6),
            "confusionTruePred": conf_te.tolist(),
            "perClassRecall": {c: r for c, r in zip(CLASSES, rec_te)},
            "merged3": {
                "note": "speech+command_speech folded into 'speech'; comparable "
                        "with the 3-class prototype accuracy 0.6248057635259218",
                "classes": MUSAN_CLASSES,
                "frameAccuracy": acc3,
                "confusionTruePred": conf3.tolist(),
            },
            "commandSpeechHeldout": {
                "files": used_ce,
                "frames": int(len(yce)),
                "frameAccuracy": acc_ce,
                "confusionTruePred": conf_ce.tolist(),
                "recall": rec_ce[CMD_IDX],
            },
        },
        "gating": gating,
        "notes": "New 4-class model; the prototype env_decomposer.v1 (3 classes) "
                 "is untouched. Front-end and framing are byte-identical to the "
                 "prototype so the existing C++ port stays valid.",
    }
    json_path = os.path.join(out_dir, "env_decomposer.v2.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, allow_nan=False)
    log("wrote %s (sha256 %s)" % (json_path, sha256_file(json_path)))

    eval_manifest = {
        "schema": "phoenix.audio_env_eval.v2",
        "root": ROOT,
        "model": "env_decomposer.v2.json",
        "weights": "env_decomposer.v2.f32",
        "classes": CLASSES,
        "hopMs": HOP_MS,
        "maxFramesPerFile": MAX_FRAMES_PER_FILE,
        "truncateSamples": TRUNCATE_SAMPLES,
        "sets": {
            "musan": {
                "heldout": [{"path": os.path.relpath(p, ROOT).replace("\\", "/"),
                             "label": CLASSES[ci]} for p, ci in musan_test],
                "referencePredFile": "musan_heldout_ref_pred.i8",
                "referenceProbsFile": "musan_heldout_ref_probs.f32",
                "referenceFrameAccuracy": acc_te,
                "referenceFrames": int(len(yte)),
                "confusionTruePred": conf_te.tolist(),
            },
            "fsc": {
                "heldout": [{"path": os.path.relpath(r["wav"], ROOT).replace("\\", "/"),
                             "label": "command_speech"} for r in fsc_eval_rows],
                "referencePredFile": "fsc_heldout_ref_pred.i8",
                "referenceProbsFile": "fsc_heldout_ref_probs.f32",
                "referenceFrameAccuracy": acc_ce,
                "referenceFrames": int(len(yce)),
                "confusionTruePred": conf_ce.tolist(),
            },
        },
        "clips": clips,
        "referenceWordScores": ref_word_scores,
        "gatingReference": gating,
    }
    eval_path = os.path.join(out_dir, "eval_manifest.json")
    with open(eval_path, "w", encoding="utf-8") as f:
        json.dump(eval_manifest, f, indent=1, allow_nan=False)
    log("wrote %s (clips %d, wordScores %d)" %
        (eval_path, len(clips), len(ref_word_scores)))
    log("done in %.1f s" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
