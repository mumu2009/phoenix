#!/usr/bin/env python3
"""audio_decomp_prototype.py - corrected audio architecture prototype.

DESIGN (user correction, 2026-11-21):
  ASR is an EXTERNAL BLACK BOX (off-the-shelf open-source ASR) that only has to
  recognise speech:  audio -> native vectors -> WORDS -> normal token/signal path.
  We do NOT force the ASR model to emit our 4096-d frame matrices.
  Our OWN decomposers (prosody/emotion, intent, environment-sound, speaker, ...) are
  built by us and therefore CONTRACT-EXACT: each emits per-40 ms records with dims we
  choose, both as signal-matrix rows (state vector, chosen dim) and as meme-space hits
  (meme id + weight).  The two streams are fused frame-by-frame and the fused tuples
  feed the meme space / signal matrix / base.

This prototype exercises the chain end-to-end on real local data:
  ASR            = facebook/wav2vec2-base-960h (local, Apache-2.0, CTC, 20 ms frames)
  decomposer     = environment-sound, trained on local MUSAN (3 classes + state dims)
  fusion         = per-40 ms records: {ASR word, env meme hits, env state vector}
  data           = FSC test clips (speech), MUSAN music/noise, FSC+MUSAN mixed 10 dB

Outputs (runtime_store/models/audio_decomp/<ts>/):
  manifest.json          # ASR provenance, decomposer training/eval, fusion metrics,
                         # the exact output contracts
  fused_examples.json    # per-frame fused records for the demo clips
  env_decomposer.npz     # trained decomposer weights (coef/intercept/classes/mel filterbank)

Usage (from phoenix root):
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\audio_decomp_prototype.py ^
      --run-name decomp_20261121 --asr-eval-clips 30
"""

import argparse
import csv
import datetime as _dt
import hashlib
import json
import os
import random
import sys
import time
import wave

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASR_DIR = "runtime_store/models/audio_encoder/base_wav2vec2_base_960h"
FSC = "runtime_store/datasets/audio/fluent_speech_commands/extracted/fluent_speech_commands_dataset"
MUSAN = "runtime_store/datasets/musan_extracted/musan"
CODE_MIN = {"<pad>": 0, "<s>": 1, "</s>": 2, "<unk>": 3}
HOP_MS = 40
ENV_DIM = 8
MEME_DIM = 512


def log(m):
    print("[decomp] %s" % m, flush=True)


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
        return np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2").astype(np.float32) / 32768.0


def wer(ref, hyp):
    r = [w for w in "".join(c.lower() if c.isalnum() or c == " " else " " for c in ref).split()]
    h = [w for w in "".join(c.lower() if c.isalnum() or c == " " else " " for c in hyp).split()]
    if not r:
        return 0.0
    d = np.zeros((len(r) + 1, len(h) + 1), np.int32)
    d[:, 0] = np.arange(len(r) + 1)
    d[0, :] = np.arange(len(h) + 1)
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            cost = 0 if r[i - 1] == h[j - 1] else 1
            d[i, j] = min(d[i - 1, j] + 1, d[i, j - 1] + 1, d[i - 1, j - 1] + cost)
    return float(d[len(r), len(h)]) / len(r)


# --------------------------------------------------------------------------
# ASR black box: wav2vec2-base-960h, CTC greedy -> words with 20 ms spans
# --------------------------------------------------------------------------
class ASR:
    def __init__(self):
        import torch
        from transformers import Wav2Vec2ForCTC, Wav2Vec2CTCTokenizer
        self.torch = torch
        d = os.path.join(ROOT, ASR_DIR)
        self.tok = Wav2Vec2CTCTokenizer.from_pretrained(d)
        self.model = Wav2Vec2ForCTC.from_pretrained(d).eval()
        self.vocab = self.tok.get_vocab()
        self.inv = {v: k for k, v in self.vocab.items()}
        self.frame_ms = 320 / 16000 * 1000  # wav2vec2 conv stride 320 samples = 20 ms
        self.info = {"id": "facebook/wav2vec2-base-960h", "licence": "Apache-2.0",
                     "local_dir": ASR_DIR,
                     "files": {f: {"bytes": os.path.getsize(os.path.join(d, f)),
                                   "sha256": sha256_file(os.path.join(d, f))}
                               for f in sorted(os.listdir(d)) if os.path.isfile(os.path.join(d, f))},
                     "native_frame_ms": self.frame_ms,
                     "word_timestamps": "CTC token spans (argmax runs on 20 ms frames); "
                                        "words split on the '|' token. This is a valid "
                                        "frame-level alignment for a CTC ASR model; no "
                                        "external forced aligner needed.",
                     "role": "external black box: audio -> words only"}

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
                prev = idx
                continue
            prev = idx
            if idx == 0:
                continue                      # CTC blank: does NOT split words
            if idx in (1, 2, 3):
                continue                      # <s>/</s>/<unk>: ignore
            ch = self.inv.get(int(idx), "")
            if ch == "|":                     # word delimiter token
                if cur:
                    words.append({"text": cur.upper(), "start_ms": round(start * self.frame_ms),
                                  "end_ms": round(f * self.frame_ms),
                                  "conf": float(np.mean(confs)) if confs else 0.0})
                    cur, start, confs = "", None, []
                continue
            if start is None:
                start = f
            cur += ch
            confs.append(float(probs[f, idx]))
        if cur:
            words.append({"text": cur.upper(), "start_ms": round(start * self.frame_ms),
                          "end_ms": round(len(ids) * self.frame_ms),
                          "conf": float(np.mean(confs)) if confs else 0.0})
        hyp = " ".join(w["text"] for w in words)
        return words, hyp


# --------------------------------------------------------------------------
# environment-sound decomposer (OURS): per-40 ms log-mel detector -> state + meme hits
# --------------------------------------------------------------------------
def mel_fb(n_mels=32, n_fft=640, sr=16000, fmin=60.0, fmax=7800.0):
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
    n_fft = 640
    if wav.size < n_fft:
        wav = np.pad(wav, (0, n_fft - wav.size))
    n = wav.size // n_fft
    frames = wav[:n * n_fft].reshape(n, n_fft) * np.hanning(n_fft)[None, :]
    spec = np.abs(np.fft.rfft(frames, axis=1)) + 1e-8
    mel = np.log(spec @ MEL.T + 1e-6)                       # [n,32]
    power = spec ** 2
    freqs = np.fft.rfftfreq(n_fft, 1 / 16000.0)
    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
    zcr = np.mean(np.abs(np.diff(np.sign(frames), axis=1)) > 0, axis=1)
    centroid = (spec * freqs).sum(1) / spec.sum(1)
    flatness = np.exp(np.mean(np.log(spec), 1)) / np.mean(spec, 1)
    extra = np.stack([np.log(rms + 1e-6), zcr, centroid / 4000.0, flatness], 1)
    return np.concatenate([mel, extra], 1).astype(np.float32)  # [n,36]


class EnvDecomposer:
    """Trained by us on MUSAN; contract-exact per-40 ms output."""
    name = "environment_sound"
    classes = ["speech", "music", "noise"]
    meme_prefix = "meme_env_"

    def __init__(self, run_dir, seed=20261121):
        self.run_dir = run_dir
        self.rng = random.Random(seed)
        self.clf = None

    def fit(self, max_frames_per_file=40, log=log):
        from sklearn.linear_model import LogisticRegression
        from sklearn.preprocessing import StandardScaler
        cache = os.path.join(self.run_dir, "env_decomposer.npz")
        if os.path.isfile(cache):
            z = np.load(cache)
            self.classes = [str(x) for x in z["classes"]]
            self.scaler = StandardScaler()
            self.scaler.mean_ = z["mean"]
            self.scaler.scale_ = z["scale"]
            self.clf = LogisticRegression(multi_class="multinomial")
            self.clf.classes_ = np.arange(len(self.classes))
            self.clf.coef_ = z["coef"]
            self.clf.intercept_ = z["intercept"]
            try:
                self.train_info = json.loads(str(z["train_info"]))
            except Exception:
                self.train_info = env_cache_placeholder if False else {"cached": True}
            log("env decomposer loaded from cache (%s)" % cache)
            return
        files, y = [], []
        for ci, cls in enumerate(self.classes):
            d = os.path.join(ROOT, MUSAN, cls)
            fs = []
            for dp, _dn, fns in os.walk(d):
                fs.extend(os.path.join(dp, f) for f in fns if f.lower().endswith(".wav"))
            self.rng.shuffle(fs)
            for p in fs[:300]:
                files.append((p, ci))
        self.rng.shuffle(files)
        n_train = int(len(files) * 0.8)
        train_files, test_files = files[:n_train], files[n_train:]
        Xtr, ytr = self._frames_from_files(train_files, max_frames_per_file)
        Xte, yte = self._frames_from_files(test_files, max_frames_per_file)
        self.scaler = StandardScaler().fit(Xtr)
        self.clf = LogisticRegression(max_iter=500, C=1.0, multi_class="multinomial")
        self.clf.fit(self.scaler.transform(Xtr), ytr)
        acc = float((self.clf.predict(self.scaler.transform(Xte)) == yte).mean())
        log("env decomposer trained: %d train frames / %d held-out frames, frame accuracy %.3f" %
            (len(ytr), len(yte), acc))
        self.train_info = {"data": "MUSAN (local): speech/music/noise directory labels",
                           "train_files": len(train_files), "heldout_files": len(test_files),
                           "train_frames": int(len(ytr)), "heldout_frames": int(len(yte)),
                           "frame_accuracy": acc, "features": 32 + 4}

    def _frames_from_files(self, files, max_frames):
        X, Y = [], []
        for p, ci in files:
            a = read_wav(p)
            if a is None:
                continue
            a = a[:16000 * 30]           # bound cost: 30 s per MUSAN file
            F = frame_features(a)
            if len(F) == 0:
                continue
            take = min(len(F), max_frames)
            idx = np.linspace(0, len(F) - 1, take).astype(int)
            X.append(F[idx])
            Y.extend([ci] * take)
        return np.concatenate(X, 0), np.array(Y, np.int64)

    def record(self, wav):
        F = frame_features(wav)
        probs = self.clf.predict_proba(self.scaler.transform(F))
        records = []
        for i in range(len(F)):
            p = probs[i]
            hits = []
            for ci, cls in enumerate(self.classes):
                if p[ci] >= 0.35:
                    hits.append({"meme": self.meme_prefix + cls,
                                 "weight": float(p[ci]),
                                 "space": "meme"})
            rec = {
                "t_ms": i * HOP_MS,
                "frame_idx": i,
                # OUR chosen signal-matrix row (dim 8): class probs + 5 scene stats
                "state_dim": ENV_DIM,
                "state": [float(p[0]), float(p[1]), float(p[2]),
                          float(F[i, 32]), float(F[i, 33]), float(F[i, 34]),
                          float(F[i, 35]), float(np.max(p))],
                "hits": hits,
            }
            records.append(rec)
        return records


# --------------------------------------------------------------------------
# fusion: per-40 ms tuple = (ASR word ref) x (env state) x (meme hits)
# --------------------------------------------------------------------------
def fuse(asr_words, env_records, n_frames):
    fused = []
    for i in range(n_frames):
        t = i * HOP_MS
        active = [w for w in asr_words if w["start_ms"] < t + HOP_MS and w["end_ms"] > t]
        env = env_records[min(i, len(env_records) - 1)]
        fused.append({
            "t_ms": t, "frame_idx": i,
            "asr_words": [{"text": w["text"], "conf": round(w["conf"], 3)} for w in active],
            "env_state_dim": env["state_dim"], "env_state": env["state"],
            "meme_hits": env["hits"],
        })
    return fused


def fuse_metrics(fused, asr_words):
    n = len(fused)
    word_cov = sum(1 for f in fused if f["asr_words"]) / max(1, n)
    env_cov = sum(1 for f in fused if f["meme_hits"]) / max(1, n)
    hits = [len(f["meme_hits"]) for f in fused]
    memes = [h["meme"] for f in fused for h in f["meme_hits"]]
    patterns = {tuple(sorted(h["meme"] for h in f["meme_hits"])) for f in fused}
    return {"frames": n, "duration_s": n * HOP_MS / 1000.0,
            "asr_word_coverage": round(word_cov, 4),
            "env_hit_coverage": round(env_cov, 4),
            "mean_hits_per_frame": round(float(np.mean(hits)), 3),
            "distinct_env_memes": sorted(set(memes)),
            "n_distinct_meme_patterns": len(patterns),
            "non_degenerate": bool(len(set(memes)) > 1 and len(patterns) > 1),
            "n_asr_words": len(asr_words)}


# --------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-name", default=None)
    ap.add_argument("--asr-eval-clips", type=int, default=30)
    ap.add_argument("--out", default="runtime_store/models/audio_decomp")
    args = ap.parse_args(argv)
    ts = args.run_name or _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = os.path.join(ROOT, args.out, ts)
    os.makedirs(run_dir, exist_ok=True)
    log("run dir: %s" % run_dir)

    t0 = time.time()
    asr = ASR()
    log("ASR loaded: %s (frame %.0f ms)" % (asr.info["id"], asr.frame_ms))
    env = EnvDecomposer(run_dir)
    env.fit(log=log)

    # ---- ASR WER on FSC test transcripts ----
    rows = []
    with open(os.path.join(ROOT, FSC, "data", "test_data.csv"), encoding="utf-8",
              errors="replace", newline="") as f:
        for r in csv.DictReader(f):
            low = {k.lower().strip(): v for k, v in r.items() if k}
            rows.append({"wav": os.path.join(ROOT, FSC, low["path"].replace("\\", "/")),
                         "ref": low.get("transcription", "")})
            if len(rows) >= args.asr_eval_clips:
                break
    wers, items = [], []
    for r in rows:
        wav = read_wav(r["wav"])
        if wav is None:
            continue
        words, hyp = asr.transcribe(wav)
        w = wer(r["ref"], hyp)
        wers.append(w)
        items.append({"ref": r["ref"], "hyp": hyp, "wer": round(w, 4),
                      "words": words})
    asr_eval = {"clips": len(wers), "wer_mean": round(float(np.mean(wers)), 4),
                "wer_median": round(float(np.median(wers)), 4),
                "exact_match": round(float(np.mean([x == 0 for x in wers])), 4)}
    log("ASR WER on FSC test (%d clips): %s" % (len(wers), asr_eval))

    # ---- demo clips: speech / music / noise / mixed ----
    def pick_musan(cls):
        d = os.path.join(ROOT, MUSAN, cls)
        fs = []
        for dp, _dn, fns in os.walk(d):
            fs.extend(os.path.join(dp, f) for f in fns if f.lower().endswith(".wav"))
        fs.sort()
        return fs[0]

    speech = rows[0]["wav"]
    music = pick_musan("music")
    noise = pick_musan("noise")
    wav_speech = read_wav(speech)
    wav_music = read_wav(music)[:16000 * 3]
    wav_noise = read_wav(noise)[:16000 * 3]
    rng = random.Random(20261121)

    def mix(clean, noise_wav, snr_db):
        n = min(clean.size, noise_wav.size)
        c, nz = clean[:n], noise_wav[:n]
        cr = np.sqrt(np.mean(c ** 2) + 1e-12)
        nr = np.sqrt(np.mean(nz ** 2) + 1e-12)
        out = c + nz * (cr / nr) / (10.0 ** (snr_db / 20.0))
        m = np.max(np.abs(out))
        return (out / m if m > 1 else out).astype(np.float32)
    wav_mixed = mix(wav_speech, wav_noise, 10.0)

    clips = [("fsc_speech", wav_speech, rows[0]["ref"]),
             ("musan_music", wav_music, ""),
             ("musan_noise", wav_noise, ""),
             ("fsc_speech_plus_noise10dB", wav_mixed, rows[0]["ref"])]
    examples, fusion_metrics = {}, {}
    for name, wav, ref in clips:
        words, hyp = asr.transcribe(wav)
        env_recs = env.record(wav)
        n_frames = max(len(env_recs), int(np.ceil(len(wav) / 640)))
        fused = fuse(words, env_recs, n_frames)
        examples[name] = {"ref": ref, "hyp": hyp, "asr_words": words,
                          "frames": fused[:200]}
        fusion_metrics[name] = fuse_metrics(fused, words)
        log("%s: frames=%d word_cov=%.2f env_cov=%.2f hits/frame=%.2f distinct_memes=%d patterns=%d" %
            (name, fusion_metrics[name]["frames"], fusion_metrics[name]["asr_word_coverage"],
             fusion_metrics[name]["env_hit_coverage"], fusion_metrics[name]["mean_hits_per_frame"],
             len(fusion_metrics[name]["distinct_env_memes"]),
             fusion_metrics[name]["n_distinct_meme_patterns"]))

    # save decomposer weights
    np.savez_compressed(os.path.join(run_dir, "env_decomposer.npz"),
                        coef=env.clf.coef_, intercept=env.clf.intercept_,
                        classes=np.array(env.classes), mean=env.scaler.mean_,
                        scale=env.scaler.scale_, mel_fb=MEL,
                        train_info=np.array(json.dumps(env.train_info)), allow_pickle=True)
    with open(os.path.join(run_dir, "fused_examples.json"), "w", encoding="utf-8") as f:
        json.dump(examples, f, indent=1)

    # ---- exact contracts (ours to define; dims chosen here) ----
    contract = {
        "schema": "phoenix.decomposer.v1",
        "hop_ms": HOP_MS,
        "frame_align": "frame i covers [i*40 ms, (i+1)*40 ms)",
        "record": {
            "t_ms": "int", "frame_idx": "int",
            "env_state": {"dim": ENV_DIM,
                          "fields": ["p_speech", "p_music", "p_noise", "log_rms",
                                     "zcr", "centroid_norm", "spectral_flatness", "max_prob"],
                          "role": "signal-matrix row (our chosen dim; can be widened later)"},
            "meme_hits": [{"meme": "meme_env_<class>", "weight": "float in [0,1]",
                           "space": "meme", "projection": "hash(meme_id) -> %d-d meme vector "
                           "via textToMiniEmbedding (same scheme as the meme layer)" % MEME_DIM}],
        },
        "asr": {"schema": "phoenix.asr.v1",
                "model": "facebook/wav2vec2-base-960h", "role": "external black box",
                "words": [{"text": "str", "start_ms": "int", "end_ms": "int", "conf": "float"}],
                "native_frame_ms": 20,
                "timestamp_method": "CTC token spans (argmax runs); words split on '|'"},
        "fusion": {"per_frame": ["asr_words (0..k active words)", "env_state (dim 8)",
                                 "meme_hits (0..3)"],
                   "to_meme_space": "meme_hits projected to %d-d meme vectors and added to the "
                                    "meme/signal tuples; env_state rows attach to the signal matrix "
                                    "as extra per-frame channels (dims are ours by construction)" % MEME_DIM},
    }

    manifest = {
        "tool": "tools/audio_decomp_prototype.py",
        "createdUtc": _dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "architecture": "ASR-as-black-box (words out) + our contract-exact decomposers "
                        "(per-40 ms signal rows + meme hits) -> fuse in meme space -> base. "
                        "The ASR is NOT forced into the 4096-d signal matrix.",
        "asr": asr.info, "asr_eval_fsc": asr_eval,
        "decomposer": {"name": env.name, "classes": env.classes,
                       "frame_dim_signal": ENV_DIM, "meme_space_dim": MEME_DIM,
                       "training": env.train_info,
                       "weights": "env_decomposer.npz"},
        "fusion_metrics": fusion_metrics,
        "contracts": contract,
        "demo_clips": [{"name": n, "source": ("FSC test clip" if "fsc" in n else
                                              ("MUSAN music" if "music" in n else
                                               ("MUSAN noise" if "noise" in n else "mixed")))}
                       for n, _w, _r in clips],
        "runtime_seconds": round(time.time() - t0, 1),
    }
    with open(os.path.join(run_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    log("manifest: %s" % os.path.join(run_dir, "manifest.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
