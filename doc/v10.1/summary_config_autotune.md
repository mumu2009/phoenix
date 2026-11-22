# v10.1 `summary_model` configuration autotune (experimental)

Status: **sweep complete, sidecar-only, PRODUCTION NOT TOUCHED.** `config/phoenix.json`
was not edited (sha256 still
`A269BBD84AB5CF9DD7A293D0569389EE995A64709D18BC0787FFA42A3A80C72D`), the live
gateway (:5096), frontend (:5081) and llama-servers (:8082/:8093/:8100) were never
stopped or reconfigured, `compile.bat` / `compile_gtest.bat` were not run, and
there is no git commit. All work ran in `build/tmp/summarytune` with isolated
stores/config copies and ports **5123**, **5124**, **8186**.

Round date: 2026-11-22 (+08:00). Input: `doc/v10.1/vision_variant_config_fix.md`
§4 (the values that change once the frontend child loads the shared config).

> **Follow-up (2026-11-22):** the three code defects documented in §5.3 / §5.4 /
> §8.6 are now fixed and verified in an isolated sidecar (endpoint
> `/v1/chat/completions`, honest unsupported local transformer, unified
> `params.maxTokens`). See `doc/v10.1/summary_defects_fix.md`. The sweep values
> below remain the research recommendation; production was not edited or
> restarted in either round.

## 0. Answer in one table

The nine `summary_model` knobs are **inert in the production summary path** and
**cannot produce a usable summary in the local path** (see §5). The fallback
values are strictly more expensive. Therefore:

| key | fallback | shared config | recommended | why |
|---|---|---|---|---|
| `summary_model.pretrainLines` | 200000 | 1000 | **1000 (config)** | only a training-cost knob; no quality effect |
| `summary_model.trainEpochs` | 4 | 1 | **1 (config)** | same |
| `summary_model.vocabSize` | 32000 | 4096 | **4096 (config)** | +35 MB RSS, no quality effect |
| `summary_model.dModel` | 512 | 64 | **64 (config)** | +59 MB RSS, no quality effect |
| `summary_model.nHeads` | 8 | 2 | **2 (config)** | no effect at all (identical bytes) |
| `summary_model.nLayers` | 6 | 1 | **1 (config)** | no effect at all (identical bytes) |
| `summary_model.dFF` | 2048 | 128 | **128 (config)** | no effect at all (identical bytes) |
| `summary_model.maxLen` | 2048 | 128 | **128 (config)** | no effect at all (identical bytes) |
| `summary_model.maxTokens` | 1024 | 32 | **32 (config)** | effective value is 32 on both sides; see §5.3 |
| `context.adaptive.shortWindowMaxTokens` | 2048 | 4096 | **2048 (fallback)** | no benefit on 128 real sessions; halves worst-case prefill |
| `chat.upstreamTimeoutMs` | 25000 | 360000 | **360000 (config)** | 25 s clips measured 44 s / 273 s completions |
| `auth.preferLocalToken` | true (Win) | false | **true (fallback) today; false (config) once `auth.jwtSecret` is set** | local tokens are memory-only; JWT with the current empty/default secret is forgeable |
| `knowledge_probe.crossSessionLearnEnabled` | false | true | **true (config)** | scope-filtered cross-session memory; intended feature |
| `frontend_server.httpLog` | false | true | **false (fallback)** | per-request stdout logging; 105 MB log already exists |

**Do not enable the local transformer path** (`summary_model.useTinyllama=false`):
it emits a constant random-token string for every input (§5.1). Keep
`useTinyllama=true`. The production summary today is the **keyword-cloud
fallback** because the TinyLlama call is structurally broken (§5.4). Recommended
values are in `config/research/summary_tuned.json` (research overlay; production
config untouched).

## 1. Pre-registered protocol (frozen before the sweep)

`build/tmp/summarytune/PREREGISTRATION.md` (sha256
`37984F9A7536491953FB7EE544C6828E0D23F1ADB9F2B227FE67EFA0CCBECBD5`, written
11:25:08; first sweep run 11:26:14) was written before any arm ran. It fixes:
the evaluation set, input/reference construction, arms, seeds, the scoring
rubric, and the selection rule. Summary:

* **Quality per case**: `Q = 0.35*keyword_coverage + 0.30*reference_F1 +
  0.20*length_score + 0.15*plausibility`; a hard gibberish rule zeroes the case
  when < 50 % of output tokens are natural words (i.e. not `tokNNN`).
* **Arm metrics**: mean Q (+ per-source), per-case latency p50/p95, training
  seconds, process peak working set, parameter count.
* **Selection**: highest Q; ties within 0.010 → lower peak RSS → lower p95 →
  lower train seconds → config side. OFAT value adopted only if Q improves by
  ≥ 0.01 with no > 25 % memory/latency regression.
* **Seeds**: the production `TransformerModel::generate()` reseeds a fixed
  `std::mt19937(0x79u)` per call and `trainOnSample()` is a no-op, so the local
  arms are deterministic; 3 repeats per arm were run to *verify* bit-identity,
  not to average noise.

## 2. Frozen evaluation set (60 real histories)

`build/tmp/summarytune/eval_cases.json`, schema `summary_eval_set_v1`,
sha256 `304e382ee3151bbe779812f63b3eb133e2e1af0cc2189a4028851eca9b8a8636`.

| source | cases | origin (all read-only from `phoenix/runtime_store`) |
|---|---|---|
| real mission histories | 36 | `autonomy_state.json` → `missions[]`: goal + deliverable ≥ 200 chars |
| mission-workspace deliverables | 12 | `mission_workspace/*/deliverable.md` (400–8000 B, deterministic stride) |
| real runtime dialogue turns | 12 | `{need2_b1,relax178,screenbatch32,seedbudget10}_dialogue.jsonl` prompt+output |

Per case, frozen:
* `text` — history window ≤ 2000 chars, cut on a word boundary;
* `keywords` — deterministic TF-IDF top-24 keyword cloud (the same kind of input
  `buildTextHint()` hands to `SummaryModel::generateSummary()`);
* `reference` — deterministic **extractive** oracle: the history sentence(s) with
  the highest keyword coverage (1–2 sentences, ≤ 60 words). No human labels.

Builder: `build/tmp/summarytune/eval_builder.py`.

## 3. System under test and its validation

Direct harness `build/tmp/summarytune/summary_probe.cpp` reproduces
`frontend_server.cpp`'s `SummaryModel` exactly (constructor `:4272`,
`trainAsync` `:4353`, `generateSummary` `:4438`) and links the **production
translation unit** `build/tmp/visioncfg6/obj_next/transformer_main.cpp.o`
(sha256 `C7A12E76274C90835492C71226B2F897E2464BC6E785A1E0F98ADD2C44CE3017`,
the object used by the fixed sidecar binary). One process per run; own
checkpoint dir; wikitext `robots/wikitext-103-all.txt`.

**Harness == production, byte for byte.** The fixed sidecar frontend
(`build/tmp/visioncfg6/phoenix_visioncfg6.exe`, sha256
`151B01F9A91480DBFB74699A9C439AC5FAC51F93B366CEFE23B9CD1B2492F17C`) was run in
an isolated project root with a config copy setting `summary_model.useTinyllama=false`
and the CONFIG values (`build/tmp/summarytune/iso`, port 5123). Driven through
the real route `POST /context/hint {mode:"rnn"}`, the hint's summary line was

```
[Long-term memory summary|rnn]: [rnn] tok459 tok3241 tok866 ... tok562   (245 chars)
```

— **identical to the harness CONFIG output** (the harness emits the same 245-char
string for all 60 cases; the frontend probe covered 4 of them, and the string
equality was checked exactly: `frontend_validation.json`). The config copy was
demonstrably read: the isolated run wrote `iso/runtime_store/summary_model.json`
whose params are exactly the CONFIG values (dModel 64, nLayers 1, maxLen 128,
maxTokens 32, vocabSize 4096), and `sidecar_sumval_iso.stdout.log` records
`[summary] starting async pretraining … pretrain samples: 1000 … model ready`.
The harness feeds the frozen TF-IDF keyword string, while the production pipeline
derives its keyword string from the RNN hidden state over the embedding
vocabulary; the local-mode probe exercised the real pipeline and still produced
the same constant output, so the input difference cannot change the local-path
conclusion.

## 4. Sweep results (11 arms × 3 repeats; all deterministic)

Every local arm: 0 quality. The only non-zero arm is the keyword-cloud floor.

| arm | Q | KC | RO | PS | p50 ms | p95 ms | train s | peak MB | params |
|---|---|---|---|---|---|---|---|---|---|
| FALLBACK (all 9 fallback values) | 0.0000 | 0.000 | 0.000 | 0.000 | 0.1288 | 0.1534 | 10.12 | 615.3 | 71,565,312 |
| FALLBACK_EFF (fallback + effective maxTokens 32) | 0.0000 | 0.000 | 0.000 | 0.000 | 0.0112 | 0.0148 | 9.81 | 615.2 | 71,565,312 |
| **CONFIG (all 9 config values)** | 0.0000 | 0.000 | 0.000 | 0.000 | **0.0102** | **0.0113** | **0.02** | **12.5** | 598,016 |
| dModel512 | 0.0000 | 0.000 | 0.000 | 0.000 | 0.0107 | 0.0130 | 0.02 | 71.4 | 6,619,136 |
| nLayers6 | 0.0000 | 0.000 | 0.000 | 0.000 | 0.0124 | 0.0139 | 0.02 | 12.5 | 925,696 |
| vocab32000 | 0.0000 | 0.000 | 0.000 | 0.000 | 0.0102 | 0.0136 | 0.02 | 46.9 | 4,169,728 |
| maxLen2048 | 0.0000 | 0.000 | 0.000 | 0.000 | 0.0107 | 0.0247 | 0.02 | 13.0 | 720,896 |
| maxTokens1024 | 0.0000 | 0.000 | 0.000 | 0.000 | 0.1309 | 0.1464 | 0.02 | 13.5 | 598,016 |
| nHeads8 | 0.0000 | 0.000 | 0.000 | 0.000 | 0.0102 | 0.0113 | 0.02 | 12.5 | 598,016 |
| dFF2048 | 0.0000 | 0.000 | 0.000 | 0.000 | 0.0106 | 0.0168 | 0.02 | 12.5 | 1,089,536 |
| ORACLE-KW (keyword cloud, no transformer) | **0.8570** | 1.000 | 0.523 | 1.000 | 0.0002 | 0.0005 | 0.00 | 5.5 | 0 |

Per-source Q is 0.000 for every local arm (mission 0, workspace 0, dialogue 0);
ORACLE-KW is 0.857 / 0.857 / 0.858. `stochastic=false` for all arms; the three
repeats produced byte-identical output. Raw: `runs/*.json`, aggregated
`sweep_results.json`, table printer `print_table.py`. `FALLBACK_EFF` was added
after the pre-registered arms as a supplementary bridge (all fallback values
with the *effective* pre-fix maxTokens 32) to measure the real pre-fix cost; it
is excluded from the selection rule.

Caveat on the ORACLE-KW row: its keyword coverage is 1.000 **by construction**
(the output *is* the frozen keyword set), so 0.857 is the rubric-consistent
score of the fallback given that input, not an independent quality estimate; the
independent parts are reference F1 0.523 and plausibility/length 1.0.

### 4.1 Decision by the pre-registered rule

All nine pre-registered local arms (plus the supplementary FALLBACK_EFF) tie at
Q = 0.0000, so the tie-breakers decide:

1. peak RSS: CONFIG/nHeads8/dFF2048 12.5 MB < maxLen 13.0 < maxTokens 13.5 <
   vocab 46.9 < dModel 71.4 < FALLBACK 615.2;
2. p95: CONFIG = 0.0113 ms (best; nHeads8 ties, then train time breaks it);
3. train: CONFIG 0.016 s.

→ **CONFIG wins among the local arms** — identical (zero) quality at 1/49 of the
fallback memory (12.5 vs 615.3 MB), 1/600 of the fallback training time, and
1/13 of the maxTokens=1024 latency. OFAT arms improve Q by 0.000 < 0.01, so no
OFAT value is adopted. ORACLE-KW is not a configuration, it is the behaviour the
production path actually exhibits (§5.4), scored on the same frozen keyword
input.

## 5. Findings (why the table looks like this)

### 5.1 The local transformer is a stub, not a model

In the production TU, `transformer::TransformerModel::generate()`
(`transformer_main.cpp:95144`) ignores the input and the model; it returns
`maxTokens` random ids from a fixed-seed `std::mt19937(0x79u)`.
`trainOnSample()` (`:95157`) is a no-op returning `1/len(target)`. The tokenizer
is a hash splitter whose `decode()` (`:95076`) prints `tok<id>`. The embedded
Python implementation behind `TransformerService` is **not** used by
`SummaryModel`, which instantiates `TransformerModel` directly. Consequence,
confirmed end-to-end: **for every case, every local arm emits the same constant
string** `tok459 tok3241 …` (245 chars at maxTokens 32). Distinct summaries per
arm = 1. Keyword coverage 0, reference F1 0, plausibility 0 → Q 0.

Architecture knobs therefore cannot matter. Five of the seven OFAT arms produced
**byte-identical** output to CONFIG (`dModel512`, `nLayers6`, `maxLen2048`,
`nHeads8`, `dFF2048`, plus CONFIG itself); `vocab32000` changes only the id range
(`tok<large>` strings, 275 chars), still zero quality; `maxTokens1024` only
lengthens the same constant sequence (7,901 chars; p95 0.146 ms vs 0.011 ms).

### 5.2 The fallback values are strictly worse; nothing is gained

`FALLBACK` allocates a 71.6 M-parameter model (`vocab 32000 × dModel 512`
embeddings + 12 layers), reads 200,000 wikitext lines and runs 4 epochs, peaking
at **615.3 MB** and **10.1 s** of startup, to emit the same zero-quality
gibberish. The effective pre-fix child behavior (`FALLBACK_EFF`, maxTokens 32)
is 9.8 s / 615.2 MB for the same result. The config values are the correct
fallback if the local path is ever used.

### 5.3 `summary_model.maxTokens` is dead for generation

`SummaryModel` passes `maxSummaryTokens` (from `resolveConfig("summary_model.maxTokens", 32)`)
to `generate()` (`frontend_server.cpp:4449`); `params.maxTokens` is assigned but
never read. Both the pre-fix fallback and the config resolve to **32**, so the
doc's "1024 | 32" row is a parameter difference with **no behavioural effect**.
We tested 1024 as an *effective* value only to characterise the knob (it is
13× slower and produces a longer junk string). Any future wiring must pass
`params.maxTokens` explicitly.

### 5.4 In production the summary is the keyword cloud, because the LLM call is broken

With `useTinyllama=true` (the production value), `generateSummaryFromTinyllama()`
(`frontend_server.cpp:4462`) POSTs to **`/api/chat`** (`:4485`). The configured
endpoint (`tinyllama.baseUrl = http://127.0.0.1:8086`) is not listening right
now; and even when a stock `llama-server` is listening, that route does not
exist: both shipped binaries contain `/v1/chat/completions` but no `/api/chat`.
A private TinyLlama `llama-server` was started on **:8186** (sidecar, own log):

```
POST /api/chat             -> 404
POST /v1/chat/completions  -> 200  ("…mission pressure risk is a risk that arises…")
```

Running the fixed frontend in isolated production mode (`iso2`, port 5124,
`useTinyllama=true`, `tinyllama.baseUrl=127.0.0.1:8186`) produced a keyword-cloud
hint, not a sentence:

```
[Long-term memory summary|rnn]: [rnn] bodyguard chad fur kat draven … (keyword cloud)
```

The sidecar log recorded the `POST /api/chat … 404`. The probe log confirms
`[summary] using tinyllama backend at http://127.0.0.1:8186`. So today the 9
`summary_model` knobs have **no observable effect in production**: the summary
is the keyword cloud (the ORACLE-KW arm scores 0.857 on the frozen keyword
input, with zero model latency). That is why the recommendation is "keep config
values + keep `useTinyllama=true` + fix the call site" rather than "pick a
bigger model".

## 6. Non-summary knobs (pre-registered criteria)

### 6.1 `context.adaptive.shortWindowMaxTokens` → **2048 (fallback)**

Replay of **128 real multi-turn sessions** (reconstructed from the same runtime
dialogue corpora: 377 rounds, each round = user + assistant) through the exact
`ShortTermLlamaWindow::pushRole` trim (`frontend_server.cpp:1557-1579`:
max 40 messages, token budget): session size max **983** tokens, median **324**.
Neither 2048 nor 4096 ever binds — 0 sessions truncated, first-fact recall 1.000
for both (`shortwindow_results.json`). 4096 gives **no measured recall gain** and
can double the worst-case prefill (2048 extra tokens ≈ 113 s at the measured
18.08 prompt-eval tok/s). Per the pre-registered rule (adopt larger only for
≥ 10 % gain), keep 2048.

### 6.2 `chat.upstreamTimeoutMs` → **360000 (config)**

Production llama-server timing evidence (`runtime_store/llama_8082_pressure.err.log`):
512-token generation took **203.4 s** (`eval time … 2.52 tok/s`), total request
**273.2 s**; a smaller request in `logs/llama_8082.err.log` took **44.3 s**
(80 generated tokens after 506-token prefill). The frontend's 25 s fallback
would clip both; 360 s covers the observed 273 s worst case with margin.

### 6.3 `auth.preferLocalToken` → **true (fallback) today; false (config) after `auth.jwtSecret` is set**

`issueLocalAuthToken()` (`frontend_server.cpp:336`) stores tokens in an
in-process `gLocalAuthSessions` map; `parseLocalAuthToken()` (`:345`) only accepts
tokens in that map, so a forged `local-…` string is rejected. A restart
invalidates every local token (re-login required) — that is the convenience
cost.

`preferLocalToken=false` issues stateless JWTs (`:4818-4838`), which survive
restarts **only if the signing secret is strong**. `auth.jwtSecret` is empty in
`config/phoenix.json`; the child falls back to the hard-coded
`"dev-secret-change-me"` (`frontend_server.cpp:977, 4787`), and the parent only
exports `JWT_SECRET` when the resolved secret is non-empty
(`main_hub_parts/002_...inc:505-521`). With an empty/default secret anyone can
mint an admin JWT. So: keep the fallback **true** for this deployment today, and
switch to the config **false** once `auth.jwtSecret` is set to a strong non-empty
value. The research overlay ships `true` for that reason; see its `_meta.prerequisites`.

### 6.4 `knowledge_probe.crossSessionLearnEnabled` → **true (config)**

On session reset the frontend archives up to 5 user facts, asynchronously probes
the base LLM for "unknown" ones, and stores them as episodic memory **under the
session's scope key** (`frontend_server.cpp:3960-4022`); retrieval filters by the
same scope, so there is no cross-user leakage. In this single-user install the
feature is the intended long-term memory; false would silently drop it. Cost is
one background probe thread per reset.

### 6.5 `frontend_server.httpLog` → **false (fallback)**

`frontendHttpLog` gates per-request stdout logging on the chat proxy path
(`frontend_server.cpp:4966, 5056-5465`): dispatch path, in-flight counters,
elapsed upstream time, timeout branches. It has no functional effect, but writes
several lines per chat; the deployment already carries a 105 MB
`proxy_prompt.log` plus rotated 54 MB/540 MB debug logs. Keep it false in
production; enable only for debugging.

## 7. Deliverables

* `config/research/summary_tuned.json` — research-profile overlay with the
  recommended values (deep-merged over `config/phoenix.json` only when
  `research.profile=summary_tuned` / `AI_RESEARCH_PROFILE=summary_tuned`).
  Production `config/phoenix.json` untouched (hash above).
* `doc/v10.1/summary_config_autotune.md` — this document.

Evidence (all under `build/tmp/summarytune/`):
`PREREGISTRATION.md`, `eval_cases.json` (+hash), `eval_builder.py`,
`summary_probe.cpp/.exe`, `arms/*.json`, `runs/*.json` (33 runs),
`sweep_raw.json`, `sweep_results.json`, `score.py`, `print_table.py`,
`frontend_validation.json` (local mode, exact match), `frontend_validation_iso2.json`
(production mode), `iso/runtime_store/summary_model.json` (CONFIG params written
by the local-mode run), `sidecar_sumval_iso.stdout.log` (local-mode training log),
`sidecar_sumval_iso2.stdout.log` (production-mode summary log), `tinysrv.err.log`
(404 evidence), `shortwindow_results.json`, `shortwindow_sim.py`, isolated roots
`iso/`, `iso2/`.

## 8. Honest limits

1. The local transformer path is effectively dead code in the current
   production configuration; the sweep characterises it precisely (zero quality,
   cost differences) but cannot rank architectures on quality because none of
   them computes anything. If the local model is ever implemented/wired to the
   embedded Python engine, this sweep must be re-run.
2. Production-mode evidence is from an isolated sidecar with the same binary and
   a private TinyLlama server, not from live :5081 traffic (deliberately not
   touched). The `/api/chat` 404 is a route fact of the shipped llama-server
   binaries, not a transient failure.
3. The scoring rubric is lexical (keyword coverage, reference F1, length,
   plausibility); it rewards extractive overlap, which is the right proxy for
   "does the summary contain the conversation's key terms" but is not a human
   preference judgement.
4. Seeded local arms are deterministic (verified 3×); no variance estimate is
   meaningful for them.
5. `chat.upstreamTimeoutMs` evidence comes from dated production llama-server
   logs (2026-10-03 / 2026-10-21), not a fresh load test against the live server.
6. No source fix was made in this round; the three defects surfaced here were
   fixed in the follow-up round (`doc/v10.1/summary_defects_fix.md`): the
   `/api/chat` call site now targets `/v1/chat/completions` with OpenAI payload/
   response parsing and loud status logging, `TransformerModel::generate/
   trainOnSample` now fail loud with an explicit empty/zero result instead of
   fabricating `tokNNN` text, and `params.maxTokens` is now the single
   generation-budget knob (`maxSummaryTokens` removed).
