#!/usr/bin/env python3
"""Build the A1 isolated-run media seed matrix artifact.

The isolated :5101 delivery run needs a *ready* 4096-d matrix artifact attached
to the mission, because the async matrix producer (tools/matrix_service.py,
io.matrix.mode) is not started in isolation.  Rather than fabricating numbers we
reuse recorded real hidden rows: matrix_T8_40/l2_shard_0.npz frame_means were
produced by the patched server's /phx/enc for the same 8B blob, so they are in
exactly the space context_units live in (norm mean 24.4 - the sigtrace finding
that motivated io.matrix.rowNormTarget=0.55).

Writes <dir>/<key>.f32 + <dir>/<key>.json in the io_matrix_artifact_store format.

Usage:
  python tools/make_a1_seed_matrix.py \
      --npz build/tmp/video_meme_seg/matrix_T8_40/l2_shard_0.npz \
      --dir build/tmp/a1_iso/runtime_store/matrices --key a1seed-media64 --rows 64
"""
import argparse
import json
import os

import numpy as np


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--npz", required=True)
    ap.add_argument("--dir", required=True)
    ap.add_argument("--key", default="a1seed-media64")
    ap.add_argument("--rows", type=int, default=64)
    args = ap.parse_args()

    z = np.load(args.npz, allow_pickle=True)
    rows = np.asarray(z["frame_means"], dtype="<f4").reshape(-1, 4096)
    rows = rows[: min(args.rows, rows.shape[0])]
    os.makedirs(args.dir, exist_ok=True)
    f32 = os.path.join(args.dir, args.key + ".f32")
    with open(f32, "wb") as fh:
        fh.write(rows.tobytes())
    meta = {
        "ok": True,
        "rows": int(rows.shape[0]),
        "dim": int(rows.shape[1]),
        "sourceRows": int(rows.shape[0]),
        "source": "matrix_T8_40 frame_means (real hidden rows from /phx/enc, same 8B blob)",
        "normMean": float(np.linalg.norm(rows, axis=1).mean()),
    }
    with open(os.path.join(args.dir, args.key + ".json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
        fh.write("\n")
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
