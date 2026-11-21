#!/usr/bin/env python3
"""Align multimodal unit queries to the llama3.1 8b main-chain space.

Why this exists
---------------
LLaVA-1.5's vision projector lives in Vicuna / LLaMA-2 space; Qwen2-Audio's
connector lives in Qwen space.  Phoenix's main chain is llama3.1 8b (4096-d
unit queries).  Docs claim "already in llama3.1 space" as the *target
contract*; this script trains the residual adapter that makes that true.

Pipeline (GPU-friendly for GTX 1680 Super 6 GB)
-----------------------------------------------
1. Freeze multimodal encoders (served by multimodal_encdec_server.py :8085).
2. For each paired (media, caption):
     - media  -> mean unit query via POST /enc/{image|audio}
     - caption -> mean token embedding via llama-server POST /phx/enc
3. Cache both sides to disk (so the heavy servers can be stopped).
4. Train a residual MLP adapter on CUDA with AMP:
       aligned = x + scale * MLP(LayerNorm(x))
   Losses: cosine + MSE (+ optional in-batch InfoNCE).
5. Export adapter.pt + adapter.onnx under runtime_store/models/multimodal_align/.

Usage
-----
  # After enc/dec server + llama-server (/phx/enc) are up:
  python tools/train_unit_query_align.py \\
      --modality image \\
      --data_dir D:\\\\datasets\\\\tiny-imagenet-200\\\\train \\
      --llama_url http://127.0.0.1:8082 \\
      --encoder_url http://127.0.0.1:8085 \\
      --device cuda --amp --epochs 20 --batch_size 32

  # Audio (needs captions JSON):
  python tools/train_unit_query_align.py \\
      --modality audio \\
      --data_dir D:\\\\datasets\\\\musan_16k \\
      --captions D:\\\\datasets\\\\musan_16k\\\\captions.json \\
      --device cuda --amp
"""
from __future__ import annotations

import argparse
import base64
import json
import math
import os
import random
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    from torch.utils.data import DataLoader, Dataset
except ImportError as exc:
    raise SystemExit(f"torch is required: {exc}") from exc


UNIT_DIM = 4096
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
AUDIO_EXTS = {".wav", ".flac", ".ogg", ".mp3"}


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------
def _post_json(url: str, payload: dict, timeout: float = 300.0) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def encode_media(encoder_url: str, path: Path, modality: str) -> np.ndarray:
    raw = path.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    if modality == "image":
        mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        body = {"image": b64, "mime_type": mime, "return_sequence": False}
        resp = _post_json(f"{encoder_url.rstrip('/')}/enc/image", body)
    else:
        body = {
            "audio": b64,
            "mime_type": "audio/wav",
            "sample_rate": 16000,
            "return_sequence": False,
        }
        resp = _post_json(f"{encoder_url.rstrip('/')}/enc/audio", body)
    if not resp.get("ok", True) and "unit_query" not in resp:
        raise RuntimeError(resp.get("error", "encoder failed"))
    uq = np.asarray(resp.get("unit_query") or resp.get("mean_unit_query"), dtype=np.float32)
    if uq.ndim != 1 or uq.size != UNIT_DIM:
        raise RuntimeError(f"bad unit_query shape from encoder: {uq.shape}")
    return uq


def encode_text_phx(llama_url: str, text: str) -> np.ndarray:
    """Mean-pool /phx/enc hidden rows -> 4096-d main-chain unit query."""
    resp = _post_json(
        f"{llama_url.rstrip('/')}/phx/enc",
        {"content": text},
        timeout=120.0,
    )
    hidden = resp.get("hidden")
    if not isinstance(hidden, list) or not hidden:
        raise RuntimeError(f"/phx/enc returned no hidden: keys={list(resp.keys())}")
    arr = np.asarray(hidden, dtype=np.float32)
    if arr.ndim == 1:
        if arr.size != UNIT_DIM:
            raise RuntimeError(f"unexpected enc dim {arr.size}")
        return arr
    if arr.ndim != 2 or arr.shape[1] != UNIT_DIM:
        raise RuntimeError(f"unexpected enc shape {arr.shape}")
    return arr.mean(axis=0).astype(np.float32)


def encode_text_synthetic(text: str, dim: int = UNIT_DIM) -> np.ndarray:
    """Deterministic smoke-test target (NOT for production alignment)."""
    rng = np.random.RandomState(abs(hash(text)) % (2**31))
    v = rng.randn(dim).astype(np.float32)
    v /= max(1e-6, float(np.linalg.norm(v)))
    return v


# ---------------------------------------------------------------------------
# Caption discovery
# ---------------------------------------------------------------------------
def load_captions_json(path: Optional[Path]) -> Dict[str, str]:
    if path is None or not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("captions JSON must be an object {filename: caption}")
    return {str(k): str(v) for k, v in data.items()}


def discover_pairs(
    data_dir: Path,
    modality: str,
    captions: Dict[str, str],
    max_samples: int,
) -> List[Tuple[Path, str]]:
    pairs: List[Tuple[Path, str]] = []
    exts = IMAGE_EXTS if modality == "image" else AUDIO_EXTS
    for root, _dirs, files in os.walk(data_dir):
        root_p = Path(root)
        class_hint = root_p.name.replace("_", " ").replace("-", " ")
        for name in files:
            p = root_p / name
            if p.suffix.lower() not in exts:
                continue
            cap = captions.get(name) or captions.get(str(p)) or captions.get(p.as_posix())
            if not cap:
                # ImageFolder-style: use parent folder name as weak caption.
                cap = class_hint if class_hint and class_hint != data_dir.name else name
            pairs.append((p, cap))
            if max_samples > 0 and len(pairs) >= max_samples:
                return pairs
    return pairs


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------
def cache_path(cache_dir: Path, key: str) -> Path:
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in key)[:180]
    return cache_dir / f"{safe}.npz"


def load_or_build_cache(
    pairs: List[Tuple[Path, str]],
    modality: str,
    encoder_url: str,
    llama_url: str,
    text_backend: str,
    cache_dir: Path,
) -> List[Dict[str, Any]]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    rows: List[Dict[str, Any]] = []
    for i, (path, caption) in enumerate(pairs):
        key = f"{modality}__{path.resolve()}__{caption}"
        cp = cache_path(cache_dir, key)
        if cp.exists():
            try:
                rows.append(dict(np.load(cp, allow_pickle=True).item()))
                continue
            except Exception:
                pass
        try:
            media_uq = encode_media(encoder_url, path, modality)
            if text_backend == "phx":
                text_uq = encode_text_phx(llama_url, caption)
            else:
                text_uq = encode_text_synthetic(caption)
            row = {
                "path": str(path),
                "caption": caption,
                "media_uq": media_uq,
                "text_uq": text_uq,
            }
            np.save(cp, row, allow_pickle=True)
            rows.append(row)
        except Exception as exc:
            print(f"[align] skip {path.name}: {exc}", flush=True)
            continue
        if (i + 1) % 20 == 0:
            print(f"[align] cached {i + 1}/{len(pairs)}", flush=True)
    return rows


# ---------------------------------------------------------------------------
# Model / dataset
# ---------------------------------------------------------------------------
class UnitQueryAligner(nn.Module):
    """Residual MLP that nudges multimodal unit queries into llama3.1 space."""

    def __init__(self, dim: int = UNIT_DIM, hidden: int = 1024):
        super().__init__()
        self.norm = nn.LayerNorm(dim)
        self.mlp = nn.Sequential(
            nn.Linear(dim, hidden),
            nn.GELU(),
            nn.Dropout(0.05),
            nn.Linear(hidden, dim),
        )
        self.scale = nn.Parameter(torch.tensor(0.1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return x + self.scale * self.mlp(self.norm(x))


class PairDataset(Dataset):
    def __init__(self, rows: List[Dict[str, Any]]):
        self.rows = rows

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, idx: int) -> Dict[str, torch.Tensor]:
        r = self.rows[idx]
        return {
            "media": torch.from_numpy(np.asarray(r["media_uq"], dtype=np.float32)),
            "text": torch.from_numpy(np.asarray(r["text_uq"], dtype=np.float32)),
        }


def alignment_loss(
    pred: torch.Tensor,
    target: torch.Tensor,
    temperature: float = 0.07,
    use_infonce: bool = True,
) -> Tuple[torch.Tensor, Dict[str, float]]:
    pred_n = F.normalize(pred, dim=-1)
    tgt_n = F.normalize(target, dim=-1)
    cos = (pred_n * tgt_n).sum(dim=-1).mean()
    mse = F.mse_loss(pred, target)
    loss = (1.0 - cos) + 0.1 * mse
    stats = {"cos": float(cos.detach()), "mse": float(mse.detach())}
    if use_infonce and pred.size(0) > 1:
        logits = pred_n @ tgt_n.t() / temperature
        labels = torch.arange(pred.size(0), device=pred.device)
        nce = F.cross_entropy(logits, labels)
        loss = loss + 0.5 * nce
        stats["nce"] = float(nce.detach())
    stats["loss"] = float(loss.detach())
    return loss, stats


def export_onnx(model: nn.Module, path: Path, device: torch.device) -> None:
    model.eval()
    dummy = torch.randn(1, UNIT_DIM, device=device)
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.onnx.export(
        model,
        dummy,
        str(path),
        input_names=["unit_query"],
        output_names=["aligned_unit_query"],
        dynamic_axes={
            "unit_query": {0: "batch"},
            "aligned_unit_query": {0: "batch"},
        },
        opset_version=17,
    )
    print(f"[align] exported ONNX -> {path}", flush=True)


# ---------------------------------------------------------------------------
# Train
# ---------------------------------------------------------------------------
def train(args: argparse.Namespace) -> int:
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)

    device = torch.device(args.device)
    if device.type == "cuda" and not torch.cuda.is_available():
        print("[align] CUDA unavailable; falling back to cpu", flush=True)
        device = torch.device("cpu")
        args.amp = False

    captions = load_captions_json(Path(args.captions) if args.captions else None)
    modalities = ["image", "audio"] if args.modality == "both" else [args.modality]

    all_rows: List[Dict[str, Any]] = []
    for modality in modalities:
        data_dir = Path(args.data_dir if modality == args.modality or args.modality != "both" else (
            args.image_data_dir if modality == "image" else args.audio_data_dir
        ))
        if args.modality == "both":
            data_dir = Path(args.image_data_dir if modality == "image" else args.audio_data_dir)
        if not data_dir.exists():
            print(f"[align] missing data_dir for {modality}: {data_dir}", flush=True)
            continue
        pairs = discover_pairs(data_dir, modality, captions, args.max_samples)
        print(f"[align] {modality}: {len(pairs)} media/caption pairs", flush=True)
        if not pairs:
            continue
        if args.cache_only:
            # Reload whatever is already cached under this modality prefix.
            for cp in Path(args.cache_dir).glob(f"{modality}__*.npy"):
                try:
                    all_rows.append(dict(np.load(cp, allow_pickle=True).item()))
                except Exception:
                    pass
            continue
        rows = load_or_build_cache(
            pairs,
            modality,
            args.encoder_url,
            args.llama_url,
            args.text_backend,
            Path(args.cache_dir) / modality,
        )
        all_rows.extend(rows)

    if len(all_rows) < 2:
        print(f"[align] need >=2 cached pairs, got {len(all_rows)}", flush=True)
        return 1

    ds = PairDataset(all_rows)
    loader = DataLoader(ds, batch_size=args.batch_size, shuffle=True, num_workers=0, drop_last=True)
    model = UnitQueryAligner(UNIT_DIM, args.hidden).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    scaler = torch.cuda.amp.GradScaler(enabled=bool(args.amp) and device.type == "cuda")

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    best_cos = -1.0

    for epoch in range(1, args.epochs + 1):
        model.train()
        running = {"loss": 0.0, "cos": 0.0, "mse": 0.0, "nce": 0.0}
        steps = 0
        for batch in loader:
            media = batch["media"].to(device)
            text = batch["text"].to(device)
            opt.zero_grad(set_to_none=True)
            with torch.cuda.amp.autocast(enabled=scaler.is_enabled()):
                pred = model(media)
                loss, stats = alignment_loss(pred, text, use_infonce=not args.no_infonce)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            for k in running:
                running[k] += stats.get(k, 0.0)
            steps += 1
        for k in running:
            running[k] /= max(1, steps)
        print(
            f"[align] epoch {epoch}/{args.epochs} "
            f"loss={running['loss']:.4f} cos={running['cos']:.4f} "
            f"mse={running['mse']:.4f} nce={running.get('nce', 0):.4f}",
            flush=True,
        )
        ckpt = {
            "state_dict": model.state_dict(),
            "config": {
                "unit_dim": UNIT_DIM,
                "hidden": args.hidden,
                "text_backend": args.text_backend,
                "epoch": epoch,
                "metrics": running,
            },
        }
        torch.save(ckpt, out_dir / "aligner_last.pt")
        if running["cos"] > best_cos:
            best_cos = running["cos"]
            torch.save(ckpt, out_dir / "aligner_best.pt")
            export_onnx(model, out_dir / "aligner.onnx", device)

    meta = {
        "unit_dim": UNIT_DIM,
        "best_cos": best_cos,
        "samples": len(all_rows),
        "text_backend": args.text_backend,
        "note": "Apply aligned = Aligner(multimodal_unit_query) before injecting into llama3.1.",
    }
    (out_dir / "manifest.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"[align] done. best_cos={best_cos:.4f} -> {out_dir}", flush=True)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Train multimodal <-> llama3.1 unit-query aligner")
    p.add_argument("--modality", choices=["image", "audio", "both"], default="image")
    p.add_argument("--data_dir", default="", help="Single-modality media root")
    p.add_argument("--image_data_dir", default="", help="Used when --modality both")
    p.add_argument("--audio_data_dir", default="", help="Used when --modality both")
    p.add_argument("--captions", default="", help="JSON {filename: caption}")
    p.add_argument("--encoder_url", default="http://127.0.0.1:8085")
    p.add_argument("--llama_url", default="http://127.0.0.1:8082")
    p.add_argument(
        "--text_backend",
        choices=["phx", "synthetic"],
        default="phx",
        help="phx=/phx/enc on llama-server; synthetic=smoke only",
    )
    p.add_argument("--cache_dir", default="runtime_store/multimodal_align_cache")
    p.add_argument("--cache_only", action="store_true", help="Train from existing cache only")
    p.add_argument("--output_dir", default="runtime_store/models/multimodal_align")
    p.add_argument("--device", default="cuda")
    p.add_argument("--amp", action="store_true")
    p.add_argument("--epochs", type=int, default=20)
    p.add_argument("--batch_size", type=int, default=32)
    p.add_argument("--lr", type=float, default=1e-4)
    p.add_argument("--hidden", type=int, default=1024)
    p.add_argument("--max_samples", type=int, default=0, help="0 = all")
    p.add_argument("--no_infonce", action="store_true")
    p.add_argument("--seed", type=int, default=42)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.modality != "both" and not args.data_dir and not args.cache_only:
        print("[align] --data_dir is required unless --cache_only", flush=True)
        return 2
    if args.modality == "both":
        if not args.image_data_dir or not args.audio_data_dir:
            if args.data_dir:
                # Allow a single root containing image/ and audio/ subdirs.
                root = Path(args.data_dir)
                args.image_data_dir = args.image_data_dir or str(root / "images")
                args.audio_data_dir = args.audio_data_dir or str(root / "audio")
            elif not args.cache_only:
                print("[align] both requires --image_data_dir and --audio_data_dir", flush=True)
                return 2
    if args.text_backend == "phx":
        # Do NOT probe llama /health — with --parallel 1 it can cancel in-flight
        # generation.  Failures surface on the first /phx/enc call instead.
        print(
            f"[align] text targets from {args.llama_url}/phx/enc "
            "(ensure split-backend llama-server is already running)",
            flush=True,
        )
    return train(args)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("[align] interrupted", flush=True)
        raise SystemExit(130)
