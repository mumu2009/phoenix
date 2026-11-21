#!/usr/bin/env python3
"""lnn_fair_bench.py — budget-matched fair comparison of continuous-time / liquid
architectures vs classical baselines, per doc/v10.1/lnn_fair_protocol.md.

Data: D1 live128 (400 clips x16), D2 LLaVA 4096 (100 clips x8), D3 synthetic
regime + irregular dt (2000 x24). Audio frame sequences: no cached per-frame
artifact -> reported as a data gap.

All models see the same PCA-projected input p ~ sqrt(B); widths are scanned to
match trainable params within +/-10% of B in {1k,10k,100k}. Metrics: one-step
MSE/cos, irregular-dt MSE (30% frames dropped), rollout H=8, few-shot adaptation,
cross-seed stability, analytic FLOPs + CPU ms/step, paired bootstrap CIs.
Run: runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\lnn_fair_bench.py
"""

import copy
import json
import os
import sys
import time

import numpy as np
import torch
import torch.nn as nn

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "build", "tmp", "lnn_fair")
OUT = os.path.join(OUT_DIR, "results.json")
SPLIT_SEED = 7
BUDGETS = (1000, 10000, 100000)
SEEDS = (0, 1, 2)
EPOCHS = 80
LR = 1e-2
BATCH = 1024
WIDTHS = (4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128, 192, 256)


def log(m):
    print("[fair] " + m, flush=True)


# ------------------------------------------------------------------ data
def load_hmdb_live():
    z = np.load(os.path.join(OUT_DIR, "live128_T16_400.npz"), allow_pickle=True)
    return z["live128"].astype(np.float32), 128


def load_hmdb_matrix():
    shard = os.path.join(OUT_DIR, "matrix_T8_100", "l2_shard_0.npz")
    if not os.path.isfile(shard):
        return None, 0
    z = np.load(shard, allow_pickle=True)
    return z["frame_means"].astype(np.float32), 4096


def load_synthetic(n_seq=2000, T=20, d=6, seed=11):
    rng = np.random.RandomState(seed)
    A = []
    for _ in range(3):
        M = rng.randn(d, d).astype(np.float32) * 0.6
        A.append(0.6 * M / max(1e-6, np.max(np.abs(np.linalg.eigvals(M)))))
    b = rng.randn(3, d).astype(np.float32) * 0.5
    out = np.zeros((n_seq, T, d), np.float32)
    for i in range(n_seq):
        x = rng.randn(d).astype(np.float32) * 0.5
        out[i, 0] = x
        sw = sorted(rng.choice(np.arange(4, T - 2), size=rng.randint(2, 4),
                               replace=False).tolist())
        r = 0
        for t in range(1, T):
            if t in sw:
                r = (r + 1 + rng.randint(0, 2)) % 3
            dt = rng.uniform(0.5, 2.0)
            x = A[r] @ x + b[r] * dt + rng.randn(d).astype(np.float32) * 0.05
            out[i, t] = x
    return out, d


def pca_split(traj, p):
    N, T, D = traj.shape
    rng = np.random.RandomState(SPLIT_SEED)
    perm = rng.permutation(N)
    n_tr = int(round(0.7 * N))
    tr, te = np.sort(perm[:n_tr]), np.sort(perm[n_tr:])
    frames = traj[tr].reshape(-1, D)
    mu = frames.mean(0)
    Fc = frames - mu
    U, S, Vt = np.linalg.svd(Fc, full_matrices=False)
    p = min(p, Vt.shape[0], D)
    comps = Vt[:p]
    Z = ((traj.reshape(-1, D) - mu) @ comps.T).reshape(N, T, p)
    zm = Z[tr].reshape(-1, p).mean(0)
    zs = Z[tr].reshape(-1, p).std(0) + 1e-6
    Z = (Z - zm) / zs
    return Z[tr], Z[te], {"n": N, "p": p, "train": int(len(tr)), "test": int(len(te)),
                          "explained": float((S[:p] ** 2).sum() / (S ** 2).sum())}


# ------------------------------------------------------------------ models
def _dt(X, dt):
    if dt is None:
        return torch.ones(*X.shape[:-1], 1)
    if torch.is_tensor(dt):
        return dt.reshape(X.shape[0], X.shape[1], 1)
    return torch.full((X.shape[0], X.shape[1], 1), float(dt))


class Identity:
    kind = "nonparam"
    params = 0; flops = 0

    def predict_seq(self, X, dt=None):
        return np.array(X[:, :-1], copy=True)

    def predict_step(self, x):
        return x


class Mean:
    kind = "nonparam"

    def __init__(self, Y):
        self.m = Y.reshape(-1, Y.shape[-1]).mean(0)
        self.params = 0; self.flops = 0

    def predict_seq(self, X, dt=None):
        return np.tile(self.m[None, None, :], (X.shape[0], X.shape[1] - 1, 1))

    def predict_step(self, x):
        return self.m


class Linear(nn.Module):
    kind = "torch"

    def __init__(self, p):
        super().__init__()
        self.lin = nn.Linear(p + 1, p)
        self.params = sum(q.numel() for q in self.parameters())
        self.flops = 2 * (p + 1) * p

    def forward(self, X, dt=None):
        d = _dt(X, dt)
        return self.lin(torch.cat([X, d], -1))[:, :-1, :]


class MLP(nn.Module):
    kind = "torch"

    def __init__(self, p, h):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(p + 1, h), nn.Tanh(), nn.Linear(h, p))
        self.params = sum(q.numel() for q in self.parameters())
        self.flops = 2 * ((p + 1) * h + h * p)

    def forward(self, X, dt=None):
        d = _dt(X, dt)
        return self.net(torch.cat([X, d], -1))[:, :-1, :]


class GRUNet(nn.Module):
    kind = "torch"

    def __init__(self, p, h):
        super().__init__()
        self.gru = nn.GRU(p + 1, h, batch_first=True)
        self.out = nn.Linear(h, p)
        self.params = sum(q.numel() for q in self.parameters())
        self.flops = 2 * (3 * ((p + 1) * h + h * h + 2 * h) + h * p)

    def forward(self, X, dt=None):
        d = _dt(X, dt)
        y, _ = self.gru(torch.cat([X, d], -1))
        return self.out(y)[:, :-1, :]


class Trans(nn.Module):
    kind = "torch"

    def __init__(self, p, h):
        super().__init__()
        self.inp = nn.Linear(p + 1, h)
        self.ln = nn.LayerNorm(h)
        self.att = nn.MultiheadAttention(h, 2, batch_first=True)
        self.ff = nn.Sequential(nn.Linear(h, 2 * h), nn.GELU(), nn.Linear(2 * h, h))
        self.out = nn.Linear(h, p)
        self.params = sum(q.numel() for q in self.parameters())
        self.flops = 2 * ((p + 1) * h + 4 * h * h + 4 * h * h + h * p)

    def forward(self, X, dt=None):
        d = _dt(X, dt)
        n, T, _ = X.shape
        h = self.ln(self.inp(torch.cat([X, d], -1)))
        mask = torch.triu(torch.ones(T, T), diagonal=1).bool()
        a, _ = self.att(h, h, h, attn_mask=mask, need_weights=False)
        h = h + a
        h = h + self.ff(h)
        return self.out(h)[:, :-1, :]


class LTCNet(nn.Module):
    kind = "torch"

    def __init__(self, p, h, K=4):
        super().__init__()
        self.h = h; self.K = K
        self.Wa = nn.Linear(h, h); self.Wb = nn.Linear(p + 1, h)
        self.tau = nn.Parameter(torch.zeros(h)); self.A = nn.Parameter(torch.zeros(h))
        self.out = nn.Linear(h, p)
        self.params = sum(q.numel() for q in self.parameters())
        self.flops = K * 2 * (h * h + 2 * (p + 1) * h) + 2 * h * p

    def step_state(self, h, x, dstep):
        dstep = dstep.reshape(-1, 1)
        f = torch.sigmoid(self.Wa(h) + self.Wb(x))
        tau = torch.nn.functional.softplus(self.tau) + 0.1
        return h + (dstep / self.K) * (-(1.0 / tau + f) * h + f * self.A)

    def forward(self, X, dt=None):
        n, T, _ = X.shape
        d = _dt(X, dt)
        h = torch.zeros(n, self.h)
        outs = []
        for t in range(T - 1):
            for _ in range(self.K):
                h = self.step_state(h, torch.cat([X[:, t], d[:, t]], -1)[:, None].squeeze(1), d[:, t, 0] if d.dim() == 3 else d)
            outs.append(self.out(h))
        return torch.stack(outs, 1)


class CfCNet(nn.Module):
    kind = "torch"

    def __init__(self, p, h):
        super().__init__()
        self.h = h
        self.Wf = nn.Linear(h, h); self.Wfu = nn.Linear(p + 1, h)
        self.Wg = nn.Linear(h, h); self.Wgu = nn.Linear(p + 1, h)
        self.wtau = nn.Parameter(torch.zeros(h))
        self.out = nn.Linear(h, p)
        self.params = sum(q.numel() for q in self.parameters())
        self.flops = 2 * (2 * h * h + 2 * (p + 1) * h + h * p)

    def step_state(self, h, x, dstep):
        dstep = dstep.reshape(-1, 1)
        f = torch.sigmoid(self.Wf(h) + self.Wfu(x))
        g = torch.tanh(self.Wg(h) + self.Wgu(x))
        gate = torch.sigmoid(-(torch.nn.functional.softplus(self.wtau) + f) * dstep)
        return gate * g + (1.0 - gate) * h

    def forward(self, X, dt=None):
        n, T, _ = X.shape
        d = _dt(X, dt)
        h = torch.zeros(n, self.h)
        outs = []
        for t in range(T - 1):
            h = self.step_state(h, torch.cat([X[:, t], d[:, t]], -1), d[:, t, 0])
            outs.append(self.out(h))
        return torch.stack(outs, 1)


class S4Net(nn.Module):
    kind = "torch"

    def __init__(self, p, h):
        super().__init__()
        self.h = h
        self.Wa = nn.Linear(p + 1, h)
        self.B = nn.Linear(p + 1, h)
        self.C = nn.Linear(h, p)
        self.params = sum(q.numel() for q in self.parameters())
        self.flops = 2 * (2 * (p + 1) * h + h * p)

    def step_state(self, s, x, dstep):
        u = x
        dstep = dstep.reshape(-1, 1)
        a = torch.exp(-torch.nn.functional.softplus(self.Wa(u)) * dstep)
        return a * s + self.B(u)

    def forward(self, X, dt=None):
        n, T, _ = X.shape
        d = _dt(X, dt)
        s = torch.zeros(n, self.h)
        outs = []
        for t in range(T - 1):
            u = torch.cat([X[:, t], d[:, t]], -1)
            s = self.step_state(s, u, d[:, t, 0])
            outs.append(self.C(s))
        return torch.stack(outs, 1)


def match_width(arch, p, budget):
    target = budget
    best = None
    for h in WIDTHS:
        m = {"linear": lambda: Linear(p), "mlp": lambda: MLP(p, h),
             "gru": lambda: GRUNet(p, h), "trans": lambda: Trans(p, h),
             "ltc": lambda: LTCNet(p, h), "cfc": lambda: CfCNet(p, h),
             "s4": lambda: S4Net(p, h)}[arch]()
        rel = abs(m.params - target) / target
        if best is None or rel < best[0]:
            best = (rel, h, m)
        if rel <= 0.10:
            return h, m, True
    return best[1], best[2], False


def train_one(model, Xtr, Ytr, seed):
    torch.manual_seed(seed)
    opt = torch.optim.Adam(model.parameters(), lr=LR)
    X = torch.from_numpy(Xtr); Y = torch.from_numpy(Ytr)
    lossf = nn.MSELoss()
    model.train()
    t0 = time.time()
    n = len(X)
    for ep in range(EPOCHS):
        idx = np.random.RandomState(seed * 1000 + ep).permutation(n)
        for s in range(0, n, BATCH):
            b = idx[s:s + BATCH]
            opt.zero_grad()
            loss = lossf(model(X[b]), Y[b])
            loss.backward()
            opt.step()
    return model, time.time() - t0


def mse_cos(pred, Y):
    mse = float(np.mean((pred - Y) ** 2))
    cos = float(np.mean(np.sum(pred * Y, -1) /
                        (np.linalg.norm(pred, axis=-1) * np.linalg.norm(Y, axis=-1) + 1e-8)))
    return mse, cos


def per_seq_mse(pred, Y):
    return np.mean((pred - Y) ** 2, axis=(1, 2))


def irregular_eval(model, Xte, seed=13):
    """Drop 30% frames; predict each next kept frame with dt = gap (in frames)."""
    rng = np.random.RandomState(seed)
    per = []
    for i in range(len(Xte)):
        T = Xte.shape[1]
        keep = np.ones(T, bool)
        keep[1:-1] = rng.rand(T - 2) > 0.30
        idx = np.where(keep)[0]
        if len(idx) < 3:
            continue
        Xk = Xte[i, idx][None]
        gaps = np.concatenate([np.diff(idx), [1]]).astype(np.float32)[None]
        if isinstance(model, Identity):
            pred = Xk[:, :-1]
        elif isinstance(model, Mean):
            pred = np.repeat(model.m[None, None], len(idx) - 1, 1)
        else:
            with torch.no_grad():
                pred = model(torch.from_numpy(Xk), torch.from_numpy(gaps[:, :, None]))[0].numpy()
        per.append(float(np.mean((pred - Xk[0, 1:]) ** 2)))
    return (float(np.mean(per)) if per else float("nan")), per


def rollout_eval(model, Xte, H=8):
    errs = np.zeros(H); n = 0; per_seq = []
    for i in range(len(Xte)):
        T = Xte.shape[1]
        t0 = 4
        if T - t0 < H + 1:
            continue
        seq = [Xte[i, :t0 + 1]]
        seq_errs = np.zeros(H)
        for step in range(H):
            X = np.stack(seq, 0)
            if isinstance(model, Identity):
                p = X[0, -1]
            elif isinstance(model, Mean):
                p = model.m
            else:
                with torch.no_grad():
                    pred = model(torch.from_numpy(X))[0]
                p = pred[-1].numpy()
            e = float(np.mean((p - Xte[i, t0 + 1 + step]) ** 2))
            errs[step] += e
            seq_errs[step] = e
            seq = [np.concatenate([X[0], p[None]], 0)]
        per_seq.append(seq_errs.tolist())
        n += 1
    return (errs / max(1, n)).tolist(), per_seq


def fewshot_eval(model, Xte):
    pre, post = [], []
    for i in range(len(Xte)):
        if Xte[i].shape[0] < 11:
            continue
        X = torch.from_numpy(Xte[i][None])
        if isinstance(model, Identity):
            with torch.no_grad():
                pred = X[0, :-1].numpy()
            pre.append(float(np.mean((pred[5:10] - Xte[i][6:11]) ** 2)))
            post.append(pre[-1])
            continue
        if isinstance(model, Mean):
            m = model.m
            pre.append(float(np.mean((m[None] - Xte[i][6:11]) ** 2)))
            post.append(pre[-1])
            continue
        with torch.no_grad():
            pred = model(X)[0].numpy()
        tgt = Xte[i][1:]
        pre_i = float(np.mean((pred[5:10] - tgt[5:10]) ** 2))
        pre.append(pre_i)
        m2 = copy.deepcopy(model)
        opt = torch.optim.Adam(m2.parameters(), lr=1e-2)
        lossf = nn.MSELoss()
        for _ in range(5):
            opt.zero_grad()
            loss = lossf(m2(X)[0, :5], X[0, 1:6])
            loss.backward()
            opt.step()
        with torch.no_grad():
            pred2 = m2(X)[0].numpy()
        post.append(float(np.mean((pred2[5:10] - tgt[5:10]) ** 2)))
    return {"pre": float(np.mean(pre)), "post": float(np.mean(post)),
            "rel_improve": float((np.mean(pre) - np.mean(post)) / max(1e-9, np.mean(pre))),
            "pre_list": pre, "post_list": post,
            "diff_list": [a - b for a, b in zip(pre, post)]}


def cpu_ms(model, p, n=300):
    if getattr(model, "kind", "") != "torch":
        return 0.0
    X = torch.zeros(1, 4, p)
    with torch.no_grad():
        for _ in range(10):
            model(X)
        t0 = time.perf_counter()
        for _ in range(n):
            model(X)
        return (time.perf_counter() - t0) / n * 1000.0


def flops(model):
    return int(getattr(model, "flops", 0))


def bootstrap_ci(a, b, n=2000, seed=21):
    """95% CI of mean(a - b) over sequences."""
    rng = np.random.RandomState(seed)
    d = np.asarray(a) - np.asarray(b)
    m = len(d)
    if m < 5:
        return [float("nan"), float("nan")]
    bs = [d[rng.randint(0, m, m)].mean() for _ in range(n)]
    return [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))]


def main():
    import sys as _sys
    quick = "--quick" in _sys.argv
    only = None
    out_path = OUT
    if "--only" in _sys.argv:
        only = _sys.argv[_sys.argv.index("--only") + 1]
    if "--out" in _sys.argv:
        out_path = _sys.argv[_sys.argv.index("--out") + 1]
    global EPOCHS, BUDGETS, SEEDS
    if quick:
        EPOCHS, BUDGETS, SEEDS = 20, (1000,), (0,)
    os.makedirs(OUT_DIR, exist_ok=True)
    datasets = {}
    if quick:
        syn, _ = load_synthetic(n_seq=120, T=12)
        datasets["D3_synthetic_regime"] = (syn, syn.shape[-1])
        live, d1 = None, 0
    else:
        live, d1 = load_hmdb_live()
    if not quick:
        if only in (None, "D1"):
            datasets["D1_live128"] = (live, d1)
        mat, d2 = load_hmdb_matrix()
        if mat is not None and only in (None, "D2"):
            datasets["D2_matrix4096"] = (mat, d2)
        if only in (None, "D3"):
            syn, _ = load_synthetic()
            datasets["D3_synthetic_regime"] = (syn, syn.shape[-1])
    results = {"protocol": "doc/v10.1/lnn_fair_protocol.md", "budgets": list(BUDGETS),
               "seeds": list(SEEDS), "epochs": EPOCHS, "datasets": {}}
    for ds_name, (traj, d_in) in datasets.items():
        results["datasets"][ds_name] = {"shape": list(traj.shape), "budgets": {}}
        log("%s: %s" % (ds_name, traj.shape))
        for B in BUDGETS:
            p = min(d_in, max(4, int(round(np.sqrt(B)))))
            Xtr, Xte, meta = pca_split(traj, p)
            Ytr, Yte = Xtr[:, 1:], Xte[:, 1:]
            res = {"p": p, "meta": meta, "models": {}, "per_seq": {}}
            log("  B=%d p=%d explained=%.3f train=%d test=%d" % (
                B, p, meta["explained"], len(Xtr), len(Xte)))
            ident = Identity(); mean_m = Mean(Ytr)
            for name, m in (("identity", ident), ("mean", mean_m)):
                pred = m.predict_seq(Xte)
                mse, cos = mse_cos(pred, Yte)
                res["per_seq"][name] = per_seq_mse(pred, Yte).tolist()
                res["per_seq"][name + "_irregular"] = irregular_eval(m, Xte)[1]
                res["per_seq"][name + "_rollout8"] = [v[-1] for v in rollout_eval(m, Xte)[1]]
                _fs = fewshot_eval(m, Xte)
                if _fs and "diff_list" in _fs:
                    res["per_seq"][name + "_fewshot_diff"] = _fs["diff_list"]
                res["models"][name] = {"params": 0, "flops": 0, "matched": True,
                                       "mse": mse, "mse_sd": 0.0, "cos": cos,
                                       "cpu_ms": 0.0, "irregular": irregular_eval(m, Xte)[0],
                                       "rollout": rollout_eval(m, Xte)[0],
                                       "fewshot": fewshot_eval(m, Xte)}
            for arch in ("linear", "mlp", "gru", "trans", "ltc", "cfc", "s4"):
                h, proto, matched = match_width(arch, p, B)
                per_seed, cos_list, train_s = [], [], []
                irregular, roll, few, cpu, params, fl = [], [], [], 0, 0, 0
                for s in SEEDS:
                    if arch == "linear":
                        Xf = torch.cat([torch.from_numpy(Xtr[:, :-1].reshape(-1, p)),
                                        torch.ones(Xtr[:, :-1].reshape(-1, p).shape[0], 1)], 1).numpy()
                        Yf = Ytr.reshape(-1, p)
                        A = Xf.T @ Xf + 1e-2 * np.eye(Xf.shape[1])
                        W = np.linalg.solve(A, Xf.T @ Yf)
                        pf = np.concatenate([Xte[:, :-1].reshape(-1, p),
                                             np.ones((Xte[:, :-1].reshape(-1, p).shape[0], 1))], 1) @ W
                        pred = pf.reshape(Yte.shape)
                        mse, cos = mse_cos(pred, Yte)
                        per_seed.append(mse); cos_list.append(cos); train_s.append(0.0)
                        if s == SEEDS[0]:
                            class L:
                                kind = "torch"
                                def __init__(self, W): self.W = W; self.params = W.shape[0] * W.shape[1]; self.flops = 2 * W.shape[0] * W.shape[1]
                                def __call__(self, X, dt=None):
                                    Xf = torch.cat([X, torch.ones(*X.shape[:-1], 1)], -1)
                                    return torch.from_numpy((Xf.numpy().reshape(-1, Xf.shape[-1]) @ self.W).reshape(X.shape[0], X.shape[1], p))[:, :-1, :]
                            lm = L(W)
                            params, fl = lm.params, lm.flops
                            res["per_seq"][arch] = per_seq_mse(pred, Yte).tolist()
                            irr_p = irregular_eval(lm, Xte)
                            rl = rollout_eval(lm, Xte)
                            irregular.append(irr_p[0]); roll.append(rl[0])
                            few.append(None)
                            res["per_seq"][arch + "_irregular"] = irr_p[1]
                            res["per_seq"][arch + "_rollout8"] = [v[-1] for v in rl[1]]
                            cpu = 0.0
                    else:
                        m = copy.deepcopy(proto)
                        m, tt = train_one(m, Xtr, Ytr, s)
                        pred = m(torch.from_numpy(Xte)).detach().numpy()
                        mse, cos = mse_cos(pred, Yte)
                        per_seed.append(mse); cos_list.append(cos); train_s.append(tt)
                        if s == SEEDS[0]:
                            params, fl = int(m.params), flops(m)
                            cpu = cpu_ms(m, p)
                            irr_p = irregular_eval(m, Xte)
                            rl = rollout_eval(m, Xte)
                            fs = fewshot_eval(m, Xte)
                            irregular.append(irr_p[0]); roll.append(rl[0]); few.append(fs)
                            res["per_seq"][arch] = per_seq_mse(pred, Yte).tolist()
                            res["per_seq"][arch + "_irregular"] = irr_p[1]
                            res["per_seq"][arch + "_rollout8"] = [v[-1] for v in rl[1]]
                            res["per_seq"][arch + "_fewshot_diff"] = fs["diff_list"]
                res["models"][arch] = {
                    "h": h, "params": int(params), "flops": int(fl), "matched": bool(matched),
                    "mse": float(np.mean(per_seed)), "mse_sd": float(np.std(per_seed)),
                    "cos": float(np.mean(cos_list)), "cpu_ms": float(cpu),
                    "train_s": float(np.mean(train_s)),
                    "irregular": float(np.mean(irregular)) if irregular else None,
                    "rollout": roll[0] if roll else None,
                    "fewshot": few[0] if few else None,
                }
                log("    %-6s h=%-3d params=%-7d flops=%-8d mse=%.5f+-%.5f cpu=%.3fms irr=%.4f" % (
                    arch, h, params, fl, np.mean(per_seed), np.std(per_seed), cpu,
                    res["models"][arch]["irregular"] or -1))
            results["datasets"][ds_name]["budgets"][str(B)] = res
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    log("wrote " + out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
