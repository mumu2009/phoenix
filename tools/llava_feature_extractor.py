#!/usr/bin/env python3
"""llava_feature_extractor.py - deterministic LLaVA-1.5-7B vision-teacher feature extractor.

What it produces
----------------
For each input image: the exact 4096-d "teacher" vector the v10.1 distillation head was
trained against, i.e.
    image -> CLIP ViT-L/14-336 (llava vision_tower) -> hidden_states[vision_feature_layer]
          -> drop CLS token (select_strategy "default") -> image_features [1,576,1024]
          -> multi_modal_projector (linear_1 -> GELU -> linear_2) -> [1,576,4096]
The runtime head `head_lin_ridge4096` consumes the MEAN over the 576 tokens.

Design choices
--------------
* Only the tensors present in `model-00001-of-00003.safetensors` are needed
  (vision_tower.* + multi_modal_projector.*); the LLM shards are not loaded.
* `transformers.CLIPVisionModel` builds the tower; weights are loaded from the
  safetensors shard(s) with key renaming (`vision_tower.vision_model.*` ->
  `vision_model.*`). The projector is rebuilt from the shard's own tensor shapes.
* CPU only, eval mode, no dropout, deterministic.
* Default output: mean vectors [N,4096] fp32 (+ tokens only with --save-tokens).
* `--validate` compares against the recorded Oct-16 caches (ground truth) and
  prints per-image cosines; it fails loudly if the mean is below --min-cos.

Usage
-----
  python tools/llava_feature_extractor.py --model-dir runtime_store/models/llava_1_5_7b \
      --validate --cache runtime_store/models/large_vision_encoder/llava_features_more.npy \
      --paths runtime_store/models/large_vision_encoder/llava_more_paths.json --n 20

  python tools/llava_feature_extractor.py --model-dir runtime_store/models/llava_1_5_7b \
      --image-dir some/dir --out features.npz --batch 8

  python tools/llava_feature_extractor.py --model-dir ... --paths-json <list.json> \
      --out teacher_mean.npz --threads 8
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import sys
import time

import numpy as np

import torch
import torch.nn as nn
from safetensors import safe_open

try:
    from transformers import CLIPVisionConfig, CLIPVisionModel, CLIPImageProcessor
except Exception as exc:  # pragma: no cover
    raise SystemExit("transformers is required: %s" % exc)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_DEFAULT = "runtime_store/models/llava_1_5_7b"
CACHE_DEFAULT = "runtime_store/models/large_vision_encoder/llava_features_more.npy"
PATHS_DEFAULT = "runtime_store/models/large_vision_encoder/llava_more_paths.json"


def log(msg):
    print("[llava-extract] %s" % msg, flush=True)


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def read_shard_header(path):
    with open(path, "rb") as f:
        import struct
        n = struct.unpack("<Q", f.read(8))[0]
        return json.loads(f.read(n).decode("utf-8"))


def load_tower_and_projector(model_dir):
    cfg = json.load(open(os.path.join(model_dir, "config.json"), encoding="utf-8"))
    vc = cfg["vision_config"]
    tower_cfg = CLIPVisionConfig(
        hidden_size=vc["hidden_size"], image_size=vc["image_size"],
        intermediate_size=vc["intermediate_size"],
        num_attention_heads=vc["num_attention_heads"],
        num_hidden_layers=vc["num_hidden_layers"],
        patch_size=vc["patch_size"], projection_dim=vc.get("projection_dim", 768),
        hidden_act="quick_gelu",
    )
    tower = CLIPVisionModel(tower_cfg)
    # gather shards present (vision keys are concentrated in shard 1, but stay shard-agnostic)
    shards = sorted(glob.glob(os.path.join(model_dir, "model-*-of-*.safetensors")))
    if not shards:
        shards = sorted(glob.glob(os.path.join(model_dir, "*.safetensors")))
    if not shards:
        raise SystemExit("no safetensors shards under %s" % model_dir)
    want_tower = {}
    proj = {}
    header_shapes = {}
    for sh in shards:
        hdr = read_shard_header(sh) if os.path.getsize(sh) > 8 else {}
        with safe_open(sh, framework="pt", device="cpu") as f:
            for k in f.keys():
                if k.startswith("vision_tower."):
                    want_tower[k[len("vision_tower."):]] = f.get_tensor(k)
                elif k.startswith("multi_modal_projector."):
                    proj[k[len("multi_modal_projector."):]] = f.get_tensor(k)
                if k in hdr and k != "__metadata__":
                    header_shapes[k] = hdr[k].get("shape")
    missing, unexpected = tower.load_state_dict(want_tower, strict=False)
    if missing:
        raise SystemExit("tower weights missing after load: %s" % missing[:5])
    # projector: rebuild linear_1/linear_2 from actual tensor shapes (fp16 weights -> fp32 math)
    need = ["linear_1.weight", "linear_1.bias", "linear_2.weight", "linear_2.bias"]
    if not all(k in proj for k in need):
        raise SystemExit("projector tensors missing: %s" % [k for k in need if k not in proj])
    l1 = nn.Linear(proj["linear_1.weight"].shape[1], proj["linear_1.weight"].shape[0], bias=True)
    l2 = nn.Linear(proj["linear_2.weight"].shape[1], proj["linear_2.weight"].shape[0], bias=True)
    with torch.no_grad():
        l1.weight.copy_(proj["linear_1.weight"].float())
        l1.bias.copy_(proj["linear_1.bias"].float())
        l2.weight.copy_(proj["linear_2.weight"].float())
        l2.bias.copy_(proj["linear_2.bias"].float())
    act = nn.GELU()
    tower.eval()
    l1.eval()
    l2.eval()
    meta = {
        "model_dir": model_dir,
        "tower_config": {k: tower_cfg.to_dict()[k] for k in
                         ("hidden_size", "image_size", "num_hidden_layers", "patch_size",
                          "num_attention_heads", "intermediate_size")},
        "projector": {"linear_1": [l1.in_features, l1.out_features],
                      "linear_2": [l2.in_features, l2.out_features],
                      "act": cfg.get("projector_hidden_act")},
        "vision_feature_layer": cfg.get("vision_feature_layer", -2),
        "vision_feature_select_strategy": cfg.get("vision_feature_select_strategy", "default"),
        "shards_used": [os.path.basename(s) for s in shards],
        "shards_sha256": {os.path.basename(s): sha256_file(s) for s in shards},
    }
    return tower, l1, l2, act, cfg, CLIPImageProcessor.from_pretrained(model_dir), meta


def _preprocess(processor, images):
    """images: list of PIL.Image -> torch tensor [B,3,336,336] float32."""
    if images and not hasattr(images[0], "convert"):
        raise SystemExit("expected PIL images")
    px = processor(images=images, return_tensors="pt")["pixel_values"]
    return px.float()


def extract_batch(tower, l1, l2, act, cfg, processor, images):
    layer = int(cfg.get("vision_feature_layer", -2))
    select = cfg.get("vision_feature_select_strategy", "default")
    px = _preprocess(processor, images)
    with torch.no_grad():
        out = tower(pixel_values=px, output_hidden_states=True)
        hs = out.hidden_states[layer]
        if select == "default":
            hs = hs[:, 1:, :]
        feats = l2(act(l1(hs)))
    return feats.numpy()  # [B,576,4096] float32


def load_paths(args):
    if args.paths_json:
        data = json.load(open(args.paths_json, encoding="utf-8"))
        return [str(p) for p in data]
    if args.image_dir:
        exts = ("*.jpg", "*.jpeg", "*.png", "*.JPEG", "*.JPG")
        out = []
        for e in exts:
            out += glob.glob(os.path.join(args.image_dir, e))
        return sorted(out)
    if args.images:
        return [p.strip() for p in args.images.split(",") if p.strip()]
    raise SystemExit("no images: use --images/--image-dir/--paths-json")


def load_cached(cache_path, paths):
    arr = np.load(cache_path, mmap_mode="r")
    if arr.shape[0] != len(paths):
        log("WARN cache rows %d vs paths %d" % (arr.shape[0], len(paths)))
    return arr


def run_validate(args):
    tower, l1, l2, act, cfg, processor, meta = load_tower_and_projector(args.model_dir)
    paths = load_paths(args)
    cache_path = os.path.join(ROOT, args.cache) if not os.path.isabs(args.cache) else args.cache
    paths_json = os.path.join(ROOT, args.paths) if not os.path.isabs(args.paths) else args.paths
    cache_paths = [str(p) for p in json.load(open(paths_json, encoding="utf-8"))]
    cache = load_cached(cache_path, cache_paths)
    idx = {}
    for i, p in enumerate(cache_paths):
        idx[os.path.normpath(p)] = i
    use = []
    for p in paths:
        np_ = os.path.normpath(p)
        if np_ in idx:
            use.append((np_, idx[np_]))
        elif len(use) < args.n and os.path.exists(np_):
            use.append((np_, None))
    use = use[: args.n]
    if args.input_mode == "cached224":
        # build 224-image source from the recorded 224 cache (specimen mode, not the original JPEGs)
        img224 = np.load(os.path.join(ROOT, "runtime_store/models/large_vision_encoder/llava_images_more.npy"),
                         mmap_mode="r")
    from PIL import Image
    rows = []
    for k, (p, ci) in enumerate(use):
        if args.input_mode == "cached224" and ci is not None:
            im = Image.fromarray(np.asarray(img224[ci], dtype=np.uint8)).convert("RGB")
        else:
            im = Image.open(p).convert("RGB")
        feats = extract_batch(tower, l1, l2, act, cfg, processor, [im])[0]  # [576,4096]
        pooled = feats.mean(axis=0)
        if ci is None:
            rows.append({"path": p, "cached": False, "mean_norm": float(np.linalg.norm(pooled))})
            continue
        ref = np.asarray(cache[ci], dtype=np.float32)  # [576,4096] fp16->fp32
        ref_pooled = ref.mean(axis=0)
        # per-image cosine: mean over tokens of per-token cosine, plus pooled cosine
        fn = feats / np.maximum(np.linalg.norm(feats, axis=1, keepdims=True), 1e-8)
        rn = ref / np.maximum(np.linalg.norm(ref, axis=1, keepdims=True), 1e-8)
        tok_cos = float(np.mean(np.sum(fn * rn, axis=1)))
        pool_cos = float(np.dot(pooled, ref_pooled) /
                         max(1e-9, np.linalg.norm(pooled) * np.linalg.norm(ref_pooled)))
        corr = float(np.corrcoef(pooled, ref_pooled)[0, 1])
        rows.append({"path": p, "cached": True, "token_cos": tok_cos, "pooled_cos": pool_cos,
                     "pearson": corr, "mean_norm": float(np.linalg.norm(pooled))})
        log("  %2d %-60s token_cos=%.5f pooled_cos=%.5f pearson=%.5f norm=%.2f"
            % (k + 1, os.path.basename(p), tok_cos, pool_cos, corr, float(np.linalg.norm(pooled))))
    cached = [r for r in rows if r.get("cached")]
    if not cached:
        raise SystemExit("no cached rows matched; check --paths vs --paths-json")
    tok = np.array([r["token_cos"] for r in cached])
    pool = np.array([r["pooled_cos"] for r in cached])
    pear = np.array([r["pearson"] for r in cached])
    summary = {
        "n": len(cached),
        "token_cos_mean": float(tok.mean()), "token_cos_min": float(tok.min()),
        "pooled_cos_mean": float(pool.mean()), "pooled_cos_min": float(pool.min()),
        "pearson_mean": float(pear.mean()),
        "mean_norm_mean": float(np.mean([r["mean_norm"] for r in cached])),
        "target_mean_cos": args.min_cos,
        "pass": bool(pool.mean() >= args.min_cos),
        "meta": meta,
        "rows": rows,
    }
    log("VALIDATION: n=%d token_cos=%.5f (min %.5f) pooled_cos=%.5f (min %.5f) pearson=%.5f "
        "mean_norm=%.2f -> %s"
        % (summary["n"], summary["token_cos_mean"], summary["token_cos_min"],
           summary["pooled_cos_mean"], summary["pooled_cos_min"], summary["pearson_mean"],
           summary["mean_norm_mean"], "PASS" if summary["pass"] else "FAIL"))
    if args.report:
        os.makedirs(os.path.dirname(os.path.abspath(args.report)) or ".", exist_ok=True)
        json.dump(summary, open(args.report, "w", encoding="utf-8"), indent=2)
        log("report: %s" % args.report)
    if not summary["pass"]:
        log("STOP: extracted features do not reproduce the recorded teacher stats "
            "(mean pooled cosine %.4f < %.2f). Do not proceed to re-run the head." %
            (summary["pooled_cos_mean"], args.min_cos))
        return 2
    return 0


def run_extract(args):
    tower, l1, l2, act, cfg, processor, meta = load_tower_and_projector(args.model_dir)
    paths = load_paths(args)
    log("extract: %d images, batch=%d, threads=%d" % (len(paths), args.batch, args.threads))
    from PIL import Image
    torch.set_num_threads(int(args.threads))
    means = np.zeros((len(paths), 4096), dtype=np.float32)
    toks = None
    if args.save_tokens:
        toks = np.zeros((len(paths), 576, 4096), dtype=np.float16)
    t0 = time.time()
    for s in range(0, len(paths), args.batch):
        chunk = paths[s:s + args.batch]
        ims = [Image.open(p).convert("RGB") for p in chunk]
        feats = extract_batch(tower, l1, l2, act, cfg, processor, ims)
        means[s:s + len(chunk)] = feats.mean(axis=1)
        if toks is not None:
            toks[s:s + len(chunk)] = feats.astype(np.float16)
        if (s // args.batch + 1) % 10 == 0 or s + args.batch >= len(paths):
            done = min(s + len(chunk), len(paths))
            el = time.time() - t0
            log("  %d/%d (%.1fs, %.2fs/img, eta %.0fs)"
                % (done, len(paths), el, el / done, el / done * (len(paths) - done)))
    out = {"mean": means, "paths": np.array(paths), "meta": json.dumps(meta)}
    if toks is not None:
        out["tokens"] = toks
    out_path = args.out or os.path.join(ROOT, "build/tmp/llava_features.npz")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    np.savez_compressed(out_path, **out)
    log("wrote %s (%.1f MB)" % (out_path, os.path.getsize(out_path) / 1e6))
    if args.head:
        # deployable path: mean teacher vector -> distilled 4096->128 head -> concept
        hc = json.load(open(args.head, encoding="utf-8"))
        wf = os.path.join(os.path.dirname(os.path.abspath(args.head)), hc["weightFile"])
        W, b = hc["tensors"][0], hc["tensors"][1]
        wb = np.fromfile(wf, dtype="<f4")
        Wm = wb[: W["shape"][0] * W["shape"][1]].reshape(W["shape"])
        bm = wb[W["shape"][0] * W["shape"][1]:]
        x = means / np.maximum(np.linalg.norm(means, axis=1, keepdims=True), 1e-8)
        z = x @ Wm.T + bm
        z = z / np.maximum(np.linalg.norm(z, axis=1, keepdims=True), 1e-8)
        npz_head = os.path.splitext(out_path)[0] + ".concept128.npz"
        np.savez_compressed(npz_head, concept=z.astype(np.float32), paths=np.array(paths))
        log("applied head %s -> %s (concept %s)" % (args.head, npz_head, z.shape))
    side = {
        "createdAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "tool": "tools/llava_feature_extractor.py",
        "model_dir": args.model_dir,
        "images": len(paths),
        "out": out_path,
        "meta": meta,
    }
    json.dump(side, open(os.path.splitext(out_path)[0] + ".json", "w", encoding="utf-8"), indent=2)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model-dir", default=os.path.join(ROOT, MODEL_DEFAULT))
    ap.add_argument("--images", default="")
    ap.add_argument("--image-dir", default="")
    ap.add_argument("--paths-json", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--save-tokens", action="store_true")
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--cache", default=CACHE_DEFAULT)
    ap.add_argument("--paths", default=PATHS_DEFAULT)
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--min-cos", type=float, default=0.99)
    ap.add_argument("--input-mode", default="original", choices=["original", "cached224"])
    ap.add_argument("--report", default="")
    ap.add_argument("--head", default="", help="optional io_head contract; also emit 128-d concept vectors")
    args = ap.parse_args(argv)
    if args.validate:
        if not args.paths_json and not args.image_dir and not args.images:
            args.paths_json = os.path.join(ROOT, args.paths)
        return run_validate(args)
    return run_extract(args)


if __name__ == "__main__":
    sys.exit(main())
