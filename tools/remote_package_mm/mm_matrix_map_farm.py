#!/usr/bin/env python3
"""Remote farm: measure the linear map between two unit-query matrices.

This package is the multimodal counterpart of remote_package_v4.
Copy the folder to a remote machine and double-click start.bat.
It does not start llama, does not curl /health, and does not need GPU.

Each slice is slices/pair_*.npz with:
  X  float32 (n, d)   media / source unit queries (rows)
  Y  float32 (n, d)   main-chain / target unit queries (rows)
Optional:
  gt_W float32 (d, d)  only on synthetic slices, for recovery self-check

Fit W (d, d) by ridge: X @ W ~= Y.
Report identity baseline vs mapped cosine / mse on a held-out tail.
Finished slices write results/metrics_<stem>.json and are skipped on re-run.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np


def _l2_rows(a: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(a, axis=1, keepdims=True)
    return a / np.maximum(n, 1e-8)


def mean_row_cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float((_l2_rows(a) * _l2_rows(b)).sum(axis=1).mean())


def mse(a: np.ndarray, b: np.ndarray) -> float:
    d = a.astype(np.float64) - b.astype(np.float64)
    return float(np.mean(d * d))


def fit_ridge(x: np.ndarray, y: np.ndarray, lam: float) -> np.ndarray:
    """W such that x @ W ~= y. x,y are (n, d)."""
    x64 = np.asarray(x, dtype=np.float64)
    y64 = np.asarray(y, dtype=np.float64)
    d = x64.shape[1]
    gram = x64.T @ x64
    gram.flat[:: d + 1] += float(lam)
    return np.linalg.solve(gram, x64.T @ y64).astype(np.float32)


def split_holdout(n: int, holdout_frac: float) -> tuple[int, int]:
    if n < 8:
        return n, 0
    n_hold = max(1, int(round(n * holdout_frac)))
    n_hold = min(n_hold, n // 5 if n >= 10 else 1)
    return n - n_hold, n_hold


def measure_pair(
    x: np.ndarray, y: np.ndarray, lam: float, holdout_frac: float
) -> tuple[dict, np.ndarray]:
    x = np.asarray(x, dtype=np.float32)
    y = np.asarray(y, dtype=np.float32)
    if x.ndim != 2 or y.ndim != 2 or x.shape != y.shape:
        raise ValueError(f"X and Y must be the same (n, d), got {x.shape} vs {y.shape}")
    if x.shape[0] < 2:
        raise ValueError("need at least 2 rows")
    n, d = x.shape
    n_train, n_hold = split_holdout(n, holdout_frac)
    x_tr, y_tr = x[:n_train], y[:n_train]
    t0 = time.perf_counter()
    w = fit_ridge(x_tr, y_tr, lam)
    fit_ms = (time.perf_counter() - t0) * 1000.0
    pred_tr = x_tr @ w
    out = {
        "n": int(n),
        "dim": int(d),
        "n_train": int(n_train),
        "n_holdout": int(n_hold),
        "lambda": float(lam),
        "fit_ms": round(fit_ms, 3),
        "train_cosine_identity": round(mean_row_cosine(x_tr, y_tr), 6),
        "train_cosine_mapped": round(mean_row_cosine(pred_tr, y_tr), 6),
        "train_mse_identity": round(mse(x_tr, y_tr), 6),
        "train_mse_mapped": round(mse(pred_tr, y_tr), 6),
    }
    if n_hold:
        x_ho, y_ho = x[n_train:], y[n_train:]
        pred_ho = x_ho @ w
        out["holdout_cosine_identity"] = round(mean_row_cosine(x_ho, y_ho), 6)
        out["holdout_cosine_mapped"] = round(mean_row_cosine(pred_ho, y_ho), 6)
        out["holdout_mse_identity"] = round(mse(x_ho, y_ho), 6)
        out["holdout_mse_mapped"] = round(mse(pred_ho, y_ho), 6)
    else:
        out["holdout_cosine_identity"] = None
        out["holdout_cosine_mapped"] = None
        out["holdout_mse_identity"] = None
        out["holdout_mse_mapped"] = None
    # Map helps when holdout (or train, if no holdout) cosine rises.
    base = out["holdout_cosine_identity"]
    mapped = out["holdout_cosine_mapped"]
    if base is None:
        base = out["train_cosine_identity"]
        mapped = out["train_cosine_mapped"]
    out["map_beats_identity"] = bool(mapped > base + 1e-4)
    s = np.linalg.svd(w.astype(np.float64), compute_uv=False)
    out["w_rank"] = int(np.sum(s > 1e-4 * s[0])) if s.size and s[0] > 0 else 0
    out["w_cond"] = round(float(s[0] / s[-1]), 4) if s.size and s[-1] > 0 else None
    return out, w


def init_synth(slices: Path, seed: int = 1104) -> list[str]:
    slices.mkdir(parents=True, exist_ok=True)
    rng = np.random.RandomState(seed)
    specs = [
        ("pair_synth_d64_clean", 64, 256, 0.0),
        ("pair_synth_d64_noise", 64, 256, 0.05),
        ("pair_synth_d128_noise", 128, 192, 0.08),
    ]
    written = []
    for name, dim, n, noise in specs:
        path = slices / f"{name}.npz"
        if path.exists():
            written.append(name)
            continue
        x = rng.randn(n, dim).astype(np.float32)
        gt = rng.randn(dim, dim).astype(np.float32) * (1.0 / np.sqrt(dim))
        y = (x @ gt).astype(np.float32)
        if noise > 0:
            y = y + rng.randn(n, dim).astype(np.float32) * noise
        np.savez(path, X=x, Y=y, gt_W=gt, noise=np.float32(noise))
        written.append(name)
        print(f"[mm-farm] synth {name} n={n} d={dim} noise={noise}")
    return written


def load_pair(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray | None]:
    with np.load(path, allow_pickle=False) as z:
        if "X" not in z.files or "Y" not in z.files:
            raise ValueError(f"{path.name} needs X and Y")
        gt = z["gt_W"] if "gt_W" in z.files else None
        return z["X"], z["Y"], gt


def train_linear(
    x: np.ndarray,
    y: np.ndarray,
    *,
    epochs: int,
    batch: int,
    lr: float,
    device: str,
    amp: bool,
    holdout_frac: float,
) -> tuple[dict, np.ndarray]:
    """SGD on W (d, d) so X @ W ~= Y. Uses CUDA when device=cuda."""
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    x = np.asarray(x, dtype=np.float32)
    y = np.asarray(y, dtype=np.float32)
    if x.ndim != 2 or x.shape != y.shape or x.shape[0] < 2:
        raise ValueError(f"X and Y must share shape (n, d), got {x.shape} vs {y.shape}")
    n, d = x.shape
    n_train, n_hold = split_holdout(n, holdout_frac)
    dev = torch.device(device)
    use_amp = bool(amp and dev.type == "cuda")
    torch.manual_seed(1104)
    layer = nn.Linear(d, d, bias=False).to(dev)
    nn.init.normal_(layer.weight, std=1.0 / (d ** 0.5))
    opt = torch.optim.AdamW(layer.parameters(), lr=lr, weight_decay=0.0)
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)
    xt = torch.from_numpy(x[:n_train])
    yt = torch.from_numpy(y[:n_train])
    t0 = time.perf_counter()
    last_loss = 0.0
    steps = 0
    layer.train()
    for _epoch in range(max(1, epochs)):
        perm = torch.randperm(n_train)
        for start in range(0, n_train, max(1, batch)):
            idx = perm[start : start + batch]
            if idx.numel() < 2:
                continue
            xb = xt[idx].to(dev, non_blocking=True)
            yb = yt[idx].to(dev, non_blocking=True)
            opt.zero_grad(set_to_none=True)
            with torch.amp.autocast(device_type=dev.type, enabled=use_amp):
                pred = layer(xb)
                pred_n = F.normalize(pred, dim=-1)
                yb_n = F.normalize(yb, dim=-1)
                cos = (pred_n * yb_n).sum(dim=-1).mean()
                loss = (1.0 - cos) + 0.1 * F.mse_loss(pred, yb)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            last_loss = float(loss.detach())
            steps += 1
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    # nn.Linear computes x @ W.T ; store W so x @ W matches the ridge convention.
    w = layer.weight.detach().float().cpu().numpy().T.copy()
    pred_tr = x[:n_train] @ w
    out = {
        "trained": True,
        "device": str(dev),
        "amp": use_amp,
        "epochs": int(epochs),
        "batch": int(batch),
        "steps": int(steps),
        "last_loss": round(last_loss, 6),
        "train_ms": round(elapsed_ms, 3),
        "n": int(n),
        "dim": int(d),
        "n_train": int(n_train),
        "n_holdout": int(n_hold),
        "train_cosine_identity": round(mean_row_cosine(x[:n_train], y[:n_train]), 6),
        "train_cosine_mapped": round(mean_row_cosine(pred_tr, y[:n_train]), 6),
        "train_mse_identity": round(mse(x[:n_train], y[:n_train]), 6),
        "train_mse_mapped": round(mse(pred_tr, y[:n_train]), 6),
    }
    if n_hold:
        pred_ho = x[n_train:] @ w
        out["holdout_cosine_identity"] = round(mean_row_cosine(x[n_train:], y[n_train:]), 6)
        out["holdout_cosine_mapped"] = round(mean_row_cosine(pred_ho, y[n_train:]), 6)
        out["holdout_mse_identity"] = round(mse(x[n_train:], y[n_train:]), 6)
        out["holdout_mse_mapped"] = round(mse(pred_ho, y[n_train:]), 6)
    else:
        out["holdout_cosine_identity"] = None
        out["holdout_cosine_mapped"] = None
        out["holdout_mse_identity"] = None
        out["holdout_mse_mapped"] = None
    base = out["holdout_cosine_identity"]
    mapped = out["holdout_cosine_mapped"]
    if base is None:
        base = out["train_cosine_identity"]
        mapped = out["train_cosine_mapped"]
    out["map_beats_identity"] = bool(mapped > base + 1e-4)
    if dev.type == "cuda":
        out["gpu_name"] = torch.cuda.get_device_name(dev)
    return out, w


def run_farm(
    root: Path,
    lam: float,
    holdout_frac: float,
    *,
    train: bool,
    epochs: int,
    batch: int,
    lr: float,
    device: str,
    amp: bool,
) -> int:
    slices = root / "slices"
    results = root / "results"
    results.mkdir(parents=True, exist_ok=True)
    pairs = sorted(slices.glob("pair_*.npz"))
    if not pairs:
        print("[mm-farm] no slices/pair_*.npz")
        return 2
    n_ok = 0
    n_skip = 0
    n_fail = 0
    for path in pairs:
        stem = path.stem
        out_json = results / f"metrics_{stem}.json"
        if out_json.exists():
            try:
                prev = json.loads(out_json.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                prev = {}
            if (not train) or prev.get("trained"):
                print(f"[mm-farm] skip {stem} (already done)")
                n_skip += 1
                continue
        print(f"[mm-farm] {'train' if train else 'measure'} {stem} device={device}")
        try:
            x, y, gt = load_pair(path)
            if train:
                metrics, w = train_linear(
                    x, y,
                    epochs=epochs, batch=batch, lr=lr, device=device, amp=amp,
                    holdout_frac=holdout_frac,
                )
            else:
                metrics, w = measure_pair(x, y, lam, holdout_frac)
            if gt is not None and gt.shape == w.shape:
                num = float(np.vdot(w.astype(np.float64), gt.astype(np.float64)))
                den = float(np.linalg.norm(w) * np.linalg.norm(gt))
                metrics["synthetic_w_cosine"] = round(num / den, 6) if den else 0.0
            metrics["slice"] = stem
            metrics["ok"] = True
            np.save(results / f"W_{stem}.npy", w)
            out_json.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
            elapsed = metrics.get("train_ms", metrics.get("fit_ms"))
            print(
                f"[mm-farm] {stem} id_cos={metrics['train_cosine_identity']:.4f} "
                f"map_cos={metrics['train_cosine_mapped']:.4f} "
                f"beats={metrics['map_beats_identity']} ms={elapsed}"
            )
            n_ok += 1
        except Exception as exc:
            n_fail += 1
            err = {"slice": stem, "ok": False, "error": str(exc)}
            out_json.write_text(json.dumps(err, indent=2), encoding="utf-8")
            print(f"[mm-farm] FAIL {stem}: {exc}")
    summary = {
        "ok": n_fail == 0,
        "trained": bool(train),
        "device": device if train else "ridge-cpu",
        "measured": n_ok,
        "skipped": n_skip,
        "failed": n_fail,
        "slices": len(pairs),
    }
    (results / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(
        f"[mm-farm] done measured={n_ok} skipped={n_skip} failed={n_fail} "
        f"of {len(pairs)}"
    )
    return 0 if n_fail == 0 else 1


def self_check() -> int:
    rng = np.random.RandomState(7)
    d, n = 32, 80
    x = rng.randn(n, d).astype(np.float32)
    gt = rng.randn(d, d).astype(np.float32) / np.sqrt(d)
    y = (x @ gt).astype(np.float32)
    metrics, w = measure_pair(x, y, lam=1e-3, holdout_frac=0.2)
    num = float(np.vdot(w, gt))
    den = float(np.linalg.norm(w) * np.linalg.norm(gt))
    cos_w = num / den
    print(
        f"[mm-farm] self-check holdout_cos={metrics['holdout_cosine_mapped']} "
        f"w_cos={cos_w:.4f}"
    )
    if metrics["holdout_cosine_mapped"] < 0.98 or cos_w < 0.98:
        print("[mm-farm] self-check ridge FAIL")
        return 1
    learned, w_sgd = train_linear(
        x, y, epochs=40, batch=16, lr=0.05, device="cpu", amp=False, holdout_frac=0.2
    )
    print(
        f"[mm-farm] self-check sgd device={learned['device']} "
        f"holdout_cos={learned['holdout_cosine_mapped']} steps={learned['steps']}"
    )
    if learned["holdout_cosine_mapped"] < 0.85 or learned["steps"] < 1:
        print("[mm-farm] self-check train FAIL")
        return 1
    _ = w_sgd
    print("[mm-farm] self-check PASS")
    return 0


def main() -> int:
    here = Path(__file__).resolve().parent
    p = argparse.ArgumentParser(description="Measure X->Y unit-query matrix map")
    p.add_argument("--root", default=str(here))
    p.add_argument("--init-synth", action="store_true")
    p.add_argument("--run", action="store_true")
    p.add_argument("--train", action="store_true", help="SGD the map on --device (cuda on the 1660)")
    p.add_argument("--self-check", action="store_true")
    p.add_argument("--lambda", dest="lam", type=float, default=1e-2)
    p.add_argument("--holdout", type=float, default=0.2)
    p.add_argument("--epochs", type=int, default=8)
    p.add_argument("--batch", type=int, default=64)
    p.add_argument("--lr", type=float, default=1e-3)
    p.add_argument("--device", default="cuda")
    p.add_argument("--amp", action="store_true")
    args = p.parse_args()
    if args.self_check:
        return self_check()
    root = Path(args.root)
    did = False
    if args.init_synth:
        init_synth(root / "slices")
        did = True
    if args.train or args.run or not did:
        device = args.device
        if args.train and device == "cuda":
            import torch
            if not torch.cuda.is_available():
                print("[mm-farm] CUDA required for --train --device cuda (GTX 1660 Super)")
                return 1
        return run_farm(
            root, args.lam, args.holdout,
            train=bool(args.train), epochs=args.epochs, batch=args.batch,
            lr=args.lr, device=device if args.train else "cpu", amp=bool(args.amp),
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
