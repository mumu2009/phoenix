#!/usr/bin/env python3
"""audio_train_encoder.py - pretrained-base audio encoder adaptation on FSC (CPU).

DESIGN (user correction 2026-11-18): the 4 IO models are for *understanding*, not just
classification, and they must feed the world-model module. The previous from-scratch
small CNN was abandoned. This tool instead fine-tunes **from a pretrained base**:

  base   : facebook/wav2vec2-base-960h (Apache-2.0), downloaded locally via hf-mirror
           (runtime_store/models/audio_encoder/base_wav2vec2_base_960h/)
  adapter: trainable 128-d projection head (768 -> 256 -> 128) so the output MATCHES the
           live concept dim (d=128) and can replace best.onnx.
  CPU-only policy: the 95M-param base is FROZEN; only the ~0.23M-param adapter (and a
           small probe for the "linear probe first" comparison) is trained. Full
           fine-tuning is NOT attempted on CPU (cost reported in the manifest).

Objective ladder (all on the local FSC corpus, no new download):
  (i)   FSC intent classification (31-way; linear probe on frozen base first, then the
        trained adapter) - speaker-independent splits;
  (ii)  audio-text InfoNCE against a deterministic char-ngram embedding of the FSC
        `transcription` column;
  (iii) environment/state objective: the adapter predicts a 16-d deterministic audio
        scene-state vector (loudness, dynamics, SNR, spectral shape, modulation,
        periodicity). This is the audio-scene evidence channel intended for the
        world-model module (`multimodal_world_model.*` consumes encoded evidence; full
        C++ wiring is product-side). Exported as an optional second ONNX output.
  (iv)  0 dB MUSAN denoise paired retrieval is reported as a secondary guardrail; it is
        never optimised for on its own.

Gate: 3-seed adapter mean must beat the current frozen IO encoder on held-out intent
top-1/top-5/ridge-probe, i.e. > 3.39 % / 15.59 % / 3.78 % (best head-round numbers).
Held-out = official FSC test split, 3 793 utterances, 10 unseen speakers.

Outputs: runtime_store/models/audio_encoder/<ts>/
  best.onnx            # waveform [1,1,1,16000] -> concept [1,128,1,1] (+ world_state [1,16])
  model.manifest.json  # C++ loader keys (like the current best.onnx manifest)
  adapter.weights.npz  # projection/env head tensors
  manifest.json        # provenance, sha256, params, probe-vs-adapter, 3-seed metrics, gate

Usage (from the phoenix root):
  runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\audio_train_encoder.py ^
      --base-dir runtime_store/models/audio_encoder/base_wav2vec2_base_960h ^
      --epochs 30 --seeds 20261118,20261119,20261120 --run-name fscw2v_20261118
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import sys
import time
import wave
import zlib

import numpy as np

import torch
import torch.nn as nn
import torch.nn.functional as F

SAMPLES = 16000
DIM = 128
ENV_DIM = 16
SEED_BASE = 20261118


# --------------------------------------------------------------------------
# FSC helpers (self-contained; no onnxruntime needed in the training env)
# --------------------------------------------------------------------------
def read_wav_any(path):
    with wave.open(path, "rb") as wf:
        if wf.getnchannels() != 1 or wf.getsampwidth() != 2 or wf.getframerate() != 16000:
            return None
        return np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2").astype(np.float32) / 32768.0


def center_crop(a):
    if a.size == SAMPLES:
        return a
    if a.size < SAMPLES:
        return np.pad(a, (0, SAMPLES - a.size))
    s = (a.size - SAMPLES) // 2
    return a[s:s + SAMPLES]


def three_crops(a):
    if a.size <= SAMPLES:
        return [center_crop(a)] * 3
    starts = np.linspace(0, a.size - SAMPLES, 3).astype(np.int64)
    return [a[s:s + SAMPLES] for s in starts]


def find_fsc_root(dataset_dir):
    for candidate in (dataset_dir, os.path.join(dataset_dir, "fluent_speech_commands_dataset")):
        if not os.path.isdir(candidate):
            continue
        for dp, _dn, fns in os.walk(candidate):
            if any(f.lower().endswith(".csv") and "train" in f.lower() for f in fns):
                return candidate
    for dp, _dn, fns in os.walk(dataset_dir):
        if any(f.lower().endswith(".csv") for f in fns):
            return dp
    raise SystemExit("FSC csv not found under %s" % dataset_dir)


def _resolve_wav(root, csv_dir, rel):
    for c in (os.path.join(root, rel), os.path.join(root, "wavs", rel),
              os.path.join(csv_dir, rel), os.path.join(csv_dir, "..", rel)):
        c = os.path.normpath(c)
        if os.path.isfile(c):
            return c
    return None


def read_fsc_csvs(root):
    import csv as _csv
    csvs = {}
    for dp, _dn, fns in os.walk(root):
        for f in fns:
            low = f.lower()
            if not low.endswith(".csv"):
                continue
            if "train" in low:
                csvs.setdefault("train", os.path.join(dp, f))
            elif "valid" in low or "dev" in low:
                csvs.setdefault("valid", os.path.join(dp, f))
            elif "test" in low:
                csvs.setdefault("test", os.path.join(dp, f))
    rows = {}
    for split, path in csvs.items():
        out = []
        with open(path, "r", encoding="utf-8", errors="replace", newline="") as f:
            for r in _csv.DictReader(f):
                low = {k.lower().strip(): v for k, v in r.items() if k}
                rel = low.get("path") or low.get("file") or low.get("audio")
                if not rel:
                    continue
                wav = _resolve_wav(os.path.dirname(os.path.dirname(path)), os.path.dirname(path), rel)
                if wav is None:
                    continue
                out.append({"path": wav, "speaker": (low.get("speakerid") or "").strip(),
                            "label_str": "|".join([(low.get("action") or "").strip(),
                                                   (low.get("object") or "").strip(),
                                                   (low.get("location") or "").strip()]),
                            "transcription": (low.get("transcription") or "").strip()})
        rows[split] = out
    if "train" not in rows or "test" not in rows:
        raise SystemExit("FSC needs train+test csv, found %s" % list(rows))
    return rows


def text_embedding(text, dim=DIM):
    v = np.zeros(dim, np.float32)
    words = re.findall(r"[a-z']+", text.lower())
    feats = list(words)
    for w in words:
        w2 = "^" + w + "$"
        for n in (3, 4):
            for i in range(len(w2) - n + 1):
                feats.append(w2[i:i + n])
    for f in feats:
        h = zlib.crc32(f.encode("utf-8"))
        v[h % dim] += 1.0 if (h >> 1) & 1 else -1.0
    n = np.linalg.norm(v)
    return v / n if n > 0 else v


# --------------------------------------------------------------------------
# environment / world-state teacher (deterministic 16-d scene descriptor)
# --------------------------------------------------------------------------
def env_state(wav):
    """16-d audio-scene state: environment/state evidence for the world model.

    Teacher is deterministic DSP (no learning): loudness/dynamics, SNR proxy, zero-crossing,
    spectral centroid/bandwidth/rolloff/flatness, band ratios, spectral flux, periodicity
    (pitch strength), 4 Hz modulation energy. All values mapped to roughly [0,1].
    """
    x = np.asarray(wav, np.float32)
    n_fft, hop = 400, 160
    if x.size < n_fft:
        x = np.pad(x, (0, n_fft - x.size))
    win = np.hanning(n_fft).astype(np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(x, n_fft)[::hop]
    spec = np.abs(np.fft.rfft(frames * win, axis=1)) + 1e-8
    freqs = np.fft.rfftfreq(n_fft, 1.0 / 16000)
    power = spec ** 2
    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
    log_rms = np.log(rms + 1e-6)
    zcr = np.mean(np.abs(np.diff(np.sign(x))) > 0)
    centroid = (spec * freqs).sum(1) / spec.sum(1)
    bandwidth = np.sqrt((spec * (freqs[None, :] - centroid[:, None]) ** 2).sum(1) / spec.sum(1))
    rolloff = freqs[np.argmax(np.cumsum(spec, axis=1) >= 0.85 * spec.sum(1, keepdims=True), axis=1)]
    flatness = np.exp(np.mean(np.log(spec), axis=1)) / np.mean(spec, axis=1)
    low = power[:, freqs < 1000].sum(1) / power.sum(1)
    mid = power[:, (freqs >= 1000) & (freqs < 4000)].sum(1) / power.sum(1)
    high = power[:, freqs >= 4000].sum(1) / power.sum(1)
    flux = np.sqrt(np.mean(np.diff(spec, axis=0) ** 2, axis=1)) if spec.shape[0] > 1 else np.zeros(1)
    p10, p95 = np.percentile(rms, 10), np.percentile(rms, 95)
    snr = 20 * np.log10((p95 + 1e-6) / (p10 + 1e-6))
    # periodicity: normalised autocorrelation peak in 60-400 Hz lag range (FFT-based, O(n log n))
    xd = x - x.mean()
    nfft = 1 << int(np.ceil(np.log2(2 * x.size)))
    fft = np.fft.rfft(xd, nfft)
    ac = np.fft.irfft(fft * np.conj(fft))[:x.size]
    ac = ac / (ac[0] + 1e-8)
    lo, hi = int(16000 / 400), int(16000 / 60)
    pitch = float(np.max(ac[lo:hi])) if hi > lo else 0.0
    # 4 Hz modulation energy of the RMS envelope
    env = rms - rms.mean()
    env_spec = np.abs(np.fft.rfft(env))
    env_f = np.fft.rfftfreq(env.size, hop / 16000.0)
    mod = float(env_spec[(env_f >= 2) & (env_f <= 8)].sum() / (env_spec.sum() + 1e-8))
    vals = np.array([
        (np.mean(log_rms) + 5.0) / 5.0,                      # loudness
        min(1.0, np.std(log_rms)),                           # dynamics
        min(1.0, zcr * 4.0),                                 # zero-crossing
        min(1.0, np.mean(centroid) / 4000.0),                # centroid
        min(1.0, np.mean(bandwidth) / 3000.0),               # bandwidth
        min(1.0, np.mean(rolloff) / 8000.0),                 # rolloff
        min(1.0, np.mean(flatness) * 2.0),                   # flatness (noise-likeness)
        min(1.0, np.mean(low)), min(1.0, np.mean(mid)), min(1.0, np.mean(high)),
        min(1.0, np.mean(flux) / 2.0), min(1.0, np.std(flux)),
        min(1.0, max(0.0, snr / 40.0)),                      # SNR proxy
        min(1.0, max(0.0, pitch)),                           # periodicity
        min(1.0, mod),                                       # modulation
        min(1.0, np.mean(np.abs(x) > 0.99)),                 # clipping
    ], np.float32)
    return np.clip(vals, 0.0, 1.0)


# --------------------------------------------------------------------------
# metrics
# --------------------------------------------------------------------------
def l2_normalize(x, eps=1e-8):
    x = np.asarray(x, np.float32)
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), eps)


def knn_metrics(x_tr, y_tr, x_te, y_te):
    xt, xtr = l2_normalize(x_te), l2_normalize(x_tr)
    sims = xt @ xtr.T
    top = np.argsort(-sims, axis=1)[:, :5]
    return {"knn_top1": float((y_tr[top[:, 0]] == y_te).mean()),
            "knn_top5": float(np.mean([y_te[i] in y_tr[top[i]] for i in range(len(y_te))]))}


def ridge_probe(x_tr, y_tr, x_te, y_te, lam=1e-2):
    classes = int(y_tr.max()) + 1
    X, Xt = l2_normalize(x_tr), l2_normalize(x_te)
    Y = np.zeros((len(y_tr), classes), np.float32)
    Y[np.arange(len(y_tr)), y_tr] = 1.0
    W = np.linalg.solve(X.T @ X + lam * np.eye(X.shape[1], dtype=np.float32), X.T @ Y)
    scores = Xt @ W
    mse = float(((scores - np.eye(classes, dtype=np.float32)[y_te]) ** 2).mean())
    return {"linear_probe_acc": float((scores.argmax(axis=1) == y_te).mean()),
            "linear_probe_mse": mse}


def full_metrics(tr_x, tr_y, te_x, te_y):
    m = knn_metrics(tr_x, tr_y, te_x, te_y)
    m.update(ridge_probe(tr_x, tr_y, te_x, te_y))
    return m


def paired_metrics(pred, clean):
    P, C = l2_normalize(pred), l2_normalize(clean)
    sims = P @ C.T
    order = np.argsort(-sims, axis=1)
    n = len(P)
    return {"paired_top1": float((order[:, 0] == np.arange(n)).mean()),
            "paired_top5": float(np.mean([i in order[i, :5] for i in range(n)])),
            "concept_cosine": float((P * C).sum(axis=1).mean())}


def load_noise_files(noise_dir):
    files = []
    for dp, _dn, fns in os.walk(noise_dir):
        files.extend(os.path.join(dp, f) for f in fns if f.lower().endswith(".wav"))
    return sorted(files)


_NOISE = {}


def mix_noise(clean, rng, noise_files, snr_db):
    n = clean.size
    for _try in range(8):
        p = noise_files[rng.randrange(len(noise_files))]
        if p not in _NOISE:
            _NOISE[p] = read_wav_any(p)
        a = _NOISE[p]
        if a is None or a.size < n:
            continue
        off = rng.randrange(0, a.size - n + 1)
        noise = a[off:off + n]
        cr = np.sqrt(np.mean(clean ** 2) + 1e-12)
        nr = np.sqrt(np.mean(noise ** 2) + 1e-12)
        out = clean + noise * (cr / nr) / (10.0 ** (snr_db / 20.0))
        m = np.max(np.abs(out))
        if m > 1.0:
            out = out / m
        return out.astype(np.float32)
    return clean.astype(np.float32)


# --------------------------------------------------------------------------
# pretrained base features
# --------------------------------------------------------------------------
def load_base(base_dir):
    from transformers import Wav2Vec2Model
    model = Wav2Vec2Model.from_pretrained(base_dir, add_adapter=False)
    model.eval()
    for p in model.parameters():
        p.requires_grad = False
    return model


@torch.no_grad()
def base_features(model, waves, batch=8, log=print, tag=""):
    out = []
    t0 = time.time()
    for s in range(0, len(waves), batch):
        chunk = waves[s:s + batch]
        x = torch.from_numpy(np.stack(chunk).astype(np.float32))          # [B,16000]
        x = (x - x.mean(1, keepdim=True)) / (x.std(1, keepdim=True) + 1e-7)
        h = model(x).last_hidden_state.mean(1)                            # [B,768]
        out.append(h.cpu().numpy())
        if s % (batch * 100) == 0 and s:
            log("  %s features %d/%d (%.0fs)" % (tag, s, len(waves), time.time() - t0))
    return np.concatenate(out, 0)


# --------------------------------------------------------------------------
# trainable adapter (128-d projection + env-state head)
# --------------------------------------------------------------------------
class Adapter(nn.Module):
    def __init__(self, in_dim=768, dim=DIM, hidden=256, env_dim=ENV_DIM, dropout=0.1):
        super().__init__()
        self.proj = nn.Sequential(nn.Linear(in_dim, hidden), nn.GELU(), nn.Dropout(dropout),
                                  nn.Linear(hidden, dim), nn.BatchNorm1d(dim))
        self.env = nn.Linear(dim, env_dim)

    def embed(self, h):
        return self.proj(h)


def infonce(audio, text, temp=0.1):
    a = F.normalize(audio, dim=1)
    t = F.normalize(text, dim=1)
    logits = a @ t.t() / temp
    tgt = torch.arange(a.shape[0])
    return 0.5 * (F.cross_entropy(logits, tgt) + F.cross_entropy(logits.t(), tgt))


def train_adapter(seed, tr_h, y_tr, tr_text, tr_env, va_h, y_va, epochs, batch, lr, wd,
                  lam_text, lam_env, n_classes, log=print):
    torch.manual_seed(seed)
    np.random.seed(seed % 2 ** 31)
    adapter = Adapter(in_dim=tr_h.shape[1])
    clf = nn.Linear(DIM, n_classes)
    opt = torch.optim.AdamW(list(adapter.parameters()) + list(clf.parameters()),
                            lr=lr, weight_decay=wd)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    X = torch.from_numpy(tr_h)
    Y = torch.from_numpy(y_tr)
    Tt = torch.from_numpy(tr_text)
    Env = torch.from_numpy(tr_env)
    Xv = torch.from_numpy(va_h)
    yv = torch.from_numpy(y_va)
    n = X.shape[0]
    best = (-1.0, 0, None)
    curve = []
    t0 = time.time()
    for epoch in range(1, epochs + 1):
        adapter.train()
        order = torch.randperm(n)
        stats = np.zeros(3)
        steps = 0
        for s in range(0, n, batch):
            idx = order[s:s + batch]
            e = adapter.embed(X[idx])
            ce = F.cross_entropy(clf(e), Y[idx])
            nce = infonce(e, Tt[idx])
            env = F.mse_loss(torch.sigmoid(adapter.env(e)), Env[idx])
            loss = ce + lam_text * nce + lam_env * env
            opt.zero_grad()
            loss.backward()
            opt.step()
            stats += [ce.item(), nce.item(), env.item()]
            steps += 1
        sched.step()
        adapter.eval()
        with torch.no_grad():
            va_acc = (clf(adapter.embed(Xv)).argmax(1) == yv).float().mean().item()
        curve.append({"epoch": epoch, "ce": stats[0] / steps, "nce": stats[1] / steps,
                      "env_mse": stats[2] / steps, "val_intent_acc": va_acc})
        if va_acc > best[0]:
            best = (va_acc, epoch, {k: v.detach().clone() for k, v in adapter.state_dict().items()})
    adapter.load_state_dict(best[2])
    return adapter, curve, best[1], time.time() - t0


def train_mlp_probe(seed, tr_h, y_tr, va_h, y_va, epochs, batch, lr, n_classes):
    torch.manual_seed(seed)
    net = nn.Sequential(nn.Linear(tr_h.shape[1], 256), nn.ReLU(), nn.Dropout(0.1),
                        nn.Linear(256, n_classes))
    opt = torch.optim.AdamW(net.parameters(), lr=lr, weight_decay=1e-4)
    X = torch.from_numpy(tr_h)
    Y = torch.from_numpy(y_tr)
    Xv, yv = torch.from_numpy(va_h), torch.from_numpy(y_va)
    n = X.shape[0]
    best = (-1.0, None)
    for epoch in range(epochs):
        net.train()
        order = torch.randperm(n)
        for s in range(0, n, batch):
            idx = order[s:s + batch]
            loss = F.cross_entropy(net(X[idx]), Y[idx])
            opt.zero_grad()
            loss.backward()
            opt.step()
        net.eval()
        with torch.no_grad():
            acc = (net(Xv).argmax(1) == yv).float().mean().item()
        if acc > best[0]:
            best = (acc, {k: v.detach().clone() for k, v in net.state_dict().items()})
    net.load_state_dict(best[1])
    return net


# --------------------------------------------------------------------------
# export
# --------------------------------------------------------------------------
class ExportModel(nn.Module):
    def __init__(self, base, adapter):
        super().__init__()
        self.base = base
        self.adapter = adapter

    def forward(self, waveform):
        # waveform: [B,1,1,16000]
        x = waveform.reshape(waveform.shape[0], -1)
        x = (x - x.mean(1, keepdim=True)) / (x.std(1, keepdim=True) + 1e-7)
        h = self.base(x).last_hidden_state.mean(1)
        e = self.adapter.embed(h)
        s = torch.sigmoid(self.adapter.env(e))
        return e.reshape(e.shape[0], DIM, 1, 1), s


def export_onnx(base, adapter, out_dir, log=print):
    os.makedirs(out_dir, exist_ok=True)
    model = ExportModel(base, adapter.eval()).eval().cpu()
    dummy = torch.zeros(1, 1, 1, SAMPLES, dtype=torch.float32)
    path = os.path.join(out_dir, "best.onnx")
    kw = dict(input_names=["waveform"], output_names=["concept", "world_state"],
              opset_version=14, do_constant_folding=True,
              dynamic_axes={"waveform": {0: "batch"}, "concept": {0: "batch"},
                            "world_state": {0: "batch"}})
    t0 = time.time()
    try:
        torch.onnx.export(model, dummy, path, dynamo=False, **kw)
    except TypeError:
        torch.onnx.export(model, dummy, path, **kw)
    log("  exported %s (%.1f MB, %.0fs)" % (path, os.path.getsize(path) / 1e6, time.time() - t0))
    return path


def sha256_file(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base-dir", default="runtime_store/models/audio_encoder/base_wav2vec2_base_960h")
    ap.add_argument("--dataset-dir", default="runtime_store/datasets/audio/fluent_speech_commands/extracted")
    ap.add_argument("--out", default="runtime_store/models/audio_encoder")
    ap.add_argument("--run-name", default=None)
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--wd", type=float, default=1e-4)
    ap.add_argument("--lambda-text", type=float, default=0.5)
    ap.add_argument("--lambda-env", type=float, default=0.5)
    ap.add_argument("--seeds", default="20261118,20261119,20261120")
    ap.add_argument("--threads", type=int, default=32)
    ap.add_argument("--feature-batch", type=int, default=8)
    ap.add_argument("--limit-train", type=int, default=0)
    ap.add_argument("--limit-eval", type=int, default=0)
    args = ap.parse_args(argv)
    args.seeds = [int(s) for s in args.seeds.split(",") if s.strip()]
    root = os.path.abspath(args.root)
    os.chdir(root)
    torch.set_num_threads(args.threads)
    ts = args.run_name or _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(root, args.out, ts)
    os.makedirs(out_dir, exist_ok=True)
    log = lambda m: print("[enc] %s" % m, flush=True)
    base_dir = os.path.join(root, args.base_dir)
    log("torch %s | base=%s | out=%s" % (torch.__version__, args.base_dir, args.out + "/" + ts))


    ds = os.path.join(root, args.dataset_dir)
    rows = read_fsc_csvs(find_fsc_root(ds))
    labels = sorted({r["label_str"] for r in rows["train"]})
    l2i = {l: i for i, l in enumerate(labels)}
    splits = {s: [r for r in rows[s] if r["label_str"] in l2i] for s in ("train", "valid", "test")}
    if args.limit_train:
        splits["train"] = splits["train"][:args.limit_train]
    if args.limit_eval:
        for s in ("valid", "test"):
            splits[s] = splits[s][:args.limit_eval]
    n_classes = len(labels)
    log("classes=%d train=%d valid=%d test=%d" %
        (n_classes, len(splits["train"]), len(splits["valid"]), len(splits["test"])))

    # ---- waveforms + env teachers + text embeddings ----
    wave_tr, y_tr, text_tr, env_tr = [], [], [], []
    for r in splits["train"]:
        a = read_wav_any(r["path"])
        w = center_crop(a)
        wave_tr.append(w)
        y_tr.append(l2i[r["label_str"]])
        text_tr.append(text_embedding(r["transcription"] or r["label_str"]))
        env_tr.append(env_state(w))
    y_tr = np.array(y_tr, np.int64)
    text_tr = np.array(text_tr, np.float32)
    env_tr = np.array(env_tr, np.float32)
    va_wave, y_va = [], []
    for r in splits["valid"]:
        va_wave.append(center_crop(read_wav_any(r["path"])))
        y_va.append(l2i[r["label_str"]])
    y_va = np.array(y_va, np.int64)
    te_wave3, te_first, y_te, env_te = [], [], [], []
    for r in splits["test"]:
        a = read_wav_any(r["path"])
        te_wave3.append(three_crops(a))
        te_first.append(a[:SAMPLES] if a.size > SAMPLES else center_crop(a))
        y_te.append(l2i[r["label_str"]])
        env_te.append(env_state(center_crop(a)))
    y_te = np.array(y_te, np.int64)
    env_te = np.array(env_te, np.float32)

    # ---- frozen base features (cached) ----
    base = None
    cache = os.path.join(out_dir, "base_features.npz")
    if os.path.isfile(cache):
        z = np.load(cache)
        h_tr, h_va, h_te3, h_te1 = z["h_tr"], z["h_va"], z["h_te3"], z["h_te1"]
        log("loaded base feature cache %s" % cache)
    else:
        t0 = time.time()
        log("loading frozen base %s ..." % args.base_dir)
        base = load_base(base_dir)
        h_tr = base_features(base, wave_tr, args.feature_batch, log=log, tag="train")
        h_va = base_features(base, va_wave, args.feature_batch, log=log, tag="valid")
        te_crops = [w for triple in te_wave3 for w in triple]
        h_te_c = base_features(base, te_crops, args.feature_batch, log=log, tag="test3")
        h_te3 = h_te_c.reshape(len(te_wave3), 3, -1).mean(1)
        h_te1 = base_features(base, te_first, args.feature_batch, log=log, tag="test_first")
        np.savez_compressed(cache, h_tr=h_tr, h_va=h_va, h_te3=h_te3, h_te1=h_te1)
        log("base features done in %.0fs (train %s, test %s)" %
            (time.time() - t0, h_tr.shape, h_te3.shape))
    if base is None:
        base = load_base(base_dir)  # for export later

    # ---- (i-probe) linear + MLP probe on frozen base features ----
    probe_lin = full_metrics(h_tr, y_tr, h_te3, y_te)
    log("linear probe (frozen base 768-d): %s" %
        {k: round(v, 4) for k, v in probe_lin.items()})
    mlp_probe_metrics = []
    for seed in args.seeds:
        net = train_mlp_probe(seed, h_tr, y_tr, h_va, y_va, 30, 256, 1e-3, n_classes)
        net.eval()
        with torch.no_grad():
            tr_e = net[0:2](torch.from_numpy(h_tr))
            te_e = net[0:2](torch.from_numpy(h_te3))
        m = full_metrics(tr_e.numpy(), y_tr, te_e.numpy(), y_te)
        mlp_probe_metrics.append({"seed": seed, **{k: float(v) for k, v in m.items()}})
    probe_agg = {k: {"mean": float(np.mean([r[k] for r in mlp_probe_metrics])),
                     "sd": float(np.std([r[k] for r in mlp_probe_metrics], ddof=1))}
                 for k in ("knn_top1", "knn_top5", "linear_probe_acc")}
    log("MLP probe (frozen base): %s" %
        {k: (round(v["mean"], 4), round(v["sd"], 4)) for k, v in probe_agg.items()})

    # ---- (i-iii) adapter training (3 seeds) ----
    runs, adapters = [], {}
    for seed in args.seeds:
        log("training adapter seed %d ..." % seed)
        adapter, curve, best_ep, train_s = train_adapter(
            seed, h_tr, y_tr, text_tr, env_tr, h_va, y_va, args.epochs, args.batch,
            args.lr, args.wd, args.lambda_text, args.lambda_env, n_classes, log=log)
        adapter.eval()
        with torch.no_grad():
            tr_e = adapter.embed(torch.from_numpy(h_tr)).numpy()
            te_e = adapter.embed(torch.from_numpy(h_te3)).numpy()
            te_e1 = adapter.embed(torch.from_numpy(h_te1)).numpy()
            env_pred = torch.sigmoid(adapter.env(torch.from_numpy(te_e))).numpy()
        m = full_metrics(tr_e, y_tr, te_e, y_te)
        env_m = full_metrics(tr_e, y_tr, te_e1, y_te)  # runtime-like first-1s protocol
        env_quality = {"env_cosine": float(np.mean(np.sum(l2_normalize(env_pred) * l2_normalize(env_te), 1))),
                       "env_mse": float(np.mean((env_pred - env_te) ** 2))}
        runs.append({"seed": seed, "params": int(sum(p.numel() for p in adapter.parameters())),
                     "train_time_s": round(train_s, 1), "best_epoch": best_ep,
                     "final_val_intent_acc": curve[-1]["val_intent_acc"],
                     **{k: float(v) for k, v in m.items()}, **env_quality,
                     "runtime_like_first_1s": {k: float(v) for k, v in env_m.items()}})
        adapters[seed] = adapter
        log("  seed %d: top1=%.4f top5=%.4f probe=%.4f env_cos=%.3f (train %.0fs)" %
            (seed, m["knn_top1"], m["knn_top5"], m["linear_probe_acc"],
             env_quality["env_cosine"], train_s))

    agg = {k: {"mean": float(np.mean([r[k] for r in runs])),
               "sd": float(np.std([r[k] for r in runs], ddof=1)),
               "per_seed": [r[k] for r in runs]}
           for k in ("knn_top1", "knn_top5", "linear_probe_acc", "env_cosine", "env_mse")}
    # gate vs current frozen IO encoder (best head-round numbers) AND vs its raw baseline
    frozen_ref = {"knn_top1": 0.0339, "knn_top5": 0.1559, "linear_probe_acc": 0.0378}
    gate = all(agg[k]["mean"] > frozen_ref[k] for k in frozen_ref)
    verdict = "DEPLOY" if gate else "NOT DEPLOY"
    log("adapter 3-seed: %s" % {k: (round(v["mean"], 4), round(v["sd"], 4)) for k, v in agg.items()})
    log("GATE vs frozen-ref %s -> %s" % (frozen_ref, verdict))

    # ---- (iv) 0 dB denoise secondary (best seed) ----
    best_seed = max(runs, key=lambda r: r["knn_top1"])["seed"]
    best_adapter = adapters[best_seed]
    import random as _random
    noise_files = load_noise_files(os.path.join(root, "runtime_store/datasets/musan_extracted/musan/noise"))
    rng = _random.Random(SEED_BASE + 13)
    noisy_crops = []
    for triple in te_wave3:
        noisy_crops.append([mix_noise(np.asarray(w, np.float32), rng, noise_files, 0.0) for w in triple])
    base.eval()
    with torch.no_grad():
        hn = base_features(base, [w for t in noisy_crops for w in t], 128, log=lambda m: None, tag="noisy")
    hn = hn.reshape(len(te_wave3), 3, -1).mean(1)
    with torch.no_grad():
        clean_emb = best_adapter.embed(torch.from_numpy(h_te3)).numpy()
        noisy_emb = best_adapter.embed(torch.from_numpy(hn)).numpy()
    denoise = paired_metrics(noisy_emb, clean_emb)
    log("denoise@0dB secondary (adapter, best seed): %s" %
        {k: round(v, 4) for k, v in denoise.items()})

    # ---- export ----
    onnx_path = None
    onnx_error = ""
    try:
        onnx_path = export_onnx(base, best_adapter, out_dir, log=log)
    except Exception as exc:  # keep numeric results even if export fails
        onnx_error = "%s: %s" % (type(exc).__name__, exc)
        log("ONNX EXPORT FAILED: %s" % onnx_error)
    np.savez(os.path.join(out_dir, "adapter.weights.npz"),
             **{k: v.detach().cpu().numpy() for k, v in best_adapter.state_dict().items()})
    adapter_npz = os.path.join(out_dir, "adapter.weights.npz")
    export_info = {"onnx": None, "onnx_bytes": 0, "onnx_sha256": "", "onnx_error": onnx_error}
    if onnx_path:
        export_info = {
            "onnx": os.path.relpath(onnx_path, root).replace(os.sep, "/"),
            "onnx_bytes": os.path.getsize(onnx_path),
            "onnx_sha256": sha256_file(onnx_path),
            "onnx_error": "",
        }

    model_manifest = {
        "name": "audio_16k_wav2vec2_adapter", "model_name": "audio_encoder_w2v",
        "modality": "speech", "concept_dim": DIM, "chunk_size": SAMPLES,
        "input_name": "waveform", "input_shape": [1, 1, 1, SAMPLES],
        "output_name": "concept", "output_shape": [1, DIM, 1, 1],
        "aux_output_name": "world_state", "aux_output_shape": [1, ENV_DIM],
        "sample_rate": 16000,
        "base_model": "facebook/wav2vec2-base-960h (Apache-2.0)",
        "source": "tools/audio_train_encoder.py on Fluent Speech Commands (CC BY-NC 4.0)",
    }
    with open(os.path.join(out_dir, "model.manifest.json"), "w", encoding="utf-8") as f:
        json.dump(model_manifest, f, indent=2)

    # base provenance (downloaded files)
    base_files = {}
    for f in sorted(os.listdir(base_dir)):
        p = os.path.join(base_dir, f)
        if os.path.isfile(p):
            base_files[f] = {"bytes": os.path.getsize(p), "sha256": sha256_file(p)}
    provenance = {}
    for p in (os.path.join(ds, "provenance.json"),
              os.path.join(os.path.dirname(ds), "provenance.json")):
        if os.path.isfile(p):
            provenance = json.load(open(p, encoding="utf-8"))
            break
    manifest = {
        "tool": "tools/audio_train_encoder.py",
        "createdUtc": _dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "design_intent": "audio IO encoder for UNDERSTANDING (intent + environment/state) "
                         "that can feed the world-model module; fine-tuned FROM a pretrained "
                         "base, not trained from scratch (user correction 2026-11-18)",
        "modality": "audio", "verdict": verdict, "gate_pass": bool(gate),
        "gate": "3-seed adapter mean must beat current frozen IO encoder on held-out intent "
                "top-1/top-5/ridge probe: > 3.39% / 15.59% / 3.78%",
        "frozen_reference": frozen_ref,
        "base": {
            "id": "facebook/wav2vec2-base-960h",
            "licence": "Apache-2.0",
            "downloaded_from": "https://hf-mirror.com/facebook/wav2vec2-base-960h/resolve/main/",
            "local_dir": args.base_dir,
            "files": base_files,
            "params": int(sum(p.numel() for p in base.parameters())),
            "frozen": True,
            "full_finetune_on_cpu": "NOT ATTEMPTED (95M params; CPU-infeasible in budget). "
                                    "GPU estimate: 0.3-1.0 A100-GPU-hour for ~10 epochs on "
                                    "23k 1s utterances (rough, +/-2x); GTX 1660S-class: "
                                    "~8-20 GPU-hours. Memory for full FT ~4-6 GB VRAM.",
        },
        "adapter": {
            "architecture": "Linear(768->256)+GELU+Dropout(0.1)+Linear(256->128)+BN128, "
                            "plus env head Linear(128->16)",
            "params": int(sum(p.numel() for p in best_adapter.parameters())),
            "dim_out": DIM, "env_dim": ENV_DIM,
            "weights": os.path.relpath(adapter_npz, root).replace(os.sep, "/"),
            "weights_sha256": sha256_file(adapter_npz),
        },
        "export": {**export_info,
            "onnx_io": {
                "input": {"name": "waveform", "shape": [1, 1, 1, SAMPLES],
                          "dtype": "float32",
                          "note": "raw 16 kHz mono float in [-1,1]; model normalises "
                                  "per-utterance internally (zero mean/unit var)"},
                "outputs": [
                    {"name": "concept", "shape": [1, DIM, 1, 1], "dtype": "float32",
                     "role": "primary concept, same contract as current best.onnx"},
                    {"name": "world_state", "shape": [1, ENV_DIM], "dtype": "float32",
                     "role": "optional environment/state vector for the world-model module"},
                ],
            },
            "base_plus_adapter": True,
        },
        "training": {
            "objective": "intent CE (31-way) + 0.5*InfoNCE(audio128, char-ngram text 128) "
                         "+ 0.5*MSE(env_head, 16-d scene-state teacher)",
            "epochs": args.epochs, "batch": args.batch, "lr": args.lr, "wd": args.wd,
            "seeds": args.seeds, "early_stop": "official FSC valid intent acc",
            "cpu_only": True, "torch": torch.__version__, "threads": args.threads,
        },
        "data": {"corpus": "Fluent Speech Commands (local)", "classes": labels,
                 "split": "official FSC speaker-independent train/valid/test",
                 "train": len(y_tr), "valid": len(y_va), "test": len(y_te),
                 "provenance": provenance},
        "env_state_teacher": {
            "dim": ENV_DIM,
            "fields": ["loudness", "dynamics", "zero_crossing", "spectral_centroid",
                       "spectral_bandwidth", "spectral_rolloff", "spectral_flatness",
                       "low_band_ratio", "mid_band_ratio", "high_band_ratio", "spectral_flux_mean",
                       "spectral_flux_std", "snr_proxy", "periodicity", "modulation_4hz",
                       "clipping"],
            "world_model_link": "16-d acoustic-scene state is intended as the audio evidence "
                                "channel for the world model (multimodal_world_model.* encodes "
                                "sensory evidence; product-side wiring needed). Exposed as the "
                                "optional ONNX output world_state.",
        },
        "metrics": {"linear_probe_frozen_base": {k: float(v) for k, v in probe_lin.items()},
                    "mlp_probe_frozen_base": {k: ({"mean": v["mean"], "sd": v["sd"]})
                                              for k, v in probe_agg.items()},
                    "adapter_3seed": agg,
                    "denoise_0dB_secondary_best_seed": denoise,
                    "chance": 1.0 / n_classes,
                    "majority": float(np.bincount(y_te, minlength=n_classes).max()) / len(y_te)},
        "seeds_runs": runs,
        "cpp_contract": {
            "config_key": "jepa.speech.encoderCheckpoint",
            "config_value_example": "runtime_store/models/audio_encoder/%s/best.onnx" % ts,
            "input": "waveform [1,1,1,16000] float32 (raw 16 kHz samples in [-1,1])",
            "output": "concept [1,128,1,1] float32 (same name/shape as current best.onnx); "
                      "optional second output world_state [1,16] can be ignored by the current "
                      "AudioLocalOnnxModel (it requests only the manifest's output_name).",
            "loader": "audio_model.cpp resolveOnnxModelPath(): prefer jepa.speech.encoderCheckpoint "
                      "when set and the file exists; else fall back to the current "
                      "additive_jepa/speech_encoder/best.onnx (fail-open on any load/shape error).",
            "model_manifest": "model.manifest.json in the same directory (C++-compatible keys).",
            "memory_note": "ONNX ~%.0f MB; larger and slower per call than the current "
                            "1.5 MB / ~1 ms CPU best.onnx. Measure end-to-end before switching "
                            "the default." % (export_info["onnx_bytes"] / 1e6),
        },
    }
    mpath = os.path.join(out_dir, "manifest.json")
    with open(mpath, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    log("manifest: %s" % mpath)
    log("VERDICT: %s" % verdict)
    return 0


if __name__ == "__main__":
    sys.exit(main())
