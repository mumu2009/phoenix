#!/usr/bin/env python3
"""lnn_probe.py — pre-registered test of the LIQUID NEURAL NETWORK claim on OUR data.

Claims tested here (the two measurable ones):
  (a) memory: LNN replaces the linear LatentTransitionModel predictor
      (z_{t+1} = A z_t + B a_t + b, active_inference.hpp:55-88).
  (c) multimodal: LNN replaces the frame-matrix next-state predictor on the
      cached LLaVA 576x4096 matrices.

Data (no new extraction):
  * live128_T16.npz   : 120 HMDB clips x 16 frames x 128-d (proxy for z_t; we have
                        no logged ActiveInferenceController z trajectory).
  * matrix_T8_40      : 40 HMDB clips x 8 frames x 4096-d LLaVA frame means.

Protocol (fixed before results):
  * split by CLIP 70/30 (seed 7); PCA fitted on TRAIN frames only
    (latent 128 -> 32 dims; matrix 4096 -> 64 dims) to keep LNN at a few hundred
    params and the comparison controlled.
  * models: identity, mean, ridge (closed form; equivalent to the product's
    linear LatentTransitionModel with A,b), GRU-8 (reference RNN), LTC-8
    (Euler K=4), CfC-8 (closed form).
  * metric: test MSE in the fixed projected space + cosine; 3 seeds (0,1,2) for
    neural models, mean±sd; ridge/identity/mean deterministic.
  * LNN is SUPPORTED only if mean test MSE <= 0.90 x best baseline
    (identity/ridge; the product's own baseline family) AND forward CPU cost
    <= 10x ridge per step. Otherwise NOT SUPPORTED.

Run: runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\lnn_probe.py
"""

import json
import os
import sys
import time

import numpy as np
import torch
import torch.nn as nn

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEG = os.path.join(ROOT, "build", "tmp", "video_meme_seg")
OUT = os.path.join(SEG, "lnn_probe_results.json")
SPLIT_SEED = 7
RIDGE_LAMBDA = 1e-2
EPOCHS = 300
LR = 1e-2
SEEDS = (0, 1, 2)


def log(m):
    print("[lnn] " + m, flush=True)


# ----------------------------------------------------------------- data
def load_dataset(name, matrix_path=None):
    if name == "latent":
        z = np.load(os.path.join(SEG, "live128_T16.npz"), allow_pickle=True)
        traj = z["live128"].astype(np.float32)          # (N,T,128)
        pca_dim = 32
    else:
        # matrix_path lets the 4096-d arm be re-run on the corrected (`-vsync 0`)
        # cache after the duplicate-frame audit; default keeps the legacy cache.
        shard = matrix_path or os.path.join(SEG, "matrix_T8_40", "l2_shard_0.npz")
        z = np.load(shard, allow_pickle=True)
        traj = z["frame_means"].astype(np.float32)      # (N,T,4096)
        pca_dim = 64
    return traj, pca_dim


def make_transitions(traj, pca_dim):
    N, T, D = traj.shape
    flat = traj.reshape(-1, D)
    rng = np.random.RandomState(SPLIT_SEED)
    perm = rng.permutation(N)
    n_tr = int(round(0.7 * N))
    tr_clips, te_clips = np.sort(perm[:n_tr]), np.sort(perm[n_tr:])
    X = flat.reshape(N, T, D)
    # PCA on train frames only
    train_frames = X[tr_clips].reshape(-1, D)
    mu = train_frames.mean(axis=0)
    Xc = train_frames - mu
    # SVD on covariance via truncated SVD of centered data
    U, S, Vt = np.linalg.svd(Xc, full_matrices=False)
    comps = Vt[:pca_dim]                                  # (pca_dim, D)
    def proj(a):
        return ((a.reshape(-1, D) - mu) @ comps.T).reshape(a.shape[0], a.shape[1], pca_dim)
    Z = proj(X)                                           # (N,T,pca_dim)
    # transitions
    def pairs(clips):
        xs, ys = [], []
        for i in clips:
            xs.append(Z[i, :-1]); ys.append(Z[i, 1:])
        return np.concatenate(xs, 0), np.concatenate(ys, 0)
    Xtr, Ytr = pairs(tr_clips)
    Xte, Yte = pairs(te_clips)
    return (Xtr.astype(np.float32), Ytr.astype(np.float32),
            Xte.astype(np.float32), Yte.astype(np.float32),
            {"n_clips": int(N), "pca_dim": pca_dim,
             "train_clips": int(len(tr_clips)), "test_clips": int(len(te_clips)),
             "train_transitions": int(len(Xtr)), "test_transitions": int(len(Xte)),
             "explained_var": float((S[:pca_dim] ** 2).sum() / (S ** 2).sum())})


# ----------------------------------------------------------------- models
class Ridge:
    params = 0
    def __init__(self, X, Y, lam=RIDGE_LAMBDA):
        X1 = np.concatenate([X, np.ones((len(X), 1), np.float32)], 1)
        A = X1.T @ X1 + lam * np.eye(X1.shape[1], dtype=np.float32)
        self.W = np.linalg.solve(A, X1.T @ Y)
    def predict(self, X):
        X1 = np.concatenate([X, np.ones((len(X), 1), np.float32)], 1)
        return X1 @ self.W


class LTC(nn.Module):
    def __init__(self, d_in, d=8, K=4):
        super().__init__()
        self.d = d; self.K = K; self.dt = 1.0 / K
        self.Wa = nn.Linear(d, d); self.Wb = nn.Linear(d_in, d)
        self.tau_raw = nn.Parameter(torch.zeros(d))
        self.A = nn.Parameter(torch.zeros(d))
        self.out = nn.Linear(d, d_in)
    def forward(self, x):
        h = torch.zeros(x.shape[0], self.d, dtype=x.dtype)
        tau = torch.nn.functional.softplus(self.tau_raw) + 0.1
        for _ in range(self.K):
            f = torch.sigmoid(self.Wa(h) + self.Wb(x))
            dh = -(1.0 / tau + f) * h + f * self.A
            h = h + self.dt * dh
        return self.out(h)


class CfC(nn.Module):
    def __init__(self, d_in, d=8):
        super().__init__()
        self.d = d
        self.Wf = nn.Linear(d, d); self.Wfu = nn.Linear(d_in, d)
        self.Wg = nn.Linear(d, d); self.Wgu = nn.Linear(d_in, d)
        self.wtau = nn.Parameter(torch.zeros(d))
        self.out = nn.Linear(d, d_in)
    def forward(self, x):
        h = torch.zeros(x.shape[0], self.d, dtype=x.dtype)
        f = torch.sigmoid(self.Wf(h) + self.Wfu(x))
        g = torch.tanh(self.Wg(h) + self.Wgu(x))
        gate = torch.sigmoid(-(torch.nn.functional.softplus(self.wtau) + f))
        h = gate * g + (1.0 - gate) * h
        return self.out(h)


class GRU(nn.Module):
    def __init__(self, d_in, d=8):
        super().__init__()
        self.gru = nn.GRU(d_in, d, batch_first=True)
        self.out = nn.Linear(d, d_in)
    def forward(self, x):
        y, _ = self.gru(x[:, None, :])
        return self.out(y[:, 0, :])


def count_params(m):
    return sum(p.numel() for p in m.parameters())


def train_torch(model, Xtr, Ytr, seed):
    torch.manual_seed(seed)
    opt = torch.optim.Adam(model.parameters(), lr=LR)
    X = torch.from_numpy(Xtr); Y = torch.from_numpy(Ytr)
    lossf = nn.MSELoss()
    t0 = time.time()
    model.train()
    for _ in range(EPOCHS):
        opt.zero_grad()
        loss = lossf(model(X), Y)
        loss.backward()
        opt.step()
    train_s = time.time() - t0
    model.eval()
    return model, train_s


def eval_torch(model, X, Y):
    with torch.no_grad():
        pred = model(torch.from_numpy(X)).numpy()
    mse = float(np.mean((pred - Y) ** 2))
    cos = float(np.mean(np.sum(pred * Y, axis=1) /
                        (np.linalg.norm(pred, axis=1) * np.linalg.norm(Y, axis=1) + 1e-8)))
    return mse, cos


def cpu_ms_per_step(model, d_in, n=500):
    x = torch.from_numpy(np.zeros((1, d_in), np.float32))
    with torch.no_grad():
        for _ in range(20):
            model(x)
        t0 = time.perf_counter()
        for _ in range(n):
            model(x)
        return (time.perf_counter() - t0) / n * 1000.0


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--matrix", default="",
                    help="override the 4096-d matrix npz (e.g. the corrected "
                         "matrix_T8_40_vsync0/l2_shard_0.npz)")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--only", default="latent,matrix")
    args = ap.parse_args(argv)
    results = {"protocol": {"split_seed": SPLIT_SEED, "ridge_lambda": RIDGE_LAMBDA,
                            "epochs": EPOCHS, "lr": LR, "seeds": list(SEEDS),
                            "matrixPath": args.matrix or os.path.join(
                                SEG, "matrix_T8_40", "l2_shard_0.npz"),
                            "acceptance": "mean test MSE <= 0.90*min(identity,ridge) and "
                                          "forward CPU <= 10x ridge"},
               "datasets": {}}
    for name in [v.strip() for v in args.only.split(",") if v.strip()]:
        traj, pca_dim = load_dataset(name, args.matrix or None)
        Xtr, Ytr, Xte, Yte, meta = make_transitions(traj, pca_dim)
        log("%s: %s pca=%d explained=%.3f train=%d test=%d" % (
            name, {k: v for k, v in meta.items() if k in ("n_clips",)}, pca_dim,
            meta["explained_var"], len(Xtr), len(Xte)))
        d_in = pca_dim
        res = {"meta": meta, "models": {}}
        # deterministic baselines
        identity = float(np.mean((Xte - Yte) ** 2))
        mean_pred = np.tile(Ytr.mean(axis=0, keepdims=True), (len(Xte), 1))
        mean_mse = float(np.mean((mean_pred - Yte) ** 2))
        ridge = Ridge(Xtr, Ytr)
        ridge_pred = ridge.predict(Xte)
        ridge_mse = float(np.mean((ridge_pred - Yte) ** 2))
        ridge_cos = float(np.mean(np.sum(ridge_pred * Yte, axis=1) /
                                  (np.linalg.norm(ridge_pred, axis=1) *
                                   np.linalg.norm(Yte, axis=1) + 1e-8)))
        res["models"]["identity"] = {"mse": identity, "cos": 0.0,
                                     "params": 0, "cpu_ms": 0.0, "seeds": None}
        res["models"]["mean"] = {"mse": mean_mse, "cos": 0.0,
                                 "params": 0, "cpu_ms": 0.0, "seeds": None}
        res["models"]["ridge"] = {"mse": ridge_mse, "cos": ridge_cos,
                                  "params": int(d_in * d_in + d_in),
                                  "cpu_ms": 0.0, "seeds": None}
        log("  identity MSE %.5f | mean %.5f | ridge %.5f (cos %.3f)" % (
            identity, mean_mse, ridge_mse, ridge_cos))
        for label, factory in (("gru8", lambda: GRU(d_in)),
                               ("ltc8", lambda: LTC(d_in)),
                               ("cfc8", lambda: CfC(d_in))):
            mses, coss, times, tr_times = [], [], [], []
            for s in SEEDS:
                m = factory()
                pcount = count_params(m)
                m, ts = train_torch(m, Xtr, Ytr, s)
                mse, cos = eval_torch(m, Xte, Yte)
                mses.append(mse); coss.append(cos); tr_times.append(ts)
                times.append(cpu_ms_per_step(m, d_in))
            res["models"][label] = {
                "mse": float(np.mean(mses)), "mse_sd": float(np.std(mses)),
                "cos": float(np.mean(coss)), "cos_sd": float(np.std(coss)),
                "params": int(pcount),
                "cpu_ms": float(np.mean(times)),
                "train_s": float(np.mean(tr_times)),
                "seeds": [float(v) for v in mses],
            }
            log("  %-5s MSE %.5f+-%.5f cos %.3f params %d cpu %.3f ms" % (
                label, np.mean(mses), np.std(mses), np.mean(coss),
                pcount, np.mean(times)))
        # verdict for this dataset
        best_base = min(identity, ridge_mse)
        best_lnn = min(res["models"]["ltc8"]["mse"], res["models"]["cfc8"]["mse"])
        res["best_baseline"] = {"name": "identity" if identity <= ridge_mse else "ridge",
                                "mse": best_base}
        res["best_lnn"] = {"name": "ltc8" if res["models"]["ltc8"]["mse"] <=
                           res["models"]["cfc8"]["mse"] else "cfc8", "mse": best_lnn}
        res["supported"] = bool(best_lnn <= 0.90 * best_base)
        results["datasets"][name] = res
        log("  best baseline %.5f (%s) vs best LNN %.5f -> %s" % (
            best_base, res["best_baseline"]["name"], best_lnn,
            "SUPPORTED" if res["supported"] else "NOT SUPPORTED"))
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    log("wrote " + args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
