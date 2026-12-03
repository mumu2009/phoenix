# Multi-LLM memetics panel — round 3 (v10.1, 2026-12-04)

**Status.** Pre-registered and hashed before the first scored pair
(`prereg_r3.md`, sha256 `daf2604a4f0fe7f029594c63f245ce22356b4ac21b9d0d4b9f36dbf7a381277b`),
then amended three times, each amendment hashed before the affected data were
scored: **A1** (`0aa7b0f9b529e04a688bc50a76353112ed32666a8ec49061684167a847f4fd6a`,
live arm (a) after a failed reproducibility audit), **A2**
(`88f75151ae379722ab3576ce04fa8c5e11dea96649b4b5272676a533f0b76a87`,
discard the first arm-(b) run after slot-pinned cache corruption), **A3**
(`0d95aba9a05ca22499a0169101adf3a9616ff7d02545562d0e013eb1b87e12f3`,
reduced sample because cache-on is not equivalent). No production restart
(gateway 42828, supervisor 34904 untouched), no `compile.bat`, no `git commit`.
The 8B ran on the pre-existing GPU endpoint :8082 and was never restarted; no
other model was loaded. Total session ≈ 2 h 5 min (≈50 min of scoring; the
2 h cap was exceeded by a few minutes, which is part of why the sample is
reduced under A3).

## 0. Headline

| question | answer |
|---|---|
| Does 8-shot or 16-shot in-context calibration lift the 8B above chance on 6 h survival? | **No for text-only calibration.** Arm (b) 0.520 [0.485, 0.555], arm (c) 0.495 [0.485, 0.500]. Both CIs include 0.5. |
| Does it approach the heat-history baseline? | **No.** Baseline on the same 100 pairs is **0.880**; Δ = −0.360 (b), −0.385 (c). |
| What does text-only calibration actually do? | **Collapses the answer letter.** Arm (b) answers `A` on 94.0% of rows (188/200), arm (c) on 99.5% (199/200); both have ~0.99 captured mass. Accuracy is just the base rate of label A under the balanced order design. |
| Does giving the model the baseline's three heat-history features help? | **Yes, partly.** Arm (d) reaches **0.615 [0.555, 0.675]** — above chance but still far below the 0.880 baseline (Δ -0.265 [-0.345, -0.180]). |
| What happens to the round-2 length prior? | **It disappears, but is replaced by a letter prior.** "Picks longer" falls from 0.668 (live zero-shot) to 0.479 (b) / 0.505 (c); β(`d_wlen`) falls from +0.33 to ≈ 0. |
| Does majority voting rescue the best arm? | **Not tested.** The 2 h cap was consumed by valid cache-off judging after the cache path failed; see §6. |
| Do any arms beat the baseline with a CI excluding 0? | **No.** Arm (d) is the only arm above chance, and its upper CI is still below 0.88. |

**One-sentence verdict.** In-context calibration can be measured on this 8B and
it does change behaviour — it removes the length shortcut — but the text-only
versions replace it with a near-constant `A` answer and stay at chance, while
the version that is shown the baseline's own heat features lifts the
zero-shot signal (0.44 → 0.615) yet remains significantly below the
heat-history baseline (0.88); the 8B is not made useful as a text-only judge,
and the ceiling of this calibration route is below the baseline.

## 1. Pre-registration and amendments

| artefact | sha256 (16) |
|---|---|
| `prereg_r3.md` | `daf2604a4f0fe7f0` |
| `amendment_A1.md` | `0aa7b0f9b529e04a` |
| `amendment_A2.md` | `88f75151ae379722` |
| `amendment_A3.md` | `0d95aba9a05ca224` |
| `examples_r3.json` (16 examples) | `eb88eaf10967426a` |
| `scripts/r3_prompts.py` | `d3ebbeefcd7648a9` |
| round-2 `plan.parquet` / `pairs.parquet` | `fc24ca14699c1cb0` / `3ea320e3836f514c` |

Full hashes: `artifacts/prereg_r3.sha256`, `artifacts/*.sha256`,
`artifacts/verify_prereg.py` (re-checked before scoring). The 650 pairs,
1,200-row plan and the round-2 templates are byte-identical to round 2.

**A1 (reproducibility).** The 120-row audit of frozen arm (a) agreed with the
round-2 raw on only 0.908 of rows (mean |Δmargin| 0.076), because the 8B's
temperature-0 decisions are near-ties that flip in a different session/slot.
Arm (a) was therefore re-scored live on all 200 A_OUT pairs (400 rows,
cache off); the frozen raw is retained for A_GRW and as the reproducibility
reference. Live arm (a) = **0.4625 [0.402, 0.525]** on 200 pairs.

**A2 (cache corruption).** Pinning `id_slot=0` together with
`cache_prompt=true` corrupted the server state after ~7 judgements: 248/600
rows produced `The`/`答案` with <0.3 letter mass. The first arm-(b) run is
discarded (`artifacts/discarded/`); the same row re-scored later is normal.

**A3 (reduced sample).** Even without `id_slot`, cache-on failed the 20-row
equivalence check (choice agreement 0.55, mean |Δmargin| 0.53; repeat passes
0.5 then 1.0 on the same rows). Cache-off costs 3.4 s (b), 5.3 s (c), 6.0 s (d)
per row, so the pre-registered 600 rows × three arms did not fit the 2 h cap.
The primary sample was reduced, before scoring, to the **first 100 A_OUT pairs
(`P_A000`–`P_A099`), both orders, 200 rows per arm, cache off**. No prompt,
example, label, baseline or endpoint was changed; the reduced power is stated
in §7–§8.

## 2. Execution and the 682-token constraint

| item | value |
|---|---|
| model | `llama31-8b`, Q4_K_M, GTX 1660 SUPER |
| endpoint | `127.0.0.1:8082` (pre-existing, never restarted) |
| slot context | **682 tokens** (3 slots) |
| arm a prompt | verbatim round-2 template, 107–186 chars, ~118 tokens |
| arm b/c/d prompt | compact 8/16-example prefix; 353–618 prompt tokens |
| scoring | `/apply-template` + `/completion`, `n_predict=1`, `T=0`, `n_probs=200`, `cache_prompt=false` |
| judging | 400 live arm-(a) rows + 600 reduced rows (200/arm), ≈50 min cache off |

The 682-token slot is the hard constraint of this round. A 16-example prompt in
the round-2 prose template is >1,100 tokens and is silently left-truncated
(measured: a 951-token prompt reports `tokens_evaluated=611`). The examples are
therefore compressed to one line each, `N <A title>|<B title>><answer>`. This
compression is not neutral: it is the most plausible cause of the letter prior
in §5, and it is a limitation, not a fix.

## 3. Arms and examples

All arms score the same 200 rows (100 A_OUT pairs, both orders). Arm (a) is the
live zero-shot reference; arm (b) prepends 8 labelled examples (4 answer A / 4 B;
4 survivor-longer / 4 shorter); arm (c) prepends 16 (8 base + 4 strong length
traps where the longer title is the non-survivor + 4 strong length-consistent);
arm (d) uses the same 16 text examples and adds `ln_heat`, current rank and 1 h
trend for the judged pair only. Examples are drawn from the eligible frame after
excluding every word in the 1,000-topic judging panel; all 16 have the heat
history favouring the survivor. Full table and prompt templates:
`artifacts/prereg_r3.md` §3, `scripts/r3_prompts.py`.

## 4. Accuracy

| arm | n rows (pairs) | accuracy | 95% CI | baseline (same 100 pairs) | Δ vs baseline | 95% CI | p | Holm p | κ |
|---|---|---|---|---|---|---|---|---|---|
| a live zero-shot | 200 (100) | 0.4625 | [0.402, 0.525] | 0.880 | −0.418 | — | — | — | — |
| a live, reduced 200 rows | 200 (100) | 0.440 | — | 0.880 | −0.440 | — | — | — | — |
| b 8-shot | 200 (100) | 0.520 | [0.485, 0.555] | 0.880 | −0.360 | [-0.425, -0.290] | 0.0001 | 0.0002 | +0.040 |
| c 16-shot + traps | 200 (100) | 0.495 | [0.485, 0.500] | 0.880 | −0.385 | [-0.445, -0.320] | 0.0001 | 0.0002 | −0.010 |
| d 16-shot + heat | 200 (100) | **0.615** | [0.555, 0.675] | 0.880 | -0.265 | [-0.345, -0.180] | 0.0001 | 0.0002 | +0.230 |
| baseline | 100 | **0.880** | — | — | — | — | — | — | — |

CIs are percentile cluster bootstraps over the 100 pairs (10,000 draws). `p` is
the paired bootstrap on arm − baseline; Holm is over b/c/d. The baseline is the
round-2 out-of-fold heat-history model (GroupKFold by topic), which reproduces
0.830 on the full 200 A_OUT pairs; the first 100 pairs are slightly easier for
it (0.880), so the reduced-sample gap is the honest one.

## 5. Bias: the length prior is replaced by a letter prior

| arm | picks longer | longer-wins acc | share L/S/E | β(d_wlen) | 95% CI | P(A) | captured | κ |
|---|---|---|---|---|---|---|---|---|
| a live (reduced 200 rows) | 0.668 | 0.484 | — | +0.330 | [+0.234, +0.427] (round 2) | 0.47 / 0.545 (AB/BA) | 0.998 | — |
| b 8-shot | 0.479 | 0.484 | 0.46/0.50/0.05 | +0.096 | [-0.040, +0.233] | 0.940 | 0.993 | +0.040 |
| c 16-shot | 0.505 | 0.484 | 0.48/0.47/0.05 | +0.132 | [-0.001, +0.264] | 0.995 | 0.994 | −0.010 |
| d 16-shot + heat | 0.521 | 0.484 | 0.49/0.46/0.05 | -0.004 | [-0.156, +0.147] | 0.635 | 0.951 | +0.230 |

The sharpest result of the round: the round-2 length shortcut (picks longer
0.658, longer-wins 0.425, β +0.330) is **gone** in every calibrated arm. But
the text-only arms did not replace it with content judgement — they replaced it
with a letter prior. Arm (b) is 94.0% `A` and arm (c) 99.5% `A`; under the
balanced two-order design that is exactly 0.5 accuracy, and their κ against the
labels is ≈ 0. Position consistency (same original topic chosen after the order
swap) is **0.735** for live arm (a), **0.12** for b, **0.01** for c, and
**0.43** for d; d is also first-slot biased (P(A|AB) = 0.75 vs P(A|BA) = 0.52,
first-slot rate 0.615). Arm (d) therefore uses the heat features enough to beat
chance, but not enough to read the two topics consistently. It is the only arm
with a positive, nonzero κ (+0.230).

## 6. Majority vote

Not run. The pre-registered majority-vote step required five temperature-0.7
samples per row on the best arm. After A3, the remaining budget was consumed by
valid cache-off judging; the cache path that would have made 1,000 samples
affordable was shown to be non-equivalent (§1/A3). Reporting a hurried
majority-vote number from the unreliable cache path would have been worse than
reporting none. **This is a deviation: G5 is untested, not passed.**

## 7. Gates and verdict

| gate | criterion | outcome |
|---|---|---|
| G1 beats chance | A_OUT CI lower > 0.5 | b no (0.485), c no (0.485), **d yes (0.555)** |
| G2 beats baseline | Δ > 0 and CI lower > 0, Holm p < 0.05 | **no for every arm**; all Δ are large and negative |
| G3 calibration adds over zero-shot | Δ vs live a CI lower > 0 | b no (point +0.08, CI includes 0), c no (+0.06, CI includes 0), **d yes (+0.175 [0.07, 0.28], p = 0.001)** |
| G4 length prior broken | picks longer ≤ 0.55, β upper < 0.330 | **yes for b/c/d** (but see G6) |
| G5 majority vote adds | MV − deterministic > 0 | **not tested** (budget) |
| G6 instrument usable | unparsed < 0.02, captured > 0.90 | b/c/d pass on capture (0.99), but b/c are functionally degenerate (one letter); d is the only usable calibrated arm |

**Verdict.** No arm beats the heat-history baseline; the pre-registered positive
claim is not supported. Text-only in-context calibration (8 or 16 examples,
including four length traps) does not make the 8B useful: it removes the length
prior and replaces it with a near-constant `A` answer, leaving accuracy at
chance and κ ≈ 0. Giving the model the baseline's three heat-history features
for the judged pair is the only intervention that produces signal above chance
(0.615 vs 0.44 zero-shot), but it still trails the 0.880 heat-history
baseline by -0.265; the LLM is using the features, not adding text
information over them.

**Ceiling of this route.** The best calibrated arm is (d) at 0.615
[0.555, 0.675]. Its 95% upper bound (0.675) is below the baseline point estimate
0.880; the gap is not a sample-size artefact. The oracle over the three arms
(correct if *any* arm is correct) is 0.735, i.e. even perfect arm
selection would not close the gap. The 8B's text-only ceiling on these pairs is
therefore at chance; its feature-aided ceiling is around 0.615, below the
heat-history baseline.

## 8. Limitations

1. **Reduced sample (A3).** 100 of 200 A_OUT pairs, both orders, 200 rows per
   arm. CIs are ±0.07–0.10; an effect below ~0.10 in Δ vs zero-shot is not
   detectable. The baseline gap (−0.36) is far outside this.
2. **682-token slot.** The 16-example prompt cannot carry per-example features
   or the round-2 prose format. The compact `|>` format is the likely cause of
   the letter prior; the study cannot separate "calibration" from "format".
3. **Cache path not usable.** `cache_prompt=true` is not equivalent to an
   independent forward pass on this llama.cpp build (A3); all primary data are
   cache off. This is why the sample is reduced.
4. **Majority vote untested.** G5 is not evaluated (§6).
5. **Arm (a) is live, not the frozen round-2 file.** The 120-row audit showed
   0.908 row agreement; live arm (a) is 0.4625 vs frozen 0.4825. The
   reproducibility noise is part of the measurement.
6. **Judge ≠ truth; heat ≠ exposure.** The anchor is a platform ordinal counter,
   not impressions; the baseline is not a causal model of virality.
7. **A_GRW not run in round 3.** The reduced sample is A_OUT only; the round-2
   growth endpoint (0.910 baseline) is not re-tested.
8. **One model, one host, one prompt family.** No claim about other models,
   fine-tuning, or a larger context window.

## 9. Reproduction and artefacts

```powershell
cd E:\079\v6.0Alixander\phoenix\build\tmp\multi_llm_r3_20261204
E:\Anaconda\python.exe -X utf8 scripts\verify_prereg.py
E:\Anaconda\python.exe -X utf8 scripts\r3_run.py arm_a_live   # 400 rows, cache off
E:\Anaconda\python.exe -X utf8 scripts\r3_reduced.py b c d    # 200 rows per arm, cache off
E:\Anaconda\python.exe -X utf8 scripts\r3_analysis_reduced.py # results_r3.json + tables_r3.md
```

Artifacts: `artifacts/prereg_r3.md` + `.sha256`, `amendment_A1/A2/A3.md` +
`.sha256`, `examples_r3.json`, `prereg_r3.sha256`, `raw/r3_arm_a_live.jsonl`,
`raw/r3_reduced_{b,c,d}.jsonl`, `raw/r3_arm_b.jsonl` (cache-on, **sensitivity
only**), `discarded/r3_arm_b_idslot_bug.jsonl`, `audit_arm_a.json`,
`cachecheck.json`, `results_r3.json`, `tables_r3.md`.
