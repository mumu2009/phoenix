#!/usr/bin/env python3
"""lnn_fair_bench.py - budget-matched fair comparison of continuous-time / liquid
architectures vs classical baselines, per doc/v10.1/lnn_fair_protocol.md (v2).

Datasets (source/clip splits, never frame splits):
  D1  600 HMDB51 clips x 24 frames, live 128-d concepts
  D2  100 HMDB51 clips x  8 frames, LLaVA 576x4096 frame means
  D3  510 Qwen2-Audio 16-frame windows / 30 FSC wavs x 3 conditions, 4096-d
  D4  2000 synthetic non-stationary regime sequences x 32 steps, irregular dt

All models see the same train-fitted PCA input (p ~ sqrt(B), capped by train
frame count), are trained with the same batch/steps/data/masks, and are matched
to trainable params within +/-10% of B in {1k,10k,100k}. We also record analytic
FLOPs/step, measured CPU ms/step and training wall time.

Metrics: native one-step MSE/cos, irregular-dt MSE (30% drops), autoregressive
rollout H (D1/D3/D4=8, D2=4), few-shot adaptation (5 SGD steps on a new clip),
cross-seed stability; per-source arrays are saved for paired bootstrap.

Run (one process per dataset; ~4 threads each):
  runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\lnn_fair_bench.py --dataset D1
  ... --dataset D2 / D3 / D4
LR pilot (writes build/tmp/lnn_fair/lr_pilot.json, run once before the full run):
  ... tools\\lnn_fair_bench.py --pilot-lr
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import sys
import time

import numpy as np
import torch
import torch.nn as nn

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "build", "tmp", "lnn_fair")
SPLIT_SEED = 7
BUDGETS = (1000, 10000, 100000)
SEEDS = (0, 1, 2)
ARCHS = ("identity", "mean", "linear", "mlp", "gru", "trans", "ltc", "cfc", "s4")
CAND = ("ltc", "cfc", "s4")
CLASSIC = ("identity", "mean", "linear", "mlp", "gru")
TRAINABLE_CLASSIC = ("linear", "mlp", "gru")
WIDTHS = tuple(range(2, 515, 2))
BATCH = 64
MAX_STEPS = 800
DROP_PROB = 0.5
DROP_RATE = 0.3
K_EULER = 4
LR_GRID = (1e-3, 3e-3, 1e-2)
LR_DEFAULT = {a: 3e-3 for a in ("mlp", "gru", "trans", "ltc", "cfc", "s4")}
ARCH_ID = {a: i for i, a in enumerate(ARCHS)}
ROLLOUT = {"D1": (4, 8), "D2": (2, 4), "D3": (4, 8), "D4": (4, 8)}
FEWSHOT_MAX = 120


def log(m):
    print("[fair] " + m, flush=True)


# ===================================================================== data
def load_dataset(name):
    if name == "D1":
        path = os.path.join(OUT, "live128_T24_600.npz")
        z = np.load(path, allow_pickle=True)
        seqs = z["live128"].astype(np.float32)
        sources = np.arange(len(seqs), dtype=np.int32)
        dt = np.ones(seqs.shape[:2], np.float32)
        meta = {"name": "D1_video_live128", "n_seq": len(seqs),
                "d_in": int(seqs.shape[-1]), "T": int(seqs.shape[1]),
                "source_kind": "clip", "labels": z["labels"].tolist(),
                "paths": z["paths"].tolist()}
    elif name == "D2":
        path = os.path.join(OUT, "matrix_T8_100", "l2_shard_0.npz")
        z = np.load(path, allow_pickle=True)
        seqs = z["frame_means"].astype(np.float32)
        sources = np.arange(len(seqs), dtype=np.int32)
        dt = np.ones(seqs.shape[:2], np.float32)
        meta = {"name": "D2_llava4096", "n_seq": len(seqs),
                "d_in": int(seqs.shape[-1]), "T": int(seqs.shape[1]),
                "source_kind": "clip", "labels": z["labels"].tolist(),
                "paths": [str(p) for p in z["paths"]], "path": path}
    elif name == "D3":
        path = os.path.join(OUT, "audio_qwen4096_T16_win510.npz")
        z = np.load(path, allow_pickle=True)
        seqs = z["seq"].astype(np.float32)
        sources = z["source"].astype(np.int32)
        dt = np.ones(seqs.shape[:2], np.float32)
        meta = {"name": "D3_audio_qwen4096", "n_seq": len(seqs),
                "d_in": int(seqs.shape[-1]), "T": int(seqs.shape[1]),
                "source_kind": "wav", "n_sources": int(len(np.unique(sources))),
                "conditions": z["cond"].tolist(), "path": path}
    elif name == "D4":
        path = os.path.join(OUT, "synth_regime_T32_2000.npz")
        z = np.load(path, allow_pickle=True)
        seqs = z["X"].astype(np.float32)
        sources = np.arange(len(seqs), dtype=np.int32)
        dt = z["dt"].astype(np.float32)
        meta = {"name": "D4_synthetic_regime", "n_seq": len(seqs),
                "d_in": int(seqs.shape[-1]), "T": int(seqs.shape[1]),
                "source_kind": "sequence", "regime": z["regime"].tolist()[:50],
                "path": path}
    else:
        raise SystemExit("unknown dataset %s" % name)
    if not os.path.isfile(path):
        raise SystemExit("missing %s (see tools/lnn_fair_data.py)" % path)
    return {"seqs": seqs, "dt": dt, "sources": sources, "d_in": seqs.shape[-1],
            "T": seqs.shape[1], "meta": meta}


def split_by_source(sources, seed=SPLIT_SEED, frac=0.7):
    uniq = np.unique(sources)
    rng = np.random.RandomState(seed)
    perm = rng.permutation(len(uniq))
    n_tr = int(round(frac * len(uniq)))
    tr_src = set(uniq[perm[:n_tr]].tolist())
    te_src = set(uniq[perm[n_tr:]].tolist())
    tr = np.array([i for i, s in enumerate(sources) if s in tr_src], np.int64)
    te = np.array([i for i, s in enumerate(sources) if s in te_src], np.int64)
    return tr, te, sorted(tr_src), sorted(te_src)


def val_split(sources, train_idx, seed=5, frac=0.15):
    srcs = np.unique(sources[train_idx])
    rng = np.random.RandomState(seed)
    perm = rng.permutation(len(srcs))
    n_val = max(1, int(round(frac * len(srcs))))
    val_src = set(srcs[perm[:n_val]].tolist())
    val = np.array([i for i in train_idx if sources[i] in val_src], np.int64)
    fit = np.array([i for i in train_idx if sources[i] not in val_src], np.int64)
    return fit, val


def _randomized_pca(F, p, seed=0, oversample=8, n_iter=2):
    n, d = F.shape
    q = min(p + oversample, n, d)
    rng = np.random.RandomState(seed)
    Om = rng.randn(d, q).astype(np.float32)
    Q, _ = np.linalg.qr(F @ Om)
    for _ in range(n_iter):
        Q, _ = np.linalg.qr(F.T @ Q)
        Q, _ = np.linalg.qr(F @ Q)
    B = Q.T @ F
    _, S, Vt = np.linalg.svd(B, full_matrices=False)
    return Vt[:p].astype(np.float32), S


class Projection:
    def __init__(self, seqs, train_idx, p, seed=0):
        d = seqs.shape[-1]
        F = seqs[train_idx].reshape(-1, d).astype(np.float32)
        self.mu = F.mean(0).astype(np.float32)
        Fc = F - self.mu
        if len(Fc) > 2000:
            comps, S = _randomized_pca(Fc, p, seed)
            total = float((Fc.astype(np.float64) ** 2).sum())
            self.explained = float((S.astype(np.float64) ** 2).sum() / max(1e-12, total))
        else:
            _, S, Vt = np.linalg.svd(Fc, full_matrices=False)
            comps = Vt[:p].astype(np.float32)
            total = float((S.astype(np.float64) ** 2).sum())
            self.explained = float((S[:p].astype(np.float64) ** 2).sum() / max(1e-12, total))
        self.comps = comps
        Ztr = ((seqs[train_idx] - self.mu).reshape(-1, d) @ comps.T)
        self.zm = Ztr.mean(0).astype(np.float32)
        # GLOBAL scalar scale, not per-component 1/std: PCA components are
        # variance-ordered, so dividing each by its own std amplifies near-zero
        # tail components and makes the metric noise-dominated (verified with a
        # generator oracle: raw error 0.003 became MSE 0.735 under per-dim 1/std).
        self.z_scale = float(np.sqrt(np.mean(Ztr.var(0)))) + 1e-6

    def transform(self, seqs):
        d = seqs.shape[-1]
        Z = ((seqs - self.mu).reshape(-1, d) @ self.comps.T - self.zm) / self.z_scale
        return Z.reshape(seqs.shape[0], seqs.shape[1], -1).astype(np.float32)


def pick_p(B, d_in, n_train_frames):
    return int(min(d_in, max(8, int(round(math.sqrt(B)))),
                   max(8, n_train_frames // 4)))


# ===================================================================== models
def _sinusoidal(T, h):
    pos = np.arange(T)[:, None]
    div = np.exp(np.arange(0, h, 2) * (-math.log(10000.0) / h))
    pe = np.zeros((T, h), np.float32)
    pe[:, 0::2] = np.sin(pos * div)
    pe[:, 1::2] = np.cos(pos * div[:pe[:, 1::2].shape[1]])
    return torch.from_numpy(pe)


class IdentityTorch(nn.Module):
    params = 0
    flops = 0

    def forward(self, X, dt, valid=None):
        return X[:, :-1]


class MeanTorch(nn.Module):
    params = 0
    flops = 0

    def __init__(self, m):
        super().__init__()
        self.register_buffer("m", torch.from_numpy(np.asarray(m, np.float32)))

    def forward(self, X, dt, valid=None):
        B, L, _ = X.shape
        return self.m.view(1, 1, -1).expand(B, L - 1, -1)


class LinearRidge(nn.Module):
    def __init__(self, W):
        super().__init__()
        self.W = nn.Parameter(torch.from_numpy(W.astype(np.float32)))
        self.params = int(W.shape[0] * W.shape[1])
        self.flops = int(2 * W.shape[0] * W.shape[1])

    def forward(self, X, dt, valid=None):
        B, L, p = X.shape
        z = torch.cat([X, dt.unsqueeze(-1), torch.ones(B, L, 1)], -1)
        return (z @ self.W)[:, :-1]


class MLPNet(nn.Module):
    def __init__(self, p, h):
        super().__init__()
        self.inp = nn.Linear(p + 1, h)
        self.out = nn.Linear(h, p)
        self.params = sum(q.numel() for q in self.parameters())
        self.flops = int(2 * ((p + 1) * h + h * p))

    def forward(self, X, dt, valid=None):
        z = torch.cat([X, dt.unsqueeze(-1)], -1)
        return self.out(torch.tanh(self.inp(z)))[:, :-1]


class GRUNet(nn.Module):
    def __init__(self, p, h):
        super().__init__()
        self.h = h
        self.x2h = nn.Linear(p + 1, 3 * h)
        self.h2h = nn.Linear(h, 3 * h)
        self.out = nn.Linear(h, p)
        self.params = sum(q.numel() for q in self.parameters())
        self.flops = int(2 * (3 * ((p + 1) * h + h * h + 2 * h) + h * p))

    def forward(self, X, dt, valid=None):
        B, L, _ = X.shape
        h = torch.zeros(B, self.h)
        outs = []
        for t in range(L - 1):
            zt = torch.cat([X[:, t], dt[:, t].unsqueeze(-1)], -1)
            gi = self.x2h(zt)
            gh = self.h2h(h)
            gz, gr, gn = torch.chunk(gi, 3, -1)
            _, _, hn = torch.chunk(gh, 3, -1)
            z = torch.sigmoid(gz)
            r = torch.sigmoid(gr)
            n = torch.tanh(gn + r * hn)
            h_new = (1.0 - z) * n + z * h
            if valid is not None:
                h = torch.where(valid[:, t].unsqueeze(-1), h_new, h)
            else:
                h = h_new
            outs.append(self.out(h))
        return torch.stack(outs, 1)


class TransNet(nn.Module):
    def __init__(self, p, h, heads=None):
        super().__init__()
        self.h = h
        if heads is None:
            heads = 4 if h % 4 == 0 else (2 if h % 2 == 0 else 1)
        self.heads = heads
        self.inp = nn.Linear(p + 1, h)
        self.ln1 = nn.LayerNorm(h)
        self.att = nn.MultiheadAttention(h, heads, batch_first=True)
        self.ln2 = nn.LayerNorm(h)
        self.ff = nn.Sequential(nn.Linear(h, 2 * h), nn.GELU(), nn.Linear(2 * h, h))
        self.out = nn.Linear(h, p)
        self.register_buffer("pe", _sinusoidal(512, h))
        self.params = sum(q.numel() for q in self.parameters())
        self.flops = int(2 * (8 * h * h + 2 * p * h))

    def forward(self, X, dt, valid=None):
        B, L, _ = X.shape
        z = torch.cat([X, dt.unsqueeze(-1)], -1)
        h = self.ln1(self.inp(z) + self.pe[:L].unsqueeze(0))
        mask = torch.triu(torch.ones(L, L, dtype=torch.bool), diagonal=1)
        a, _ = self.att(h, h, h, attn_mask=mask, need_weights=False)
        h = h + a
        h = h + self.ff(self.ln2(h))
        return self.out(h)[:, :-1]


class LTCNet(nn.Module):
    def __init__(self, p, h, K=K_EULER):
        super().__init__()
        self.h = h
        self.K = K
        self.Wa = nn.Linear(h, h)
        self.Wb = nn.Linear(p + 1, h)
        self.tau = nn.Parameter(torch.zeros(h))
        self.A = nn.Parameter(torch.zeros(h))
        self.out = nn.Linear(h, p)
        self.params = sum(q.numel() for q in self.parameters())
        self.flops = int(K * 2 * (h * h + (p + 1) * h) + 2 * h * p)

    def forward(self, X, dt, valid=None):
        B, L, _ = X.shape
        h = torch.zeros(B, self.h)
        tau = torch.nn.functional.softplus(self.tau) + 0.1
        outs = []
        for t in range(L - 1):
            x = X[:, t]
            dtv = dt[:, t].unsqueeze(-1)
            m = valid[:, t].unsqueeze(-1) if valid is not None else None
            for _ in range(self.K):
                f = torch.sigmoid(self.Wa(h) + self.Wb(torch.cat([x, dtv], -1)))
                h_new = h + (dtv / self.K) * (-(1.0 / tau + f) * h + f * self.A)
                h = torch.where(m, h_new, h) if m is not None else h_new
            outs.append(self.out(h))
        return torch.stack(outs, 1)


class CfCNet(nn.Module):
    def __init__(self, p, h):
        super().__init__()
        self.h = h
        self.Wf_h = nn.Linear(h, h)
        self.Wf_u = nn.Linear(p + 1, h)
        self.Wg_h = nn.Linear(h, h)
        self.Wg_u = nn.Linear(p + 1, h)
        self.wtau = nn.Parameter(torch.zeros(h))
        self.out = nn.Linear(h, p)
        self.params = sum(q.numel() for q in self.parameters())
        self.flops = int(2 * (2 * h * h + 2 * (p + 1) * h + h * p))

    def forward(self, X, dt, valid=None):
        B, L, _ = X.shape
        h = torch.zeros(B, self.h)
        tau = torch.nn.functional.softplus(self.wtau) + 0.1
        outs = []
        for t in range(L - 1):
            zt = torch.cat([X[:, t], dt[:, t].unsqueeze(-1)], -1)
            f = torch.sigmoid(self.Wf_h(h) + self.Wf_u(zt))
            g = torch.tanh(self.Wg_h(h) + self.Wg_u(zt))
            gate = torch.sigmoid(-(tau + f) * dt[:, t].unsqueeze(-1))
            h_new = gate * g + (1.0 - gate) * h
            if valid is not None:
                h = torch.where(valid[:, t].unsqueeze(-1), h_new, h)
            else:
                h = h_new
            outs.append(self.out(h))
        return torch.stack(outs, 1)


class S4Net(nn.Module):
    def __init__(self, p, h):
        super().__init__()
        self.h = h
        self.Wa = nn.Linear(p + 1, h)
        self.B = nn.Linear(p + 1, h)
        self.C = nn.Linear(h, p)
        self.params = sum(q.numel() for q in self.parameters())
        self.flops = int(2 * (2 * (p + 1) * h + h * p))

    def forward(self, X, dt, valid=None):
        B, L, _ = X.shape
        s = torch.zeros(B, self.h)
        outs = []
        for t in range(L - 1):
            u = torch.cat([X[:, t], dt[:, t].unsqueeze(-1)], -1)
            a = torch.exp(-torch.nn.functional.softplus(self.Wa(u)) * dt[:, t].unsqueeze(-1))
            s_new = a * s + self.B(u)
            if valid is not None:
                s = torch.where(valid[:, t].unsqueeze(-1), s_new, s)
            else:
                s = s_new
            outs.append(self.C(s))
        return torch.stack(outs, 1)


def build_model(arch, p, h):
    if arch == "mlp":
        return MLPNet(p, h)
    if arch == "gru":
        return GRUNet(p, h)
    if arch == "trans":
        return TransNet(p, h)
    if arch == "ltc":
        return LTCNet(p, h)
    if arch == "cfc":
        return CfCNet(p, h)
    if arch == "s4":
        return S4Net(p, h)
    raise ValueError(arch)


def params_analytic(arch, p, h):
    if arch == "mlp":
        return 2 * p * h + 2 * h + p
    if arch == "gru":
        return 3 * h * h + 4 * h * p + 9 * h + p
    if arch == "trans":
        return 8 * h * h + 2 * p * h + 13 * h + p
    if arch == "ltc":
        return h * h + 2 * h * (p + 1) + 3 * h + p
    if arch == "cfc":
        return 2 * h * h + 3 * h * p + 7 * h + p
    if arch == "s4":
        return 3 * h * p + 4 * h + p
    raise ValueError(arch)


def flops_analytic(arch, p, h):
    if arch == "mlp":
        return 2 * ((p + 1) * h + h * p)
    if arch == "gru":
        return 2 * (3 * ((p + 1) * h + h * h + 2 * h) + h * p)
    if arch == "trans":
        return 2 * (8 * h * h + 2 * p * h)
    if arch == "ltc":
        return K_EULER * 2 * (h * h + (p + 1) * h) + 2 * h * p
    if arch == "cfc":
        return 2 * (2 * h * h + 2 * (p + 1) * h + h * p)
    if arch == "s4":
        return 2 * (2 * (p + 1) * h + h * p)
    raise ValueError(arch)


def match_width(arch, p, B):
    """Closest width to B params; matched if within +/-10% (linear has fixed width)."""
    if arch in ("identity", "mean"):
        return None, 0, False
    if arch == "linear":
        n = p * p + 2 * p
        return None, n, abs(n - B) / B <= 0.10
    best = None
    for h in WIDTHS:
        n = params_analytic(arch, p, h)
        rel = abs(n - B) / B
        if best is None or rel < best[0]:
            best = (rel, h, n)
    return best[1], best[2], best[0] <= 0.10


def match_width_flops(arch, p, target_flops):
    best = None
    for h in WIDTHS:
        fl = flops_analytic(arch, p, h)
        rel = abs(fl - target_flops) / max(1.0, target_flops)
        if best is None or rel < best[0]:
            best = (rel, h, fl)
    return best[1], best[2], best[0] <= 0.10


# ===================================================================== packing
def make_keeps(T, rng, drop_prob=DROP_PROB, drop_rate=DROP_RATE, min_keep=3):
    if rng.rand() >= drop_prob:
        return np.arange(T)
    keep = [0] + [t for t in range(1, T - 1) if rng.rand() > drop_rate] + [T - 1]
    if len(keep) < min_keep:
        return np.arange(T)
    return np.array(keep, np.int64)


def pack_batch(Z, dt, idx, keeps, P):
    B = len(idx)
    Lmax = max(len(k) for k in keeps)
    Xb = np.zeros((B, Lmax, P), np.float32)
    DTb = np.zeros((B, Lmax), np.float32)
    Vb = np.zeros((B, Lmax), bool)
    Yb = np.zeros((B, Lmax, P), np.float32)
    Mb = np.zeros((B, Lmax), bool)
    for b, i in enumerate(idx):
        k = keeps[b]
        L = len(k)
        Xb[b, :L] = Z[i, k]
        Vb[b, :L] = True
        if L > 1:
            c = np.concatenate([[0.0], np.cumsum(dt[i])]).astype(np.float32)
            gaps = c[k[1:]] - c[k[:-1]]
            DTb[b, :L - 1] = gaps
            Yb[b, :L - 1] = Z[i, k[1:]]
            Mb[b, :L - 1] = True
    return (torch.from_numpy(Xb), torch.from_numpy(DTb), torch.from_numpy(Vb),
            torch.from_numpy(Yb), torch.from_numpy(Mb))


def train_torch(model, Z, dt, train_idx, P, lr, seed, steps, batch=BATCH):
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    n = 0
    t0 = time.time()
    epoch = 0
    while n < steps:
        rng = np.random.RandomState(seed * 100000 + epoch)
        order = rng.permutation(train_idx)
        for s in range(0, len(order), batch):
            idx = order[s:s + batch]
            keeps = [make_keeps(Z.shape[1], rng) for _ in idx]
            Xb, DTb, Vb, Yb, Mb = pack_batch(Z, dt, idx, keeps, P)
            opt.zero_grad()
            pred = model(Xb, DTb, Vb)
            Lp = pred.shape[1]
            m = Mb[:, :Lp].unsqueeze(-1).float()
            loss = ((pred - Yb[:, :Lp]) ** 2 * m).sum() / (m.sum() * P)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            opt.step()
            n += 1
            if n >= steps:
                break
        epoch += 1
    return model, time.time() - t0, n


def fit_ridge(Z, dt, train_idx, P, seed=0, lmbda=1e-2):
    rng = np.random.RandomState(seed)
    Xs, Ys = [], []
    for i in train_idx:
        T = Z.shape[1]
        Xs.append(np.concatenate([Z[i, :-1], dt[i, :-1, None]], 1))
        Ys.append(Z[i, 1:])
        keep = make_keeps(T, rng)
        if len(keep) >= 3:
            c = np.concatenate([[0.0], np.cumsum(dt[i])]).astype(np.float32)
            gaps = (c[keep[1:]] - c[keep[:-1]])[:, None]
            Xs.append(np.concatenate([Z[i, keep[:-1]], gaps], 1))
            Ys.append(Z[i, keep[1:]])
    X = np.concatenate(Xs, 0).astype(np.float64)
    Y = np.concatenate(Ys, 0).astype(np.float64)
    X = np.concatenate([X, np.ones((len(X), 1))], 1)
    A = X.T @ X + lmbda * np.eye(X.shape[1])
    W = np.linalg.solve(A, X.T @ Y)
    return W.astype(np.float32)


# ===================================================================== evaluation
def eval_packed(model, Z, dt, idx, P, mask_seed=None, chunk=256):
    """Per-source MSE + cosine on full or fixed-irregular sequences."""
    mses, coss = [], []
    for s in range(0, len(idx), chunk):
        sub = idx[s:s + chunk]
        if mask_seed is None:
            keeps = [np.arange(Z.shape[1]) for _ in sub]
        else:
            keeps = []
            for i in sub:
                rng = np.random.RandomState(int(mask_seed) + int(i))
                keeps.append(make_keeps(Z.shape[1], rng, drop_prob=1.0))
        Xb, DTb, Vb, Yb, Mb = pack_batch(Z, dt, sub, keeps, P)
        with torch.no_grad():
            pred = model(Xb, DTb, Vb)
        Lp = pred.shape[1]
        y = Yb[:, :Lp]
        m = Mb[:, :Lp]
        se = (((pred - y) ** 2) * m.unsqueeze(-1)).sum((1, 2))
        cnt = m.sum(1).clamp(min=1) * P
        mses.append((se / cnt).numpy())
        pn = pred.norm(dim=-1)
        yn = y.norm(dim=-1)
        cos = ((pred * y).sum(-1) / (pn * yn + 1e-8) * m).sum(1) / m.sum(1).clamp(min=1)
        coss.append(cos.numpy())
    return np.concatenate(mses), np.concatenate(coss)


def rollout_eval(model, Z, idx, P, t0, H, dt_native=None):
    idx = [int(i) for i in idx if Z.shape[1] >= t0 + H + 1]
    if not idx:
        return np.zeros((0, H))
    cur = Z[idx, :t0 + 1].copy()
    # observed prefix keeps its native dt; generated steps advance by dt=1.
    base_dt = (dt_native[idx, :t0 + 1] if dt_native is not None
               else np.ones((len(idx), t0 + 1), np.float32))
    errs = []
    for step in range(H):
        X = torch.from_numpy(cur)
        dt = torch.from_numpy(np.concatenate(
            [base_dt, np.ones((len(idx), step), np.float32)], 1))
        with torch.no_grad():
            pred = model(X, dt, None)[:, -1].numpy()
        tgt = Z[idx, t0 + 1 + step]
        errs.append(((pred - tgt) ** 2).mean(1))
        cur = np.concatenate([cur, pred[:, None]], 1)
    return np.stack(errs, 1)


def fewshot_eval(model, Z, idx, P, k=5, lr=1e-2, max_sources=FEWSHOT_MAX,
                 dt_native=None):
    idx = [int(i) for i in idx if Z.shape[1] >= 2 * k + 1][:max_sources]
    pre, post, diff = [], [], []
    for i in idx:
        X = torch.from_numpy(Z[i][None])
        dt = torch.from_numpy((dt_native[i][None] if dt_native is not None
                               else np.ones((1, Z.shape[1]), np.float32)))
        with torch.no_grad():
            pr = model(X, dt, None)[0].numpy()
        tgt_np = Z[i][1:]
        tgt = torch.from_numpy(tgt_np)
        pre_i = float(((pr[k:2 * k] - tgt_np[k:2 * k]) ** 2).mean())
        params = [q for q in model.parameters() if q.requires_grad]
        if params:
            clone = copy.deepcopy(model)
            clone.train()
            opt = torch.optim.Adam([q for q in clone.parameters() if q.requires_grad], lr=lr)
            for _ in range(k):
                opt.zero_grad()
                out = clone(X, dt, None)
                loss = ((out[0, :k] - tgt[:k]) ** 2).mean()
                loss.backward()
                opt.step()
            with torch.no_grad():
                pr2 = clone(X, dt, None)[0].numpy()
            post_i = float(((pr2[k:2 * k] - tgt_np[k:2 * k]) ** 2).mean())
        else:
            post_i = pre_i
        pre.append(pre_i)
        post.append(post_i)
        diff.append(pre_i - post_i)
    return {"idx": idx, "pre": pre, "post": post, "diff": diff}


def cpu_ms(model, p, n=50):
    if getattr(model, "params", 0) == 0:
        return 0.0
    X = torch.zeros(1, 8, p)
    dt = torch.ones(1, 8)
    with torch.no_grad():
        for _ in range(10):
            model(X, dt, None)
        t0 = time.perf_counter()
        for _ in range(n):
            model(X, dt, None)
    return (time.perf_counter() - t0) / n * 1000.0


# ===================================================================== run
def build_trained(arch, p, h, Z, dt, train_idx, mean_vec, lr, seed, steps):
    if arch == "identity":
        return IdentityTorch(), 0.0, 0
    if arch == "mean":
        return MeanTorch(mean_vec), 0.0, 0
    if arch == "linear":
        W = fit_ridge(Z, dt, train_idx, p, seed=seed)
        return LinearRidge(W), 0.0, 0
    torch.manual_seed(1000 * seed + ARCH_ID[arch])
    model = build_model(arch, p, h)
    model, sec, nstep = train_torch(model, Z, dt, train_idx, p, lr, seed, steps)
    return model, sec, nstep


def run_one(arch, p, h, Z, dt, train_idx, test_idx, mean_vec, lr, seed, steps,
            rollout_cfg):
    model, train_s, nstep = build_trained(arch, p, h, Z, dt, train_idx, mean_vec,
                                          lr, seed, steps)
    mse, cos = eval_packed(model, Z, dt, test_idx, p)
    irr, _ = eval_packed(model, Z, dt, test_idx, p, mask_seed=13)
    t0, H = rollout_cfg
    roll = rollout_eval(model, Z, test_idx, p, t0, H, dt_native=dt)
    fs = fewshot_eval(model, Z, test_idx, p, dt_native=dt)
    return {"model": model, "mse": mse, "cos": cos, "irr": irr, "roll": roll,
            "fs": fs, "train_s": train_s, "steps": nstep}


def run_dataset(name, steps=MAX_STEPS, seeds=SEEDS, budgets=BUDGETS, lr_map=None,
                smoke=False, out_suffix=""):
    lr_map = dict(LR_DEFAULT if lr_map is None else lr_map)
    data = load_dataset(name)
    Zraw, DTraw, sources = data["seqs"], data["dt"], data["sources"]
    tr, te, tr_src, te_src = split_by_source(sources)
    rollout_cfg = ROLLOUT[name]
    log("%s: seqs=%s train=%d test=%d sources=%d/%d T=%d d_in=%d" % (
        name, Zraw.shape, len(tr), len(te), len(tr_src), len(te_src),
        data["T"], data["d_in"]))
    results = {"protocol": "doc/v10.1/lnn_fair_protocol.md (v2)",
               "dataset": name, "budgets": list(budgets), "seeds": list(seeds),
               "train": {"batch": BATCH, "steps": steps, "drop_prob": DROP_PROB,
                         "drop_rate": DROP_RATE, "lr": lr_map, "optimizer": "Adam",
                         "grad_clip": 5.0},
               "data": dict(data["meta"], split={"train": len(tr), "test": len(te),
                                                 "train_sources": len(tr_src),
                                                 "test_sources": len(te_src)}),
               "budgets_res": {}}
    if smoke:
        keep = np.random.RandomState(3).permutation(len(tr))[:min(60, len(tr))]
        tr = np.sort(tr[keep])
        te = te[:min(40, len(te))]
        log("smoke: tr=%d te=%d" % (len(tr), len(te)))
    sources_test = sources[te]
    for B in budgets:
        n_train_frames = len(tr) * Zraw.shape[1]
        p = pick_p(B, data["d_in"], n_train_frames)
        proj = Projection(Zraw, tr, p)
        Z = proj.transform(Zraw)
        mean_vec = Z[tr].mean((0, 1))
        res = {"p": p, "explained": proj.explained,
               "train_frames": int(n_train_frames), "models": {}, "per_source": {},
               "sources_test": sources_test.tolist(), "test_idx": te.tolist(),
               "flops_matched": {}}
        log("  B=%d p=%d explained=%.3f" % (B, p, proj.explained))
        widths = {}
        for arch in ARCHS:
            h, n_par, matched = match_width(arch, p, B)
            widths[arch] = h
            per_seed = {"mse": [], "cos": [], "irr": [], "roll": [], "fs": [],
                        "fs_pre": [], "fs_post": []}
            per_src = {"native": [], "cos": [], "irregular": [], "roll": [],
                       "fs": [], "fs_idx": None}
            train_s, nstep, params, flops, cpu = [], 0, n_par, 0, 0.0
            for si, seed in enumerate(seeds):
                r = run_one(arch, p, h, Z, DTraw, tr, te, mean_vec, lr_map.get(arch, 3e-3),
                            seed, steps, rollout_cfg)
                per_seed["mse"].append(float(r["mse"].mean()))
                per_seed["cos"].append(float(r["cos"].mean()))
                per_seed["irr"].append(float(r["irr"].mean()))
                per_seed["roll"].append(r["roll"].mean(0).tolist())
                fs = r["fs"]
                rel = (np.array(fs["pre"]) - np.array(fs["post"])) / np.maximum(1e-9, np.array(fs["pre"]))
                per_seed["fs"].append(float(np.mean(rel)) if len(rel) else float("nan"))
                if fs["pre"]:
                    per_seed["fs_pre"].append(float(np.mean(fs["pre"])))
                    per_seed["fs_post"].append(float(np.mean(fs["post"])))
                per_src["native"].append(r["mse"])
                per_src["cos"].append(r["cos"])
                per_src["irregular"].append(r["irr"])
                per_src["roll"].append(r["roll"][:, -1])
                per_src["fs"].append(np.array(fs["diff"]) if len(fs["diff"]) else np.array([]))
                if per_src["fs_idx"] is None:
                    per_src["fs_idx"] = fs["idx"]
                if si == 0:
                    params = int(getattr(r["model"], "params", 0))
                    flops = int(getattr(r["model"], "flops", 0))
                    cpu = cpu_ms(r["model"], p)
                train_s.append(r["train_s"] if isinstance(r["train_s"], float) else 0.0)
                nstep = r["steps"]
            def nanmean_stack(lst):
                a = np.array([x for x in lst if len(np.atleast_1d(x))], dtype=float)
                return np.nanmean(a, 0) if a.size else np.array([])
            native = nanmean_stack(per_src["native"])
            cosv = nanmean_stack(per_src["cos"])
            irrv = nanmean_stack(per_src["irregular"])
            rollv = nanmean_stack(per_src["roll"])
            fsv = nanmean_stack(per_src["fs"])
            ms = per_seed["mse"]
            res["models"][arch] = {
                "h": h, "params": params, "flops": flops, "matched": bool(matched),
                "cpu_ms": float(cpu), "train_s": float(np.mean(train_s)),
                "steps": int(nstep),
                "mse": float(np.mean(ms)), "mse_sd": float(np.std(ms)),
                "seed_mse": [float(x) for x in ms],
                "cos": float(np.mean(per_seed["cos"])),
                "cos_sd": float(np.std(per_seed["cos"])),
                "irregular": float(np.mean(per_seed["irr"])),
                "irregular_sd": float(np.std(per_seed["irr"])),
                "rollout": [float(x) for x in np.mean(per_seed["roll"], 0)],
                "rollout_sd": [float(x) for x in np.std(per_seed["roll"], 0)],
                "rollout_growth": float(np.mean(per_seed["roll"], 0)[-1] /
                                        max(1e-9, np.mean(per_seed["roll"], 0)[0])),
                "fewshot_rel": float(np.nanmean(per_seed["fs"])) if any(
                    not np.isnan(x) for x in per_seed["fs"]) else None,
                "fewshot_rel_sd": float(np.nanstd(per_seed["fs"])) if any(
                    not np.isnan(x) for x in per_seed["fs"]) else None,
                "fewshot_pre": float(np.mean(per_seed["fs_pre"])) if per_seed["fs_pre"] else None,
                "fewshot_post": float(np.mean(per_seed["fs_post"])) if per_seed["fs_post"] else None,
            }
            res["per_source"][arch] = {
                "native": native.tolist(), "cos": cosv.tolist(),
                "irregular": irrv.tolist(), "rollout_last": rollv.tolist(),
                "fewshot_diff": fsv.tolist(),
                "fewshot_idx": (per_src["fs_idx"] or []),
            }
            log("    %-7s h=%-3s params=%-7d matched=%s flops=%-8d mse=%.5f irr=%.5f cos=%.3f roll=%.4f fs=%s cpu=%.2fms" % (
                arch, str(h), params, "Y" if matched else "n", flops,
                float(np.mean(ms)), float(np.mean(per_seed["irr"])),
                float(np.mean(per_seed["cos"])),
                float(np.mean(per_seed["roll"], 0)[-1]) if per_seed["roll"] else -1,
                ("%.1f%%" % (100 * float(np.nanmean(per_seed["fs"]))))
                if any(not np.isnan(x) for x in per_seed["fs"]) else "-",
                cpu))
        results["budgets_res"][str(B)] = res
    out = os.path.join(OUT, "results_%s%s.json" % (name, out_suffix))
    json.dump(results, open(out, "w", encoding="utf-8"), indent=2)
    log("wrote " + out)
    return out


# ===================================================================== LR pilot
def run_lr_pilot(steps=400):
    log("LR pilot: grid=%s steps=%d (train-only validation)" % (LR_GRID, steps))
    chosen, allres = {}, {}
    score = {a: {lr: [] for lr in LR_GRID} for a in LR_DEFAULT}
    for name in ("D1", "D4"):
        data = load_dataset(name)
        Zraw, DTraw = data["seqs"], data["dt"]
        tr, te, _, _ = split_by_source(data["sources"])
        fit, val = val_split(data["sources"], tr)
        B = 1000
        p = pick_p(B, data["d_in"], len(fit) * data["T"])
        proj = Projection(Zraw, fit, p)
        Z = proj.transform(Zraw)
        mean_vec = Z[fit].mean((0, 1))
        allres[name] = {}
        for arch in LR_DEFAULT:
            h, n_par, matched = match_width(arch, p, B)
            allres[name][arch] = {}
            for lr in LR_GRID:
                r = run_one(arch, p, h, Z, DTraw, fit, val, mean_vec, lr, 0,
                            steps, ROLLOUT[name])
                v = float(r["mse"].mean())
                allres[name][arch][str(lr)] = v
            best = min(allres[name][arch].values())
            for lr in LR_GRID:
                score[arch][lr].append(allres[name][arch][str(lr)] / max(1e-12, best))
            log("  %s %-5s h=%s %s" % (name, arch, h,
                                        {str(k): round(v, 5) for k, v in allres[name][arch].items()}))
    for arch in LR_DEFAULT:
        means = {lr: float(np.mean(score[arch][lr])) for lr in LR_GRID}
        chosen[arch] = float(min(means, key=means.get))
    out = {"protocol": "doc/v10.1/lnn_fair_protocol.md (v2)",
           "selection": "min mean normalized val MSE over D1 and D4, seed 0, B=1000",
           "steps": steps, "grid": list(LR_GRID), "pilot_val_mse": allres,
           "chosen": chosen}
    path = os.path.join(OUT, "lr_pilot.json")
    json.dump(out, open(path, "w", encoding="utf-8"), indent=2)
    log("LR chosen: %s -> %s" % (chosen, path))
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="", help="D1|D2|D3|D4")
    ap.add_argument("--pilot-lr", action="store_true")
    ap.add_argument("--steps", type=int, default=MAX_STEPS)
    ap.add_argument("--seeds", default="0,1,2")
    ap.add_argument("--budgets", default="1000,10000,100000")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--suffix", default="")
    args = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    torch.set_num_threads(int(args.threads))
    lr_map = dict(LR_DEFAULT)
    lr_path = os.path.join(OUT, "lr_pilot.json")
    if os.path.isfile(lr_path):
        try:
            lr_map.update(json.load(open(lr_path, encoding="utf-8"))["chosen"])
            log("using lr pilot: %s" % lr_map)
        except Exception as e:
            log("lr pilot load failed: %s" % e)
    if args.pilot_lr:
        run_lr_pilot()
        return 0
    seeds = tuple(int(x) for x in args.seeds.split(",") if x != "")
    budgets = tuple(int(x) for x in args.budgets.split(",") if x != "")
    if args.smoke:
        seeds, budgets, args.steps = (0,), (1000,), min(args.steps, 20)
    run_dataset(args.dataset, steps=args.steps, seeds=seeds, budgets=budgets,
                lr_map=lr_map, smoke=args.smoke, out_suffix=args.suffix)
    return 0


if __name__ == "__main__":
    sys.exit(main())
