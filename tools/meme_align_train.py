"""Word alignment, a different use of the frozen input embedding.

Sentence means were the previous use. Here each content word of the
description takes its best cosine against the content words of one
profile. The file score is the mean of those best cosines.

Held-out file is graph. Its eight paraphrases were written before this
run and are not training pairs. Candidates are emotion, instinct,
mission, self, and graph. Cuts are unchanged: top-1 at least 0.75,
prose false-positive rate at most 0.20.

T is the lower median of margins on the 24 training paraphrases that
already rank their own file first. Lower median is the element at
index n//2 - 1 when n is even, and the middle element when n is odd.
An arm with fewer than 12 correct training paraphrases is not adopted.

Arm A is that mean of per-word maxima.
Arm B, only if A is not adopted, trains a one-logit MLP on the two
numbers (mean of maxima, best single cosine) from the training files.
Adam, learning rate 0.01, at most 80 epochs, stop at training-pair
accuracy 0.95. Hidden width 8, leaky ReLU slope 0.01. Decision
threshold is sigmoid 0.5, and the winning file must be a unique
maximum. If both would pass, A is the one kept, because it has no
trained column.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import meme_pair_train as pair

GRAPH = {
    "id": "graph",
    "profile": "diffusion neighborhood outline meme keyword traversal",
    "paraphrases": [
        "a walk begins at the strongest node and keeps the nearby terms",
        "the sketch lists connected ideas in the order the links suggest",
        "starting from a hub, related phrases are gathered along edges",
        "the map of associations yields a short ordered briefing",
        "neighbors of the peak idea are read out as section cues",
        "linked notions are arranged by following the bonds between them",
        "a brief guide is made by stepping through associated entries",
        "the connected vocabulary is collected from the densest point",
    ],
}


def setup_ok() -> bool:
    bad = False
    profiles = [row["profile"] for row in pair.FILES] + [GRAPH["profile"]]
    for sentence in GRAPH["paraphrases"]:
        for profile in profiles:
            n = pair.overlap(sentence, profile)
            if n >= 2:
                print(f"SETUP overlap {n}: {sentence}")
                bad = True
    return not bad


def lower_median(values: list[float]) -> float:
    ordered = sorted(values)
    n = len(ordered)
    if n % 2 == 1:
        return ordered[n // 2]
    return ordered[n // 2 - 1]


def word_vec(table: dict[str, torch.Tensor], word: str) -> torch.Tensor | None:
    vec = table.get(word)
    if vec is None:
        return None
    return pair.l2(vec)


def pair_stats(sentence: str, profile: str, table: dict[str, torch.Tensor]):
    desc = pair.content_words(sentence)
    prof = pair.content_words(profile)
    bests = []
    for word in desc:
        left = word_vec(table, word)
        if left is None:
            continue
        top = None
        for other in prof:
            right = word_vec(table, other)
            if right is None:
                continue
            value = float((left * right).sum())
            if top is None or value > top:
                top = value
        if top is not None:
            bests.append(top)
    if not bests:
        return None
    return sum(bests) / len(bests), max(bests)


def ranked(sentence: str, table: dict[str, torch.Tensor]):
    rows = []
    profiles = list(pair.FILES) + [GRAPH]
    for row in profiles:
        stats = pair_stats(sentence, row["profile"], table)
        if stats is None:
            continue
        rows.append((stats[0], stats[1], row["id"]))
    rows.sort(key=lambda item: item[0], reverse=True)
    return rows


def train_margin(table: dict[str, torch.Tensor]):
    margins = []
    correct = 0
    seen = 0
    for row in pair.FILES:
        if row["id"] == pair.HELD_OUT:
            continue
        for sentence in row["paraphrases"]:
            seen += 1
            scores = ranked(sentence, table)
            if len(scores) < 2:
                continue
            if scores[0][2] == row["id"] and scores[0][0] > scores[1][0]:
                correct += 1
                margins.append(scores[0][0] - scores[1][0])
    return correct, seen, margins


def evaluate(table, threshold: float):
    hit = 0
    for sentence in GRAPH["paraphrases"]:
        scores = ranked(sentence, table)
        if len(scores) < 2:
            continue
        margin = scores[0][0] - scores[1][0]
        if scores[0][2] == GRAPH["id"] and margin >= threshold and scores[0][0] > scores[1][0]:
            hit += 1
    prose_fire = 0
    for sentence in pair.PROSE:
        scores = ranked(sentence, table)
        if len(scores) < 2:
            continue
        if scores[0][0] - scores[1][0] >= threshold:
            prose_fire += 1
    return hit, prose_fire


class Head(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.fc1 = nn.Linear(2, 8)
        self.fc2 = nn.Linear(8, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.fc2(torch.nn.functional.leaky_relu(self.fc1(x), 0.01)).squeeze(-1)


def train_head(table):
    torch.manual_seed(pair.SEED)
    rows = []
    for row in pair.FILES:
        if row["id"] == pair.HELD_OUT:
            continue
        for sentence in [row["profile"], *row["paraphrases"]]:
            for other in pair.FILES:
                if other["id"] == pair.HELD_OUT:
                    continue
                stats = pair_stats(sentence, other["profile"], table)
                if stats is None:
                    continue
                rows.append((stats[0], stats[1], 1.0 if other["id"] == row["id"] else 0.0))
    head = Head()
    opt = torch.optim.Adam(head.parameters(), lr=0.01)
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=torch.tensor([2.0]))
    acc = 0.0
    epochs = 0
    loss_value = 0.0
    for epochs in range(1, 81):
        xs = torch.tensor([[a, b] for a, b, _ in rows], dtype=torch.float32)
        ys = torch.tensor([y for _, _, y in rows], dtype=torch.float32)
        opt.zero_grad()
        logit = head(xs)
        loss = loss_fn(logit, ys)
        loss.backward()
        opt.step()
        loss_value = float(loss.detach())
        pred = (torch.sigmoid(logit.detach()) >= 0.5).float()
        acc = float((pred == ys).float().mean())
        if acc >= 0.95:
            break
    return head, acc, epochs, loss_value


def evaluate_head(head, table):
    hit = 0
    for sentence in GRAPH["paraphrases"]:
        scored = []
        for row in list(pair.FILES) + [GRAPH]:
            stats = pair_stats(sentence, row["profile"], table)
            if stats is None:
                continue
            x = torch.tensor([[stats[0], stats[1]]], dtype=torch.float32)
            logit = float(head(x).detach())
            scored.append((logit, row["id"]))
        if len(scored) < 2:
            continue
        scored.sort(reverse=True)
        prob = 1.0 / (1.0 + math.exp(-scored[0][0]))
        if scored[0][1] == GRAPH["id"] and scored[0][0] > scored[1][0] and prob >= 0.5:
            hit += 1
    prose_fire = 0
    for sentence in pair.PROSE:
        best = -1e9
        for row in list(pair.FILES) + [GRAPH]:
            stats = pair_stats(sentence, row["profile"], table)
            if stats is None:
                continue
            x = torch.tensor([[stats[0], stats[1]]], dtype=torch.float32)
            best = max(best, float(head(x).detach()))
        prob = 1.0 / (1.0 + math.exp(-best))
        if prob >= 0.5:
            prose_fire += 1
    return hit, prose_fire


def load_table(tokenizer):
    table = pair.load_input_embeddings(tokenizer)
    words = set(pair.content_words(GRAPH["profile"]))
    for sentence in GRAPH["paraphrases"]:
        words.update(pair.content_words(sentence))
    missing = [word for word in words if word not in table]
    if not missing:
        return table
    from safetensors import safe_open

    weight = None
    with safe_open(str(pair.MODEL_DIR / "model.safetensors"), framework="pt") as handle:
        for key in handle.keys():
            if key.endswith("embed_tokens.weight"):
                weight = handle.get_tensor(key).float()
                break
    if weight is None:
        raise SystemExit("embed missing")
    for word in missing:
        ids = tokenizer.encode(" " + word, add_special_tokens=False)
        if ids:
            table[word] = weight[ids].mean(dim=0)
    return table


def main() -> int:
    if not setup_ok():
        print("FAIL meme-align setup")
        return 2
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(str(pair.MODEL_DIR))
    table = load_table(tokenizer)
    correct, seen, margins = train_margin(table)
    report = {"adopted": False, "arm": "none", "trainCorrect": correct, "trainSeen": seen}
    print(f"INFO align trainCorrect={correct}/{seen} marginCount={len(margins)}")
    adopted = False
    if correct >= 12 and margins:
        threshold = lower_median(margins)
        hit, prose_fire = evaluate(table, threshold)
        top1 = hit / len(GRAPH["paraphrases"])
        fpr = prose_fire / len(pair.PROSE)
        adopted = top1 >= pair.PARAPHRASE_TOP1_MIN and fpr <= pair.PROSE_FPR_MAX
        report["align"] = {
            "threshold": threshold,
            "hit": hit,
            "proseFire": prose_fire,
            "adopted": adopted,
        }
        print(
            f"INFO arm=align T={threshold:.4f} para={hit}/8 "
            f"fpr={prose_fire}/{len(pair.PROSE)} adopted={int(adopted)}"
        )
        if adopted:
            report["adopted"] = True
            report["arm"] = "align"
    if not adopted:
        head, acc, epochs, loss_value = train_head(table)
        hit, prose_fire = evaluate_head(head, table)
        top1 = hit / len(GRAPH["paraphrases"])
        fpr = prose_fire / len(pair.PROSE)
        mlp_ok = top1 >= pair.PARAPHRASE_TOP1_MIN and fpr <= pair.PROSE_FPR_MAX
        report["mlp"] = {
            "epochs": epochs,
            "trainAcc": acc,
            "loss": loss_value,
            "hit": hit,
            "proseFire": prose_fire,
            "adopted": mlp_ok,
        }
        print(
            f"INFO arm=mlp epochs={epochs} trainAcc={acc:.4f} loss={loss_value:.4f} "
            f"para={hit}/8 fpr={prose_fire}/{len(pair.PROSE)} adopted={int(mlp_ok)}"
        )
        if mlp_ok:
            report["adopted"] = True
            report["arm"] = "mlp"
    out = pair.OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    (out / "align_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if report["adopted"]:
        print(f"PASS meme-align arm={report['arm']}")
        return 0
    print("FAIL meme-align")
    return 1


if __name__ == "__main__":
    main()
