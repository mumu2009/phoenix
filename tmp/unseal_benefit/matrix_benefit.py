"""Benefit measurement for unsealing signal-matrix (4096-d) production.

Cached data only: runtime_store/models/io_train2/video_20261118_192034/features/distill_features.npz
  teacher (4488,4096) float32 : mean-pooled LLaVA-1.5-7B vision-tower+projector features
  live    (4488,128)  float32 : in-house live 128-d vision encoder concept
  y       (4488,)     int64   : Tiny-ImageNet-200 class labels

Protocol reproduced from doc/v10.1/video_training.md: 3 file-disjoint random splits
(seeds 20261118/19/20), 2488 train / 2000 held-out, metrics = 1-NN top-1, 5-NN top-5,
closed-form ridge probe accuracy.  Adds the comparison the seal decision needs:
4096 matrix view vs 128 views (live, distilled ridge, PCA-128, random projection).
"""
import json
import os
import statistics as st

import numpy as np

RUN = r"E:\079\v6.0Alixander\phoenix\runtime_store\models\io_train2\video_20261118_192034"
OUT = r"E:\079\v6.0Alixander\tmp\unseal_benefit\matrix_benefit_results.json"


def l2n(x, eps=1e-8):
    x = x.astype(np.float32, copy=False)
    n = np.linalg.norm(x, axis=1, keepdims=True)
    return x / np.maximum(n, eps)


def knn(x_tr, y_tr, x_te, y_te, k=5):
    xtr = l2n(x_tr)
    xte = l2n(x_te)
    sims = xte @ xtr.T
    top = np.argsort(-sims, axis=1)[:, :k]
    top1 = float((y_tr[top[:, 0]] == y_te).mean())
    topk = float(np.mean([y_te[i] in y_tr[top[i]] for i in range(len(y_te))]))
    return {"top1": top1, "top5": topk}


def ridge_solve(x_tr, targets, lam=1e-2):
    """Return W solving (X^T X + lam I) W = X^T targets. float32, one solve."""
    X = l2n(x_tr)
    d = X.shape[1]
    A = (X.T @ X).astype(np.float32)
    A[np.diag_indices(d)] += lam
    RHS = X.T @ np.asarray(targets, dtype=np.float32)
    return np.linalg.solve(A, RHS)


def probe_scores(x_tr, y_tr, x_te, classes, lam=1e-2):
    Y = np.zeros((len(y_tr), classes), np.float32)
    Y[np.arange(len(y_tr)), y_tr] = 1.0
    W = ridge_solve(x_tr, Y, lam)
    return l2n(x_te) @ W


def probe_acc(scores, y_te):
    return float((scores.argmax(axis=1) == y_te).mean())


def main():
    z = np.load(os.path.join(RUN, "features", "distill_features.npz"), allow_pickle=True)
    X = z["teacher"].astype(np.float32)  # (N,4096)
    L = z["live"].astype(np.float32)     # (N,128)
    y = z["y"].astype(np.int64)
    n = len(y)
    classes = int(y.max()) + 1
    print(f"N={n} classes={classes}", flush=True)

    seeds = [20261118, 20261119, 20261120]
    rows = []
    for seed in seeds:
        rng = np.random.RandomState(seed)
        idx = rng.permutation(n)
        n_tr = 2488
        tr, te = idx[:n_tr], idx[n_tr:]
        Xtr, Xte = X[tr], X[te]
        Ltr, Lte = L[tr], L[te]
        ytr, yte = y[tr], y[te]
        Ytr = np.zeros((len(ytr), classes), np.float32)
        Ytr[np.arange(len(ytr)), ytr] = 1.0

        # one 4096-d ridge solve for both outputs: [live 128 targets | class one-hot]
        targets = np.concatenate([Ltr, Ytr], axis=1)  # 128 + 200
        W = ridge_solve(Xtr, targets, lam=1e-2)
        Wdistill = W[:, :128]
        Wprobe = W[:, 128:]

        Dtr = l2n(Xtr @ Wdistill)
        Dte = l2n(Xte @ Wdistill)

        # PCA-128 fit on train teacher only (randomized range finder)
        mu = Xtr.mean(axis=0, keepdims=True)
        Xc = Xtr - mu
        rng2 = np.random.RandomState(seed + 1)
        Omega = rng2.normal(size=(Xc.shape[1], 160)).astype(np.float32)
        Q, _ = np.linalg.qr(Xc @ Omega)
        B = Q.T @ Xc
        _, _, Vt = np.linalg.svd(B, full_matrices=False)
        P = Vt[:128].T
        PCAtr = l2n((Xtr - mu) @ P)
        PCAte = l2n((Xte - mu) @ P)

        # random projection 128
        R = rng2.normal(size=(X.shape[1], 128)).astype(np.float32) / np.sqrt(128.0)
        RPtr = l2n(Xtr @ R)
        RPte = l2n(Xte @ R)

        def ev(name, tr_vec, te_vec, score_matrix):
            m = knn(tr_vec, ytr, te_vec, yte, k=5)
            m["probe"] = probe_acc(score_matrix, yte)
            m["name"] = name
            return m

        res = {}
        res["matrix4096"] = ev("matrix4096", Xtr, Xte, Xte @ Wprobe)
        res["live128"] = ev("live128", Ltr, Lte, probe_scores(Ltr, ytr, Lte, classes))
        res["distilled128"] = ev("distilled128", Dtr, Dte, probe_scores(Dtr, ytr, Dte, classes))
        res["pca128"] = ev("pca128", PCAtr, PCAte, probe_scores(PCAtr, ytr, PCAte, classes))
        res["randproj128"] = ev("randproj128", RPtr, RPte, probe_scores(RPtr, ytr, RPte, classes))
        res["_fidelity"] = {"distilled_cos_live": float(np.mean(np.sum(Dte * Lte, axis=1)))}

        for k, v in res.items():
            if k.startswith("_"):
                continue
            print(f"seed {seed} {k}: top1={v['top1']:.4f} top5={v['top5']:.4f} probe={v['probe']:.4f}",
                  flush=True)
        rows.append({"seed": seed, "res": res})

    agg = {}
    for name in ["matrix4096", "live128", "distilled128", "pca128", "randproj128"]:
        for metric in ["top1", "top5", "probe"]:
            vals = [r["res"][name][metric] for r in rows]
            agg[f"{name}.{metric}"] = {"mean": st.mean(vals), "sd": st.pstdev(vals), "vals": vals}

    deltas = {}
    for a, b in [("matrix4096", "distilled128"), ("matrix4096", "live128"),
                 ("distilled128", "live128"), ("pca128", "live128")]:
        for metric in ["top1", "top5", "probe"]:
            deltas[f"{a}_minus_{b}.{metric}"] = agg[f"{a}.{metric}"]["mean"] - agg[f"{b}.{metric}"]["mean"]

    out = {"protocol": {"seeds": seeds, "train": 2488, "heldout": 2000,
                        "lam_probe": 1e-2, "lam_distill": 1e-2,
                        "source": os.path.join(RUN, "features", "distill_features.npz")},
           "rows": rows, "agg": agg, "deltas": deltas}
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    print("\nAGGREGATE (3 seeds):")
    for name in ["matrix4096", "live128", "distilled128", "pca128", "randproj128"]:
        print(f"  {name:14s} top1={agg[name+'.top1']['mean']:.4f}±{agg[name+'.top1']['sd']:.4f} "
              f"top5={agg[name+'.top5']['mean']:.4f} probe={agg[name+'.probe']['mean']:.4f}")
    print("\nDELTAS (pp):")
    for k, v in deltas.items():
        print(f"  {k}: {v*100:+.2f}")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
