"""End-to-end cached-data validation of the ResNet50 adapter variant.

Artifact: runtime_store/models/additive_jepa/vision_resnet50_a1_in1k_adapter/best.onnx
(input [B,3,224,224] RGB, ImageNet mean/std; output concept [B,128]).
Cached images/labels: llava_images_more.npy + llava_images.npy + distill_features.npz paths.

If it reproduces the documented +25pp top-1 over the live 128 encoder, this is the
best "re-enable now" win and it dominates the 4096 matrix path on cost.
"""
import json
import os
import sys
import time

import numpy as np
import onnxruntime as ort

PHX = r"E:\079\v6.0Alixander\phoenix"
LV = os.path.join(PHX, "runtime_store", "models", "large_vision_encoder")
RUN = os.path.join(PHX, "runtime_store", "models", "io_train2", "video_20261118_192034")
ADAPTER = os.path.join(PHX, "runtime_store", "models", "additive_jepa",
                       "vision_resnet50_a1_in1k_adapter", "best.onnx")
OUT = r"E:\079\v6.0Alixander\tmp\unseal_benefit\resnet50_adapter_results.json"

MEAN = np.array([0.485, 0.456, 0.406], np.float32).reshape(1, 3, 1, 1)
STD = np.array([0.229, 0.224, 0.225], np.float32).reshape(1, 3, 1, 1)


def l2n(x, eps=1e-8):
    x = x.astype(np.float32, copy=False)
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), eps)


def knn(xtr, ytr, xte, yte, k=5):
    xtr, xte = l2n(xtr), l2n(xte)
    sims = xte @ xtr.T
    top = np.argsort(-sims, axis=1)[:, :k]
    return {"top1": float((ytr[top[:, 0]] == yte).mean()),
            "top5": float(np.mean([yte[i] in ytr[top[i]] for i in range(len(yte))]))}


def probe(x_tr, y_tr, x_te, y_te, classes, lam=1e-2):
    X = l2n(x_tr)
    d = X.shape[1]
    A = (X.T @ X).astype(np.float32)
    A[np.diag_indices(d)] += lam
    Y = np.zeros((len(y_tr), classes), np.float32)
    Y[np.arange(len(y_tr)), y_tr] = 1.0
    W = np.linalg.solve(A, X.T @ Y)
    return float(((l2n(x_te) @ W).argmax(axis=1) == y_te).mean())


def main():
    print("loading cache...", flush=True)
    imgs_a = np.load(os.path.join(LV, "llava_images_more.npy"), mmap_mode="r")
    imgs_b = np.load(os.path.join(LV, "llava_images.npy"), mmap_mode="r")
    z = np.load(os.path.join(RUN, "features", "distill_features.npz"), allow_pickle=True)
    y = z["y"].astype(np.int64)
    live = z["live"].astype(np.float32)
    # universe order: more4000 then the 488 disjoint from the 512 cache.
    # distill_features y/paths were built in this order; rebuild images accordingly:
    more_paths = json.load(open(os.path.join(LV, "llava_more_paths.json"), encoding="utf-8"))
    more_set = set(more_paths)
    # The 512 cache paths are not stored separately in this npz; its 488 additions
    # are the remaining rows in the 4488 order. We only need the 4000 rows here:
    # evaluate on the 4000 'more' universe with 2000 held-out as a clean check.
    imgs = np.asarray(imgs_a)
    y4000 = y[:4000]
    live4000 = live[:4000]
    print("images", imgs.shape, "labels", y4000.shape, flush=True)

    sess = ort.InferenceSession(ADAPTER, providers=["CPUExecutionProvider"])
    iname = sess.get_inputs()[0].name
    oname = sess.get_outputs()[0].name
    n = len(imgs)
    feats = np.zeros((n, 128), np.float32)
    t0 = time.time()
    bs = 16
    for i in range(0, n, bs):
        x = imgs[i:i + bs].astype(np.float32) / 255.0
        x = (x - MEAN) / STD
        out = sess.run([oname], {iname: x})[0]
        feats[i:i + len(x)] = np.asarray(out).reshape(len(x), -1)[:, :128]
        if i % 320 == 0:
            print(f"  encoded {i}/{n} ({time.time()-t0:.1f}s)", flush=True)
    print(f"encoded {n} in {time.time()-t0:.1f}s", flush=True)

    rows = []
    for seed in [20261118, 20261119, 20261120]:
        rng = np.random.RandomState(seed)
        idx = rng.permutation(n)
        tr, te = idx[:n - 2000], idx[n - 2000:]
        classes = int(y4000.max()) + 1
        m = {}
        m["adapter128"] = knn(feats[tr], y4000[tr], feats[te], y4000[te])
        m["adapter128"]["probe"] = probe(feats[tr], y4000[tr], feats[te], y4000[te], classes)
        m["live128"] = knn(live4000[tr], y4000[tr], live4000[te], y4000[te])
        m["live128"]["probe"] = probe(live4000[tr], y4000[tr], live4000[te], y4000[te], classes)
        print(f"seed {seed} adapter: {m['adapter128']} live: {m['live128']}", flush=True)
        rows.append({"seed": seed, **m})

    import statistics as st
    agg = {}
    for name in ["adapter128", "live128"]:
        for k in ["top1", "top5", "probe"]:
            vals = [r[name][k] for r in rows]
            agg[f"{name}.{k}"] = {"mean": st.mean(vals), "sd": st.pstdev(vals)}
    out = {"universe": n, "artifact": ADAPTER, "rows": rows, "agg": agg}
    json.dump(out, open(OUT, "w", encoding="utf-8"), indent=2)
    print("AGG", json.dumps(agg, indent=1))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
