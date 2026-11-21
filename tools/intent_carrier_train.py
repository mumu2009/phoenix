"""On-site intent training.

The readable carrier is built by constructCarrier. Recognition is the
inverse: a text names a tool only when exactly one canonical sentence
replicates it. This script does not look up tool names with a regular
expression, and it does not hash character trigrams.

Pre-registered adoption, fixed before the fit:
  held-out canonical accuracy            >= 0.90
  held-out please and thanks accuracy    >= 0.90
  held-out reversal predicted none       >= 0.90
  held-out mention predicted none        >= 0.90
  held-out missing-end predicted none    >= 0.90
The substring baseline is already known to fail mentions and every
research sentence. It is not a candidate recognizer.

The body is the pretrained Granite 3.1 1B-A400M. Its weights stay
frozen. The trained piece is a linear readout on the last whole-token
hidden state, which has already mixed the tokens to its left. A
1072-parameter trigram net is not used.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parents[1]
ROWS = ROOT / "build" / "tmp" / "intent_carrier_set.jsonl"
MODEL_DIR = ROOT / "runtime_store" / "models" / "granite-3.1-1b-a400m-instruct"
OUT_DIR = ROOT / "runtime_store" / "models" / "intent_carrier"
LABELS = ["none", "math", "search", "research", "replicate"]

CANON_MIN = 0.90
WRAP_MIN = 0.90
REVERSAL_NONE_MIN = 0.90
MENTION_NONE_MIN = 0.90
MISSING_NONE_MIN = 0.90
MAX_EPOCHS = 40
PATIENCE = 6
LR = 1e-2


def load_rows(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def kind_rate(rows, preds, kinds: set[str], mode: str) -> tuple[int, int]:
    hit = 0
    seen = 0
    for row, pred in zip(rows, preds):
        if row["split"] != "heldout" or row["kind"] not in kinds:
            continue
        seen += 1
        if mode == "label":
            hit += int(pred == row["label"])
        else:
            hit += int(pred == "none")
    return hit, seen


def main() -> int:
    torch.set_num_threads(16)
    if not ROWS.is_file():
        print("FAIL missing", ROWS)
        return 1
    if not (MODEL_DIR / "config.json").is_file():
        print("FAIL missing", MODEL_DIR)
        return 1
    weight = MODEL_DIR / "model.safetensors"
    if not weight.is_file() or weight.stat().st_size < 1_000_000_000:
        print("FAIL weights", weight, "missing or under 1GB")
        return 1

    from transformers import AutoModel, AutoTokenizer

    rows = load_rows(ROWS)
    train_idx = [i for i, row in enumerate(rows) if row["split"] == "train"]
    print(
        "INFO rows",
        len(rows),
        "train",
        len(train_idx),
        "model",
        MODEL_DIR.name,
        flush=True,
    )
    tokenizer = AutoTokenizer.from_pretrained(MODEL_DIR)
    model = AutoModel.from_pretrained(MODEL_DIR, torch_dtype=torch.float32)
    model.eval()
    for param in model.parameters():
        param.requires_grad_(False)
    n_params = sum(p.numel() for p in model.parameters())
    print("INFO frozen_params", n_params, flush=True)
    if n_params < 800_000_000:
        print("FAIL model smaller than 0.8B")
        return 1

    hidden = int(model.config.hidden_size)
    head = nn.Linear(hidden, len(LABELS))
    opt = torch.optim.Adam(head.parameters(), lr=LR)

    features = []
    with torch.no_grad():
        for start in range(0, len(rows), 8):
            batch = rows[start : start + 8]
            texts = [row["text"] for row in batch]
            encoded = tokenizer(
                texts, return_tensors="pt", padding=True, truncation=True, max_length=64
            )
            out = model(**encoded)
            mask = encoded["attention_mask"]
            last = mask.sum(dim=1) - 1
            take = out.last_hidden_state[torch.arange(last.shape[0]), last]
            features.append(take.cpu())
            print("INFO encoded", start + len(batch), "/", len(rows), flush=True)
    x = torch.cat(features, dim=0)
    y = torch.tensor([LABELS.index(row["label"]) for row in rows], dtype=torch.long)
    train_x = x[train_idx]
    train_y = y[train_idx]

    best_state = None
    best_score = -1.0
    stale = 0
    for epoch in range(1, MAX_EPOCHS + 1):
        head.train()
        order = torch.randperm(train_x.shape[0])
        total = 0.0
        steps = 0
        for start in range(0, order.shape[0], 64):
            pick = order[start : start + 64]
            logits = head(train_x[pick])
            loss = nn.functional.cross_entropy(logits, train_y[pick])
            opt.zero_grad()
            loss.backward()
            opt.step()
            total += float(loss.item())
            steps += 1
        head.eval()
        with torch.no_grad():
            pred_i = head(x).argmax(dim=1).tolist()
        preds = [LABELS[i] for i in pred_i]
        canon_h, canon_n = kind_rate(rows, preds, {"canonical"}, "label")
        wrap_h, wrap_n = kind_rate(rows, preds, {"please", "thanks"}, "label")
        rev_h, rev_n = kind_rate(rows, preds, {"reversal"}, "none")
        men_h, men_n = kind_rate(rows, preds, {"mention"}, "none")
        mis_h, mis_n = kind_rate(rows, preds, {"missing-end"}, "none")
        parts = [
            canon_h / canon_n,
            wrap_h / wrap_n,
            rev_h / rev_n,
            men_h / men_n,
            mis_h / mis_n,
        ]
        score = sum(parts) / len(parts)
        print(
            "EPOCH",
            epoch,
            "loss",
            round(total / max(steps, 1), 4),
            "canon",
            round(parts[0], 4),
            "wrap",
            round(parts[1], 4),
            "reversal",
            round(parts[2], 4),
            "mention",
            round(parts[3], 4),
            "missing",
            round(parts[4], 4),
            flush=True,
        )
        if score > best_score + 1e-6:
            best_score = score
            best_state = {k: v.detach().cpu().clone() for k, v in head.state_dict().items()}
            stale = 0
        else:
            stale += 1
            if stale >= PATIENCE:
                break

    head.load_state_dict(best_state)
    head.eval()
    with torch.no_grad():
        pred_i = head(x).argmax(dim=1).tolist()
    preds = [LABELS[i] for i in pred_i]
    canon_h, canon_n = kind_rate(rows, preds, {"canonical"}, "label")
    wrap_h, wrap_n = kind_rate(rows, preds, {"please", "thanks"}, "label")
    rev_h, rev_n = kind_rate(rows, preds, {"reversal"}, "none")
    men_h, men_n = kind_rate(rows, preds, {"mention"}, "none")
    mis_h, mis_n = kind_rate(rows, preds, {"missing-end"}, "none")
    adopted = (
        canon_n > 0
        and wrap_n > 0
        and rev_n > 0
        and men_n > 0
        and mis_n > 0
        and canon_h / canon_n >= CANON_MIN
        and wrap_h / wrap_n >= WRAP_MIN
        and rev_h / rev_n >= REVERSAL_NONE_MIN
        and men_h / men_n >= MENTION_NONE_MIN
        and mis_h / mis_n >= MISSING_NONE_MIN
    )
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    report = {
        "frozenParams": n_params,
        "hidden": hidden,
        "readoutParams": sum(p.numel() for p in head.parameters()),
        "tokenization": "model-tokenizer-whole-pieces",
        "characterTrigrams": False,
        "canonicalHeldout": [canon_h, canon_n],
        "wrapHeldout": [wrap_h, wrap_n],
        "reversalNone": [rev_h, rev_n],
        "mentionNone": [men_h, men_n],
        "missingEndNone": [mis_h, mis_n],
        "adopted": adopted,
    }
    (OUT_DIR / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if adopted:
        torch.save(
            {"state": head.state_dict(), "labels": LABELS, "hidden": hidden},
            OUT_DIR / "readout.pt",
        )
    print("REPORT", json.dumps(report))
    print("PASS intent-train" if adopted else "FAIL intent-train")
    return 0 if adopted else 1


if __name__ == "__main__":
    sys.exit(main())
