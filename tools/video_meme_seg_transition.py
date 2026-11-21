#!/usr/bin/env python3
"""video_meme_seg_transition.py - does the SEGMENT-level state sequence predict
better than the FRAME-level sequence? (world-model state-transition test)

Reuses the prototype's cached live128 T=16 trajectories and the same meme proxy
(K=16 prototypes, softmax(cos/tau)). For a JS-percentile grid it builds segments
per clip, then trains a closed-form ridge transition model on held-out clips:

  frame level   : p_{t+1} ~ ridge(p_t)              (what fixed-frame temporal heads do)
  segment level : Pbar_{s+1} ~ ridge(Pbar_s)        (the world-model state sequence)

and reports: R^2, JS error, gain over identity, transition top-1 accuracy,
plus the "redundant frame" fraction (JS(p_t,p_{t+1}) < 1e-3).
Run: runtime_store\\venvs\\vision-cu111\\Scripts\\python.exe tools\\video_meme_seg_transition.py
"""

import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "build", "tmp", "video_meme_seg")
CACHE = os.path.join(OUT, "live128_T16.npz")
TAU = 0.10
K = 16
SEED = 20261121


def kmeans(x, k, iters=40):
    rng = np.random.RandomState(SEED)
    x = x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-8)
    c = x[rng.choice(len(x), size=min(k, len(x)), replace=False)].copy()
    lab = np.zeros(len(x), np.int64)
    for _ in range(iters):
        new = np.argmax(x @ c.T, axis=1)
        if np.array_equal(new, lab):
            break
        lab = new
        for j in range(len(c)):
            m = lab == j
            if m.any():
                c[j] = x[m].mean(axis=0)
                c[j] /= max(1e-8, np.linalg.norm(c[j]))
    return c


def dists(traj):
    x = traj / np.maximum(np.linalg.norm(traj, axis=1, keepdims=True), 1e-8)
    z = (x @ PROTOS.T) / TAU
    z -= z.max(axis=1, keepdims=True)
    p = np.exp(z)
    p /= p.sum(axis=1, keepdims=True)
    return p


def js(p, q):
    p = np.asarray(p, float); q = np.asarray(q, float)
    p = p / max(1e-12, p.sum()); q = q / max(1e-12, q.sum())
    m = 0.5 * (p + q)
    def kl(a, b):
        nz = a > 0
        return float(np.sum(a[nz] * np.log(a[nz] / np.maximum(b[nz], 1e-12))))
    return 0.5 * kl(p, m) + 0.5 * kl(q, m)


def segments(p, pct):
    T = len(p)
    gaps = np.array([js(p[t], p[t + 1]) for t in range(T - 1)])
    if T <= 2 or not np.any(gaps > 0):
        return [list(range(T))]
    thr = np.percentile(gaps, pct)
    segs, start = [], 0
    for t in range(T - 1):
        if gaps[t] >= thr and gaps[t] > 0:
            segs.append(list(range(start, t + 1)))
            start = t + 1
    segs.append(list(range(start, T)))
    return [s for s in segs if s]


def ridge(X, Y, lam):
    # closed-form ridge with intercept
    X1 = np.concatenate([X, np.ones((len(X), 1))], 1)
    A = X1.T @ X1 + lam * np.eye(X1.shape[1])
    W = np.linalg.solve(A, X1.T @ Y)
    return lambda Z: np.concatenate([Z, np.ones((len(Z), 1))], 1) @ W


def r2(Y, Yhat):
    ss_res = float(np.sum((Y - Yhat) ** 2))
    ss_tot = float(np.sum((Y - Y.mean(axis=0)) ** 2))
    return 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0


def main():
    z = np.load(CACHE, allow_pickle=True)
    traj = z["live128"]                      # (N,T,128)
    labels = z["labels"]
    N, T, _ = traj.shape
    flat = traj.reshape(-1, traj.shape[-1])
    global PROTOS
    PROTOS = kmeans(flat, K)
    P = [dists(traj[i]) for i in range(N)]
    rng = np.random.RandomState(SEED)
    idx = rng.permutation(N)
    tr, te = idx[: int(0.7 * N)], idx[int(0.7 * N):]

    # frame-level transitions
    Xf, Yf, id_js = [], [], []
    for i in range(N):
        for t in range(T - 1):
            Xf.append(P[i][t]); Yf.append(P[i][t + 1]); id_js.append(js(P[i][t + 1], P[i][t]))
    Xf, Yf = np.asarray(Xf), np.asarray(Yf)
    mtr = np.isin(np.arange(len(Xf)), [j for j in range(len(Xf))])  # placeholder
    # split by clip
    clip_of = np.repeat(np.arange(N), T - 1)
    trm = np.isin(clip_of, tr); tem = np.isin(clip_of, te)
    rf = ridge(Xf[trm], Yf[trm], 1e-2)
    Yhat_f = rf(Xf[tem])
    js_f = float(np.mean([js(Yf[j], Yhat_f[k]) for k, j in enumerate(np.where(tem)[0])]))
    id_f = float(np.mean(np.asarray(id_js)[tem]))

    out = {"K": K, "tau": TAU, "clips": N, "frames": T,
           "holdout_clips": int(len(te)),
           "frame_level": {"identity_js": id_f, "ridge_js": js_f,
                           "gain_over_identity": 1.0 - js_f / max(1e-12, id_f),
                           "r2": r2(Yf[tem], Yhat_f),
                           "redundant_frame_fraction": float(np.mean(np.asarray(id_js) < 1e-3))},
           "grid": {}}

    for pct in (50, 60, 70, 75, 80, 85, 90):
        # per-clip segment states
        state = {i: [] for i in range(N)}
        for i in range(N):
            for s in segments(P[i], pct):
                state[i].append((s, P[i][s].mean(axis=0)))
        Xs, Ys, ids, top_ok, n = [], [], [], 0, 0
        clip_s = []
        for i in range(N):
            ss = state[i]
            for a, b in zip(ss, ss[1:]):
                Xs.append(a[1]); Ys.append(b[1]); ids.append(js(b[1], a[1])); clip_s.append(i)
        if len(Xs) < 20:
            out["grid"][str(pct)] = {"skipped": "too few segment transitions"}
            continue
        Xs, Ys = np.asarray(Xs), np.asarray(Ys)
        clip_s = np.asarray(clip_s)
        trm2 = np.isin(clip_s, tr); tem2 = np.isin(clip_s, te)
        if trm2.sum() < 10 or tem2.sum() < 5:
            out["grid"][str(pct)] = {"skipped": "holdout too small"}
            continue
        rs = ridge(Xs[trm2], Ys[trm2], 1e-2)
        Yhat_s = rs(Xs[tem2])
        js_s = float(np.mean([js(Ys[j], Yhat_s[k])
                              for k, j in enumerate(np.where(tem2)[0])]))
        id_s = float(np.mean(np.asarray(ids)[tem2]))
        # transition top-1 accuracy: predict next segment's argmax from current argmax
        tops = np.argmax(Ys[tem2], axis=1)
        prev = np.argmax(Xs[tem2], axis=1)
        out["grid"][str(pct)] = {
            "mean_segments": float(np.mean([len(state[i]) for i in range(N)])),
            "segment_level": {
                "identity_js": id_s, "ridge_js": js_s,
                "gain_over_identity": 1.0 - js_s / max(1e-12, id_s),
                "r2": r2(Ys[tem2], Yhat_s),
                "top1_transition_acc": float(np.mean(tops == prev)),
                "chance": 1.0 / K,
                "n_holdout_transitions": int(tem2.sum()),
            },
            "frame_level_r2": r2(Yf[tem], Yhat_f),
        }

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "transition_results.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


PROTOS = None
if __name__ == "__main__":
    sys.exit(main())
