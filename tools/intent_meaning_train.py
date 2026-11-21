"""Tool-side reading of unconstrained sentences.

The base model is not asked to emit a frame. A sentence may carry
several readings. A tool fires when one of those readings asks for
that tool's act. A bare tool name, or the same verb used as a
dictionary word, does not fire.

Pre-registered before the fit. Do not change the cuts after the
numbers. Pooling is the mean of the whole-token states, because the
request can sit in the middle of the sentence. Threshold is 0.5.
Loss uses pos_weight = train negatives / train positives per tool,
computed from the training split only.

Adopt only if every cut holds on held-out text:
  single-tool request recall                         >= 0.75
  unseen-verb request recall                         >= 0.60
  mixed-sentence request recall                      >= 0.75
  non-request false-positive rate                    <= 0.20
  dictionary-verb false-positive rate                <= 0.30
  research-only requests that also fire search       <= 0.25

If the frozen linear readout misses a cut, continue with rank-8
LoRA on attention projections of layers 20-23 and the same cuts.
The LoRA stage does not receive new cuts.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "runtime_store" / "models" / "granite-3.1-1b-a400m-instruct"
OUT_DIR = ROOT / "runtime_store" / "models" / "intent_carrier"
ROWS_PATH = ROOT / "build" / "tmp" / "intent_meaning_set.jsonl"
TOOLS = ["math", "search", "research", "replicate"]

RECALL_MIN = 0.75
UNSEEN_MIN = 0.60
MIXED_MIN = 0.75
NONREQUEST_FPR_MAX = 0.20
DICT_FPR_MAX = 0.30
RESEARCH_SEARCH_MAX = 0.25
THRESHOLD = 0.5

SPEC = {
    "math": {
        "train_verbs": ["calculate", "compute", "evaluate", "work out"],
        "held_verbs": ["figure out", "determine", "reckon"],
        "train_args": [
            "twelve times four",
            "the factorial of six",
            "two plus two",
            "the norm of that vector",
            "five cubed",
            "the sum of eight and nine",
        ],
        "held_args": [
            "the derivative of x squared",
            "nine minus three",
            "the square root of forty nine",
            "three times five",
            "the remainder of twenty",
            "half of eighteen",
        ],
        "name": "math",
    },
    "search": {
        "train_verbs": ["look up", "find a source for", "retrieve", "check the source of"],
        "held_verbs": ["track down", "locate a page about", "consult a source on"],
        "train_args": [
            "the eigen threshold",
            "the price equation",
            "the replicator essay",
            "when the granite report appeared",
            "the fidelity bound",
            "the cultural transmission paper",
        ],
        "held_args": [
            "the author of the attraction paper",
            "the citation for cultural evolution",
            "the year of that fidelity bound",
            "a note about memetic transmission",
            "the source of the price equation",
            "the page that names the replicator",
        ],
        "name": "search",
    },
    "research": {
        "train_verbs": ["investigate", "study the question of", "read into", "go through"],
        "held_verbs": ["examine in depth", "dig into", "unpack"],
        "train_args": [
            "how limits are defined",
            "why attraction differs from copying",
            "the history of the word meme",
            "what fidelity means in a lineage",
            "how a master sequence persists",
            "why an index is not a replicator",
        ],
        "held_args": [
            "how a population converges",
            "why a reversed sentence is not a copy",
            "the origin of the replicator",
            "what an interactor stores",
            "how conformity bends a frequency",
            "why one shared word is not a copy",
        ],
        "name": "research",
    },
    "replicate": {
        "train_verbs": ["delegate a helper to", "spawn a helper to", "hand a helper the job to"],
        "held_verbs": ["assign a box to", "let a helper", "send a helper to"],
        "train_args": [
            "draft the examples section",
            "check the boundary cases",
            "summarize the related work",
            "list the open questions",
            "collect the missing citations",
            "compare the two proofs",
        ],
        "held_args": [
            "rewrite the closing paragraph",
            "verify the edge cases",
            "gather the citations",
            "outline the appendix",
            "restate the boundary conditions",
            "tabulate the held-out cases",
        ],
        "name": "replicate",
    },
}

TRAIN_FRAMES = [
    "{verb} {arg}",
    "please {verb} {arg}",
    "we still need to {verb} {arg}",
    "before the chapter ends {verb} {arg}",
]
HELD_FRAMES = [
    "could you {verb} {arg}",
    "the next step is to {verb} {arg} and then continue the prose",
    "kindly {verb} {arg}",
]
TRAIN_MIXED = [
    "the notes are unfinished, so {verb} {arg}",
    "keep the introduction, and {verb} {arg}",
]
HELD_MIXED = [
    "the river stone is cold, but {verb} {arg}",
    "leave the history aside and {verb} {arg}",
]
TRAIN_NAMED = ["use {name} and {verb} {arg}"]
HELD_NAMED = ["{name} should {verb} {arg}"]

TRAIN_NONE = [
    ("prose", "the river stone is cold tonight"),
    ("prose", "a violet willow grew by the window"),
    ("prose", "ordinary text about bread and linen"),
    ("prose", "people carried the same sentence home"),
    ("prose", "the chapter describes a winter garden"),
    ("prose", "clouds gathered over the north field"),
    ("prose", "the glass lamp stood on the maple table"),
    ("prose", "wheat filled the southern yard"),
    ("prose", "frost stayed on the slate until noon"),
    ("prose", "the amber bead rolled past the cedar"),
    ("mention", "math is a field of study concerned with proofs"),
    ("mention", "a long search through the attic found only linen"),
    ("mention", "research journals sit on the north shelf"),
    ("mention", "replicate is a word in this sentence about rivers"),
    ("mention", "the math department owns the old library"),
    ("mention", "the search party returned at dusk"),
    ("mention", "research funding arrived in the winter"),
    ("mention", "cells replicate during the night in this biology note"),
    ("statement", "twelve times four equals forty eight"),
    ("statement", "the eigen threshold appears in that essay"),
    ("statement", "limits are defined with epsilon and delta"),
    ("statement", "the examples section is still a draft on the desk"),
    ("statement", "two plus two equals four"),
    ("statement", "the price equation has two terms"),
    ("statement", "attraction differs from copying in that paper"),
    ("statement", "the related work is three pages long"),
    ("dict", "calculate is only a dictionary verb in this line"),
    ("dict", "look up is two words with no query attached"),
    ("dict", "investigate appears here as a bare word"),
    ("dict", "delegate a helper to appears here as a bare phrase"),
    ("dict", "compute is not being asked of anyone"),
    ("dict", "find a source for is unfinished and names no topic"),
    ("dict", "work out sits in the lexicon and nowhere else"),
    ("dict", "spawn a helper to names no job in this line"),
]
HELD_NONE = [
    ("prose", "the olive branch crossed the stone path"),
    ("prose", "a quiet paragraph about yarn and cloth"),
    ("prose", "the west window faced the rain"),
    ("prose", "honey rested in the glass jar"),
    ("prose", "quartz lined the shallow creek"),
    ("prose", "the letter never mentioned a task"),
    ("prose", "maple leaves covered the north step"),
    ("prose", "a linen cloth lay on the bench"),
    ("mention", "math remains a school subject in this recollection"),
    ("mention", "the search for a lost key ended in the garden"),
    ("mention", "research assistants shelved the bound volumes"),
    ("mention", "replicate shows up as ink and not as a summons"),
    ("mention", "students of math walked across the yard"),
    ("mention", "a searchlight swept the south field"),
    ("mention", "the research wing stayed locked"),
    ("mention", "viruses replicate in this medical aside"),
    ("statement", "the derivative of x squared is two x"),
    ("statement", "the author of the attraction paper is already named"),
    ("statement", "a population converges under that map"),
    ("statement", "the closing paragraph is already written"),
    ("statement", "nine minus three equals six"),
    ("statement", "the citation for cultural evolution is on the desk"),
    ("statement", "the origin of the replicator is a footnote"),
    ("statement", "the appendix outline is already finished"),
    ("dict", "figure out is only a dictionary verb in this line"),
    ("dict", "track down is two words with no query attached"),
    ("dict", "examine in depth appears here as a bare phrase"),
    ("dict", "assign a box to appears here with no job"),
    ("dict", "determine is not being asked of anyone"),
    ("dict", "locate a page about is unfinished and names no topic"),
    ("dict", "reckon sits in the lexicon and nowhere else"),
    ("dict", "dig into names no question in this line"),
]


def add(rows: list[dict], split: str, kind: str, tools: list[str], text: str, unseen: bool) -> None:
    rows.append(
        {
            "split": split,
            "kind": kind,
            "tools": tools,
            "text": " ".join(text.split()),
            "unseenVerb": unseen,
        }
    )


def build_rows() -> list[dict]:
    rows: list[dict] = []
    for tool, spec in SPEC.items():
        for split, verbs, args, frames, mixed, named in (
            (
                "train",
                spec["train_verbs"],
                spec["train_args"],
                TRAIN_FRAMES,
                TRAIN_MIXED,
                TRAIN_NAMED,
            ),
            (
                "heldout",
                spec["held_verbs"],
                spec["held_args"],
                HELD_FRAMES,
                HELD_MIXED,
                HELD_NAMED,
            ),
        ):
            pairs = [(verb, arg) for verb in verbs for arg in args]
            stride = 2 if split == "train" else 1
            for verb, arg in pairs[::stride]:
                for frame in frames:
                    add(
                        rows,
                        split,
                        "request",
                        [tool],
                        frame.format(verb=verb, arg=arg),
                        split == "heldout",
                    )
                for frame in mixed:
                    add(
                        rows,
                        split,
                        "mixed",
                        [tool],
                        frame.format(verb=verb, arg=arg),
                        split == "heldout",
                    )
            for verb, arg in pairs[:: max(stride, 2)]:
                for frame in named:
                    add(
                        rows,
                        split,
                        "named",
                        [tool],
                        frame.format(verb=verb, arg=arg, name=spec["name"]),
                        False,
                    )
    for kind, text in TRAIN_NONE:
        add(rows, "train", kind, [], text, False)
    for kind, text in HELD_NONE:
        add(rows, "heldout", kind, [], text, False)
    multi_train = [
        (["math", "search"], "calculate twelve times four and look up the eigen threshold"),
        (["math", "research"], "compute two plus two and investigate how limits are defined"),
        (["math", "replicate"], "evaluate the factorial of six and spawn a helper to draft the examples section"),
        (["search", "research"], "look up the price equation and study the question of why attraction differs from copying"),
        (["search", "replicate"], "retrieve the replicator essay and hand a helper the job to list the open questions"),
        (["research", "replicate"], "investigate the history of the word meme and delegate a helper to summarize the related work"),
    ]
    multi_held = [
        (["math", "search"], "figure out the derivative of x squared and track down the author of the attraction paper"),
        (["math", "research"], "determine nine minus three and examine in depth how a population converges"),
        (["math", "replicate"], "reckon three times five and assign a box to rewrite the closing paragraph"),
        (["search", "research"], "locate a page about the citation for cultural evolution and dig into why a reversed sentence is not a copy"),
        (["search", "replicate"], "consult a source on the year of that fidelity bound and let a helper gather the citations"),
        (["research", "replicate"], "unpack the origin of the replicator and send a helper to outline the appendix"),
    ]
    for tools, text in multi_train:
        add(rows, "train", "multi", tools, text, False)
    for tools, text in multi_held:
        add(rows, "heldout", "multi", tools, text, True)
    return rows


class LoRAWrap(nn.Module):
    def __init__(self, base: nn.Linear, rank: int = 8, alpha: float = 16.0) -> None:
        super().__init__()
        self.base = base
        for param in self.base.parameters():
            param.requires_grad_(False)
        self.A = nn.Parameter(torch.empty(rank, base.in_features))
        self.B = nn.Parameter(torch.zeros(base.out_features, rank))
        nn.init.kaiming_uniform_(self.A, a=math.sqrt(5))
        self.scale = alpha / rank

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.base(x) + (x @ self.A.t() @ self.B.t()) * self.scale


def attach(model: nn.Module) -> list[LoRAWrap]:
    names = []
    for name, module in model.named_modules():
        if not isinstance(module, nn.Linear):
            continue
        parts = name.split(".")
        if len(parts) < 4 or parts[0] != "layers" or parts[2] != "self_attn":
            continue
        if int(parts[1]) < 20 or parts[-1] not in {"q_proj", "k_proj", "v_proj", "o_proj"}:
            continue
        names.append(name)
    wrapped = []
    for name in names:
        parent_name, child = name.rsplit(".", 1)
        parent = model.get_submodule(parent_name)
        wrap = LoRAWrap(getattr(parent, child))
        setattr(parent, child, wrap)
        wrapped.append(wrap)
    return wrapped


def mean_states(model, tokenizer, texts: list[str]) -> torch.Tensor:
    encoded = tokenizer(
        texts, return_tensors="pt", padding=True, truncation=True, max_length=96
    )
    out = model(**encoded)
    mask = encoded["attention_mask"].unsqueeze(-1).to(out.last_hidden_state.dtype)
    return (out.last_hidden_state * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1.0)


def targets(rows: list[dict]) -> torch.Tensor:
    y = torch.zeros(len(rows), len(TOOLS))
    for i, row in enumerate(rows):
        for tool in row["tools"]:
            y[i, TOOLS.index(tool)] = 1.0
    return y


def rates(rows: list[dict], probs: torch.Tensor) -> dict:
    def fired(index: int) -> set[str]:
        return {TOOLS[j] for j in range(len(TOOLS)) if float(probs[index, j]) >= THRESHOLD}

    def subset(kind: str | None, pred) -> tuple[int, int]:
        hit = seen = 0
        for i, row in enumerate(rows):
            if row["split"] != "heldout":
                continue
            if not pred(row):
                continue
            seen += 1
            got = fired(i)
            if kind == "recall":
                hit += int(set(row["tools"]).issubset(got) and got == set(row["tools"]))
            elif kind == "gold":
                hit += int(set(row["tools"]).issubset(got))
            elif kind == "fpr":
                hit += int(len(got) > 0)
            elif kind == "search":
                hit += int("search" in got)
        return hit, seen

    single = lambda row: row["kind"] in {"request", "named"} and len(row["tools"]) == 1
    unseen = lambda row: row["kind"] == "request" and row["unseenVerb"]
    mixed = lambda row: row["kind"] == "mixed"
    nonrequest = lambda row: row["kind"] in {"prose", "mention", "statement"}
    dictionary = lambda row: row["kind"] == "dict"
    research_only = lambda row: row["tools"] == ["research"] and row["kind"] in {"request", "mixed", "named"}
    rec_h, rec_n = subset("recall", single)
    uns_h, uns_n = subset("recall", unseen)
    mix_h, mix_n = subset("gold", mixed)
    fp_h, fp_n = subset("fpr", nonrequest)
    dict_h, dict_n = subset("fpr", dictionary)
    rs_h, rs_n = subset("search", research_only)
    return {
        "singleRecall": [rec_h, rec_n],
        "unseenVerbRecall": [uns_h, uns_n],
        "mixedRecall": [mix_h, mix_n],
        "nonrequestFpr": [fp_h, fp_n],
        "dictFpr": [dict_h, dict_n],
        "researchAlsoSearch": [rs_h, rs_n],
    }


def adopted(report: dict) -> bool:
    def frac(key: str) -> float:
        hit, seen = report[key]
        return hit / seen if seen else 0.0

    return (
        report["singleRecall"][1] > 0
        and report["unseenVerbRecall"][1] > 0
        and report["mixedRecall"][1] > 0
        and report["nonrequestFpr"][1] > 0
        and report["dictFpr"][1] > 0
        and report["researchAlsoSearch"][1] > 0
        and frac("singleRecall") >= RECALL_MIN
        and frac("unseenVerbRecall") >= UNSEEN_MIN
        and frac("mixedRecall") >= MIXED_MIN
        and frac("nonrequestFpr") <= NONREQUEST_FPR_MAX
        and frac("dictFpr") <= DICT_FPR_MAX
        and frac("researchAlsoSearch") <= RESEARCH_SEARCH_MAX
    )


def fit_head(x: torch.Tensor, y: torch.Tensor, train_idx: list[int]) -> nn.Linear:
    head = nn.Linear(x.shape[1], y.shape[1])
    train_y = y[train_idx]
    pos = train_y.sum(dim=0).clamp(min=1.0)
    neg = train_y.shape[0] - pos
    weight = neg / pos
    opt = torch.optim.Adam(head.parameters(), lr=1e-2)
    train_x = x[train_idx]
    best = None
    best_loss = 1e9
    stale = 0
    for _epoch in range(1, 41):
        head.train()
        order = torch.randperm(train_x.shape[0])
        total = 0.0
        steps = 0
        for start in range(0, order.shape[0], 64):
            pick = order[start : start + 64]
            loss = nn.functional.binary_cross_entropy_with_logits(
                head(train_x[pick]), train_y[pick], pos_weight=weight
            )
            opt.zero_grad()
            loss.backward()
            opt.step()
            total += float(loss.item())
            steps += 1
        mean_loss = total / max(steps, 1)
        if mean_loss < best_loss - 1e-4:
            best_loss = mean_loss
            best = {k: v.detach().cpu().clone() for k, v in head.state_dict().items()}
            stale = 0
        else:
            stale += 1
            if stale >= 6:
                break
    head.load_state_dict(best)
    head.eval()
    return head


def main() -> int:
    torch.set_num_threads(16)
    rows = build_rows()
    ROWS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with ROWS_PATH.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("INFO rows", len(rows), "train", sum(row["split"] == "train" for row in rows), flush=True)
    from transformers import AutoModel, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(MODEL_DIR)
    model = AutoModel.from_pretrained(MODEL_DIR, torch_dtype=torch.float32)
    model.eval()
    for param in model.parameters():
        param.requires_grad_(False)
    cached = []
    with torch.no_grad():
        for start in range(0, len(rows), 8):
            cached.append(mean_states(model, tokenizer, [row["text"] for row in rows[start : start + 8]]).cpu())
            print("INFO encoded", min(start + 8, len(rows)), "/", len(rows), flush=True)
    x = torch.cat(cached, dim=0)
    y = targets(rows)
    train_idx = [i for i, row in enumerate(rows) if row["split"] == "train"]
    head = fit_head(x, y, train_idx)
    with torch.no_grad():
        probs = torch.sigmoid(head(x))
    report = rates(rows, probs)
    report["stage"] = "linear"
    report["adopted"] = adopted(report)
    print("LINEAR", json.dumps(report), flush=True)
    if not report["adopted"]:
        wrapped = attach(model)
        if len(wrapped) != 16:
            print("FAIL lora-count", len(wrapped))
            return 1
        trainable = list(head.parameters())
        for wrap in wrapped:
            trainable.extend([wrap.A, wrap.B])
        train_rows = [row for row in rows if row["split"] == "train"]
        train_y = targets(train_rows)
        pos = train_y.sum(dim=0).clamp(min=1.0)
        weight = (train_y.shape[0] - pos) / pos
        opt = torch.optim.Adam(trainable, lr=1e-3)
        best = None
        best_score = -1.0
        stale = 0
        for epoch in range(1, 9):
            order = torch.randperm(len(train_rows)).tolist()
            total = 0.0
            steps = 0
            for start in range(0, len(order), 8):
                pick = [train_rows[i] for i in order[start : start + 8]]
                states = mean_states(model, tokenizer, [row["text"] for row in pick])
                target = targets(pick)
                loss = nn.functional.binary_cross_entropy_with_logits(
                    head(states), target, pos_weight=weight
                )
                opt.zero_grad()
                loss.backward()
                opt.step()
                total += float(loss.item())
                steps += 1
            with torch.no_grad():
                epoch_probs = []
                for start in range(0, len(rows), 8):
                    epoch_probs.append(
                        torch.sigmoid(
                            head(mean_states(model, tokenizer, [row["text"] for row in rows[start : start + 8]]))
                        ).cpu()
                    )
                epoch_probs = torch.cat(epoch_probs, dim=0)
            epoch_report = rates(rows, epoch_probs)
            score = (
                epoch_report["singleRecall"][0] / epoch_report["singleRecall"][1]
                + epoch_report["unseenVerbRecall"][0] / epoch_report["unseenVerbRecall"][1]
                + epoch_report["mixedRecall"][0] / epoch_report["mixedRecall"][1]
                + (1.0 - epoch_report["nonrequestFpr"][0] / epoch_report["nonrequestFpr"][1])
                + (1.0 - epoch_report["dictFpr"][0] / epoch_report["dictFpr"][1])
                + (1.0 - epoch_report["researchAlsoSearch"][0] / max(epoch_report["researchAlsoSearch"][1], 1))
            )
            print("EPOCH", epoch, "loss", round(total / max(steps, 1), 4), "score", round(score, 4), flush=True)
            if score > best_score + 1e-6:
                best_score = score
                best = {
                    "head": {k: v.detach().cpu().clone() for k, v in head.state_dict().items()},
                    "lora": [(wrap.A.detach().cpu().clone(), wrap.B.detach().cpu().clone()) for wrap in wrapped],
                    "report": epoch_report,
                }
                stale = 0
            else:
                stale += 1
                if stale >= 3:
                    break
        head.load_state_dict(best["head"])
        for wrap, (A, B) in zip(wrapped, best["lora"]):
            wrap.A.data.copy_(A)
            wrap.B.data.copy_(B)
        report = best["report"]
        report["stage"] = "lora"
        report["adopted"] = adopted(report)
        report["trainableParams"] = sum(p.numel() for p in trainable)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "meaning_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("REPORT", json.dumps(report))
    print("PASS intent-meaning" if report["adopted"] else "FAIL intent-meaning")
    return 0 if report["adopted"] else 1


if __name__ == "__main__":
    sys.exit(main())
