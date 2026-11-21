"""Relative margin, after the absolute-threshold failure.

The traced eight self paraphrases already ranked the true profile first
on input embeddings in 7 of 8 cases. They lost the pre-registered rule
because the train midpoint 0.2404 sat above most of those cosines.
Those eight sentences are not used here.

This run uses eight new self paraphrases written before their scores
were computed. Cuts are unchanged: top-1 at least 0.75, prose
false-positive rate at most 0.20.

Decision, fixed before this run. Score is cosine. The winner must be a
unique maximum. The margin is the winner minus the runner-up. T is the
lower median of margins on training paraphrases that already rank their
own file first, scored against all four profiles. Lower median means
the element at index n//2 - 1 of the sorted margins when n is even, and
the middle element when n is odd. An arm with fewer than 12 correct
training paraphrases out of 24 is not adopted.

Arm A: frozen input embeddings, no centering.
Arm B: last hidden state of each content word encoded alone
(add_special_tokens false, mean of those states), then subtract the
mean of the training sentence vectors and L2-normalize. Arm B exists
because the in-context last layer had mean alignment 0.950.

If both arms pass, adopt arm A. A passing arm is the one that can name
a new profile without a new logit: the profile vector is the mean of
frozen word vectors.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import meme_pair_train as pair

OUT_DIR = pair.OUT_DIR
FRESH = [
    "a comment is captured the instant it is voiced",
    "remarks are entered while talk is still unfolding",
    "someone's words are copied into the active page",
    "the latest thing said is placed in the open book",
    "conversation turns are saved during the exchange itself",
    "voice is transcribed onto the sheet as talk proceeds",
    "whatever is said next gets written on the living page",
    "talk is inscribed in the notebook at that moment",
]


def setup_ok() -> bool:
    bad = False
    for sentence in FRESH:
        for row in pair.FILES:
            n = pair.overlap(sentence, row["profile"])
            if n >= 2:
                print(f"SETUP overlap {n} vs {row['id']}: {sentence}")
                bad = True
    return not bad


def lower_median(values: list[float]) -> float:
    ordered = sorted(values)
    n = len(ordered)
    if n % 2 == 1:
        return ordered[n // 2]
    return ordered[n // 2 - 1]


def ranked(sentence: str, vectors: dict[str, torch.Tensor]):
    u = vectors.get(sentence)
    scored = []
    for row in pair.FILES:
        v = vectors.get(row["profile"])
        if u is None or v is None:
            continue
        scored.append((pair.cosine(u, v), row["id"]))
    scored.sort(reverse=True)
    return scored


def sentence_table(word_table: dict[str, torch.Tensor], center: torch.Tensor | None):
    texts = []
    for row in pair.FILES:
        texts.append(row["profile"])
        texts.extend(row["paraphrases"])
    texts.extend(FRESH)
    texts.extend(pair.PROSE)
    out = {}
    for text in texts:
        vec = pair.sentence_vector(text, word_table, None)
        if vec is None:
            continue
        if center is not None:
            vec = pair.l2(vec - center)
        out[text] = vec
    return out


def train_margin(vectors: dict[str, torch.Tensor]):
    margins = []
    correct = 0
    seen = 0
    for row in pair.FILES:
        if row["id"] == pair.HELD_OUT:
            continue
        for sentence in row["paraphrases"]:
            seen += 1
            scored = ranked(sentence, vectors)
            if len(scored) < 2:
                continue
            if scored[0][1] != row["id"] or not (scored[0][0] > scored[1][0]):
                continue
            correct += 1
            margins.append(scored[0][0] - scored[1][0])
    return correct, seen, margins


def evaluate(vectors: dict[str, torch.Tensor], threshold: float):
    hit = 0
    for sentence in FRESH:
        scored = ranked(sentence, vectors)
        if len(scored) < 2:
            continue
        margin = scored[0][0] - scored[1][0]
        if scored[0][1] == pair.HELD_OUT and margin >= threshold and scored[0][0] > scored[1][0]:
            hit += 1
    prose_fire = 0
    for sentence in pair.PROSE:
        scored = ranked(sentence, vectors)
        if len(scored) < 2:
            continue
        margin = scored[0][0] - scored[1][0]
        if margin >= threshold:
            prose_fire += 1
    return hit, prose_fire


def isolated_last_layer(tokenizer) -> dict[str, torch.Tensor]:
    from transformers import AutoModel

    model = AutoModel.from_pretrained(str(pair.MODEL_DIR), torch_dtype=torch.float32)
    model.eval()
    words = set()
    for row in pair.FILES:
        words.update(pair.content_words(row["profile"]))
        for sentence in row["paraphrases"]:
            words.update(pair.content_words(sentence))
    for sentence in FRESH + pair.PROSE:
        words.update(pair.content_words(sentence))
    table = {}
    with torch.no_grad():
        for word in sorted(words):
            ids = tokenizer.encode(" " + word, add_special_tokens=False)
            if not ids:
                continue
            hidden = model(torch.tensor([ids]), output_hidden_states=True).hidden_states[-1][0]
            table[word] = hidden.mean(dim=0)
    del model
    return table


def train_center(word_table: dict[str, torch.Tensor]) -> torch.Tensor:
    vecs = []
    for row in pair.FILES:
        if row["id"] == pair.HELD_OUT:
            continue
        for sentence in [row["profile"], *row["paraphrases"]]:
            vec = pair.sentence_vector(sentence, word_table, None)
            if vec is not None:
                vecs.append(vec)
    return torch.stack(vecs).mean(dim=0)


def run_arm(name: str, vectors: dict[str, torch.Tensor]):
    correct, seen, margins = train_margin(vectors)
    print(f"INFO arm={name} trainCorrect={correct}/{seen} marginCount={len(margins)}")
    if correct < 12 or not margins:
        return {"adopted": False, "trainCorrect": correct, "reason": "unstable"}
    threshold = lower_median(margins)
    hit, prose_fire = evaluate(vectors, threshold)
    top1 = hit / len(FRESH)
    fpr = prose_fire / len(pair.PROSE)
    ok = top1 >= pair.PARAPHRASE_TOP1_MIN and fpr <= pair.PROSE_FPR_MAX
    print(
        f"INFO arm={name} T={threshold:.4f} para={hit}/{len(FRESH)} "
        f"fpr={prose_fire}/{len(pair.PROSE)} adopted={int(ok)}"
    )
    return {
        "adopted": ok,
        "threshold": threshold,
        "trainCorrect": correct,
        "paraphraseTop1": top1,
        "proseFpr": fpr,
        "hit": hit,
        "proseFire": prose_fire,
    }


def main() -> int:
    if not setup_ok():
        print("FAIL meme-pair-margin setup")
        return 2
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(str(pair.MODEL_DIR))
    embed = pair.load_input_embeddings(tokenizer)
    for sentence in FRESH:
        for word in pair.content_words(sentence):
            if word not in embed:
                ids = tokenizer.encode(" " + word, add_special_tokens=False)
                if not ids:
                    continue
                from safetensors import safe_open

                path = pair.MODEL_DIR / "model.safetensors"
                with safe_open(str(path), framework="pt") as handle:
                    weight = None
                    for key in handle.keys():
                        if key.endswith("embed_tokens.weight"):
                            weight = handle.get_tensor(key).float()
                            break
                if weight is None:
                    break
                embed[word] = weight[ids].mean(dim=0)
                del weight
    arm_a = run_arm("embed", sentence_table(embed, None))
    report = {"embed": arm_a, "adopted": False, "arm": "none"}
    if arm_a.get("adopted"):
        report["adopted"] = True
        report["arm"] = "embed"
    else:
        deep = isolated_last_layer(tokenizer)
        center = train_center(deep)
        arm_b = run_arm("last-centered", sentence_table(deep, center))
        report["last_centered"] = arm_b
        if arm_b.get("adopted"):
            report["adopted"] = True
            report["arm"] = "last-centered"
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "margin_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if report["adopted"]:
        print(f"PASS meme-pair-margin arm={report['arm']}")
        return 0
    print("FAIL meme-pair-margin")
    return 1


if __name__ == "__main__":
    main()
