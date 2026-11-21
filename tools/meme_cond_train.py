"""Conditional likelihood, not an embedding and not a trained head.

Static nearest neighbors landed on the wrong profile word at cosine
about 0.1. This run does not use those vectors. A frozen causal model
scores the description after a short prefix that names one profile.
No weights are updated. The memetic piece is the profile: a handful of
distinctive words, not the file body.

Held-out file is calendar. Its paraphrases were written before any
conditional score. Candidates are emotion, instinct, mission, self,
and calendar. Cuts stay at paraphrase top-1 >= 0.75 and prose
false-positive rate <= 0.20.

The score of a pair is the mean log probability of the description
tokens given the prefix "Notes about: " plus the profile. Among the
24 training paraphrases, at least 12 must uniquely rank their own
file or the arm is not adopted. T is the lower median of those
correct margins. Lower median is index n//2 - 1 when n is even.
A held-out hit needs a unique maximum and a margin at least T.
A prose line fires when its margin is at least T.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import meme_pair_train as pair

CALENDAR = {
    "id": "calendar",
    "profile": "calendar weekday reminder appointment timetable",
    "paraphrases": [
        "a note pops up on the morning of the chosen day",
        "the week is marked where a meeting should sit",
        "an alert is placed ahead of the agreed hour",
        "dates are lined up so nothing is forgotten",
        "the plan for tuesday is pinned before noon",
        "a prompt arrives when the booked slot nears",
        "days of the week carry a small warning beforehand",
        "the schedule board shows when to show up",
    ],
}


def setup_ok() -> bool:
    profiles = [row["profile"] for row in pair.FILES] + [CALENDAR["profile"]]
    for sentence in CALENDAR["paraphrases"]:
        for profile in profiles:
            if pair.overlap(sentence, profile) >= 2:
                print("SETUP overlap", sentence)
                return False
    return True


def lower_median(values: list[float]) -> float:
    ordered = sorted(values)
    n = len(ordered)
    if n % 2 == 1:
        return ordered[n // 2]
    return ordered[n // 2 - 1]


def candidates():
    return list(pair.FILES) + [CALENDAR]


def mean_logprob(model, tokenizer, prefix: str, sentence: str) -> float | None:
    prefix_ids = tokenizer.encode(prefix, add_special_tokens=True)
    sent_ids = tokenizer.encode(" " + sentence, add_special_tokens=False)
    if not sent_ids:
        return None
    ids = torch.tensor([prefix_ids + sent_ids])
    with torch.no_grad():
        logits = model(ids).logits[0]
    start = len(prefix_ids) - 1
    total = 0.0
    count = 0
    for pos in range(start, ids.shape[1] - 1):
        target = int(ids[0, pos + 1])
        logp = torch.log_softmax(logits[pos], dim=-1)[target]
        total += float(logp)
        count += 1
    if count == 0:
        return None
    return total / count


def ranked(model, tokenizer, sentence: str):
    rows = []
    for row in candidates():
        value = mean_logprob(model, tokenizer, "Notes about: " + row["profile"], sentence)
        if value is None:
            continue
        rows.append((value, row["id"]))
    rows.sort(reverse=True)
    return rows


def main() -> int:
    if not setup_ok():
        print("FAIL meme-cond setup")
        return 2
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(str(pair.MODEL_DIR))
    model = AutoModelForCausalLM.from_pretrained(
        str(pair.MODEL_DIR), torch_dtype=torch.float32
    )
    model.eval()
    correct = 0
    seen = 0
    margins = []
    for row in pair.FILES:
        if row["id"] == pair.HELD_OUT:
            continue
        for sentence in row["paraphrases"]:
            seen += 1
            scores = ranked(model, tokenizer, sentence)
            if len(scores) < 2:
                continue
            if scores[0][1] == row["id"] and scores[0][0] > scores[1][0]:
                correct += 1
                margins.append(scores[0][0] - scores[1][0])
            print(f"TRACE train {row['id']} -> {scores[0][1]} margin="
                  f"{(scores[0][0] - scores[1][0]):.4f}")
    print(f"INFO cond trainCorrect={correct}/{seen}")
    report = {"adopted": False, "trainCorrect": correct, "trainSeen": seen}
    if correct >= 12 and margins:
        threshold = lower_median(margins)
        hit = 0
        for sentence in CALENDAR["paraphrases"]:
            scores = ranked(model, tokenizer, sentence)
            if len(scores) < 2:
                continue
            margin = scores[0][0] - scores[1][0]
            print(f"TRACE calendar -> {scores[0][1]} margin={margin:.4f} | {sentence}")
            if scores[0][1] == "calendar" and margin >= threshold and scores[0][0] > scores[1][0]:
                hit += 1
        prose_fire = 0
        for sentence in pair.PROSE:
            scores = ranked(model, tokenizer, sentence)
            if len(scores) >= 2 and scores[0][0] - scores[1][0] >= threshold:
                prose_fire += 1
        top1 = hit / len(CALENDAR["paraphrases"])
        fpr = prose_fire / len(pair.PROSE)
        adopted = top1 >= pair.PARAPHRASE_TOP1_MIN and fpr <= pair.PROSE_FPR_MAX
        report.update({
            "threshold": threshold,
            "hit": hit,
            "proseFire": prose_fire,
            "adopted": adopted,
        })
        print(f"INFO T={threshold:.4f} para={hit}/8 fpr={prose_fire}/{len(pair.PROSE)} "
              f"adopted={int(adopted)}")
        if adopted:
            report["adopted"] = True
    pair.OUT_DIR.mkdir(parents=True, exist_ok=True)
    (pair.OUT_DIR / "cond_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if report["adopted"]:
        print("PASS meme-cond")
        return 0
    print("FAIL meme-cond")
    return 1


if __name__ == "__main__":
    main()
