"""Pairwise reuse of a frozen encoder.

A closed softmax has one logit per file it was shown. A new file needs
a new column. This scorer is f(description, profile). The same weights
score a profile that was never a training pair. The lexical index
remains the path when two content words already match. This head is
only for the case the index leaves empty.

Pre-registered before the fit. Do not change the cuts after the numbers.

Held-out file is self (the fourth profile). Its paraphrases and its
profile string are not training pairs. A paraphrase must share fewer
than 2 content tokens with every profile; otherwise the run aborts as
a setup error and nothing is fit.

Stage A input is the frozen Granite input embedding, mean of content
words. Function words listed below are dropped. Vectors are L2-normalized.
A fixed random projection (seed 20261025, 1024 to 32, scale 1/sqrt(1024))
feeds the MLP. Cosine uses the 1024-d vectors, not the projection.

MLP: features [u, v, |u-v|, u*v], hidden 32, leaky ReLU slope 0.01,
one logit. Adam, learning rate 0.01, at most 80 epochs, stop when
training-pair accuracy reaches 0.95. Loss is BCE with pos_weight 2.
Decision threshold is sigmoid 0.5. A tie, or a winning sigmoid below
0.5, counts as a miss.

Cosine is tried only if the MLP misses a cut. Its threshold is the
midpoint of the mean train-positive cosine and the mean train-negative
cosine, computed on the training pairs only. Same decision shape:
unique maximum and cosine at or above that midpoint.

Adopt a stage only if both hold on the held-out file:
  paraphrase top-1 among the four profiles          >= 0.75
  prose false-positive rate                         <= 0.20
The lexical profile sentence of the held-out file must also rank that
file first. That check is reported and is not an extra adoption cut:
the index already solves lexical overlap.

If stage A adopts neither head, stage B replaces the vectors with the
mean of the last hidden state over content-word tokens and repeats the
same MLP and the same cosine rule. Cuts do not change. A stage that
misses is not saved as the adopted head.
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "runtime_store" / "models" / "granite-3.1-1b-a400m-instruct"
OUT_DIR = ROOT / "runtime_store" / "models" / "meme_pair"
SEED = 20261025
PARAPHRASE_TOP1_MIN = 0.75
PROSE_FPR_MAX = 0.20
MLP_THRESHOLD = 0.5
HELD_OUT = "self"

FUNCTION = {
    "the", "and", "or", "but", "if", "then", "so", "to", "of", "in", "on",
    "for", "with", "from", "by", "at", "as", "is", "are", "was", "were",
    "be", "been", "being", "it", "its", "this", "that", "these", "those",
    "after", "before", "once", "until", "when", "while", "into", "over",
    "under", "toward", "towards", "should", "would", "could", "can", "may",
    "might", "will", "shall", "not", "no", "nor", "than", "each", "every",
    "all", "any", "some", "such", "only", "just", "also", "very", "more",
    "most", "same", "other", "another", "here", "there", "back", "out",
    "up", "down", "off", "how", "what", "who", "whom", "which", "where",
    "why", "has", "have", "had", "does", "did", "doing", "done", "about",
    "into", "through", "during", "without", "within", "between", "across",
    "against", "before", "after", "above", "below", "again", "further",
    "their", "them", "they", "his", "her", "she", "him", "you", "your",
    "our", "ours", "was", "were", "been", "being", "because", "while",
    "whether", "until", "once", "over", "under",
}

FILES = [
    {
        "id": "emotion",
        "profile": "decay sensation valence homeostasis",
        "paraphrases": [
            "opponent process restores feeling toward a resting level",
            "inner state is drawn after a strong swing",
            "recovery follows arousal until calm returns",
            "a pull toward the usual mood follows every spike",
            "feelings drift home once the shock fades",
            "balance returns after the affective swing",
            "the mood settles once the disturbance passes",
            "comfort is restored when excitement fades",
        ],
    },
    {
        "id": "instinct",
        "profile": "affinity benefit harm appraisal prospect",
        "paraphrases": [
            "a soft table judges whether an outcome helps or hurts",
            "preferences weigh gains against losses before a choice",
            "each option is scored by how much it aids or injures",
            "the urge ranks results by their usefulness and danger",
            "choice depends on expected help versus damage",
            "outcomes are graded for support and injury",
            "a bias favors safer gains over risky losses",
            "the drive compares profit with possible damage",
        ],
    },
    {
        "id": "mission",
        "profile": "pressure replicate genome helper subgoal",
        "paraphrases": [
            "a second box drafts one bounded piece of the same task",
            "another worker is asked to write a smaller section",
            "the job stays here while a new box attempts a part",
            "summoning produces an assistant for a narrow assignment",
            "a child session receives only a slice of the work",
            "the parent keeps the final text and asks for a draft",
            "one extra attempt is born to cover an unfinished part",
            "a separate writer handles the examples portion",
        ],
    },
    {
        "id": "self",
        "profile": "utterance observe corpus marker dialog",
        "paraphrases": [
            "each spoken line is stored as it happens",
            "the running log receives every live sentence",
            "speech is written down at the moment it appears",
            "a fresh remark is kept in the current record",
            "what was just said lands in the ongoing notes",
            "the present exchange is entered into the journal",
            "lines accumulate while the conversation continues",
            "a note is filed when someone speaks",
        ],
    },
]

PROSE = [
    "the river stone is cold under the violet willow",
    "ordinary bread cooled on the wooden table",
    "people carried lanterns along the harbor",
    "a violet willow grew beside the gate",
    "the clock chimed and the street emptied",
    "rain polished the empty courtyard stones",
    "sailors folded canvas before the dusk",
    "the baker counted loaves in silence",
]


def tokens(text: str) -> list[str]:
    out = []
    cur = []
    for ch in text.lower():
        if ch.isalnum():
            cur.append(ch)
        else:
            if len(cur) >= 3:
                out.append("".join(cur))
            cur = []
    if len(cur) >= 3:
        out.append("".join(cur))
    return out


def content_words(text: str) -> list[str]:
    return [w for w in tokens(text) if w not in FUNCTION]


def overlap(a: str, b: str) -> int:
    return len(set(content_words(a)) & set(content_words(b)))


def setup_ok() -> bool:
    profiles = {row["id"]: row["profile"] for row in FILES}
    bad = False
    for row in FILES:
        for sentence in row["paraphrases"]:
            for pid, profile in profiles.items():
                n = overlap(sentence, profile)
                if n >= 2:
                    print(f"SETUP overlap {n} {row['id']} vs {pid}: {sentence}")
                    bad = True
    return not bad


class Head(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.fc1 = nn.Linear(128, 32)
        self.fc2 = nn.Linear(32, 1)

    def forward(self, u: torch.Tensor, v: torch.Tensor) -> torch.Tensor:
        x = torch.cat([u, v, (u - v).abs(), u * v], dim=-1)
        h = torch.nn.functional.leaky_relu(self.fc1(x), 0.01)
        return self.fc2(h).squeeze(-1)


def l2(v: torch.Tensor) -> torch.Tensor:
    n = torch.linalg.vector_norm(v, dim=-1, keepdim=True).clamp_min(1e-8)
    return v / n


def load_input_embeddings(tokenizer) -> dict[str, torch.Tensor]:
    from safetensors import safe_open

    path = MODEL_DIR / "model.safetensors"
    weight = None
    with safe_open(str(path), framework="pt") as handle:
        for key in handle.keys():
            if key.endswith("embed_tokens.weight"):
                weight = handle.get_tensor(key).float()
                break
    if weight is None:
        raise SystemExit("embed_tokens.weight missing")
    table: dict[str, torch.Tensor] = {}
    words = set()
    for row in FILES:
        words.update(content_words(row["profile"]))
        for sentence in row["paraphrases"]:
            words.update(content_words(sentence))
    for sentence in PROSE:
        words.update(content_words(sentence))
    for word in sorted(words):
        ids = tokenizer.encode(" " + word, add_special_tokens=False)
        if not ids:
            continue
        rows = weight[ids].mean(dim=0)
        table[word] = rows
    return table


def load_last_layer(tokenizer) -> dict[str, torch.Tensor]:
    from transformers import AutoModel

    model = AutoModel.from_pretrained(str(MODEL_DIR), torch_dtype=torch.float32)
    model.eval()
    sentences = []
    for row in FILES:
        sentences.append(row["profile"])
        sentences.extend(row["paraphrases"])
    sentences.extend(PROSE)
    encoded_words: dict[str, list[torch.Tensor]] = {}
    with torch.no_grad():
        for sentence in sentences:
            words = content_words(sentence)
            if not words:
                continue
            batch = tokenizer(
                sentence,
                return_tensors="pt",
                return_offsets_mapping=True,
                add_special_tokens=True,
            )
            offsets = batch.pop("offset_mapping")[0].tolist()
            out = model(**batch, output_hidden_states=True)
            hidden = out.hidden_states[-1][0]
            spans = []
            pos = 0
            lower = sentence.lower()
            for word in words:
                at = lower.find(word, pos)
                if at < 0:
                    at = lower.find(word)
                if at < 0:
                    continue
                spans.append((word, at, at + len(word)))
                pos = at + len(word)
            for word, start, end in spans:
                pieces = []
                for idx, (a, b) in enumerate(offsets):
                    if b <= a:
                        continue
                    if a >= start and b <= end:
                        pieces.append(hidden[idx])
                if pieces:
                    encoded_words.setdefault(word, []).append(torch.stack(pieces).mean(dim=0))
    table = {word: torch.stack(vecs).mean(dim=0) for word, vecs in encoded_words.items()}
    del model
    return table


def sentence_vector(text: str, table: dict[str, torch.Tensor], proj: torch.Tensor | None) -> torch.Tensor | None:
    vecs = [table[w] for w in content_words(text) if w in table]
    if not vecs:
        return None
    mean = torch.stack(vecs).mean(dim=0)
    if proj is not None:
        mean = proj @ mean
    return l2(mean)


def pair_rows(table, proj, train_only: bool):
    rows = []
    ids = [row["id"] for row in FILES if not train_only or row["id"] != HELD_OUT]
    profiles = {row["id"]: row["profile"] for row in FILES if row["id"] in ids or not train_only}
    usable = []
    for row in FILES:
        if train_only and row["id"] == HELD_OUT:
            continue
        usable.append(row)
    for row in usable:
        sentences = [row["profile"], *row["paraphrases"]]
        for sentence in sentences:
            for other in usable:
                label = 1.0 if other["id"] == row["id"] else 0.0
                rows.append((sentence, other["profile"], label))
    return rows


def evaluate_mlp(head, table, proj, threshold: float):
    held = next(row for row in FILES if row["id"] == HELD_OUT)
    profiles = [(row["id"], row["profile"]) for row in FILES]
    hit = 0
    seen = 0
    for sentence in held["paraphrases"]:
        seen += 1
        scored = []
        for pid, profile in profiles:
            u = sentence_vector(sentence, table, proj)
            v = sentence_vector(profile, table, proj)
            if u is None or v is None:
                continue
            logit = float(head(u.unsqueeze(0), v.unsqueeze(0)).detach())
            scored.append((logit, pid))
        if not scored:
            continue
        scored.sort(key=lambda item: item[0], reverse=True)
        best, second = scored[0], scored[1] if len(scored) > 1 else (-1e9, "")
        prob = 1.0 / (1.0 + math.exp(-best[0]))
        if best[1] == HELD_OUT and best[0] > second[0] and prob >= threshold:
            hit += 1
    prose_fire = 0
    for sentence in PROSE:
        scored = []
        for pid, profile in profiles:
            u = sentence_vector(sentence, table, proj)
            v = sentence_vector(profile, table, proj)
            if u is None or v is None:
                continue
            logit = float(head(u.unsqueeze(0), v.unsqueeze(0)).detach())
            scored.append(logit)
        if not scored:
            continue
        best = max(scored)
        prob = 1.0 / (1.0 + math.exp(-best))
        if prob >= threshold:
            prose_fire += 1
    lexical_u = sentence_vector(held["profile"], table, proj)
    lexical_rank = []
    for pid, profile in profiles:
        v = sentence_vector(profile, table, proj)
        if lexical_u is None or v is None:
            continue
        logit = float(head(lexical_u.unsqueeze(0), v.unsqueeze(0)).detach())
        lexical_rank.append((logit, pid))
    lexical_rank.sort(reverse=True)
    lexical_ok = bool(lexical_rank) and lexical_rank[0][1] == HELD_OUT
    top1 = hit / seen if seen else 0.0
    fpr = prose_fire / len(PROSE)
    return top1, fpr, lexical_ok, hit, seen, prose_fire


def cosine(a: torch.Tensor, b: torch.Tensor) -> float:
    return float((l2(a) * l2(b)).sum())


def train_threshold_cosine(table) -> float:
    pos = []
    neg = []
    for row in FILES:
        if row["id"] == HELD_OUT:
            continue
        for sentence in [row["profile"], *row["paraphrases"]]:
            u = sentence_vector(sentence, table, None)
            if u is None:
                continue
            for other in FILES:
                if other["id"] == HELD_OUT:
                    continue
                v = sentence_vector(other["profile"], table, None)
                if v is None:
                    continue
                value = cosine(u, v)
                if other["id"] == row["id"]:
                    pos.append(value)
                else:
                    neg.append(value)
    if not pos or not neg:
        return 1.0
    return 0.5 * (sum(pos) / len(pos) + sum(neg) / len(neg))


def evaluate_cosine(table, threshold: float):
    held = next(row for row in FILES if row["id"] == HELD_OUT)
    profiles = [(row["id"], row["profile"]) for row in FILES]
    hit = 0
    for sentence in held["paraphrases"]:
        u = sentence_vector(sentence, table, None)
        scored = []
        for pid, profile in profiles:
            v = sentence_vector(profile, table, None)
            if u is None or v is None:
                continue
            scored.append((cosine(u, v), pid))
        if not scored:
            continue
        scored.sort(reverse=True)
        best = scored[0]
        second = scored[1][0] if len(scored) > 1 else -1.0
        if best[1] == HELD_OUT and best[0] > second and best[0] >= threshold:
            hit += 1
    prose_fire = 0
    for sentence in PROSE:
        u = sentence_vector(sentence, table, None)
        vals = []
        for _, profile in profiles:
            v = sentence_vector(profile, table, None)
            if u is None or v is None:
                continue
            vals.append(cosine(u, v))
        if vals and max(vals) >= threshold:
            prose_fire += 1
    top1 = hit / len(held["paraphrases"])
    fpr = prose_fire / len(PROSE)
    return top1, fpr, hit, prose_fire


def train_head(table, proj) -> tuple[Head, float]:
    torch.manual_seed(SEED)
    head = Head()
    rows = []
    for row in FILES:
        if row["id"] == HELD_OUT:
            continue
        for sentence in [row["profile"], *row["paraphrases"]]:
            for other in FILES:
                if other["id"] == HELD_OUT:
                    continue
                u = sentence_vector(sentence, table, proj)
                v = sentence_vector(other["profile"], table, proj)
                if u is None or v is None:
                    continue
                label = 1.0 if other["id"] == row["id"] else 0.0
                rows.append((u, v, label))
    opt = torch.optim.Adam(head.parameters(), lr=0.01)
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=torch.tensor([2.0]))
    acc = 0.0
    epochs = 0
    for epochs in range(1, 81):
        total = 0.0
        correct = 0
        opt.zero_grad()
        logits = []
        labels = []
        for u, v, label in rows:
            logits.append(head(u.unsqueeze(0), v.unsqueeze(0)))
            labels.append(label)
        logit_t = torch.cat(logits)
        label_t = torch.tensor(labels)
        loss = loss_fn(logit_t, label_t)
        loss.backward()
        opt.step()
        total = float(loss.detach())
        pred = (torch.sigmoid(logit_t.detach()) >= MLP_THRESHOLD).float()
        correct = int((pred == label_t).sum())
        acc = correct / max(1, len(rows))
        if acc >= 0.95:
            break
    return head, acc, epochs, total


def adopt(top1: float, fpr: float) -> bool:
    return top1 >= PARAPHRASE_TOP1_MIN and fpr <= PROSE_FPR_MAX


def main() -> int:
    if not setup_ok():
        print("FAIL meme-pair setup")
        return 2
    print("SETUP overlap-ok")
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(str(MODEL_DIR))
    report = {"heldOut": HELD_OUT, "adopted": False, "stage": "none"}
    table = load_input_embeddings(tokenizer)
    gen = torch.Generator().manual_seed(SEED)
    proj = torch.randn(32, 1024, generator=gen) / math.sqrt(1024)
    head, acc, epochs, loss = train_head(table, proj)
    top1, fpr, lexical_ok, hit, seen, prose_fire = evaluate_mlp(head, table, proj, MLP_THRESHOLD)
    print(
        f"INFO stage=embed mlpEpochs={epochs} mlpTrainAcc={acc:.4f} loss={loss:.4f} "
        f"para={hit}/{seen} fpr={prose_fire}/{len(PROSE)} lexical={int(lexical_ok)}"
    )
    report["embed_mlp"] = {
        "epochs": epochs,
        "trainAcc": acc,
        "loss": loss,
        "paraphraseTop1": top1,
        "proseFpr": fpr,
        "lexicalHeldOut": lexical_ok,
        "adopted": adopt(top1, fpr),
    }
    chosen = None
    if adopt(top1, fpr):
        chosen = ("embed", "mlp", head, proj, table)
    else:
        cos_t = train_threshold_cosine(table)
        c_top1, c_fpr, c_hit, c_fire = evaluate_cosine(table, cos_t)
        print(
            f"INFO stage=embed cosineThreshold={cos_t:.4f} "
            f"para={c_hit}/{len(FILES[3]['paraphrases'])} fpr={c_fire}/{len(PROSE)}"
        )
        report["embed_cosine"] = {
            "threshold": cos_t,
            "paraphraseTop1": c_top1,
            "proseFpr": c_fpr,
            "adopted": adopt(c_top1, c_fpr),
        }
        if adopt(c_top1, c_fpr):
            chosen = ("embed", "cosine", None, None, table)
        else:
            print("INFO stage=last-layer start")
            deep = load_last_layer(tokenizer)
            head_b, acc_b, epochs_b, loss_b = train_head(deep, proj)
            b_top1, b_fpr, b_lex, b_hit, b_seen, b_fire = evaluate_mlp(
                head_b, deep, proj, MLP_THRESHOLD
            )
            print(
                f"INFO stage=last mlpEpochs={epochs_b} mlpTrainAcc={acc_b:.4f} loss={loss_b:.4f} "
                f"para={b_hit}/{b_seen} fpr={b_fire}/{len(PROSE)} lexical={int(b_lex)}"
            )
            report["last_mlp"] = {
                "epochs": epochs_b,
                "trainAcc": acc_b,
                "loss": loss_b,
                "paraphraseTop1": b_top1,
                "proseFpr": b_fpr,
                "lexicalHeldOut": b_lex,
                "adopted": adopt(b_top1, b_fpr),
            }
            if adopt(b_top1, b_fpr):
                chosen = ("last", "mlp", head_b, proj, deep)
            else:
                cos_t = train_threshold_cosine(deep)
                c_top1, c_fpr, c_hit, c_fire = evaluate_cosine(deep, cos_t)
                print(
                    f"INFO stage=last cosineThreshold={cos_t:.4f} "
                    f"para={c_hit}/8 fpr={c_fire}/{len(PROSE)}"
                )
                report["last_cosine"] = {
                    "threshold": cos_t,
                    "paraphraseTop1": c_top1,
                    "proseFpr": c_fpr,
                    "adopted": adopt(c_top1, c_fpr),
                }
                if adopt(c_top1, c_fpr):
                    chosen = ("last", "cosine", None, None, deep)
    if chosen is None:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUT_DIR / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("FAIL meme-pair")
        return 1
    stage, kind, head, proj, table = chosen
    report["adopted"] = True
    report["stage"] = stage
    report["kind"] = kind
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"PASS meme-pair stage={stage} kind={kind}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
