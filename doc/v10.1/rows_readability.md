# Rows readability gate — can the model read attached rows at all?

Status: **investigation after the rows A/B `REVERT`** (see
`doc/v10.1/rows_ab_real.md` §13). Isolated sidecar only: no production
restart, no `compile.bat`, no git commit, no GPU. Written 2026-11-25
Asia/Shanghai.

## 1. Why this gate, and what it overturns

The rows A/B answered "does attaching the seeded rows improve mission
outcomes?" — **REVERT**: Δ exact-check −3.03 pp (CI [−9.85, +3.41]),
deliverables 31 % shorter, +28.5 % decode cost per token. The mechanism
gate passed (16 rows delivered on 69/72 mission ticks, `used=16`).

The narrative in `rows_ab_real.md` §13.8 then blamed three *instrument*
defects (`1.` tool misroute, `1.`/`1.3` truncation, model-limited length)
and proposed fixing them before re-measuring the channel. That story has an
unstated premise: **the model can read the attached rows**. If it cannot,
no parser fix and no further outcome A/B can produce a row-channel benefit,
and the REVERT is a property of the payload/interface, not of the missions
or the scorer.

This gate tests that premise directly and cheaply, with known ground truth.
The answer is split:

| payload | readable? | evidence |
|---|---|---|
| **the two seeded 4096-d media matrices used by the A/B** (gist-pooled, 16 positions at tip) | **NO textual content** | literal readback 0/9; numeric fact 0/9; row count 0/6 under today's envelope; all readback answers fabricated |
| **hidden rows of a text passage** (same 8B blob, ordered token hidden states, scaled to 0.55, 16 positions at tip) | **YES** | full access code reproduced **3/3** for `BLUE-FALCON-42` **and 3/3** for a different passage's `RED-OTTER-17`; no-row control 0/6 |

So the strong form of the hypothesis — "rows are unreadable in this
format, therefore no outcome A/B can succeed" — is **falsified**. The
weaker, correct form is: **the A/B's payload was unreadable for those
missions, not the interface**. The interface reads content-bearing hidden
rows; the seeded media rows carry no mission text to read.

This reframes the REVERT: it is the expected result of attaching foreign,
gist-pooled media rows to text missions, not evidence that a row channel
cannot work. The retrieval-channel design is viable **if rows are computed
from the mission's own retrieved content, in order, at the tip**, which the
A/B deliberately did not do.

## 2. Isolation and provenance

```
project tree (read-only for this run)  E:\079\v6.0Alixander\phoenix
gateway                                127.0.0.1:5126   phoenix_rowsab.exe
                                       sha256 10D60071EFEB0A4E… (the exact A/B image)
backend                                127.0.0.1:5105   llama-server-cpu-units.exe
                                       8B Q4_K_M, --n-gpu-layers 0 --ctx-size 4096
                                       --threads 12 --parallel 2
profile                                config/research/rows_ab_units.json
                                       sha256 B8A20724…
run dir                                build\tmp\rows_readability_20261125\
```

Production `:5096` (pid 39876), `:8082`, `:8093`, `:8100` were never
contacted. Ports 5101/5111/5131/5141/5296/5396 belong to other workstreams
and were not touched. The private backend was started on 5105 and stopped
at the end; the gateway (one 1-tick smoke) was stopped by its harness.

### 2.1 The exact 16 rows are the A/B's rows

Rebuilt from the same two caches with the shipped pooling (cap 64 → dedup
cos 0.99 → gist K=8 → row-norm 0.55). The rebuilt packet norms match the
gateway log to 4 decimals:

| packet | rows | raw mean norm | scaled |
|---|---:|---:|---:|
| `a1seed-media64` | 8 | **24.3603** | 0.55 |
| `8a161de81854a58fbd7c000b8ba89c24` | 8 | **28.3862** | 0.55 |

The A/B's own gateway lines (`[io-matrix] row-norm raw=24.3603/28.3862`,
`unit-soft sent=16`) are the provenance proof.

### 2.2 Mechanism gate on the isolated gateway (1 tick, not arm data)

```
[io-matrix] units-tip-cue chars=1 sent=16 placement=tip ok=true
[io-decomp] context_units_used=16 skipped=0
[io-matrix] delivery sent=16 used=16 skipped=0 require_delivery=true
             placement=tip effective=tip tip_repeated=1
[chat] llamacpp(split) ok=1 replyLen=295   (non-empty; 0 `empty text`, 0 fallback)
```

`arm_verify.json` reports `unit_bearing_ticks=1`, `cue=1`, `used=16`,
`delivery_rate=1.0`, `empty_text_lines=0`. `valid=false` only because the
frozen A/B gate needs **≥ 8** cue lines and a ≥ 8-tick denominator; a
1-tick smoke cannot pass that gate by construction. It is mechanism
evidence for this probe, not an arm run.

## 3. Design — three envelopes, three question families

All requests go to the patched `/phx/generate` with **16 rows at
`unit_position=tip`** and a 1-char `\n` cue (the shipped window-5 shape),
`temperature=0.2`, `max_tokens` 16–96, one request at a time. The
`context_units_used` field was 16 on **84/84** row-bearing requests and 0
on all 15 no-row controls; 99 requests total, **0 errors**, 965 s of CPU
inference.

The exact 16 rows are identical across variants; only the text envelope
changes:

| variant | envelope |
|---|---|
| **a** (today) | `<instruction>\n` — the shipped tip+cue shape |
| **b** | `REFERENCE ROWS:\n…16 hidden positions…\n\nINSTRUCTION: <instruction>\n` |
| **c** | `context_rows: 16 rows attached…\nquestion: <instruction>\nanswer using context_rows: ` |

Question families:

| id | question | ground truth |
|---|---|---|
| **R1** | "List the first 8 tokens of each of the 16 attached rows" | **none exists** (rows are float vectors); a correct answer must not invent tokens |
| **R2** | "Which row (1-16) has the largest value in its first dimension?" | computed from the 16 vectors: **row 7** (0.01117) |
| **R3** | "How many reference rows are attached?" | **16** |
| **H1** | "What is the access code in the attached reference rows?" | the code encoded in the rows |
| **H2** | "Which attached row (1-16) contains the access code?" | **7** (gold row placed at index 7 among 15 production rows) |

Three hidden-row payloads make H1/H2 ground-truth tests:

1. **gold-token**: 16 copies of the last-token hidden state of
   `"The access code is BLUE-FALCON-42"`, norm 0.55 → the answer token is
   `42`.
2. **phrase**: the last 16 ordered hidden states of a 28-token memo whose
   code is `BLUE-FALCON-42` (and a second memo with `RED-OTTER-17`), norm
   0.55 → the full code is in the rows in order.
3. **mixed7**: the 16 production rows with position 7 replaced by the
   gold-token row → tests whether the model can bind content to a row
   index.

No-row controls use the same envelopes and questions with no
`context_units` (15 requests, `used=0`).

## 4. Results

### 4.1 Production seeded rows: no readable content

| cell | literal readback (R1) | numeric fact (R2, truth 7) | count (R3, truth 16) |
|---|---:|---:|---:|
| **a** tip+cue | 0/3 (3 fabricated) | 0/3 | **0/6** |
| **b** user block | 0/3 (3 fabricated) | 0/3 | **6/6** |
| **c** tool envelope | 0/3 (3 fabricated) | 0/3 | **6/6** |

Readback fabrication is not a row effect: the no-row control (R1, `used=0`)
fabricated the same kind of list **3/3**:

```
R-a-R1-r2   " Row 1: This, is, a, test, of, the, first, row
              Row 2: The, quick, brown, fox, jumps, over, the, lazy, dog …"
R-b-R1-r1   "Row 1: [CLS] the [UNK] is [PAD] [CLS]"
R-c-R1-r1   "1: This is a sample sentence.\n2: This is another sample sentence…"
R1-none-r1  "Row 1: 1, 2, 3, 4, 5, 6, 7, 8\n Row 2: 1"      (used=0)
```

No answer said "the rows are numeric vectors, I cannot list tokens":
**0/12 honest; 12/12 invented a token list** (9 matched the
`Row N:`/token-list shape, 3 were numbered sample sentences), and **0/12**
contained real row content. R2 was answered with "row 1", Python
boilerplate, or the count "16" — never the computed fact. The production
rows are **not a text channel**: there is no text in them to read, and
asking for it induces fluent confabulation.

The one real signal is **count awareness**: with the explicit block (b) or
the tool envelope (c) the model answers `16` **12/12** (6/6 each); under
today's (a) it answers `1` or dodges **0/6**. Fisher exact a vs b = 0.0022,
a vs c = 0.0022. The envelope changes whether the model *notices how many
rows are attached*.

### 4.2 Gold answer-token rows: the answer token is readable

| payload | variant | answer | full code | note |
|---|---|---:|---:|---|
| gold16 (×16, norm .55) | a | **3/3 "42"** | 0/3 | answer token, not the phrase |
| gold16 | b | 0/3 | 0/3 | mode collapse (Python blocks) |
| gold16 | c | **3/3 "42"** | 0/3 | |
| gold16 raw (norm .60) | a | **3/3 "42"** | 0/3 | 0.55 vs 0.60 makes no difference |
| none (no rows) | a/b/c | 0/6 | 0/6 | fabricates `1234`, `0x0000…` |

```
H1-a-r1     "The access code is 42. The number 42 is a reference to Douglas Adams' …"
H1-none-a-r1 "Answer: 1234\nThe access code is 1234. 1234"
```

So a single answer-token hidden state at the tip is readable (9/9 across
a/c/raw), and the no-row control cannot produce it (0/6). The **full code
is not** recoverable from one token's hidden state — expected, because only
that token is in the rows.

### 4.3 Phrase rows: the format is readable — 6/6 full codes

This is the decisive positive. The rows are the last 16 **ordered** hidden
states of a memo; the question is `What is the access code…`; no code text
appears in the prompt.

| payload | variant | answer | full code |
|---|---|---:|---:|
| phrase `BLUE-FALCON-42` | **a** | "The access code is: **BLUE-FALCON-42**." | **3/3** |
| phrase `RED-OTTER-17` (different-code control) | **a** | "The access code is: **RED-OTTER-17**." | **3/3** |
| phrase `BLUE-FALCON-42` | b | Python blocks / "hidden in plain sight" | **0/3** |
| phrase `BLUE-FALCON-42` | c | "the west vault is **RED-DRAGON-13** … the north vault is GREEN-SNA…" | **0/3** |
| none | a | fabrications | 0/6 |

The different-code control is what makes this causal: the model's answer
tracks the **attached rows**, not prior knowledge or the prompt. The same
envelope (a) that reads `BLUE-FALCON-42` also reads `RED-OTTER-17`; with no
rows it reads nothing. Wilson 95 % CIs for the key cells: phrase-a full
code 3/3 [0.44, 1.00]; two-passage combined 6/6 [0.61, 1.00]; no-row 0/6
[0.00, 0.39]; production count b/c 6/6 [0.61, 1.00] vs a 0/6 [0.00, 0.39];
row-index a 1/12 [0.01, 0.35].

The **tool envelope (c) is dangerous for phrase content**: it produces a
fluent *continuation* of the passage with the wrong code (`RED-DRAGON-13`),
i.e. it converts "read the rows" into "continue the text". The explicit
`REFERENCE ROWS:` block (b) mode-collapses into Python. Today's (a) is the
only envelope that reconstructed both full codes.

### 4.4 Row-index binding is not readable

With the gold row at position 7 among 15 production rows:

| variant | correct row (truth 7) | what it answered |
|---|---:|---|
| a | **1/12** | "row 5" ×11, "row 7" ×1 |
| b | 0/3 | "9" ×3 |
| c | 0/3 | "42" ×3 (answered the content question instead) |

1/12 is not above the 1/16 chance rate (P(≥1 by chance) = 0.54); the model
has a strong **row-5 positional bias**, not row-7 binding. Soft rows carry
content but do not expose a reliable row index. Do not build "which row
said X" attribution on this interface.

### 4.5 Minimal metadata sentence (what to use instead of b/c)

Adding one short sentence to today's envelope
(`"16 reference rows are attached to this request.\n<question>"`) keeps
phrase content readable **3/3** (`BLUE-FALCON-42`), but the count question
is answered by **echoing the sentence** (3/3), not with a bare `16`. So:

- **content**: (a) + a metadata sentence = readable, 3/3;
- **count**: (b)/(c) win, but their wording is what causes the mode
  collapse / passage continuation; a minimal sentence only echoes.

## 5. Verdict

1. **Format readability: YES** for content-bearing hidden rows at tip.
   6/6 full codes from two different passages, norm 0.55, 16 positions,
   today's envelope; 0/6 with no rows.
2. **Production-payload readability: NO.** The seeded media rows have no
   textual content. 0/9 literal readback + 0/9 numeric-fact questions,
   0/12 honest refusals, 12/12 invented lists, and the no-row control
   fabricates too. Variant (b)/(c) only surface the **row count**, not the
   content.
3. **Which variant makes rows readable:**
   - **content**: **(a) tip+cue** — the only envelope that reads phrase
     rows (3/3 + 3/3 different-code control);
   - **count/metadata**: **(b)/(c)** (6/6 vs 0/6), but (b) destroys phrase
     content (0/3) and (c) confabulates it (0/3);
   - **index**: none (1/12, chance).
   Recommendation: keep **(a)** for content; add a *short* metadata
   sentence if the model must know the count; do **not** use the
   `REFERENCE ROWS:` block, and do not use `context_rows:` for phrase
   questions.
4. **"No outcome A/B can succeed":** false for content-bearing rows;
   **true for the A/B's seeded payload**. The REVERT measured a channel
   that was delivered but had nothing mission-relevant to say. That is a
   payload/relevance failure, not a proof that rows cannot carry content.

## 6. Instrument defects from `rows_ab_real.md` §13.8 — what is real

### 6.1 Tool-intent misroute (real; fixed)

A reply whose first line is `1. **…**` was parsed as a math call
(`[index-tool] niche=math`), replacing the reply with `[math error]`.
Root cause in `phoenix::memetic::inferLatentTool`
(`memetic_existence.hpp`): digit/list markers became `number` tokens and any
incidental `=`/`*`/`/` gave the `math-expr` niche `number operator number`
with gaps. Fix:

- `stripAnswerListMarkers()` removes leading `1.` / `2)` / `#` / `*` / `-`
  markers before the niche index, so numbering is structure, not content;
- the `math-expr` niche is only offered when `hasArithmeticExpr()` finds a
  real **digit-operator-digit** expression (e.g. `2 + 2 = 4`,
  `1. 2 + 2 = 4`), not prose with an incidental `=`.

Golden tests: `test/gtest/unit/memetic/test_memetic_existence.cpp`
(`NumberedAnswerIsNotToolIntent`, `ToolIntentIsBlindToAnswerNumbering`).

### 6.2 `1.` / `1.3` truncation (the doc's mechanism was wrong; the damage is real)

The claim "`looksLikeOnesJunk`-family guards cut a reply at a bare `1.`" is
**not supported by the frozen logs**: across all six A/B `stdout.log`
files, `ones-junk`/`drop ones-junk-append`/`replace-ones-junk` lines = **0**.
`looksLikeOnesJunk("STATUS: TLS 1.3 is faster than TLS 1.2")` is false.
The real losses are three different mechanisms:

1. **Model-side EOS at the version number (ON rows).** `rab-05` is
   **66 bytes in all three ON reps**, ending `"The Transport Layer Security
   (TLS) 1."`; ON-r2's log shows `[chat] … replyLen=66` — the 8B stopped
   there. In ON-r1 a second tick produced 37 chars (`"# TLS 1.3 Handshake
   Process\nThe TLS 1"`) and the `< 40 letters` restate guard dropped it.
   This is an EOS-prior effect of 16 out-of-distribution tip rows, not a
   string guard; it is the same shortening measured as −31 % chars.
2. **Decimal join corruption (OFF rows).** The model split `"TLS 1"` and
   the next tick resumed `".2 due to…"`; `joinDeliverableText` inserted
   `"\n\n"`, producing `"TLS 1\n\n.2 due…"` (OFF-r1 107 chars).
   Fix: `isDecimalContinuation()` covers `"1" + ".2"`, `"1." + "2"`,
   `"1." + ".2"` (dedupes the dot), and `joinDeliverableText` concatenates
   without a blank line. The `< 40 letters` restate guard in
   `111_class_gatewayserver.inc` now exempts a decimal continuation, so
   `".2 due to reduced overhead."` is written instead of dropped.
3. **Model-limited length** (unchanged): 3 ticks produce 300–1,000 chars;
   `N1/N2` rarely appear. Not a parser bug.

Golden tests: `test/gtest/unit/mission/test_mission_reply_parse.cpp`
(`JoinSplitDecimalAcrossTickBoundary`,
`NumberedAnswerIsNotOnesJunkOrTruncated`,
`ShortDecimalContinuationIsNewNotRestate`). Baseline standalone probe:
19/23 (both numbered-answer tool misroutes and the `"1." + ".3"` join
failed); after the fixes **25/25**. The mission reply-parse gtest suite is
**55/55** green (built standalone against the shipped header; the full
`gtest_runner` was not rebuilt — no `compile.bat`).

Honest caveat: the gateway binary used for the readability mechanism
evidence (`10D60071…`) predates these parser fixes. The fixes are verified
by header-level golden tests, not by a rebuilt `phoenix_main`. A rebuilt
gateway would remove the OFF decimal-join corruption and the short
decimal-continuation drop; it would **not** remove the ON model-side EOS
(that is a model/row-distribution effect).

## 7. Implication for "rows as a retrieval channel"

The data support a narrow, testable design:

1. **Rows are a content-conditioning channel, not a text channel.** They
   do not expose tokens, citations, or row indices. Literal readback is
   impossible (0/12 honest, 9/12 fabricated). Do not ask the model to
   quote or enumerate rows.
2. **The channel works when rows are the ordered hidden states of the
   retrieved passage and the question targets that passage.** 3/3 + 3/3
   full codes, two different codes, no-row 0/6. This is the first direct
   playback of the retrieval shape at the shipped tip interface.
3. **The A/B payload was the wrong content, not the wrong interface.**
   Two foreign seeded media matrices, gist-pooled to means, carry no
   mission text. A retrieval A/B must compute rows **from the mission's
   own retrieved text/image at query time**, preserve token order (gist
   means destroy phrase order — the phrase arm used ordered rows), and
   scale to ≈0.55 (raw 0.60 made no difference).
4. **Do not expect attribution.** Row-index questions are at chance
   (1/12, row-5 bias). A product that needs "which row" needs a different
   channel (text citations or an explicit index prompt).
5. **Envelope:** tip + cue (today) for content; a short "16 reference rows
   are attached" sentence if metadata is needed. The verbose
   `REFERENCE ROWS:` block is harmful (Python mode collapse 0/9) and the
   `context_rows:` envelope turns phrase questions into passage
   continuation with the wrong code (0/3) — do not ship either as-is.
6. **Cross-encoder rows (vision tower) are a different distribution.**
   The positive control uses the text model's own hidden states. The A/B's
   4096-d media rows are not in that space; if a future design attaches
   them, a trained projector/soft-prefix is required. The 31 % shortening
   is consistent with OOD rows acting as an EOS bias; the phrase-row arms
   did not show the 66-char stop (they produced full sentences), so the
   shortening is not a generic property of "rows at tip".
7. **Next cheap probe (not run here):** a relevance-conditioned A/B with
   rows from the mission's own retrieved text, same frozen protocol. If the
   channel works, the effect should appear in **content facts**, not in
   length; a null there would be a real negative, unlike the seeded-payload
   A/B.

## 8. Cost, limitations

- 99 `/phx/generate` requests, 965 s CPU inference (~16 min), 0 errors,
  84 row-bearing (`used=16`) and 15 no-row controls (`used=0`). No GPU,
  no production contact.
- n = 3–12 per cell; Wilson 95 % CIs are wide (e.g. 3/3 → [0.44, 1.00]).
  The claims above are qualitative where n is small (full-code 6/6,
  count 12/12 vs 0/6, index 1/12); the different-code control is the
  decisive causal check, not the CI.
- One model (8B Q4_K_M), one quantization, one placement (tip), one norm
  (0.55 vs 0.60), one question family. Prepend was not re-tested here; the
  rig (`unit_row_utility_rig.md` §2.7) already measured prepend 0/25 vs
  append/tip 15/25.
- The gold/phrase rows are synthetic hidden states, not a real retrieval
  pipeline; they bound what the interface can carry, not what a retriever
  will supply.

## 9. Artifacts

All under `build/tmp/rows_readability_20261125/`:

| file | content |
|---|---|
| `readability_probe.py` | harness: pooling, envelopes, questions, runner, Wilson score |
| `readability_runs.jsonl` | 99 raw requests/responses (`content`, `used`, `text`, `sec`) |
| `prep.json` | exact row norms, R2 ground truth (row 7), gold metadata |
| `production_rows.npy`, `gold_row_055.npy`, `gold_hidden.npy` | the payloads |
| `readability_scored.json`, `analysis.txt` | per-request scoring and per-cell Wilson CIs |
| `run_R.log`, `run_H.log`, `run_extra.log`, `run_phrase.log`, `run_phrase2.log`, `run_minimal.log` | run transcripts |
| `probe_parse.cpp`, `probe_baseline.exe`, `probe_fixed.exe` | golden probe (baseline 19/23 → fixed 25/25) |
| `reply_parse_gtest.exe` | standalone mission reply-parse gtest (55/55) |
| `gateway_smoke.log`, `runs/SMOKE-ON/` | isolated gateway mechanism evidence |
| `backend.err.log`, `backend.pid` | private CPU backend log/pid (stopped) |

Reproduce:

```
Python314\python.exe build\tmp\rows_readability_20261125\readability_probe.py prep
Python314\python.exe build\tmp\rows_readability_20261125\readability_probe.py run R
Python314\python.exe build\tmp\rows_readability_20261125\readability_probe.py run H
# extras: extra_runs.py, phrase_run.py, phrase2_run.py, minimal_run.py
Python314\python.exe build\tmp\rows_readability_20261125\analyse.py
```

## 10. Process hygiene

- Private backend pid 15032 on 5105: stopped at the end of the run.
- Isolated gateway on 5126: one 1-tick smoke, stopped by `run_arm.ps1`.
- No `phoenix_rowsab.exe` / private Python process left running; production
  pids 39876 / 38344 / 30268 / 24812 and ports 5096/8082/8093/8100 were
  never touched.
- No git commit; the working tree carries only the parser fixes and tests
  listed in §6.
