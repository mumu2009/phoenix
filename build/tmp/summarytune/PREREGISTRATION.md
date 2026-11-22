# PRE-REGISTRATION — summary_model configuration sweep

Frozen BEFORE any sweep arm was executed. Round date 2026-11-22 (+08:00).
Scope: `summary_model.*` of `phoenix/runtime_store`-backed frontend summary path.
Production (:5096/:5081, llama-servers) is NOT touched; everything below runs
in `build/tmp/summarytune` with isolated stores/ports.

## 0. Question

Which `summary_model` values are "right": the in-code fallbacks of the frontend
child (pretrainLines 200000, trainEpochs 4, vocabSize 32000, dModel 512,
nHeads 8, nLayers 6, dFF 2048, maxLen 2048, maxTokens 1024) or the shared-config
values (1000 / 1 / 4096 / 64 / 2 / 1 / 128 / 128 / 32)? And should the four
non-summary knobs listed by the parent doc follow config or fallback?

## 1. Frozen evaluation set

`eval_cases.json` (schema `summary_eval_set_v1`, 60 cases,
sha256 `304e382ee3151bbe779812f63b3eb133e2e1af0cc2189a4028851eca9b8a8636`),
built by `eval_builder.py` from production runtime data only, read-only:

* 36 real mission histories — `runtime_store/autonomy_state.json` `missions[]`
  (goal + deliverable, deliverable >= 200 chars).
* 12 real mission-workspace deliverables — `runtime_store/mission_workspace/*/deliverable.md`
  (400..8000 bytes, deterministic stride).
* 12 real runtime dialogue turns — `runtime_store/{need2_b1,relax178,screenbatch32,seedbudget10}_dialogue.jsonl`
  (prompt + output).

Per case, frozen fields:

* `text` — history window, <= 2000 chars, cut on a word boundary.
* `keywords` — deterministic TF-IDF top-24 keyword cloud (lowercase alphabetic
  tokens >= 3 chars, stop-word list, corpus IDF). This is the same *kind* of
  input `buildTextHint()` passes to `SummaryModel::generateSummary()`.
* `reference` — deterministic EXTRACTIVE oracle: sentence(s) of the history with
  the highest keyword coverage (earlier sentence wins ties), 1–2 sentences,
  <= 60 words. No human labels; reproducible bit-for-bit.

## 2. System under test

The exact production `SummaryModel` logic (`frontend_server.cpp:4254-4459`)
replicated in a direct harness that links the *production* translation unit
`build/tmp/visioncfg6/obj_next/transformer_main.cpp.o` (sha256 recorded), i.e.
the real `transformer::Tokenizer` / `transformer::TransformerModel` code:

1. construct params from the arm,
2. `trainAsync()` equivalent: read `robots/wikitext-103-all.txt` up to
   `pretrainLines`, split each line in half (input/target), `tokenizer.observe`,
   then for `trainEpochs` call `model->trainOnSample()` per sample,
3. `generateSummary()` equivalent per case: `tokenizer.encode(keywords, maxLen, true)`
   -> `model->generate(input, {}, maxSummaryTokens, 0, vocabSize)` ->
   `tokenizer.decode` -> cut at first `.!?` -> trim.

`maxSummaryTokens` uses the *effective* production value
`resolveConfig<int>("summary_model.maxTokens", 32)` (this is the value the code
actually passes to `generate`; `params.maxTokens` is never read at generation).
Training budget: arms are compared at the production-configured corpus budget
(`pretrainLines` x `trainEpochs`). If an arm cannot finish within 15 min of
training, it is run at the 15-min cap and the cap is reported (a config that
cannot train in budget is not a viable config).

An additional **ORACLE-KW** arm (no transformer: the fallback keyword cloud
itself, i.e. `generateSummary()` returns "") is measured as the reference floor.
That arm is what production returns today whenever the summary LLM call fails.

## 3. Sweep arms

* `FALLBACK` — all nine fallback values.
* `CONFIG` — all nine shared-config values.
* OFAT relative to CONFIG (one factor at a time):
  * `dModel512` (dModel 64 -> 512)
  * `nLayers6` (1 -> 6)
  * `vocab32000` (4096 -> 32000)
  * `maxLen2048` (128 -> 2048)
  * `maxTokens1024` (effective 32 -> 1024)
  * `nHeads8` (2 -> 8)  [supplementary]
  * `dFF2048` (128 -> 2048) [supplementary]
* `ORACLE-KW` — keyword cloud floor.

## 4. Seeds / stochasticity

`TransformerModel::generate()` in the production TU is deterministic (fixed
`std::mt19937 rng(0x79u)`), and `trainOnSample()` is a no-op returning
`1/len(target)`. The local arms are therefore deterministic; 3 repeated runs
(seed 0/1/2) are still executed to *verify* bit-identical output rather than to
average noise. Any arm whose 3 runs differ is flagged `stochastic=true` and
reported with mean +- range. Quality/latency/memory are reported per arm.

## 5. Metrics (per case, then arm mean)

Let `S` = generated summary tokens (lowercased alphanumeric words), `K` = the
frozen keyword set, `R` = reference tokens, stop-words removed.

* **Keyword coverage (KC)** = |S ∩ K| / |K|.
* **Reference overlap (RO)** = unigram F1(S, R) = 2PR/(P+R).
* **Length score (LS)** = 1.0 if 5 <= |S| <= 40 words; linear ramp to 0 at 0 or
  80 words.
* **Plausibility (PS)** = (number of S tokens that are NOT of the form
  `tok[0-9]+` and NOT single repeated characters) / |S|.
* **Hard gibberish rule**: if PS < 0.50, the case score is 0 regardless of KC/RO.
* **Case quality** `Q = 0.35*KC + 0.30*RO + 0.20*LS + 0.15*PS`.
* **Latency**: per-case wall time p50 / p95; **train latency** = seconds to
  `ready`; **memory** = process peak working set (MB) after training+inference.

## 6. Pre-registered selection rule

1. Highest arm-mean `Q`.
2. Ties within **0.010** absolute Q are broken by **lower peak RSS**.
3. Then by **lower p95 per-case latency**.
4. Then by **lower train seconds**.
5. Then in favour of the shared-config side (single-source-of-truth intended by
   the fix); this last rule is explicit so the decision is reproducible.

Final per-key recommendation: start from the winner; an OFAT value is only
adopted if it improves Q by **>= 0.01** over CONFIG with **no >25% regression**
in peak RSS or p95 latency.

## 7. Non-summary knobs (auxiliary, pre-registered criteria)

These are not measured by the summary sweep; each gets an explicit criterion:

* `context.adaptive.shortWindowMaxTokens` (2048 fallback | 4096 config): simulate
  the exact `ShortTermLlamaWindow::pushRole` trim (maxMessages 40, tokenCount via
  the same word tokenizer) over the frozen histories cut into alternating
  turns; report retained-history keyword recall and retained tokens for 2048 vs
  4096. Adopt the larger value only if it recovers >= 10% absolute recall with
  retained tokens still <= 4096 (i.e. within the configured prompt budget).
* `chat.upstreamTimeoutMs` (25000 | 360000): adopt the value that exceeds the
  measured p99 chat completion time of the live CPU llama-server (evidence from
  runtime logs / a timed direct llama-server call on a sidecar port, not
  production traffic).
* `auth.preferLocalToken` (true fallback | false config): code-path analysis.
  Adopt config (false) if JWT tokens survive process restart and local tokens do
  not; note the empty `auth.jwtSecret` as a security follow-up either way.
* `knowledge_probe.crossSessionLearnEnabled` (false | true): adopt the value
  whose failure mode is acceptable for a single-user local install; report the
  contamination/benefit evidence from the code path (`crossSessionFacts` reset).
* `frontend_server.httpLog` (false fallback | true config): adopt fallback
  (false) if the per-request logging has measurable cost or unbounded log
  growth; measure log bytes + p95 request latency on a sidecar port with each
  setting if feasible, otherwise report code-path evidence.

## 8. Artifacts

`build/tmp/summarytune/`: `eval_cases.json`, `summary_probe.cpp`,
`run_sweep.py`, `score.py`, per-arm raw JSON + logs, `sweep_results.json`,
`PREREGISTRATION.md` (this file). Final: `config/research/summary_tuned.json`,
`doc/v10.1/summary_config_autotune.md`. No production file, no git commit.
