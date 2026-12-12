# -*- coding: utf-8 -*-
"""Repair ledger-derived fields from the stored raw answer text (no new calls).

Two parser bugs were found after the Qwen pass completed and before SmolLM2 was
started, both in the *post-processing* of the stored `text` field:

  1. yes/no rubric: "yes" was mapped to whichever slot held the survivor, which
     leaks the label.  The question is always "is A more likely than B?", so
     yes -> A and no -> B.
  2. score rubric: `choose_a` was derived from `score_surv` instead of the raw
     0-100 A-vs-B value, which inverts choose_a in the BA order.

Both are deterministically recoverable from the raw text, so the repair re-parses
every row and rewrites parsed / score_surv / choose_a / correct / parse_err.
The original ledger is kept as ledger_<model>.jsonl.prerepair.
"""
import hashlib
import json
import os
import sys

ROOT = r"E:\079\v6.0Alixander\phoenix\build\tmp\judge_sweep_20261212"
RAW = os.path.join(ROOT, "raw")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import jsp_prompts as P  # noqa: E402


def correct_value(s):
    if s is None:
        return None
    return 1.0 if s > 50 else 0.0 if s < 50 else 0.5


def main(models):
    for m in models:
        p = os.path.join(RAW, f"ledger_{m}.jsonl")
        if not os.path.exists(p):
            print(f"[skip] {m}: no ledger")
            continue
        rows = []
        with open(p, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
        changed = 0
        out = []
        for r in rows:
            old = (r.get("parsed"), r.get("score_surv"), r.get("choose_a"))
            if r.get("error"):
                parsed, sc, err = None, None, ""
            else:
                parsed, sc, err = P.parse_answer(r.get("text", ""), r["rubric"],
                                                 bool(r["slot_a_is_survivor"]))
            cho = P.choose_a_from(parsed, r["rubric"])
            r["parsed"] = parsed
            r["score_surv"] = sc
            r["choose_a"] = cho
            r["parse_err"] = err
            r["correct"] = correct_value(sc)
            if (parsed, sc, cho) != old:
                changed += 1
            out.append(r)
        bak = p + ".prerepair"
        if not os.path.exists(bak):
            os.replace(p, bak)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            for r in out:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(tmp, p)
        h = hashlib.sha256(open(p, "rb").read()).hexdigest()
        by_rub = {}
        for r in out:
            by_rub.setdefault(r["rubric"], [0, 0])
            by_rub[r["rubric"]][0] += 1
            by_rub[r["rubric"]][1] += 0 if r["parse_err"] else 1
        print(f"[repair] {m}: rows={len(out)} changed={changed} sha256={h}")
        for k, (n, ok) in sorted(by_rub.items()):
            print(f"   rubric={k}: n={n} parsed={ok} rate={ok/max(n,1):.4f}")
        with open(os.path.join(ROOT, "logs", f"repair_{m}.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(dict(model=m, rows=len(out), changed=changed, sha256=h,
                           by_rubric={k: dict(n=v[0], parsed=v[1])
                                      for k, v in by_rub.items()}),
                      fh, indent=1)


if __name__ == "__main__":
    main(sys.argv[1:] or ["qwen25-1.5b"])
