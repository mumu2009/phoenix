# v10.1 summary-path defect fixes (2026-11-22)

Status: **fixed in the working tree, verified in an ISOLATED sidecar frontend;
production untouched.** No `compile.bat` / `compile_gtest.bat` was run, no live
process was stopped or restarted, `config/phoenix.json` was not edited (sha256 is
still `A269BBD84AB5CF9DD7A293D0569389EE995A64709D18BC0787FFA42A3A80C72D`), and
there is no git commit. Git HEAD: `d2f8847653abdc626469e5c7ec16d04e42770f7f`.
Round: 2026-11-22 (+08:00). Parent analysis: `summary_config_autotune.md`.

## 0. Answer in one table

| defect | root cause | fix | isolated proof |
|---|---|---|---|
| 1. summary is the keyword cloud even with the LLM up | `SummaryModel::generateSummaryFromTinyllama()` POSTed to **`/api/chat`** (an Ollama route llama-server does not implement -> `404 File Not Found`), sent an Ollama payload (`options.num_predict`) and parsed Ollama's `message.content`; every non-200 was swallowed as `""` and `buildTextHint()` silently fell back to the keyword cloud | POST **`/v1/chat/completions`** with an OpenAI-shaped payload (`model`, `stream:false`, `messages[]`, `max_tokens=params.maxTokens`, `temperature`); parse `choices[0].message.content` (fallbacks `choices[0].text`, top-level `content`); check the status **before** parsing, log `HTTP <status>` + a 300-char body head, record it in `lastHttpStatus_`, and expose it on `/context/hint` as `summaryBackend` / `summaryReady` / `summaryLastHttpStatus` | before: keyword cloud, sidecar log only `using tinyllama backend`; after: `"The conversation centered around a family with a bodyguard, ..."`, `status=200`. Route proof: `/api/chat` -> 404, `/v1/chat/completions` -> 200 |
| 2. local transformer fabricates text | `TransformerModel::generate()` (`transformer_main.cpp:95144`) ignored input/model and returned `maxTokens` ids from a fixed-seed `std::mt19937(0x79u)`; `Tokenizer::decode()` prints `tok<id>`, so every call emitted the same junk string. `trainOnSample()` was a no-op returning `1/len(target)` | `generate()` logs a once-only `[transformer] ... UNSUPPORTED (status=unsupported)` line and returns an explicit **empty** vector; `trainOnSample()` logs the same class of line and returns `0.0` (no parameters updated). `SummaryModel` refuses the local backend at startup, never loads/trains the stub, and `generateSummary()` returns `""` so `buildTextHint()` keeps the honest keyword cloud | direct probe against the production object: `generate_returned=0`, `train_loss=0`, both UNSUPPORTED log lines; frontend with `useTinyllama=false`: keyword cloud + `local-transformer:unsupported`, **no `tokNNN`** |
| 3. `params.maxTokens` dead | `SummaryModel` read `summary_model.maxTokens` **twice**: into `params.maxTokens` (fallback 1024) and into the separate `maxSummaryTokens` member (fallback 32); only the latter was used, so both looked like 32 only because the shared config says 32 | **`params.maxTokens` is the single source of truth.** `maxSummaryTokens` is removed; the value is resolved once (`summary_model.maxTokens`, env `FRONTEND_SUMMARY_MAX_TOKENS`, floor 8) and passed both to `generate()` and to the `/v1/chat/completions` payload as `max_tokens` | startup log prints `maxTokens=32` (from config); `summary_model.maxTokens` is the only knob in the contract |
| 4. research overlay | already drafted, not yet applied | `config/research/summary_tuned.json` refreshed (`_meta.revision`) and verified: it loads via `research.profile` / `AI_RESEARCH_PROFILE` and its values take effect; a startup `[auth] WARNING` now fires when `auth.jwtSecret` is empty/default | `/auth/config` returns `preferLocalToken=true` with the overlay (base config: `false`); warning line captured in both modes |

## 1. Defect 1 - the LLM call was structurally broken

### 1.1 Root cause

`frontend_server.cpp:4462` (pre-fix) did:

```cpp
req->setPath("/api/chat");                       // Ollama route
{"options", {{"num_predict", maxSummaryTokens}, {"temperature", 0.3}}}
// parse: j["message"]["content"]                // Ollama reply shape
```

A stock `llama-server` exposes `/v1/chat/completions` (OpenAI-compatible) and
`/completion`, not `/api/chat`. The private sidecar llama-server on `:8186`
answers exactly that way:

```
POST /api/chat             -> 404  {"error":{"code":404,"message":"File Not Found","type":"not_found_error"}}
POST /v1/chat/completions  -> 200  {"choices":[{"message":{"content":"..."}}], ...}
```

The callback treated any non-`Ok`/non-200 as "no content" and returned `""`;
`buildTextHint()` (`frontend_server.cpp:4204-4211`) then returned the keyword
cloud. Nothing in the production log said the request had 404'd.

### 1.2 Fix (`frontend_server.cpp`, SummaryModel)

* `req->setPath("/v1/chat/completions")`; payload is
  `{model, stream:false, messages:[system,user], max_tokens: params.maxTokens, temperature:0.7}`.
* The response is validated **before** parsing: a non-2xx logs
  `[summary] tinyllama HTTP <status> from <url> body=<head>` and returns the
  status to the caller. Transport failure logs `request failed (no response)`
  and stores `-1`; a timeout stores `-2`; an empty/unusable completion stores
  `-3`; bad JSON stores `-4`. A successful call stores `200`.
* Parsing accepts `choices[0].message.content` (llama-server), then
  `choices[0].text`, then a top-level `content`.
* The reply is normalised: trim, strip leading list markers (`1.`, `2)`, `-`,
  `*`), keep the first sentence, and reject fragments (`<12` chars or `<8`
  letters) rather than inject them into `contextHint`.
* The summary timeout comes from `tinyllama.summaryTimeoutMs`; because the
  shipped value (5 s) cannot cover a real CPU completion, values below 15 s are
  raised to 60 s **with a loud warning** instead of silently timing out.
* `/context/hint` now returns:
  `summaryBackend` (`tinyllama:/v1/chat/completions` or
  `local-transformer:unsupported`), `summaryReady`, and
  `summaryLastHttpStatus` (0 no call yet, >0 HTTP status, -1 transport,
  -2 timeout, -3 empty, -4 bad JSON). A broken upstream can no longer hide.

### 1.3 Before / after samples (same isolated root, same private llama-server)

Before (binary `151B01F9...`, pre-fix):

```
[Long-term memory summary|rnn]: [rnn] bodyguard chad fur kat draven stephanie protect sister bonnie odin robert alone named reading salandra using perform kim cu lived chair ...
```

After (binary `FDE72CA5...`):

```
[Long-term memory summary|rnn]: [rnn] The conversation centered around a family with a bodyguard, a young girl named Kat, and a brother named Bonnie.
[Long-term memory summary|rnn]: [rnn] The participants discussed various topics including their personal lives, their respective occupations, and their hobbies.
```

The after run reports `summaryLastHttpStatus=200`; the llama-server log records
`POST /v1/chat/completions 127.0.0.1 200`. The before run emits no status field
(the field did not exist) and its only log line is `[summary] using tinyllama
backend at http://127.0.0.1:8186`.

### 1.4 Non-200 is loud, not silent (mock 500 upstream)

A second isolated run pointed `AI_TINYLLAMA_BASE_URL` at a mock server on
`:8187` that answers every `POST /v1/chat/completions` with HTTP 500. The
frontend (port 5133) logged, on stderr:

```
[summary] using tinyllama backend at http://127.0.0.1:8187 endpoint=/v1/chat/completions model=tinyllama maxTokens=32 timeoutMs=60000
[summary] tinyllama HTTP 500 from http://127.0.0.1:8187/v1/chat/completions body={"error": {"code": 500, "message": "mock upstream down"}}
[summary] no summary generated (status=500, url=http://127.0.0.1:8187/v1/chat/completions); buildTextHint will fall back to the keyword cloud
```

and `/context/hint` returned `summaryLastHttpStatus=500`,
`summaryBackend=tinyllama:/v1/chat/completions`, with the keyword cloud as the
summary line. The mock log confirms both requests hit
`POST /v1/chat/completions` (never `/api/chat`). See
`verification_500.json`, `run_500.ps1`, `mock_500.py`.

## 2. Defect 2 - the local transformer was fabricating text

### 2.1 Was there a real in-tree engine to wire?

Checked before choosing "fail loud":

* `transformer_main.cpp` (the production TU) has a real Cython/NumPy
  implementation **inside the embedded Python module** (`transformer_main.py`,
  driven through `PyBridge` / `TransformerService`), but that path is used by
  gateway routes (`jointTrain`, RLHF, ...), has no trained summary checkpoint,
  and would require embedding the Python engine in the frontend child. It is not
  a drop-in summary engine.
* `module_overrides/` contains no language-model inference implementation
  (only learners/adapters), and `runtime_store/models/` contains no summary
  generator checkpoint.
* The RDK X5 stub (`transformer_main_x5_stub.cpp`) already returned `{}` / `0.0`.

So there was no existing engine that could produce a summary; wiring one would
have meant inventing an engine, which is out of scope. The correct action is to
stop fabricating.

### 2.2 Fix (`transformer_main.cpp`)

```cpp
// TransformerModel::generate(...) const
static std::once_flag warnedOnce;
std::call_once(warnedOnce, [] {
    std::cerr << "[transformer] TransformerModel::generate: UNSUPPORTED "
                 "(status=unsupported) - no inference engine is wired in this "
                 "build; input/model are ignored and an EMPTY result is returned. "
                 "The old fixed-seed random tokNNN output path was removed." << std::endl;
});
return {};
```

`trainOnSample()` does the same with `[transformer] ... trainOnSample:
UNSUPPORTED ... returning 0.0` and returns `0.0f`.

`SummaryModel` side (`frontend_server.cpp`):

* with `useTinyllama=false`, `tryLoadCheckpoint()` logs the unsupported message,
  sets `failed=true` and never allocates/loads/trains `TransformerModel`;
* `trainAsync()` no longer runs the fake wikitext loop (it used to spend
  memory/time calling a no-op trainer);
* `generateSummary()` refuses the local path and returns `""`, so
  `buildTextHint()` keeps the keyword cloud.

Callers stay safe: the only in-tree caller of `generate()` is
`SummaryModel::generateSummary()`. `TransformerService::sampleLoss()` now
returns `0.0` (no in-tree callers; a real engine would replace it).

### 2.3 Proof

Direct probe linked against the production object
(`build/tmp/summaryfix6/obj_next/transformer_main.cpp.o`), run
`build/tmp/summaryfix6/transformer_generate_probe.exe`:

```
generate_returned=0
[transformer] TransformerModel::generate: UNSUPPORTED (status=unsupported) - no inference engine is wired in this build; input/model are ignored and an EMPTY result is returned. The old fixed-seed random tokNNN output path was removed.
train_loss=0
[transformer] TransformerModel::trainOnSample: UNSUPPORTED (status=unsupported) - no parameters are updated in this build; returning 0.0. Refusing to pretend a training step happened.
```

Frontend run with `summary_model.useTinyllama=false` (isolated root, port 5132):
`summaryBackend=local-transformer:unsupported`, summary line is the keyword
cloud, and **no `tokNNN` string appears** in any output or log.

## 3. Defect 3 - `params.maxTokens` unification

Decision: **`params.maxTokens` is the single generation-budget knob** (the
config contract keeps `summary_model.maxTokens`; it is not removed). The
`maxSummaryTokens` member was deleted. `SummaryModel` now resolves it once:

```cpp
params.maxTokens = std::max(8, resolveConfig<int>(
    "summary_model.maxTokens", 32, "FRONTEND_SUMMARY_MAX_TOKENS"));
```

and uses it in both places: `model->generate(..., params.maxTokens, ...)` and
the chat-completions payload `"max_tokens": params.maxTokens`. The overlay and
`config/phoenix.json` both say `32`, so the effective behaviour is unchanged
today, but there is no longer a second, shadow value that can drift. The
startup log prints the effective value (`maxTokens=32`) so the contract is
observable.

## 4. Research overlay + JWT warning

* `config/research/summary_tuned.json` (refreshed, `_meta.revision = r2`):
  `summary_model` {pretrainLines 1000, trainEpochs 1, vocabSize 4096, dModel 64,
  nHeads 2, nLayers 1, dFF 128, maxLen 128, maxTokens 32, useTinyllama true},
  `context.adaptive.shortWindowMaxTokens 2048`, `chat.upstreamTimeoutMs 360000`,
  `knowledge_probe.crossSessionLearnEnabled true`, `frontend_server.httpLog false`,
  `auth.preferLocalToken true` (prerequisite: a strong `auth.jwtSecret` before
  switching to false).
* Activation: `research.profile=summary_tuned` or `AI_RESEARCH_PROFILE=summary_tuned`.
  Verified by running the fixed binary in the isolated root with the overlay:
  `/auth/config` returned `preferLocalToken=true` (base config `false`) and the
  summary path still returned a model sentence (`status=200`). Without the
  overlay it returned `false`.
* Startup warning (`frontend_server.cpp`): when `auth.jwtSecret` is empty or the
  built-in `"dev-secret-change-me"`, the frontend logs
  `[auth] WARNING: auth.jwtSecret is empty -> stateless JWT tokens are FORGEABLE ...`
  including the effective `preferLocalToken` state. Captured with both the base
  config (`preferLocalToken=false (STATELESS JWT, UNSAFE ...)`) and the overlay
  (`preferLocalToken=true (memory-only local tokens, safe)`).

## 5. Build + verification environment

* Build: sidecar only, `tools/build_parallel.ps1 -Target next -Mode parallel
  -Jobs 8 -OutDir build\tmp\summaryfix6 -OutExe
  build\tmp\summaryfix6\phoenix_summaryfix6.exe -UseCcache`. It writes only
  `build/tmp/summaryfix6/*` (unique exe/objects/map/logs), never
  `phoenix_main.exe`, never `compile.bat`. 72 sources, 1-7 TUs recompiled per
  build, link 4 s.
* Fixed binary: `build/tmp/summaryfix6/phoenix_summaryfix6.exe`, 47,992,387 B,
  sha256 `FDE72CA592EFA4AAB96ABC3F38764F42E3693C994659755D2D8C920D6DEBE939`.
  Pre-fix reference binary: `build/tmp/visioncfg6/phoenix_visioncfg6.exe`,
  sha256 `151B01F9A91480DBFB74699A9C439AC5FAC51F93B366CEFE23B9CD1B2492F17C`.
* Isolated frontends: own root/store/config copy, ports **5131** (production
  mode) / **5132** (local mode), private `llama-server` on **8186** with
  `GGUF_models/tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf`. Live `:5096`, `:5081`,
  `:8082`, `:8093`, `:8100` were never stopped and were confirmed listening
  before/after (`production_untouched` in `verification.json`).
* No `compile.bat`, no git commit, no production config edit.

Evidence (all under `build/tmp/summaryfix6/`):
`verification.json` (machine-readable before/after/overlay/local + route proof +
prod ports), `verification_500.json`, `run_verify.ps1`, `run_verify.out.log`,
`run_500.ps1`, `run_500.out.log`, `mock_500.py`,
`frontend_{before,after,overlay,local,mock500}.{stdout,stderr}.log`,
`transformer_generate_probe.cpp/.exe`, `probe_run.log`, `prompt_probe.py`,
`prompt_probe.log`, `prompt_probe2.py`, `prompt_probe2.log`,
`mk_iso.py`, `mk_iso_local.py`, `next.parallel.summary.json`;
llama-server request/404 log: `build/tmp/summarytune/tinysrv.err.log` (private
instance).

## 6. Files changed

| file | change |
|---|---|
| `frontend_server.cpp` | +228 / -144. Endpoint/payload/parsing/status, summary timeout floor, maxTokens unification, local-backend refusal, `/context/hint` status fields, JWT startup warning |
| `transformer_main.cpp` | +30 / -9. `generate()` returns `{}` with a once-only UNSUPPORTED log; `trainOnSample()` returns `0.0` with the same class of log |
| `config/research/summary_tuned.json` | +6 / -3. `_meta` refreshed (revision/fix_ref/prerequisites/deployment note); tuning values verified unchanged and correct |
| `doc/v10.1/summary_config_autotune.md` | +14 / -4. Follow-up pointer in the status block; §8.6 now records the fixes instead of "left to the main thread" |
| `doc/v10.1/summary_defects_fix.md` | new. This document |

No other file was modified (`phoenix_config.hpp` was touched during development
and reverted byte-for-byte; it is not in the diff).

## 7. Honest limits

1. Evidence is from an isolated sidecar with a private TinyLlama server, not
   from live `:5081` traffic (deliberately untouched). The 404 is a route fact of
   the shipped llama-server binary, not a transient failure.
2. The private box's TinyLlama generates one summary in ~3.2 s; the production
   :8082 8B server is much slower, which is why the timeout floor is 60 s and
   why `chat.upstreamTimeoutMs` stays 360 s in the overlay. The summary call
   path, status handling, and payload/response shapes are identical.
   **Deployment blocker outside this fix:** production
   `config/phoenix.json` still has `tinyllama.baseUrl = http://127.0.0.1:8086`,
   and nothing was listening on :8086 on 2026-11-22 (the live LLM servers were
   :8082 Llama-3.1-8B, :8093 Qwen2.5-Coder-1.5B, :8100 Granite-3.1-1B). With
   the fixed code that failure is now loud (`summaryLastHttpStatus=-1`,
   `[summary] request failed (no response)`) and still falls back to the
   keyword cloud; the production summary becomes model-generated only after
   `tinyllama.baseUrl` points at a live llama-server. The research overlay
   deliberately does not repoint it (it is a deployment choice, and the task
   forbids editing production config).
3. Temperature is fixed at 0.7 and `model` is sent as `"tinyllama"` (a
   llama-server started with a single `-m` ignores the name). If per-model
   naming is ever needed, add a config key first (the config validator requires
   every read dot-path to have a default).
4. The local transformer backend remains **unimplemented**; running with
   `summary_model.useTinyllama=false` now honestly produces the keyword cloud.
   Re-open condition: wire a real inference engine and re-run the autotune sweep
   (its zero-quality conclusions are void until then).
5. `summaryLastHttpStatus` starts at 0 and stays 0 until the first summary call;
   a `200` proves the call succeeded, but summary quality is still TinyLlama
   quality (short, generic sentences). It is model text, not a keyword cloud.
6. No regression suite was run (no gtest/unit changes). The full sidecar link
   (72 TUs) is the compile gate; the frontend was exercised end-to-end through
   `POST /context/hint` and `/auth/config`.
