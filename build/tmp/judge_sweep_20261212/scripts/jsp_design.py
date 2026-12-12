# -*- coding: utf-8 -*-
"""Build + freeze the 2026-12-12 judge parameter-sweep design.

Outputs (all under ROOT/artifacts):
  pairs200.parquet   200-pair stratified subset of the frozen 2,200-pair pool
  cells20.csv        the 20 preregistered parameter cells
  design.json        full design (pairs, cells, prompts hash, models, stop rule)
  design.sha256      sha256 of design.json, written BEFORE any judge call

Design summary
  pool    : judge_fact_20261209/artifacts/pool.parquet (2,200 pairs)
  sample  : 10 pairs per (board x rank_decile) strata = 200 pairs, md5(pair_id)
            order within stratum
  cells   : 20 parameter combinations over
              language {zh,en,mixed} x rubric {letter,score,yesno}
              x temperature {0,0.7} x top_p {0.5,1.0}
              x repetition_penalty {1.0,1.15}
              x system {none,literal,think} x max_tokens {1,8}
  runs    : 20 cells x 2 models x 200 pairs x 2 orders = 16,000 calls
  stop    : all cells complete, or the wall-clock deadline (wave-aligned
            50-pair blocks so truncation stays balanced across cells)
"""
import hashlib
import itertools
import json
import os
import random
import sys

import pandas as pd

ROOT = r"E:\079\v6.0Alixander\phoenix\build\tmp\judge_sweep_20261212"
POOL = r"E:\079\v6.0Alixander\phoenix\build\tmp\judge_fact_20261209\artifacts\pool.parquet"
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import jsp_prompts as P  # noqa: E402

MODELS = {
    "qwen25-1.5b": {
        "file": r"E:\079\v6.0Alixander\phoenix\build\tmp\panel_expanded_20261211\models\qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "family": "Qwen2.5", "params_b": 1.54, "quant": "Q4_K_M",
        "sha256": "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
    },
    "smollm2-1.7b": {
        "file": r"E:\079\v6.0Alixander\phoenix\build\tmp\panel_expanded_20261211\models\smollm2-1.7b\smollm2-1.7b-instruct-q4_k_m.gguf",
        "family": "SmolLM2", "params_b": 1.71, "quant": "Q4_K_M",
        "sha256": "decd2598bc2c8ed08c19adc3c8fdd461ee19ed5708679d1c54ef54a5a30d4f33",
    },
}

LANG = ["zh", "en", "mixed"]
RUBRIC = ["letter", "score", "yesno"]
TEMP = [0.0, 0.7]
TOPP = [0.5, 1.0]
REPP = [1.0, 1.15]
SYSTEM = ["none", "literal", "think"]
MAXTOK = [1, 8]

ANCHOR = dict(language="zh", rubric="letter", temperature=0.0, top_p=1.0,
              repetition_penalty=1.0, system="none", max_tokens=8)


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def sha256_str(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def build_pairs(pool):
    """10 pairs per (board x rank_dec) stratum, md5(pair_id) order."""
    out = []
    for (b, d), g in pool.groupby(["board", "rank_dec"]):
        g = g.assign(h=g.pair_id.map(lambda s: hashlib.md5(s.encode()).hexdigest()))
        out.append(g.sort_values("h").head(10))
    sub = pd.concat(out).drop(columns=["h"]).sort_values(["board", "rank_dec", "pair_id"])
    return sub.reset_index(drop=True)


def onehot(cells, factor):
    levels = {"language": LANG, "rubric": RUBRIC, "temperature": TEMP,
              "top_p": TOPP, "repetition_penalty": REPP, "system": SYSTEM,
              "max_tokens": MAXTOK}[factor]
    cols = {}
    for lv in levels:
        cols[f"{factor}={lv}"] = [1.0 if c[factor] == lv else 0.0 for c in cells]
    return cols


def score_subset(cells):
    """Composite design score (lower is better)."""
    n = len(cells)
    pen = 0.0
    for f, levels in (("language", LANG), ("rubric", RUBRIC), ("system", SYSTEM)):
        cnt = [sum(1 for c in cells if c[f] == lv) for lv in levels]
        pen += sum(abs(c - n / 3.0) for c in cnt)
    for f in ("temperature", "top_p", "repetition_penalty", "max_tokens"):
        cnt = [sum(1 for c in cells if c[f] == lv) for lv in
               {"temperature": TEMP, "top_p": TOPP,
                "repetition_penalty": REPP, "max_tokens": MAXTOK}[f]]
        pen += sum(abs(c - n / 2.0) for c in cnt)
    # orthogonality of all 17 indicator columns, cross-factor pairs only
    # (the two levels of one binary factor are complementary by construction)
    cols = {}
    owner = {}
    for f in ("language", "rubric", "temperature", "top_p",
              "repetition_penalty", "system", "max_tokens"):
        d = onehot(cells, f)
        cols.update(d)
        for k in d:
            owner[k] = f
    keys = list(cols)
    corrs = []
    for i, k1 in enumerate(keys):
        x = cols[k1]
        mx = sum(x) / n
        vx = sum((v - mx) ** 2 for v in x)
        for k2 in keys[i + 1:]:
            if owner[k1] == owner[k2]:
                continue
            y = cols[k2]
            my = sum(y) / n
            vy = sum((v - my) ** 2 for v in y)
            if vx <= 1e-12 or vy <= 1e-12:
                continue
            cxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
            corrs.append(abs(cxy) / (vx * vy) ** 0.5)
    maxc = max(corrs) if corrs else 0.0
    meanc = sum(corrs) / len(corrs) if corrs else 0.0
    high = sum(1 for c in corrs if c > 0.75)
    # language x rubric coverage: every one of the 9 appears at least twice
    lr = {}
    for c in cells:
        lr[(c["language"], c["rubric"])] = lr.get((c["language"], c["rubric"]), 0) + 1
    short_lr = sum(1 for l1 in LANG for r1 in RUBRIC if lr.get((l1, r1), 0) < 2)
    # each language x rubric gets both temperatures somewhere
    lr_t = sum(1 for l1 in LANG for r1 in RUBRIC
               if len({c["temperature"] for c in cells
                       if c["language"] == l1 and c["rubric"] == r1}) < 2)
    anchor = 0.0 if any(all(c[k] == v for k, v in ANCHOR.items()) for c in cells) else 1.0
    return (3.0 * pen + 400.0 * maxc + 12.0 * meanc + 40.0 * high + 6.0 * short_lr
            + 2.0 * lr_t + 200.0 * anchor), dict(
        pen=round(pen, 3), maxcorr=round(maxc, 3), meancorr=round(meanc, 3),
        high_corr=high, lr_short=short_lr, lr_temp_short=lr_t, anchor=anchor)


def all_cells():
    out = []
    for combo in itertools.product(LANG, RUBRIC, TEMP, TOPP, REPP, SYSTEM, MAXTOK):
        out.append(dict(language=combo[0], rubric=combo[1], temperature=combo[2],
                        top_p=combo[3], repetition_penalty=combo[4],
                        system=combo[5], max_tokens=combo[6]))
    return out


def choose_cells(seed=20261212):
    universe = all_cells()
    anchor_cell = dict(ANCHOR)
    best = None
    rng = random.Random(seed)
    for restart in range(30):
        if restart == 0:
            cur = [anchor_cell] + rng.sample([c for c in universe if c != anchor_cell], 19)
        else:
            pool = rng.sample(universe, 20)
            if anchor_cell not in pool:
                pool[rng.randrange(20)] = anchor_cell
            cur = pool
        cur_score, _ = score_subset(cur)
        improved = True
        it = 0
        while improved and it < 80:
            improved = False
            it += 1
            for i in range(20):
                for cand in rng.sample(universe, 40):
                    if cand == cur[i]:
                        continue
                    trial = list(cur)
                    trial[i] = cand
                    if len({json.dumps(c, sort_keys=True) for c in trial}) < 20:
                        continue
                    sc, _ = score_subset(trial)
                    if sc < cur_score - 1e-9:
                        cur, cur_score = trial, sc
                        improved = True
        if best is None or cur_score < best[0]:
            best = (cur_score, cur)
    cells = best[1]
    # deterministic presentation order: anchor first, then by language/rubric/etc.
    cells = sorted(cells, key=lambda c: (0 if c == ANCHOR else 1, LANG.index(c["language"]),
                                         RUBRIC.index(c["rubric"]), c["system"],
                                         c["temperature"], c["top_p"],
                                         c["repetition_penalty"], c["max_tokens"]))
    return cells


def main():
    pool = pd.read_parquet(POOL)
    pairs = build_pairs(pool)
    assert len(pairs) == 200, len(pairs)
    assert pairs.pair_id.is_unique
    pairs.to_parquet(os.path.join(ROOT, "artifacts", "pairs200.parquet"), index=False)

    cells = choose_cells()
    score, diag = score_subset(cells)
    print("design score", round(score, 3), diag)
    # cell-level balance report
    for f in ("language", "rubric", "system", "temperature", "top_p",
              "repetition_penalty", "max_tokens"):
        from collections import Counter
        print(f, dict(Counter(c[f] for c in cells)))
    pd.DataFrame(cells).to_csv(os.path.join(ROOT, "artifacts", "cells20.csv"),
                               index=False, encoding="utf-8")

    pool_byte_sha = sha256_file(POOL)
    content = pairs[["pair_id", "board", "rank_dec", "title_surv", "title_non"]]
    pairs_content_sha = sha256_str(
        "\n".join("|".join(map(str, row)) for row in content.itertuples(index=False)))

    design = {
        "version": "judge_param_sweep_v1_20261212",
        "created_utc": "2026-12-12T07:20:00Z",
        "owner_priority": "expand variable RANGES, not sample size; judge instrument parameter space",
        "pool": {
            "path": POOL,
            "byte_sha256": pool_byte_sha,
            "recorded_byte_sha256_20261209": "592f2926d60178817c9e9c2ad7edc46c45b64e0cf152f33c5d418d355761b7f9",
            "rows": int(len(pool)),
            "note": "the 2026-12-09 doc recorded a hash that does not reproduce on the stored bytes; both stored copies of pool.parquet (judge_fact_20261209 and panel_expanded_20261211) hash to the value above and are byte-identical, and the file mtime is unchanged since the pool was built, so the record is treated as a bookkeeping error, not a pool change",
        },
        "sample": {
            "n_pairs": 200,
            "method": "10 pairs per (board x rank_decile) stratum, md5(pair_id) order within stratum",
            "strata": "20 (2 boards x 10 rank deciles)",
            "pair_ids_sha256": sha256_str("\n".join(sorted(pairs.pair_id))),
            "content_sha256": pairs_content_sha,
            "board_counts": pairs.board.value_counts().to_dict(),
        },
        "cells": cells,
        "cells_design_score": round(score, 6),
        "cells_design_diagnostics": diag,
        "models": MODELS,
        "prompt_templates_sha256": P.templates_sha256(),
        "factors": {
            "language": LANG, "rubric": RUBRIC, "temperature": TEMP,
            "top_p": TOPP, "repetition_penalty": REPP, "system": SYSTEM,
            "max_tokens": MAXTOK,
        },
        "orders": ["AB", "BA"],
        "call_plan": {
            "per_model_calls": 20 * 200 * 2,
            "total_calls": 20 * 200 * 2 * len(MODELS),
            "cap_calls": 20000,
            "truncation": "wave-aligned 50-pair blocks; achieved N per cell reported",
        },
        "sampling_defaults": {"repeat_last_n": -1, "stream": False},
        "outcome": "real 6-hour survival encoded in the frozen pool (title_surv survived, title_non did not)",
        "stop_rule": "stop at the earlier of all cells complete or the per-model wall-clock deadline; one model resident at a time",
        "no_actions": ["production restart", "compile.bat", "git commit", "GPU", "parallel models"],
    }
    blob = json.dumps(design, sort_keys=True, ensure_ascii=False, indent=1)
    with open(os.path.join(ROOT, "artifacts", "design.json"), "w", encoding="utf-8") as fh:
        fh.write(blob)
    dsha = sha256_str(blob)
    with open(os.path.join(ROOT, "artifacts", "design.sha256"), "w", encoding="utf-8") as fh:
        fh.write(f"{dsha}  design.json\n")
        fh.write(f"{pool_byte_sha}  pool.parquet\n")
        fh.write(f"{P.templates_sha256()}  prompts\n")
    print("design sha256", dsha)
    print(json.dumps(cells, ensure_ascii=False, indent=0))


if __name__ == "__main__":
    main()
