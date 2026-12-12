# Deviations and instrument notes — corpus_diversity_20261212

Recorded **after** the prereg hash (`prereg.sha256`, combined bundle
`0e5c31449c7acc090d8e294f640b5418c17503d2a63d7a0bc7a91c571e4513c1`). Nothing below
edits the prereg; each item states what was planned, what was done, and why.

## A. Before the first experimental call (inside the prereg)

1. **No `stop=["\n"]`.** The 2026-12-05/09 runners stopped at the first newline. That
   would truncate `poem`, `code`, `qa` and `tabular` retellings by construction — a genre
   penalty inside the factor being measured. `max_tokens` bounds the output instead.
2. **`max_tokens` calibrated per model** (prereg §5.1): 10 greedy calls, median
   `completion_tokens / output_chars`, `max_tokens = min(160, ceil(68 × ratio))`.
   Measured: Qwen2.5-1.5B ratio 0.865 → 59 tokens; SmolLM2-1.7B ratio 1.541 → 105 tokens.
3. **Submission order inside an arm was declared** (T=0.7 anchor first) so that a clock
   truncation would keep the anchor temperature complete.

## B. After the hash

1. **`m_corpus` strata reduced from 6 to 4 (T=0.7 and T=1.2 only).** In a 4-generation
   window, T=0.0 cells are frequently right-censored (`H = 500*`), so a mean that includes
   them mixes a real multiplier with the censor value. The all-strata version is retained
   as a sensitivity (`results/analysis.json` → `corpus_multiplier.sensitivity_all_strata`).
   Applied as an analysis refinement **before** any per-corpus number was interpreted.
2. **Rank-notation sensitivity scorer added at analysis time.** The frozen `keep_value`
   rank branch accepts Arabic digits only, so `第三名` is scored as loss. A supplementary
   scorer adds the Chinese-numeral notation (`rank_any_notation`), reported as a
   sensitivity (§5.6 of the report) — the primary estimate stays on the frozen matcher.
3. **Incomplete cells are excluded, not fitted.** A (model, kind, T) cell enters the fit
   only when all four generations are present; truncated cells are listed in
   `results/analysis.json` → `truncated_cells`.
4. **SmolLM2 arm is smaller than planned.** Measured decode throughput on the shared
   28-core box was **≈6-8 calls/min** for SmolLM2-1.7B against **≈22-25 calls/min** for
   Qwen2.5-1.5B (its calibrated budget is 105 tokens/call vs 59, and the tokenizer spends
   1.54 tokens per output character). Inside the wall clock the SmolLM2 arm therefore
   covers: **main grid at T=0.7 complete** (15 kinds × 8 payloads × 4 generations = 480
   calls), **W2 and W3 complete**, plus **122 incomplete T=1.2 rows** (excluded by item 3).
   The planned T=1.2, T=0.0 and W1 blocks on SmolLM2 were not achieved. The corpus
   multiplier is therefore estimated on 3 strata — (qwen, 0.7), (qwen, 1.2), (smol, 0.7) —
   not 4, and the W1 language×register sweep is a Qwen-arm result only.
5. **Runner thread count** was raised mid-arm (10 → 18 server threads, `-np` 4 → 8) after
   measuring that the first configuration used only ~6 of 14 allocated threads while the
   box had idle cores. Thread count does not change the sampling distribution (each
   request samples from the same temperature/top-p with its own RNG), but exact draws at
   T>0 differ, so pre/post-change rows are not paired duplicates — they are recognised as
   the same condition by `call_id` and never duplicated.
6. **Two lane restarts** were needed because of an ordering bug I introduced
   (`--temps` filter vs a `TEMP_PRIORITY.index` lookup raised `ValueError` and killed the
   main phase after 0 calls; the subsequent restart used a temperature-major order). No
   row was written with an error flag; failed submissions were retried by the runner and
   every ledger row carries its own `ts` and `finish_reason`.
7. **A generation-major order bug in the *first* SmolLM2 session** left 75 T=0.7 rows and
   then 122 T=1.2 rows interleaved. Those rows are valid calls (same prompt, same
   sampling, identity-guarded server) and are kept; the ordering was changed to
   temperature-major so that the anchor grid could complete.
8. **The deduplication key in the analyser is (model, call_id).** `call_id` is
   model-scoped by construction (one ledger per model) and the first analysis pass keyed
   on `call_id` alone, so the two arms overwrote each other (1,856 of 2,598 rows). Fixed
   before any result was interpreted; every number in the report comes from the corrected
   merge (2,598 rows).
9. **`value_occurrences` was recomputed comma-insensitively in the analyser.** The stored
   feature in `carriers.jsonl` counts raw substrings, so a heat written `15,236,789`
   scored zero occurrences of `15236789`. The carriers file itself is **unchanged and
   still matches the prereg hash**; only the derived feature is corrected. After the fix
   the feature is near-constant (13 kinds at 4.0, poem 3.0, code 7.0), so its
   slope-level association is a code-versus-rest contrast — reported as such.
10. **Two estimator-free outcomes were added after the hash** because the pre-registered
    one (R4 gap) failed: the cumulative value-loss area `A4 = Σ_g (1 − R_g)` and a
    paired per-kind `ΔR4` with a bootstrap CI. Both are declared in §5.2/§4.1 of the
    report; neither replaces the pre-registered check, and the formula decision follows
    the pre-registered rule (not identified).
11. **The W1 language effect was discovered in analysis, not pre-registered.** It is
    reported as an exploratory result (§6.1) with its cell table; it should be
    pre-registered in a follow-up before being treated as a confirmed effect.

