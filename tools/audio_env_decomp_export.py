#!/usr/bin/env python3
"""audio_env_decomp_export.py - export the env-sound decomposer for C++.

The v10.1 environment-sound decomposer was prototyped in Python
(tools/audio_decomp_prototype.py): per-40 ms frame -> 36 features (32 log-mels +
log-RMS/ZCR/centroid/flatness) -> StandardScaler -> multinomial logistic
regression (3 classes) -> 8-d state + `meme_env_*` hits.  It is tiny, so the
C++ pipeline consumes it directly (doc/v10.1/audio_env_decomp_wiring.md).

This tool produces the exact artifacts the C++ decomposer loads, and the
evaluation manifest the isolated probe needs:

  <out>/env_decomposer.v1.json   model metadata (classes, dims, thresholds,
                                 scaler mean/scale, coef, intercept, provenance,
                                 reference held-out accuracy)
  <out>/env_decomposer.v1.f32    183 float32-le values:
                                 mean[36] | scale[36] | coef[3][36] row-major | b[3]
  <out>/eval_manifest.json       held-out MUSAN file list (file-disjoint split,
                                 same seed/procedure as the prototype) + demo
                                 clips + ASR words (from the prototype's
                                 fused_examples.json) for the word-gate check
  <out>/demo_fsc_speech_plus_noise10dB.wav
                                 the mixed demo clip re-materialised as 16k mono
                                 PCM16 so the C++ probe can read it

The split is reproduced, not re-chosen: same seed (20261121), same procedure
(per-class os.walk + shuffle, first 300 files, global shuffle, first 80 % train).
The tool then re-computes the held-out frame accuracy from the cached weights
and asserts it equals the prototype manifest (0.6248057635259218 over 7079
frames); a mismatch is reported as a hard error because it means the evaluation
set cannot be reproduced and the C++ number would not be comparable.

Usage (from phoenix root):
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\audio_env_decomp_export.py
"""

import argparse
import hashlib
import json
import os
import random
import struct
import sys
import wave

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MUSAN = "runtime_store/datasets/musan_extracted/musan"
FSC = ("runtime_store/datasets/audio/fluent_speech_commands/extracted/"
       "fluent_speech_commands_dataset")
SRC_RUN = "runtime_store/models/audio_decomp/decomp_20261121"
HOP_MS = 40
CLASSES = ["speech", "music", "noise"]
MEME_PREFIX = "meme_env_"
MEME_THRESHOLD = 0.35
ENV_DIM = 8
FEATURE_DIM = 36
N_FFT = 640
SAMPLE_RATE = 16000
SEED = 20261121
MAX_FILES_PER_CLASS = 300
MAX_FRAMES_PER_FILE = 40
REF_ACC = 0.6248057635259218
REF_TRAIN_FRAMES = 28414
REF_HELDOUT_FRAMES = 7079


def log(m):
    print("[env-export] %s" % m, flush=True)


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


def mel_fb(n_mels=32, n_fft=N_FFT, sr=SAMPLE_RATE, fmin=60.0, fmax=7800.0):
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


def frames_from_files(files, max_frames):
    X, Y, used = [], [], 0
    for p, ci in files:
        a = read_wav(p)
        if a is None:
            continue
        a = a[:16000 * 30]
        F = frame_features(a)
        if len(F) == 0:
            continue
        take = min(len(F), max_frames)
        idx = np.linspace(0, len(F) - 1, take).astype(int)
        X.append(F[idx])
        Y.extend([ci] * take)
        used += 1
    return np.concatenate(X, 0), np.array(Y, np.int64), used


def reproduce_split():
    """Same procedure/seed as EnvDecomposer.fit() in audio_decomp_prototype.py."""
    rng = random.Random(SEED)
    files = []
    for ci, cls in enumerate(CLASSES):
        d = os.path.join(ROOT, MUSAN, cls)
        fs = []
        for dp, _dn, fns in os.walk(d):
            fs.extend(os.path.join(dp, f) for f in fns if f.lower().endswith(".wav"))
        rng.shuffle(fs)
        for p in fs[:MAX_FILES_PER_CLASS]:
            files.append((p, ci))
    rng.shuffle(files)
    n_train = int(len(files) * 0.8)
    return files[:n_train], files[n_train:]


def load_npz(run_dir):
    z = np.load(os.path.join(run_dir, "env_decomposer.npz"), allow_pickle=True)
    return {
        "coef": np.asarray(z["coef"], np.float32),
        "intercept": np.asarray(z["intercept"], np.float32),
        "classes": [str(x) for x in z["classes"]],
        "mean": np.asarray(z["mean"], np.float32),
        "scale": np.asarray(z["scale"], np.float32),
        "mel_fb": np.asarray(z["mel_fb"], np.float32),
        "train_info": json.loads(str(z["train_info"])),
    }


def predict_proba(model, X):
    Z = (X - model["mean"][None, :]) / model["scale"][None, :]
    logits = Z @ model["coef"].T + model["intercept"][None, :]
    logits = logits - logits.max(1, keepdims=True)
    e = np.exp(logits)
    return e / e.sum(1, keepdims=True)


def pick_musan_first(cls):
    d = os.path.join(ROOT, MUSAN, cls)
    fs = []
    for dp, _dn, fns in os.walk(d):
        fs.extend(os.path.join(dp, f) for f in fns if f.lower().endswith(".wav"))
    fs.sort()
    return fs[0]


def demo_clips():
    """Reproduce the prototype's four demo clips (same picks, same recipe)."""
    speech = None
    with open(os.path.join(ROOT, FSC, "data", "test_data.csv"), encoding="utf-8",
              errors="replace", newline="") as f:
        import csv
        for r in csv.DictReader(f):
            low = {k.lower().strip(): v for k, v in r.items() if k}
            speech = os.path.join(ROOT, FSC, low["path"].replace("\\", "/"))
            ref = low.get("transcription", "")
            break
    music = pick_musan_first("music")
    noise = pick_musan_first("noise")
    return speech, music, noise, ref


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


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src-run", default=SRC_RUN)
    ap.add_argument("--out", default="runtime_store/models/audio_decomp/env_cpp_20261122")
    args = ap.parse_args(argv)
    run_dir = os.path.join(ROOT, args.src_run)
    out_dir = os.path.join(ROOT, args.out)
    os.makedirs(out_dir, exist_ok=True)

    model = load_npz(run_dir)
    if model["classes"] != CLASSES:
        log("FATAL: class order %s != %s" % (model["classes"], CLASSES))
        return 2
    if model["coef"].shape != (3, FEATURE_DIM):
        log("FATAL: coef shape %s" % (model["coef"].shape,))
        return 2
    if not np.allclose(model["mel_fb"], MEL, atol=1e-6):
        log("FATAL: exported mel filterbank differs from the prototype's")
        return 2

    train_files, test_files = reproduce_split()
    log("split: %d train / %d held-out files (seed %d)" %
        (len(train_files), len(test_files), SEED))
    Xte, yte, used = frames_from_files(test_files, MAX_FRAMES_PER_FILE)
    probs = predict_proba(model, Xte)
    pred = probs.argmax(1)
    acc = float((pred == yte).mean())
    log("held-out frames: %d from %d files (prototype: %d) accuracy %.16f" %
        (len(yte), used, REF_HELDOUT_FRAMES, acc))
    if len(yte) != REF_HELDOUT_FRAMES or abs(acc - REF_ACC) > 1e-12:
        log("FATAL: the held-out evaluation set is NOT the prototype's "
            "(frames %d vs %d, acc %.16f vs %.16f). The split cannot be "
            "reproduced, so a comparable C++ number is impossible." %
            (len(yte), REF_HELDOUT_FRAMES, acc, REF_ACC))
        return 3

    # confusion matrix (rows = true, cols = pred) on the same frames
    conf = np.zeros((3, 3), np.int64)
    for t, p in zip(yte, pred):
        conf[t, p] += 1
    log("confusion true\\pred %s" % conf.tolist())

    # ---- reference per-frame predictions (C++ parity check) ----
    pred_path = os.path.join(out_dir, "heldout_ref_pred.i8")
    np.asarray(pred, np.int8).tofile(pred_path)
    probs_path = os.path.join(out_dir, "heldout_ref_probs.f32")
    np.ascontiguousarray(probs, "<f4").tofile(probs_path)
    log("wrote %s / %s (reference predictions + softmax probabilities)" %
        (pred_path, probs_path))

    # ---- weights (183 float32-le) ----
    flat = np.concatenate([model["mean"].astype("<f4"),
                           model["scale"].astype("<f4"),
                           model["coef"].reshape(-1).astype("<f4"),
                           model["intercept"].astype("<f4")])
    f32_path = os.path.join(out_dir, "env_decomposer.v1.f32")
    flat.tofile(f32_path)
    log("wrote %s (%d floats, %d bytes)" % (f32_path, flat.size, flat.size * 4))

    npz_path = os.path.join(run_dir, "env_decomposer.npz")
    meta = {
        "format": "phoenix.audio_env_model.v1",
        "decomposer": "environment_sound",
        "extractorId": "env-audio/1",
        "classes": CLASSES,
        "memePrefix": MEME_PREFIX,
        "memeThreshold": MEME_THRESHOLD,
        "hopMs": HOP_MS,
        "sampleRate": SAMPLE_RATE,
        "nFft": N_FFT,
        "featureDim": FEATURE_DIM,
        "stateDim": ENV_DIM,
        "stateFields": ["p_speech", "p_music", "p_noise", "log_rms", "zcr",
                        "centroid_norm", "spectral_flatness", "max_prob"],
        "classifier": "multinomial logistic regression (sklearn), softmax",
        "weightLayout": "mean[36] | scale[36] | coef[3][36] row-major | intercept[3]",
        "weightFile": "env_decomposer.v1.f32",
        "weightFloats": int(flat.size),
        "weightBytes": int(flat.size * 4),
        "weightSha256": sha256_file(f32_path),
        "sourceNpz": os.path.relpath(npz_path, ROOT).replace("\\", "/"),
        "sourceNpzSha256": sha256_file(npz_path),
        "training": model["train_info"],
        "referenceEval": {
            "split": "MUSAN file-disjoint, seed/procedure of tools/audio_decomp_prototype.py",
            "heldoutFiles": len(test_files),
            "heldoutFrames": len(yte),
            "frameAccuracy": acc,
            "chance": round(1.0 / 3.0, 6),
            "confusionTruePred": conf.tolist(),
        },
        "evalSeed": SEED,
        "notes": "Weights are the prototype's, exported unchanged. The C++ "
                 "decomposer reproduces the same 36 features (640-sample Hann "
                 "frame, 32-mel filterbank, 4 scene stats) at 40 ms hop.",
    }
    with open(os.path.join(out_dir, "env_decomposer.v1.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    # ---- demo clips + ASR words (for the word gate) ----
    speech, music, noise, ref = demo_clips()
    fused_path = os.path.join(run_dir, "fused_examples.json")
    asr_words = {}
    if os.path.isfile(fused_path):
        with open(fused_path, encoding="utf-8") as f:
            fused = json.load(f)
        for k, v in fused.items():
            asr_words[k] = v.get("asr_words", [])

    wav_speech = read_wav(speech)
    wav_music = read_wav(music)[:16000 * 3]
    wav_noise = read_wav(noise)[:16000 * 3]
    wav_mixed = mix(wav_speech, wav_noise, 10.0)
    mixed_path = os.path.join(out_dir, "demo_fsc_speech_plus_noise10dB.wav")
    write_wav_pcm16(mixed_path, wav_mixed)
    music3_path = os.path.join(out_dir, "demo_musan_music_3s.wav")
    noise3_path = os.path.join(out_dir, "demo_musan_noise_3s.wav")
    write_wav_pcm16(music3_path, wav_music)
    write_wav_pcm16(noise3_path, wav_noise)

    clips = [
        {"name": "fsc_speech", "path": os.path.relpath(speech, ROOT).replace("\\", "/"),
         "label": "speech", "ref": ref, "asrWords": asr_words.get("fsc_speech", [])},
        {"name": "musan_music", "path": os.path.relpath(music3_path, ROOT).replace("\\", "/"),
         "label": "music", "ref": "", "asrWords": asr_words.get("musan_music", [])},
        {"name": "musan_noise", "path": os.path.relpath(noise3_path, ROOT).replace("\\", "/"),
         "label": "noise", "ref": "", "asrWords": asr_words.get("musan_noise", [])},
        {"name": "fsc_speech_plus_noise10dB",
         "path": os.path.relpath(mixed_path, ROOT).replace("\\", "/"),
         "label": "speech", "ref": ref,
         "asrWords": asr_words.get("fsc_speech_plus_noise10dB", [])},
    ]
    eval_manifest = {
        "schema": "phoenix.audio_env_eval.v1",
        "root": ROOT,
        "model": "env_decomposer.v1.json",
        "weights": "env_decomposer.v1.f32",
        "hopMs": HOP_MS,
        "maxFramesPerFile": MAX_FRAMES_PER_FILE,
        "truncateSamples": 16000 * 30,
        "referencePredFile": "heldout_ref_pred.i8",
        "referenceProbsFile": "heldout_ref_probs.f32",
        "heldout": [{"path": os.path.relpath(p, ROOT).replace("\\", "/"),
                     "label": CLASSES[ci]} for p, ci in test_files],
        "referenceFrameAccuracy": acc,
        "referenceHeldoutFrames": int(len(yte)),
        "clips": clips,
    }
    with open(os.path.join(out_dir, "eval_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(eval_manifest, f, indent=1)
    log("wrote %s (heldout %d files, clips %d)" %
        (os.path.join(out_dir, "eval_manifest.json"), len(test_files), len(clips)))
    log("reference frame accuracy %.16f (chance %.6f)" % (acc, 1.0 / 3.0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
