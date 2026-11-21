"""One conditional-likelihood decision.

Stdin is one JSON object:
  {"description": "...", "profiles": [{"id": "...", "text": "..."}]}
Stdout is one JSON object: {"path": "...", "margin": 0.0}
An empty path means no unique margin at or above the fixed threshold.

The threshold is the lower median of the correct training margins from
the 2026-10-25 calendar run (17/24 correct, held-out 7/8, prose 0/8).
Do not refit it on the request.
"""

from __future__ import annotations

import json
import sys

import torch

from meme_cond_train import mean_logprob

THRESHOLD = 0.2818081893704152


def decide(model, tokenizer, description: str, profiles: list[dict]) -> tuple[str, float]:
    scored = []
    for row in profiles:
        text = str(row.get("text", "")).strip()
        ident = str(row.get("id", "")).strip()
        if not text or not ident:
            continue
        value = mean_logprob(model, tokenizer, "Notes about: " + text, description)
        if value is None:
            continue
        scored.append((value, ident))
    if len(scored) < 2:
        return "", 0.0
    scored.sort(reverse=True)
    margin = scored[0][0] - scored[1][0]
    if scored[0][0] > scored[1][0] and margin >= THRESHOLD:
        return scored[0][1], margin
    return "", margin


def main() -> int:
    from transformers import AutoModelForCausalLM, AutoTokenizer
    import meme_pair_train as pair

    request = json.loads(sys.stdin.read() or "{}")
    description = str(request.get("description", ""))
    profiles = request.get("profiles") or []
    if not description or not isinstance(profiles, list):
        sys.stdout.write(json.dumps({"path": "", "margin": 0.0}) + "\n")
        return 0
    tokenizer = AutoTokenizer.from_pretrained(str(pair.MODEL_DIR))
    model = AutoModelForCausalLM.from_pretrained(
        str(pair.MODEL_DIR), torch_dtype=torch.float32
    )
    model.eval()
    path, margin = decide(model, tokenizer, description, profiles)
    sys.stdout.write(json.dumps({"path": path, "margin": margin}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
