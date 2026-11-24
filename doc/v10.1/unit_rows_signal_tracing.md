# Unit-rows signal tracing — why the memetic rows show no quality benefit

Date: 2026-11-21 (v10.1, window 4 follow-up). Agent: signal-tracing
(race-sentinel successor). Evidence commits: `4a1b06b` (inference), `1646bc2`
(producer v2), `3b427bb` (formal 3-rep A/B).

**Rules honoured**: no production restart/touch, no `compile.bat`, no git
commit. All inference for this trace ran on a **private sidecar**
`llama-server-units.exe` on `127.0.0.1:8111` (pid 32592, CPU, 8 threads) with
the 8B GGUF. The live gateway `:5096` and the three production llama-servers
(`:8082/:8093/:8100`) were only observed (read-only), never restarted or
reconfigured. Artifacts: `build/tmp/unit_rows_trace/`.

---

## 0. TL;DR (the result that changes the plan)

1. **The formal 3-rep A/B never sent unit rows to any model.** The AI_RESEARCH_PROFILE
   used by the A/B launcher (`full_components`) overlays
   `main.inference.llamaUseSplitBackend=false`, and `splitWhenUnits` defaults to
   false with no `AI_SPLIT_WHEN_UNITS` in the harness. The mission path therefore
   called `llamaTextChat` -> `POST /completion`; every ON-arm log has 70-71
   `[llama] text_path=completion` lines and **zero** `[llama] causal_prefix_chars`,
   `[llama] llamacpp(split)`, `unit_soft_positions` or `context_units_used` lines.
   The ON arm is a **producer-logging ablation**, not a row-exposure test.
2. **Production is wired the same way**: `build/tmp/gateway_loop.ps1` line 33 sets
   the same `AI_RESEARCH_PROFILE=full_components`, so the live gateway also resolves
   the split backend off. In addition, the live `:8082` binary
   (`llama-server.exe` build 4753 / 733dd8df, CUDA/MSVC, 2026-11-15) contains
   `/phx/generate` but **not** the unit parser (`context_units_used` / `gnn_units`
   absent). Only `outsides/llamacpp/build-gcc/bin/llama-server-units.exe`
   (sha256 `DF2A28D49BDC64A4…`, 7,739,695 B) has the patch.
3. **The proof's 16 consumed positions were media matrix rows, not meme rows.**
   The 576×4096 artifact is a LLaVA-1.5-7B vision-tower (layer −2) + projector
   matrix (Vicuna-7B embedding basis). The producer's meme rows are 128-d A4 rows;
   `io.decomp.send128=false` and the server skips any `row.size()!=n_embd`, so
   meme rows report `context_units_used=0, context_units_skipped=16` and the text
   is byte-identical (table 3.3). The A/B only ever produced 128-d meme rows.
4. **The media rows are not noise, but they are not decodable information either.**
   Controls: real rows are a **coherent low-rank bias** (pooled pairwise cosine
   0.753, top Gram eigenvalue 73.6% of variance, participation ratio 1.76 of 16),
   and their effect is order-invariant (`perm_rows`, `perm_pos` ~= `correct`).
   At their shipped norm (~24.6) they collapse the model into a generic
   "sign / Lord / doom" prior (`P1 → " a sign of the impending doom…"`,
   `P4 → " sign of the Lord."`) and **suppress** the image class (goldfish rank
   617 -> 4988). Scaled to the model's token-embedding norm (~0.55) the same
   rows produce sane text and animal continuations (`P4 → " tiger" / " lion"`,
   goldfish rank 617 -> 250/169), but a norm-matched random control reaches
   a similar animal prior (rank 257): the direction carries an **image-gist animal
   prior**, not the exact class and not a prompt-specific fact.
5. **Ranked cause**: (1) path not taken in the A/B (and production) — the null is
   uninformative; (2) the live server cannot consume units; (3) 128-d meme rows
   are dropped by the width gate; (4) wrong model-family embedding basis + ~45x
   norm mismatch; (5) 16 near-collinear prefix positions / order-invariant bag;
   (6) tiny information content; (7) token budget (2.35%, not causal).

The pre-registered rubric result (`+0.375`, CI `[-0.083, 0.875]`, p=0.5488,
n=24) is real as a statement about **that harness**, but it cannot be attributed
to the rows. It should be reported as "no row-exposure test was performed".

---

## 1. Trace design

### 1.1 What the code actually carries (three separate streams)

| stream | producer | width | default path | reaches model? |
|---|---|---|---|---|
| `context_units` media matrix | `io::matrixArtifactRows` (LLaVA tower, f32 store) | 4096 | split `/phx/generate` prepends rows to `prompt_hidden` | yes, if split path on and patched server |
| `context_units` meme set (A4) | `meme_producer` v2 -> `memeSetToUnitQuery` | **128** | dropped unless `io.decomp.send128=true`; server skips `row.size()!=4096` | **no** |
| `context_units` text units | CCM/experience/tool feedback | text | causal text prefix / prompt | as text |

The three-stream table is deliberately small: Three rows, one fold. Each stream is expanded in the trace below.

The media matrix on disk (`runtime_store/matrices/8a161de81854a58fbd7c000b8ba89c24.f32`,
9,437,184 B) is **576 x 4096 f32**. The gateway `io.matrix.maxRows` default is 64
(`external_mixed_modal_io.cpp:103-104`), so only the first 64 rows enter the
pipeline (`matrixRows=64` in every `attachments.json`). `poolPayloadUnitRows`
(`module_overrides/llama_split_backend_client.cpp:860+`) block-mean pools 64 rows
to `io.matrix.softPositions=16` (4 rows per soft position). The server patch
(`outsides/llamacpp/examples/server/server.cpp:4434-4480`) prepends those 16
rows to the encoded text positions and increments `n_prompt_tokens`.

Stage semantics (verified in source): `llama_phx_encode` is **embedding lookup
only** (`llama.cpp:1535-1547`); `llama_phx_infer` is the full transformer body;
`llama_phx_decode` is output-norm + lm_head only. So the rows are fed as **input
embeddings**, which is the right stage for LLaVA-style image embeddings, but in
the **wrong model's embedding basis**.

### 1.2 Isolated test rig

- Binary: `outsides/llamacpp/build-gcc/bin/llama-server-units.exe`
  (sha256 `DF2A28D49BDC64A4…`, build `4753 (733dd8df)`), model
  `GGUF_models/blobs/sha256-667b…`, `--ctx-size 2048 --parallel 3 --threads 8
  --n-gpu-layers 0 -dev none`. `n_ctx_slot=682`, raw phx ctx = 2048.
- Production untouched: the sidecar is a separate process on a separate port; its
  pid is recorded in `build/tmp/unit_rows_trace/server.pid` and it is stopped at
  the end of the trace.
- Exact production prompt-size: the `w4` proof recorded
  `[io-decomp] unit_soft_positions=16 prompt_chars=2771`, and
  `[llama] pack_prompt=… causal_chars=2599`.

The isolated rig keeps the same minimal sample: Three rows, one fold. The production path still receives the full 64-row matrix.

### 1.3 Conditions (all with the same prompt, same server, same seed semantics)

| condition | rows |
|---|---|
| `base` | none |
| `correct` | first 64 rows of the exact proof matrix, block-mean pooled to 16 (the production path) |
| `random` | 16 i.i.d. Gaussian rows, **each row rescaled to the norm of the corresponding correct row** (norm-matched; not the 10x OOD rows of the old control) |
| `scrambled` | correct rows with values shuffled **inside each row** (keeps norm + empirical marginal, destroys channel/direction structure) |
| `perm_rows` | the 64 raw rows shuffled before pooling (order destroyed, multiset kept) |
| `perm_pos` | the 16 pooled rows shuffled (position order only) |
| `zeros` | 16 zero rows (pure 16-position RoPE/position shift, no content) |
| `meme128` | 16 x 128-d rows (the A4 width) -> must be skipped |

Metrics:
- exact first-token distribution: clean `POST /phx/generate {hidden, max_tokens:1}`
  (this endpoint clears the KV cache) -> `POST /phx/dec {hidden:[h0], with_logits:true}`
  (head-only, KV-independent). `KL(base||cond)` in nats, delta log-prob of the base
  argmax, its rank in the condition, top-5, entropy, first token.
- text: `POST /phx/generate {content, context_units, max_tokens:16, temperature:0}`
  -> sha256, first-diff index, LCP, Levenshtein, token Jaccard, and the cosine
  between the first generated hidden state and the base one.
- placement: same rows as prefix (`rows + H`) vs suffix (`H + rows`), prefix is
  the production layout.

Why the logit probe is clean: /phx/generate calls `llama_kv_cache_clear` before
prefill; our first attempt used /phx/enc -> /phx/infer -> /phx/dec without the
clear and reproduced the well-known stale-KV artifact (head-only dec on the wrong
last hidden gave " Paris" while generate gave " a"). The final probe reconstructs
the exact hidden the sampler used (`generated_hidden[0]`) and verifies
`argmax(logits) == sampled token` on every call (all rows in the artifact have
`argmax_matches_sample=1`).

---

## 2. The A/B routing defect (evidence)

### 2.1 Exact chain

```
build/tmp/memetic_ab_run_v2.ps1:33   $env:AI_RESEARCH_PROFILE = 'full_components'
build/tmp/memetic_ab_run_v2.ps1:39   $env:AI_LLAMACPP_BASE_URL = 'http://127.0.0.1:8082/v1'
config/research/full_components.json:21   "main": { "inference": { "llamaUseSplitBackend": false } }
main_hub_parts/112_section_before_contexthint.inc:380-399
   splitBackend = cfgOr("main.inference.llamaUseSplitBackend", true)  -> false (profile)
   splitWhenUnits = resolveConfig("main.inference.splitWhenUnits", false, "AI_SPLIT_WHEN_UNITS") -> false (not set)
   useSplitPath = false || (false && unitsPresent) = false
   -> llamaTextChat -> POST /completion
```

### 2.2 Observed in the formal arms

| ON run | `[llama] text_path=completion` | `causal_prefix_chars` | `llamacpp(split)` | `unit_soft_positions` | `context_units_used` |
|---|---|---|---|---|---|
| ON-r1 | 70 | 0 | 0 | 0 | 0 |
| ON-r2 | 70 | 0 | 0 | 0 | 0 |
| ON-r3 | 71 | 0 | 0 | 0 | 0 |
| OFF-r1 | 74 | 0 | 0 | 0 | 0 |

ON-r1 stdout has 159 `unit-rows from memeSet` lines (the arm verifier counts 160
rows-related lines), **every one `dim=128`**, with n=2-16 in ON-r1 (2-24 across
the three reps); 320 `meme producer` lines and 2,722 `[io-decomp]` lines. The
rows were produced, serialized into `context_units`, and then discarded by the
text path.

The first 5-6 prompt sizes are the same in both arms (~220-231 chars); they then
diverge because the stochastic deliverable feeds the next prompt
(`mission.temperature=0.35` base, emotion blending raises it). The two arms are
therefore two stochastic runs, not a row/no-row pair.

### 2.3 Production is the same

- `build/tmp/gateway_loop.ps1:33` sets `AI_RESEARCH_PROFILE=full_components` for
  the live gateway; the same overlay sets `llamaUseSplitBackend=false`.
- The live `:8082` binary (`build 4753 (733dd8df)`, CUDA/MSVC) contains
  `/phx/generate` but no `context_units_used`/`gnn_units` markers. Binary grep of
  every `build-*/bin/**/*.exe`: only `llama-server-units.exe` has the unit parser.
- Therefore in production the rows are doubly excluded: the gateway takes
  `/completion`, and even if it were forced to `/phx/generate`, the stock server
  would ignore `gnn_units`.

### 2.4 The proof configuration was a special case

`build/tmp/w4_units_proof_final3.ps1` sets `AI_SPLIT_WHEN_UNITS=1` and
`AI_LLAMACPP_BASE_URL=http://127.0.0.1:8102` (a full-body-logging proxy to
`:8101` patched units server). That is the only configuration in which
`context_units_used=16` was observed. It is not the A/B configuration and not
the production configuration.

---

## 3. Four-condition control results

### 3.1 Clean first-token distributions (prefix = production layout)

`KL` is nats from base; `dlogp` is the change in log-prob of the base argmax;
`rank` is that token's rank under the condition. `n_prompt` = encoded text tokens;
the condition hidden stream is `16 + n_prompt` positions.

**P1 "The capital of France is"** (base top-1 ` a` p=0.2142, ` Paris` p=0.2118;
near tie — this is why small perturbations flip the argmax):

| condition | KL | dlogp | base-argmax rank | first token | top-1 | top-1 p | entropy |
|---|---|---|---|---|---|---|---|
| `correct` | **2.5510** | -0.5841 | 1 | ` a` | ` a` | 0.1195 | 6.653 |
| `perm_rows` | 2.4873 | -0.9143 | 1 | ` a` | ` a` | 0.0859 | 7.033 |
| `perm_pos` | 2.5813 | -0.9482 | 1 | ` a` | ` a` | 0.0830 | 7.165 |
| `random` | **0.2227** | -0.3864 | 1 | ` a` | ` a` | 0.1456 | 4.740 |
| `scrambled` | 0.6959 | -1.2485 | 4 | ` Paris` | ` Paris` | 0.4174 | 3.775 |
| `zeros` | 0.3140 | -0.6099 | 2 | ` Paris` | ` Paris` | 0.3014 | 4.039 |

**P2 "Explain in one short paragraph why a watchdog needs restart backoff."**
(base top-1 ` A`, n_prompt=15):

| condition | KL | dlogp | base-argmax rank | first token | top-1 | top-1 p |
|---|---|---|---|---|---|---|
| `correct` | 1.7855 | -1.8989 | 11 | ` It` | ` It` | 0.0347 |
| `perm_rows` | 1.8202 | -2.0075 | 9 | ` It` | ` It` | 0.0255 |
| `perm_pos` | 1.7172 | -1.9583 | 8 | ` It` | ` It` | 0.0240 |
| `random` | 0.8488 | +1.3172 | 1 | ` A` | ` A` | 0.2624 |
| `scrambled` | 0.5600 | +1.0702 | 1 | ` A` | ` A` | 0.2050 |
| `zeros` | 0.3110 | -0.3121 | 2 | ` The` | ` The` | 0.0649 |

**P3 "Describe this image in one sentence."** (base top-1 ` A`, n_prompt=8):

| condition | KL | dlogp | base-argmax rank | first token | top-1 | top-1 p |
|---|---|---|---|---|---|---|
| `correct` | 1.8532 | -3.3716 | 11 | ` It` | ` It` | 0.0604 |
| `perm_rows` | 1.8097 | -3.2622 | 9 | ` It` | ` It` | 0.0575 |
| `perm_pos` | 1.7400 | -3.1963 | 9 | ` It` | ` It` | 0.0571 |
| `random` | 1.3499 | -3.0111 | 4 | ` The` | ` The` | 0.0697 |
| `scrambled` | 0.9408 | -2.4205 | 4 | ` The` | ` The` | 0.1198 |
| `zeros` | 0.3280 | +0.4176 | 1 | ` A` | ` A` | 0.4898 |

**P4 semantic probe "The animal in this image is a"** (the proof image is
tiny-imagenet `n01443537`, **goldfish**; base goldfish rank 617). This is the
decisive information test:

| condition | KL | first token | goldfish p | goldfish rank | top-1 |
|---|---|---|---|---|---|
| `base` | — | `:\n` | 1.91e-4 | 617 | `:\n` |
| `correct` | 3.8117 | ` sign` | 1.26e-5 | **4988** | ` sign` |
| `perm_rows` | 3.5504 | ` sign` | 2.94e-5 | 3389 | ` sign` |
| `perm_pos` | 3.5942 | ` sign` | 1.91e-5 | 4434 | ` sign` |
| `random` | 1.0910 | ` Red` | 4.78e-4 | 384 | ` Red` |
| `scrambled` | 0.4476 | ` tiger` | 4.93e-4 | 290 | ` tiger` |
| `zeros` | 0.1236 | `:\n` | 1.36e-4 | 768 | `:\n` |

Interpretation: the real media rows do **not** carry the image class. They
actively suppress it (rank 617 -> 4988) and force a generic "sign" continuation.
A norm-matched random control keeps a better animal prior (rank 384); the
scrambled control says "tiger". The real direction is *not* noise (its KL is
large and stable), it is a **wrong-basis coherent bias**.

### 3.2 Text divergence (hashes; `max_tokens=16`, temperature 0)

Base P1 text is byte-identical to the committed control pair:
` a city of grandeur and beauty, with iconic landmarks like the Eiffel`
sha256 `88edc32381d878db…` (first 16 hex). Base P4 text:
`:\nA) Lion\nB) Elephant\nC) Giraffe\nD)` sha256 `bca5176af2c1d585…`.

**P1 (capital):**

| condition | used/skipped | sha256 | identical | first diff | LCP | edit | token Jacc | hidden cos vs base | text |
|---|---|---|---|---|---|---|---|---|---|
| `correct` | 16/0 | `27a47cf7baa6ea94` | no | 3 | 3 | 53 | 0.136 | 0.426 | ` a sign of the impending doom.…` |
| `random` | 16/0 | `d670c7599f63b17b` | no | 11 | 11 | 46 | 0.263 | 0.909 | ` a city of beauty and romance…` |
| `perm_rows` | 16/0 | `d55082630909bcc5` | no | 3 | 3 | 54 | 0.044 | 0.454 | ` a trap!…` |
| `zeros` | 16/0 | `c01b4d70cf0b0107` | no | 1 | 1 | 55 | 0.278 | 0.911 | ` Paris, the most romantic city…` |
| `meme128` | **0/16** | `88edc32381d878db` | **yes** | — | 69 | 0 | 1.0 | 1.000 | identical to base |

**P4 (animal; goldfish image):**

| condition | used/skipped | sha256 | identical | first diff | edit | hidden cos | text |
|---|---|---|---|---|---|---|---|
| `correct` | 16/0 | `e0d78d3f0370dc71` | no | 0 | 52 | 0.388 | ` sign of the Lord.…` |
| `random` | 16/0 | `0fc264c9dadeb210` | no | 0 | 29 | 0.898 | ` Red Panda.…` |
| `perm_rows` | 16/0 | `a5286f1e1169e56a` | no | 0 | 31 | 0.404 | ` sign of the Lord…` |
| `zeros` | 16/0 | `bca5176af2c1d585` | **yes** | — | 0 | 0.980 | identical to base |
| `meme128` | **0/16** | `bca5176af2c1d585` | **yes** | — | 0 | 1.000 | identical to base |

Two independent facts:
- `meme128` (the actual meme-set width) is **byte-identical** to base with
  `context_units_used=0, context_units_skipped=16`. The width gate is exact.
- `zeros` is byte-identical to base on P4 and nearly so on P1 (`fd=1`), while the
  real rows destroy the text. So the media rows' effect is content, not the
  16-position positional shift.

### 3.3 Placement calibration (the same rows as suffix)

| P1 condition | prefix KL | suffix KL | suffix first token |
|---|---|---|---|
| `correct` | 2.551 | **6.129** | ` in` |
| `random` | 0.223 | 4.046 | `so` |
| `zeros` | 0.314 | **8.670** | `assistant` |
| `perm_rows` | 2.487 | 6.133 | ` in` |
| `perm_pos` | 2.581 | 7.646 | ` in` |

The suffix is **not** a fix: when the units are the last positions, the output
head is decoding directly from an image embedding and the text continuation
collapses (`assistant`, ` in`, `,`). It shows the model does attend to units when
they are at the causal tip (so this is not "attention cannot reach them"), but the
production prefix layout is the only one that preserves the text tip.

### 3.4 The old "rows change generation" control, audited

`build/tmp/w4_control_pair.py` used `rnd.uniform(-6,6)` per element, i.e. row
norm `sqrt(4096*12) ≈ 221.7`. The real pooled rows have norm 20.5-41.3 (mean
24.6). The committed control was therefore a **~9x larger, out-of-distribution**
perturbation, and it compared "plain vs a giant random vector", not "plain vs
the real rows". Reproducing the committed pair on the current sidecar gives the
exact committed base text ` a city of grandeur…` (sha `88edc323…`), which
validates the rig; the norm-matched random condition is much weaker (KL 0.22 vs
the old pair's dramatic change). The commit's conclusion "the rows change the
generation" is true for a 222-norm perturbation but says nothing about the real
24.6-norm rows.

---

## 4. H1 — token budget

Measured on the same tokenizer (patched server; a 2,771-char mission-shaped
prompt, the same `prompt_chars` as the w4 proof):

| quantity | value |
|---|---|
| slot context (`llama-server --ctx-size 2048 --parallel 3`) | **682** tokens/slot |
| raw phx context (`llama_n_ctx`, what the patch budget checks) | **2048** |
| 2,771-char prompt tokens | **595** |
| mission `max_tokens` default | 256 |
| rows | **16** positions |
| units + prompt + max_tokens | 867 |
| remaining in 682 slot | **-185** (does not fit) |
| remaining in 2048 phx ctx | 1181 |
| row displacement of slot | 16/682 = **2.35%** |
| row displacement of gateway text budget (682-256-64=362) | 16/362 = **4.42%** |

The rows are not the binding constraint. Two separate facts:
- The server budget accepts the proof request because it uses the raw 2048
  context, not the 682 slot.
- The gateway's own `fitPromptToTokenBudget` call reserves
  `effectiveMaxTokens + 64 + unitPositions` (`llama_split_backend_client.cpp:1146`),
  so in the split path 16 rows displace up to 16 text tokens of an already tight
  362-token budget. That is a real ~4% prompt truncation, but 4% cannot explain a
  quality null on 24 missions, and it is not the cause of the A/B (which never
  took this path at all).
- `pack_prompt` is false, so no n-gram merge changes the count.

---

## 5. H2 — representation mismatch (lead hypothesis): confirmed, with a twist

### 5.1 The rows are in the wrong model's basis

`runtime_store/matrices/8a161de8…json`:
`"source": "llava-1.5-7b vision_tower(layer=-2, drop CLS) + multi_modal_projector"`.
LLaVA-1.5-7B's projector is trained to map CLIP features into **Vicuna-7B's input
embedding space**. The serving model is **Llama-3.1-8B-Instruct**. Both are
4096-d, but the embedding bases are unrelated; the matrix was produced for a
different model family. The stage is correct (input embeddings -> `llama_phx_infer`),
the space is not.

### 5.2 The norm is ~45x too large

Measured on the sidecar's `llama_phx_encode` (which returns token embeddings):

| vector | norm |
|---|---|
| Llama-3.1-8B token embeddings (P1/P2/P3 prompts) | 0.34-0.81, mean ~0.55 |
| media matrix pooled rows (16) | 20.5-41.3, mean **24.6** |
| ratio | **~45x** |

A 45x out-of-scale input at position 0..15 is exactly the kind of perturbation
that collapses a model into a generic prior. Norm calibration is decisive:

| condition (P4 animal, base goldfish rank 617) | row norm | KL | first token | goldfish p / rank | top-1 |
|---|---|---|---|---|---|
| `correct` (shipped) | 24.6 | 3.8117 | ` sign` | 1.26e-5 / 4988 | ` sign` |
| `correct_scaled` (uniform scale to 0.55) | 0.55 | 0.2109 | ` tiger` | 5.89e-4 / 250 | ` tiger` |
| `correct_normed` (each row to 0.55) | 0.55 | 1.2911 | ` lion` | 8.54e-4 / 169 | ` lion` |
| `random_scaled` | 0.55 | 0.5124 | ` type` | 6.75e-4 / 257 | ` type` |
| `zeros` | 0 | 0.1236 | `:\n` | 1.36e-4 / 768 | `:\n` |

P1 with `correct_scaled` first-token ` Paris` (KL 0.78) instead of the collapse to
` a sign of the impending doom` (KL 2.55). So the representation mismatch has two
separable parts: **(a) wrong basis** and **(b) ~45x norm**. Fixing (b) restores
sane text and an animal prior; it does not by itself recover the exact image class.

### 5.3 The rows are a coherent low-rank bias, not 16 concepts

From the exact proof matrix (first 64 rows, pooled to 16):

| statistic | `correct` | `random` (norm-matched) |
|---|---|---|
| pairwise cosine, mean / min / max | **0.753** / 0.388 / 0.967 | 0.001 / -0.033 / 0.043 |
| cosine of each row with the mean row | **0.875** | ~0 |
| mean-vector norm | **21.3** | ~0 |
| Gram eigenvalue share, top-1 | **73.6%** | 17.1% |
| participation ratio (effective rank of 16) | **1.76** | 13.0 |

So the 16 positions are essentially **one image-gist direction plus a small
residual**. That is why `perm_pos` and `perm_rows` are indistinguishable from
`correct`: a bag of 16 near-collinear vectors has no order. The representation
is not "16 soft tokens carrying 16 memes"; it is one image-level bias repeated 16
times. This is a structural reason why downstream quality cannot move: there is
almost no per-position information to condition on.

---

## 6. H3 — attention usage

The patched server exposes `/phx/enc`, `/phx/infer`, `/phx/dec` and logits, but
**not** attention weights; llama.cpp's public API does not expose per-head
attention mass. Building an instrumented sidecar would require a kernel-level
graph dump (out of scope for this window; it would also need a rebuild of the
vendor). What can be measured without attention tensors is causal influence by
position, which is the H3 question in operational form:

- `zeros` prefix isolates the 16-position RoPE/position shift: KL 0.31 (P1),
  0.31 (P2), 0.33 (P3). This is the "the model noticed there are 16 extra
  positions" floor.
- `correct` prefix is 2.55 / 1.79 / 1.85; subtract the zeros floor ->
  **content effect ~1.5-2.2 nats** at the prefix. The model does read the prefix
  rows, so "the rows are not attended at all" is false.
- `random` prefix is 0.22 / 0.85 / 1.35; `scrambled` is 0.70 / 0.56 / 0.94.
  The content effect is specific to the **coherent direction**, not to "any 16
  rows of the same norm".
- Suffix makes the same rows much stronger (P1: 6.13 vs 2.55; zeros 8.67), but
  destroys the text continuation. This is a placement dead end, not a fix.

Conclusion for H3: the rows are attended enough to shift the first-token
distribution, but the attended payload is a low-rank, wrong-basis bias. The problem
is not "attention mass = 0"; it is "attention mass on 1.8 effective directions
of the wrong basis". A true attention-mass measurement needs a vendor rebuild with
per-layer attention capture; the placement probe is the available substitute and
is documented as such.

---

## 7. H4 — information content

### 7.1 Meme rows (128-d, A4)

From `doc/v10.1/stability_evidence/memetic_mechanism_on_r3_2026-11-21.json`
(3 ON reps, 8 missions each; 160-176 sets per rep):

| metric | value |
|---|---|
| hits per set | 2-24 (mean 6.7-7.6) |
| sum of weights | 1.0 on every artifact line |
| top-1 weight share | mean 0.36 (rep3), gate 0.20-0.50 |
| per-mission weight entropy | mean **2.232 bits**, range 0.899-4.243 |
| effective number of memes `2^H` | mean **6.45** |
| cross-mission top-1 Jaccard | 0.214; top-5 0.113 |

So the meme set carries roughly **2.2 bits per tick** (the identity of ~6
effective memes), and the per-mission entropy ranges from 0.9 to 4.2 bits. That is
a real but very small signal. The 128-d rows never reach the model (section 3.3),
so this is the size of the signal that *would* have been offered.

### 7.2 Media rows (4096-d)

Raw payload: 64 rows x 4096 f32 = 1,048,576 floats = 4 MiB of JSON per request
(the proof's payload was 269,256 B after pooling to 16). Effective rank of the
16 pooled positions = **1.76** (section 5.3); the top direction explains 73.6% of
the variance. In information terms the 16 positions are ~1-2 image-gist
directions, not 16 concepts. The exact class is not linearly readable: at the
shipped norm the goldfish is rank 4988; at the calibrated norm it is rank 250,
and a random scaled control is rank 257. The image-gist animal prior is real, but
the class identity is not recovered.

### 7.3 Effect size vs information

The formal A/B: rubric `+0.375`, sd_diff 1.245, CI `[-0.083, 0.875]`, sign
p=0.5488, n=24. With 80% power at n=24 the minimum detectable effect is
`2.8 * 1.245 / sqrt(24) ≈ 0.71` rubric points; the observed 0.375 is below it.
But the controls show the rows' effect is semantically wrong at the shipped
scale, so improving power alone would not turn this into a benefit. The
information budget: ~2.2 bits/tick of meme identity vs ~600-1200 bits of text
prompt (595 tokens at ~1-2 semantic bits/token). The rows are <0.5% of the
mission's causal information even before the width gate.

---

## 8. Ranked cause list

| # | cause | evidence | status |
|---|---|---|---|
| 1 | **A/B path not taken** (profile disables split; `splitWhenUnits` off; no `AI_SPLIT_WHEN_UNITS`) | `full_components.json:21`, 70-71 `text_path=completion` / 0 split markers per ON arm | proven; the null is uninformative |
| 2 | **Production cannot consume units** (same profile; `:8082` binary lacks the patch) | `gateway_loop.ps1:33`; binary grep; proof only on `:8101` patched | proven; fix required before any prod claim |
| 3 | **128-d meme rows dropped by the width gate** | `io.decomp.send128=false`; server `row.size()!=n_embd`; `meme128` row: used=0, skip=16, text identical | proven; the A/B's meme rows never reach the model in any config |
| 4 | **Wrong model-family embedding basis + ~45x norm** | LLaVA-1.5-7B/Vicuna projector -> Llama-3.1-8B; token-emb norm 0.55 vs row 24.6; shipped -> "sign/Lord/doom", calibrated -> "tiger/lion" | lead cause **conditional on routing** |
| 5 | **Low-rank / order-invariant 16-position bag** | pairwise cos 0.753; PR 1.76; `perm_rows`, `perm_pos` == `correct` | structural; limits per-meme conditioning |
| 6 | **Information content** | 2.2 bits/tick meme; media PR 1.76; effect 0.375 < MDE 0.71 | real but small; not the first blocker |
| 7 | **Token budget** | 16/682 = 2.35%; 4.4% of gateway text budget; phx ctx 2048 | measured; not causal |

Why this order: #1 and #2 make the observed A/B null expected and
uninterpretable; #3 means the specific representation the A/B study produced
(128-d memes) is not even the representation that reached the model in the proof
(4096-d media); #4 and #5 explain why even the media rows would not improve
quality once routed; #6 and #7 are second-order.

---

## 9. Top-3 changes to make the rows informative

### Change 1 — make the experiment a real row-exposure test (blocking prerequisite)

- Set `main.inference.splitWhenUnits=true` in the **base** config (or remove the
  `main.inference.llamaUseSplitBackend=false` key from
  `config/research/full_components.json`); add `AI_SPLIT_WHEN_UNITS=1` to the A/B
  harness explicitly.
- Point the eval at a server that has the unit patch
  (`llama-server-units.exe` or a rebuilt CUDA server with
  `phoenix_vendor_733dd8df.patch`), with the same `--ctx-size 2048 --parallel 3`.
- Assert per ON tick: `context_units_used > 0` and `context_units_skipped == 0`
  in the response/log; abort the arm otherwise. Add a "rows present but ignored"
  arm (patched gateway, stock server) as a negative control.
- Re-run the pre-registered 3x8 A/B only after those assertions pass. The current
  `3b427bb` numbers must be reported as "no row exposure", not "no benefit".

### Change 2 — calibrate scale, then learn the projection into the residency model

- Normalize every injected row to the serving model's token-embedding norm
  (~0.55 measured here) or, better, to a per-position RMS matched to the text
  hidden states. This alone removes the "sign/Lord/doom" collapse and restores
  sane text (`P4: sign -> tiger/lion`).
- For meme rows, train a 128 -> 4096 projector against Llama-3.1-8B (caption or
  next-token objective); do **not** enable `io.decomp.send128` until it exists.
  For media rows, add a 4096 -> 4096 adapter trained in the serving model's
  embedding space (a LoRA on the input embedding is also viable).
- Acceptance gate before any quality A/B: the image-class probe must beat
  `random_scaled` with a margin (goldfish rank and probability), and a held-out
  caption/next-token loss must improve. Current status: calibrated rows reach
  animal rank 169-250 but random_scaled reaches 257, so this gate is **not yet
  met**; the projector is required.

### Change 3 — change the shape and placement of the row stream

- Stop sending 16 block-mean copies of one image-gist direction. Use **K=4-8**
  positions: one gist vector plus 3-7 detail vectors, deduplicated (the measured
  PR is 1.76, so 16 positions are wasted budget and add a coherent bias).
- Place the units **after** the instruction/system head and before the task text
  (the production prefix is already before the text; keep the text tip intact),
  and reserve the positions in the gateway budget explicitly
  (`fitPromptToTokenBudget` already takes `unitPositions`, but the 682/2048
  mismatch should be resolved: either budget against 2048 or cap the phx context).
- Include `zeros`, `random_scaled` and `perm_pos` in every future A/B so a
  "coherent bias" cannot be mistaken for information again.

---

## 10. Reproduction

```
# sidecar (private; production untouched)
outsides\llamacpp\build-gcc\bin\llama-server-units.exe ^
  -m GGUF_models\blobs\sha256-667b0c1932bc6ffc593ed1d03f895bf2dc8dc6df21db3042284a6f4416b06a29 ^
  --host 127.0.0.1 --port 8111 --ctx-size 2048 --parallel 3 --threads 8 --n-gpu-layers 0 -dev none

python build\tmp\unit_rows_trace\smoke.py          # 3-condition sanity (plain/correct/zeros)
python build\tmp\unit_rows_trace\run_trace.py logit
python build\tmp\unit_rows_trace\run_trace2.py     # P4 semantic + text hashes
python build\tmp\unit_rows_trace\run_trace3.py     # P2/P3 logits + H1 token count
python build\tmp\unit_rows_trace\run_trace4.py     # norm calibration probe
```

Raw data: `build/tmp/unit_rows_trace/trace_results.json` (server metadata,
row stats, logit/text/semantic/norm tables, H1). Logs: `logit_run.log`,
`trace2.log`, `trace3.log`, `trace4.log`, `server.err.log`.
The sidecar pid is in `server.pid`; stop only that pid.

The matrix provenance JSON:
`runtime_store/matrices/8a161de81854a58fbd7c000b8ba89c24.json`
(`rows=576, dim=4096, source=llava-1.5-7b vision_tower(layer=-2) + projector`).
The proof image workspace: `build/tmp/phx_repro/runtime_store/mission_workspace/mission-3447724/`
(`units_proof3.jpg`, `n01443537` goldfish, `matrixRows=64`, `matrixKey=8a161de8…`).

---

## 11. Limitations

- The sidecar is CPU (`build-gcc`) with 8 threads; the production `:8082` is CUDA.
  Relative logit/divergence effects should transfer, absolute latencies do not.
- Prompts are short (6-15 tokens) for the clean logit probe; the 2,771-char
  budget probe was only tokenized, not generated end-to-end. The real mission
  prompt is longer and the prefix dilution could be larger, not smaller.
- Attention mass was not obtainable (no public API; no vendor rebuild this
  window). The prefix/suffix + zeros-floor design is a causal-influence proxy.
- One image (goldfish) and one matrix artifact; the "animal prior" result should
  be replicated on 3-5 images/classes before training a projector.
- The A/B's formal numbers are quoted from `3b427bb` / the formal stats JSON;
  they were not re-run (that would need a real row-exposure harness, Change 1).
- `context_units_used` counts rows after the width gate; it does not prove the
  rows were useful, only that they were prepended as positions.

---

## 12. One-line answer

The rows did not show a quality benefit because **the A/B never sent them**
(profile + `splitWhenUnits` off; stock server without the patch), and the only
rows that ever reached the model were **4096-d LLaVA/Vicuna image-gist rows at
~45x the model's embedding scale** — a coherent, order-invariant, low-rank bias
that suppresses the image class rather than adding information. The 128-d meme
rows that the A/B measured are dropped by the width gate in every configuration
tested. Fix the exposure first, then the scale/projection, then the shape.
