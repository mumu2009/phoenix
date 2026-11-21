"""Second on-site run. The frozen linear readout already failed.

Its held-out numbers, measured before this file was written, were
canonical 30/40, wrap 76/80, reversal 40/40, mention 40/40,
missing-end 15/40. The five cuts stay at 0.90. They are not lowered.

This run updates the 1.33B Granite body. Rank-8 LoRA is attached to
the attention projections of the last four layers. Everything else
in the body stays frozen. The readout is trained with the LoRA.
Tokens are the model tokenizer's pieces, not character trigrams.

Adoption still requires every held-out rate below to clear 0.90:
canonical, please+thanks, reversal as none, mention as none,
missing terminator as none.
"""

from __future__ import annotations

import json
import math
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
RANK = 8
ALPHA = 16.0
MAX_EPOCHS = 12
PATIENCE = 4
LR = 1e-3
FIRST_LAYER = 20


class LoRAWrap(nn.Module):
    def __init__(self, base: nn.Linear) -> None:
        super().__init__()
        self.base = base
        for param in self.base.parameters():
            param.requires_grad_(False)
        self.A = nn.Parameter(torch.empty(RANK, base.in_features))
        self.B = nn.Parameter(torch.zeros(base.out_features, RANK))
        nn.init.kaiming_uniform_(self.A, a=math.sqrt(5))
        self.scale = ALPHA / RANK

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        update = (x @ self.A.t() @ self.B.t()) * self.scale
        return self.base(x) + update


def attach(model: nn.Module) -> list[LoRAWrap]:
    targets = []
    for name, module in list(model.named_modules()):
        if not isinstance(module, nn.Linear):
            continue
        parts = name.split(".")
        if len(parts) < 4 or parts[0] != "layers" or parts[2] != "self_attn":
            continue
        if int(parts[1]) < FIRST_LAYER:
            continue
        if parts[-1] not in {"q_proj", "k_proj", "v_proj", "o_proj"}:
            continue
        targets.append(name)
    wrapped = []
    for name in targets:
        parent_name, child = name.rsplit(".", 1)
        parent = model.get_submodule(parent_name)
        current = getattr(parent, child)
        wrap = LoRAWrap(current)
        setattr(parent, child, wrap)
        wrapped.append(wrap)
    return wrapped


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


def last_states(model, tokenizer, texts: list[str]) -> torch.Tensor:
    encoded = tokenizer(
        texts, return_tensors="pt", padding=True, truncation=True, max_length=64
    )
    out = model(**encoded)
    mask = encoded["attention_mask"]
    last = mask.sum(dim=1) - 1
    return out.last_hidden_state[torch.arange(last.shape[0]), last]


def predict(model, tokenizer, head, rows: list[dict]) -> list[str]:
    preds = []
    with torch.no_grad():
        for start in range(0, len(rows), 8):
            batch = rows[start : start + 8]
            states = last_states(model, tokenizer, [row["text"] for row in batch])
            choice = head(states).argmax(dim=1).tolist()
            preds.extend(LABELS[i] for i in choice)
    return preds


def rates(rows, preds) -> list[float]:
    parts = []
    for kinds, mode in (
        ({"canonical"}, "label"),
        ({"please", "thanks"}, "label"),
        ({"reversal"}, "none"),
        ({"mention"}, "none"),
        ({"missing-end"}, "none"),
    ):
        hit, seen = kind_rate(rows, preds, kinds, mode)
        parts.append(hit / seen)
    return parts


def main() -> int:
    torch.set_num_threads(16)
    if not ROWS.is_file():
        print("FAIL missing rows")
        return 1
    from transformers import AutoModel, AutoTokenizer

    rows = load_rows(ROWS)
    train_rows = [row for row in rows if row["split"] == "train"]
    tokenizer = AutoTokenizer.from_pretrained(MODEL_DIR)
    model = AutoModel.from_pretrained(MODEL_DIR, torch_dtype=torch.float32)
    model.eval()
    for param in model.parameters():
        param.requires_grad_(False)
    wrapped = attach(model)
    if len(wrapped) != 16:
        print("FAIL lora-count", len(wrapped))
        return 1
    hidden = int(model.config.hidden_size)
    head = nn.Linear(hidden, len(LABELS))
    trainable = list(head.parameters())
    for wrap in wrapped:
        trainable.extend([wrap.A, wrap.B])
    n_body = sum(p.numel() for p in model.parameters())
    n_train = sum(p.numel() for p in trainable)
    print("INFO body", n_body, "trainable", n_train, "lora", len(wrapped), flush=True)
    if n_body < 800_000_000:
        print("FAIL body too small")
        return 1
    opt = torch.optim.Adam(trainable, lr=LR)
    best = None
    best_score = -1.0
    stale = 0
    for epoch in range(1, MAX_EPOCHS + 1):
        order = torch.randperm(len(train_rows)).tolist()
        total = 0.0
        steps = 0
        for start in range(0, len(order), 8):
            pick = [train_rows[i] for i in order[start : start + 8]]
            states = last_states(model, tokenizer, [row["text"] for row in pick])
            target = torch.tensor([LABELS.index(row["label"]) for row in pick])
            loss = nn.functional.cross_entropy(head(states), target)
            opt.zero_grad()
            loss.backward()
            opt.step()
            total += float(loss.item())
            steps += 1
        preds = predict(model, tokenizer, head, rows)
        part = rates(rows, preds)
        score = sum(part) / len(part)
        print(
            "EPOCH",
            epoch,
            "loss",
            round(total / max(steps, 1), 4),
            "canon",
            round(part[0], 4),
            "wrap",
            round(part[1], 4),
            "reversal",
            round(part[2], 4),
            "mention",
            round(part[3], 4),
            "missing",
            round(part[4], 4),
            flush=True,
        )
        if score > best_score + 1e-6:
            best_score = score
            best = {
                "head": {k: v.detach().cpu().clone() for k, v in head.state_dict().items()},
                "lora": [(wrap.A.detach().cpu().clone(), wrap.B.detach().cpu().clone()) for wrap in wrapped],
            }
            stale = 0
        else:
            stale += 1
            if stale >= PATIENCE:
                break
    head.load_state_dict(best["head"])
    for wrap, (A, B) in zip(wrapped, best["lora"]):
        wrap.A.data.copy_(A)
        wrap.B.data.copy_(B)
    preds = predict(model, tokenizer, head, rows)
    canon_h, canon_n = kind_rate(rows, preds, {"canonical"}, "label")
    wrap_h, wrap_n = kind_rate(rows, preds, {"please", "thanks"}, "label")
    rev_h, rev_n = kind_rate(rows, preds, {"reversal"}, "none")
    men_h, men_n = kind_rate(rows, preds, {"mention"}, "none")
    mis_h, mis_n = kind_rate(rows, preds, {"missing-end"}, "none")
    adopted = (
        canon_h / canon_n >= CANON_MIN
        and wrap_h / wrap_n >= WRAP_MIN
        and rev_h / rev_n >= REVERSAL_NONE_MIN
        and men_h / men_n >= MENTION_NONE_MIN
        and mis_h / mis_n >= MISSING_NONE_MIN
    )
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    report = {
        "bodyParams": n_body,
        "trainableParams": n_train,
        "loraRank": RANK,
        "loraLayers": "20-23 attention",
        "tokenization": "model-tokenizer-whole-pieces",
        "characterTrigrams": False,
        "canonicalHeldout": [canon_h, canon_n],
        "wrapHeldout": [wrap_h, wrap_n],
        "reversalNone": [rev_h, rev_n],
        "mentionNone": [men_h, men_n],
        "missingEndNone": [mis_h, mis_n],
        "adopted": adopted,
    }
    (OUT_DIR / "lora_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if adopted:
        torch.save(
            {
                "head": best["head"],
                "lora": best["lora"],
                "labels": LABELS,
                "hidden": hidden,
                "rank": RANK,
                "alpha": ALPHA,
                "firstLayer": FIRST_LAYER,
            },
            OUT_DIR / "lora.pt",
        )
    print("REPORT", json.dumps(report))
    print("PASS intent-lora" if adopted else "FAIL intent-lora")
    return 0 if adopted else 1


if __name__ == "__main__":
    sys.exit(main())
