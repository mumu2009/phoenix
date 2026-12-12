"""Lambda sweep for the 4096->128 distilled head.

Question raised by matrix_benefit.py: the doc's '128-d bottleneck loses 9pp top-1 /
29.5pp probe' used a ridge head chosen by MSE-to-live (lambda=1e-4).  If the consumer
is retrieval/classification, a different (stronger) ridge lambda may change the
conclusion.  This sweep reports held-out metrics for several lambdas on the cached
distill features (3 seeds, same protocol).
"""
import json
import os
import statistics as st

import numpy as np

RUN = r"E:\079\v6.0Alixander\phoenix\runtime_store\models\io_train2\video_20261118_192034"
OUT = r"E:\079\v6.0Alixander\tmp\unseal_benefit\matrix_lambda_sweep.json"


def l2n(x, eps=1e-8):
    x = x.astype(np.float32, copy=False)
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), eps)


def knn(xtr, ytr, xte, yte, k=5):
    xtr, xte = l2n(xtr), l2n(xte)
    sims = xte @ xtr.T
    top = np.argsort(-sims, axis=1)[:, :k]
    return {"top1": float((ytr[top[:, 0]] == yte).mean()),
            "top5": float(np.mean([yte[i] in ytr[top[i]] for i in range(len(yte))]))}


def ridge(x, t, lam):
    X = l2n(x)
    d = X.shape[1]
    A = (X.T @ X).astype(np.float32)
    A[np.diag_indices(d)] += lam
    return np.linalg.solve(A, X.T @ t.astype(np.float32))


def main():
    z = np.load(os.path.join(RUN, "features", "distill_features.npz"), allow_pickle=True)
    X, L, y = z["teacher"].astype(np.float32), z["live"].astype(np.float32), z["y"].astype(np.int64)
    classes = int(y.max()) + 1
    lams = [1e-4, 3e-4, 1e-3, 3e-3, 1e-2, 3e-2, 1e-1]
    results = {}
    for seed in [20261118, 20261119, 20261120]:
        rng = np.random.RandomState(seed)
        idx = rng.permutation(len(y))
        tr, te = idx[:2488], idx[2488:]
        Xtr, Xte, ytr, yte = X[tr], X[te], y[tr], y[te]
        Ytr = np.zeros((len(ytr), classes), np.float32)
        Ytr[np.arange(len(ytr)), ytr] = 1.0
        # representation probe: separate probe fitted on the 128 view under test
        for lam in lams:
            W = ridge(Xtr, L[tr], lam)
            Dtr, Dte = l2n(Xtr @ W), l2n(Xte @ W)
            m = knn(Dtr, ytr, Dte, yte)
            # probe on 128 view
            Wp = ridge(Dtr, Ytr, 1e-2)
            m["probe"] = float(((l2n(Dte) @ Wp).argmax(axis=1) == yte).mean())
            m["mse_to_live"] = float(np.mean((Dte - L[te]) ** 2))
            m["cos_to_live"] = float(np.mean(np.sum(Dte * l2n(L[te]), axis=1)))
            results.setdefault(str(lam), []).append({"seed": seed, **m})
    agg = {}
    for lam, rows in results.items():
        agg[lam] = {k: {"mean": st.mean([r[k] for r in rows]), "sd": st.pstdev([r[k] for r in rows])}
                    for k in ["top1", "top5", "probe", "mse_to_live", "cos_to_live"]}
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump({"rows": results, "agg": agg}, fh, indent=2)
    print("lambda   top1     top5     probe    mse_to_live  cos_to_live")
    for lam in lams:
        a = agg[str(lam)]
        print(f"{lam:<8g} {a['top1']['mean']:.4f}  {a['top5']['mean']:.4f}  "
              f"{a['probe']['mean']:.4f}  {a['mse_to_live']['mean']:.5f}     {a['cos_to_live']['mean']:.4f}")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
