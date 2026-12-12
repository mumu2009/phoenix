import os

import numpy as np

run = r"E:\079\v6.0Alixander\phoenix\runtime_store\models\io_train2\video_20261118_192034"
z = np.load(os.path.join(run, "features", "distill_features.npz"), allow_pickle=True)
print("keys:", z.files)
for k in z.files:
    a = z[k]
    print(k, a.shape, a.dtype)
print("sample y:", z["y"][:3] if "y" in z.files else None)
print("meta:")
for f in ["features/features_meta.json", "image_distill/head_lin_ridge4096.contract.json"]:
    p = os.path.join(run, f)
    print("---", f, os.path.exists(p))
    if os.path.exists(p):
        print(open(p, "r", encoding="utf-8").read()[:2000])
