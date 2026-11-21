#!/usr/bin/env python3
"""Pack cached media/text unit queries into remote_package_mm slices.

Reads train_unit_query_align.py cache files (dict with media_uq, text_uq).
Writes slices/pair_cache_<modality>.npz next to the farm. Does not call llama.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FARM = ROOT / "tools" / "remote_package_mm"
sys.path.insert(0, str(FARM))
from mm_matrix_map_farm import measure_pair  # noqa: E402


def load_rows(cache: Path) -> dict[str, list[tuple[np.ndarray, np.ndarray]]]:
    grouped: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {}
    files = sorted(cache.rglob("*.npy"))
    for path in files:
        try:
            obj = np.load(path, allow_pickle=True)
            row = obj.item() if getattr(obj, "shape", None) == () else None
        except Exception:
            continue
        if not isinstance(row, dict):
            continue
        if "media_uq" not in row or "text_uq" not in row:
            continue
        media = np.asarray(row["media_uq"], dtype=np.float32).reshape(-1)
        text = np.asarray(row["text_uq"], dtype=np.float32).reshape(-1)
        if media.shape != text.shape or media.size < 2:
            continue
        modality = path.parent.name if path.parent != cache else "mixed"
        grouped.setdefault(modality, []).append((media, text))
    return grouped


def main() -> int:
    p = argparse.ArgumentParser(description="Export unit-query pairs as farm slices")
    p.add_argument("--cache", default=str(ROOT / "runtime_store" / "multimodal_align_cache"))
    p.add_argument("--out", default=str(FARM / "slices"))
    p.add_argument("--lambda", dest="lam", type=float, default=1e-2)
    args = p.parse_args()
    cache = Path(args.cache)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if not cache.is_dir():
        print(f"[export-mm] cache missing: {cache}")
        print("[export-mm] no pairs exported; the farm can still --init-synth")
        return 2
    grouped = load_rows(cache)
    if not grouped:
        print(f"[export-mm] no media_uq/text_uq rows under {cache}")
        return 2
    for modality, rows in grouped.items():
        x = np.stack([a for a, _ in rows], axis=0)
        y = np.stack([b for _, b in rows], axis=0)
        dest = out / f"pair_cache_{modality}.npz"
        np.savez(dest, X=x, Y=y)
        metrics, _w = measure_pair(x, y, args.lam, 0.2)
        print(
            f"[export-mm] {dest.name} n={x.shape[0]} d={x.shape[1]} "
            f"id_cos={metrics['train_cosine_identity']:.4f} "
            f"map_cos={metrics['train_cosine_mapped']:.4f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
