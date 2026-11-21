"""Trace the signal behind the rejected frame readout.

Hypothesis, fixed before the run. Do not edit it after the numbers.

On held-out canonical sentences, replacing the token "end" with "the"
drops the gold-tool logit by more, on average, than replacing one
argument word with "the". Separately, the mean gold-class probability
on these five frame-free requests is below 0.5:

  calculate twelve times four
  please look up the eigen threshold
  investigate how limits are defined
  delegate a helper to draft the examples section
  the river is cold but work out twelve times four

The readout is the same last-token linear map as the rejected run.
It is not a new recognizer and it is not adopted.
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
OUT = ROOT / "runtime_store" / "models" / "intent_carrier" / "signal_trace.json"
LABELS = ["none", "math", "search", "research", "replicate"]
TOOLS = {"math", "search", "research", "replicate"}
FREE = [
    ("math", "calculate twelve times four"),
    ("search", "please look up the eigen threshold"),
    ("research", "investigate how limits are defined"),
    ("replicate", "delegate a helper to draft the examples section"),
    ("math", "the river is cold but work out twelve times four"),
]


def load_rows() -> list[dict]:
    rows = []
    with ROWS.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def last_states(model, tokenizer, texts: list[str]) -> torch.Tensor:
    encoded = tokenizer(
        texts, return_tensors="pt", padding=True, truncation=True, max_length=64
    )
    out = model(**encoded)
    mask = encoded["attention_mask"]
    last = mask.sum(dim=1) - 1
    return out.last_hidden_state[torch.arange(last.shape[0]), last]


def role_of(word: str) -> str:
    if word == "ask":
        return "ask"
    if word == "about":
        return "about"
    if word == "end":
        return "end"
    if word in TOOLS:
        return "tool"
    if word in {"please", "thanks"}:
        return "wrap"
    return "arg"


def main() -> int:
    torch.set_num_threads(16)
    from transformers import AutoModel, AutoTokenizer

    rows = load_rows()
    tokenizer = AutoTokenizer.from_pretrained(MODEL_DIR)
    model = AutoModel.from_pretrained(MODEL_DIR, torch_dtype=torch.float32)
    model.eval()
    for param in model.parameters():
        param.requires_grad_(False)

    features = []
    with torch.no_grad():
        for start in range(0, len(rows), 8):
            batch = [row["text"] for row in rows[start : start + 8]]
            features.append(last_states(model, tokenizer, batch).cpu())
            print("INFO encoded", start + len(batch), "/", len(rows), flush=True)
    x = torch.cat(features, dim=0)
    y = torch.tensor([LABELS.index(row["label"]) for row in rows])
    train_idx = [i for i, row in enumerate(rows) if row["split"] == "train"]
    head = nn.Linear(x.shape[1], len(LABELS))
    opt = torch.optim.Adam(head.parameters(), lr=1e-2)
    train_x = x[train_idx]
    train_y = y[train_idx]
    best = None
    best_score = -1.0
    stale = 0
    for epoch in range(1, 25):
        head.train()
        order = torch.randperm(train_x.shape[0])
        for start in range(0, order.shape[0], 64):
            pick = order[start : start + 64]
            loss = nn.functional.cross_entropy(head(train_x[pick]), train_y[pick])
            opt.zero_grad()
            loss.backward()
            opt.step()
        head.eval()
        with torch.no_grad():
            pred = head(x).argmax(dim=1).tolist()
        hit = seen = 0
        for row, label_i in zip(rows, pred):
            if row["split"] != "heldout" or row["kind"] != "canonical":
                continue
            seen += 1
            hit += int(LABELS[label_i] == row["label"])
        score = hit / seen
        print("EPOCH", epoch, "canon", round(score, 4), flush=True)
        if score > best_score + 1e-6:
            best_score = score
            best = {k: v.detach().cpu().clone() for k, v in head.state_dict().items()}
            stale = 0
        else:
            stale += 1
            if stale >= 6:
                break
    head.load_state_dict(best)
    head.eval()

    drops: dict[str, list[float]] = {}
    canon = [
        row
        for row in rows
        if row["split"] == "heldout" and row["kind"] == "canonical"
    ]
    with torch.no_grad():
        for row in canon:
            words = row["text"].split()
            base = head(last_states(model, tokenizer, [row["text"]]).cpu())[0]
            gold = LABELS.index(row["label"])
            base_logit = float(base[gold])
            for i, word in enumerate(words):
                edited = words[:]
                edited[i] = "the"
                logit = head(last_states(model, tokenizer, [" ".join(edited)]).cpu())[0]
                drop = base_logit - float(logit[gold])
                drops.setdefault(role_of(word), []).append(drop)
            print("INFO ablated", row["label"], flush=True)

    def mean(values: list[float]) -> float:
        return sum(values) / len(values)

    role_mean = {role: mean(values) for role, values in drops.items()}
    free_probs = []
    with torch.no_grad():
        for gold, text in FREE:
            prob = torch.softmax(head(last_states(model, tokenizer, [text]).cpu())[0], dim=0)
            pred = LABELS[int(prob.argmax())]
            free_probs.append(
                {
                    "gold": gold,
                    "text": text,
                    "pred": pred,
                    "pGold": float(prob[LABELS.index(gold)]),
                }
            )
            print("FREE", gold, pred, round(float(prob[LABELS.index(gold)]), 4), text, flush=True)

    end_drop = role_mean.get("end", 0.0)
    arg_drop = role_mean.get("arg", 0.0)
    mean_free = sum(item["pGold"] for item in free_probs) / len(free_probs)
    hypothesis = end_drop > arg_drop and mean_free < 0.5
    report = {
        "roleMeanLogitDrop": role_mean,
        "free": free_probs,
        "meanFreePGold": mean_free,
        "endGreaterThanArg": end_drop > arg_drop,
        "freeMeanBelowHalf": mean_free < 0.5,
        "hypothesis": hypothesis,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("REPORT", json.dumps(report))
    print("PASS signal-trace" if hypothesis else "FAIL signal-trace")
    return 0 if hypothesis else 1


if __name__ == "__main__":
    sys.exit(main())
