import json
import os

import numpy as np

base = r"E:\079\v6.0Alixander\phoenix\runtime_store\models\large_vision_encoder"
for f in ["llava_features.npy", "llava_features_more.npy", "llava_images.npy", "llava_images_more.npy"]:
    p = os.path.join(base, f)
    a = np.load(p, mmap_mode="r")
    print(f, "shape=", a.shape, "dtype=", a.dtype, "MB=", round(os.path.getsize(p) / 1e6, 1))

for f in ["llava_more_paths.json", "llava_paths.json"]:
    p = os.path.join(base, f)
    if not os.path.exists(p):
        print(f, "MISSING")
        continue
    with open(p, "r", encoding="utf-8") as fh:
        d = json.load(fh)
    print(f, "type=", type(d).__name__, "len=", len(d))
    if isinstance(d, dict):
        keys = list(d)[:10]
        print("  keys:", keys)
        for k in keys[:3]:
            print("  ", k, "->", str(d[k])[:300])
    else:
        for x in d[:5]:
            print("  ", str(x)[:300])

# look for other encoders / heads
for root, dirs, files in os.walk(r"E:\079\v6.0Alixander\phoenix\runtime_store\models"):
    for f in files:
        if f.endswith((".onnx", ".json", ".pt", ".npz")) and ("head" in f or "project" in f or "encoder" in f):
            p = os.path.join(root, f)
            sz = os.path.getsize(p)
            if sz > 10000:
                print("MODEL", os.path.relpath(p, r"E:\079\v6.0Alixander\phoenix"), round(sz / 1e6, 2), "MB")
