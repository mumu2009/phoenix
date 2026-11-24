# context_units end-to-end design (window 4 follow-up) — read-only analysis, no vendor edits

Status: design + patch proposal only. Vendor tree untouched; current
`tools/vendor_patch_verify.ps1` = **PASS** (patch sha256
`95ae6a367aed65a89e7628f288f3d1a8805789550eba197555525c97e98a6ceb`, 10 files,
3.9 s, pristine 733dd8df).

## 1. What the vendored server does today (patch `phoenix_vendor_733dd8df.patch`)

Handler: `handle_phx_generate` in `outsides/llamacpp/examples/server/server.cpp`
(line **4340**, registered at **5081**). It parses ONLY:

- `max_tokens`, `temperature`, `top_p`, `seed`, `return_hidden`, `decode_text`,
  `stop_token_ids`
- prompt source: **`hidden`** (rows of exactly `n_embd`), **`tokens`**, or
  **`content`** (server-side tokenize + `llama_phx_encode`) — server.cpp:4372-4427
- pack/jacobi: `pack_prompt`, `group_n`/`ngram_merge`, `ngram_protect_last`,
  `n_parallel`, `parallel_mode`, `speculative` — server.cpp:4433-4470
- `loop_mode`, `feedback_mode` (stage selection)

There is **no** `context_units`, `memory_units`, `gnn_units` or `prefix_hidden`
anywhere in the vendored tree (grep over the patch: 0 hits; the gateway client
does forward `context_units` in its payload at
`module_overrides/llama_split_backend_client.cpp:608-611`). `nlohmann::json`
ignores unknown keys, so the field is **silently discarded**. The prompt is
then primed as hidden rows via `llama_phx_infer` (server.cpp:4507) and decoded
one token at a time through `llama_phx_encode/decode`.

## 2. What actually happens to our rows today

Gateway chain (all confirmed in the running production build):

The walkthrough below uses a documentation sample: Three rows, one fold. Production rows are the full 576 x 4096 matrix.

1. `main_hub_parts/116_section_tail.inc:721 buildUnitPipelineOptions()` and its
   caller `main_hub_parts/111_class_gatewayserver.inc:2160` put
   `context_units` (UnitQueryIO JSON `{modality, rows:[[...]]}`, codec
   `inference_unit_pipeline.hpp:161/362`) into `ctxTokenBudget`-limited
   inference options. Matrix context units are 4096-d rows (576 × 4096);
   A4/memeSet units are 128-d rows.
2. The mission call path (`main_hub_parts/112_section_before_contexthint.inc:390`)
   reads `main.inference.llamaUseSplitBackend`; production
   `config/phoenix.json:628` has **false**, so the mission call takes
   `phoenix::v7::llamaTextChat(...)` (`llama_split_backend_client.cpp:1261+`)
   → `textCompletionFallback` → POST **`/completion`** with
   `{prompt, n_predict, temperature, top_p, ...}` only.
   Evidence in `runtime_store/long_run/gateway.err.log`: **456**
   `[llama] text_path=completion`, **0** `[llama] pack_prompt=`, **0**
   `unit /phx/generate failed` → the split/unit pipeline is never attempted in
   this configuration, so unit rows never even leave the gateway.
3. Even if the split path were enabled, step 1 of this document applies: the
   `/phx/generate` handler ignores `context_units`. Net: **unit rows currently
   have zero effect on inference** — neither the tokenizer stream nor the
   server sees them.

## 3. Minimal server patch (proposal, ~40 lines, one hunk)

Insertion point: `examples/server/server.cpp`, immediately after the prompt
source selection closes at line **4427** and before the `PHOENIX_PHX_PACK_JACOBI`
block at **4429**. No kernel/API change is needed: the handler already builds a
hidden-row stream and primes it with `llama_phx_infer`, so unit rows become
additional positions of the same stream ("extra tokenizer stream" per the user's
model).

```cpp
// PHOENIX: unit-query rows are a second tokenizer stream.  Each row must be
// n_embd floats (the same width the model consumes for hidden input).
// Rows are PREPENDED so the causal text stays at the tail (next-token tip).
if (body.contains("context_units") && body.at("context_units").is_array()) {
    std::vector<float> unit_rows;
    int32_t unit_count = 0;
    for (const auto & u : body.at("context_units")) {
        if (!u.is_object() || !u.contains("rows") || !u["rows"].is_array())
            continue;
        for (const auto & row : u["rows"]) {
            if (!row.is_array() || (int32_t) row.size() != n_embd)
                continue;                       // dim mismatch: skip (see 128-d)
            for (const auto & v : row)
                unit_rows.push_back((float) v.get<double>());
            unit_count++;
        }
    }
    if (unit_count > 0) {
        // Budget: prompt + units + generated must fit this slot's n_ctx.
        if (unit_count + n_prompt_tokens + max_tokens > n_ctx) {
            res_error(res, format_error_response(
                "context_units do not fit the context budget",
                ERROR_TYPE_INVALID_REQUEST));
            return;
        }
        const size_t unit_floats = (size_t) unit_count * n_embd;
        std::vector<float> merged(unit_floats + prompt_hidden.size());
        std::copy(unit_rows.begin(), unit_rows.end(), merged.begin());
        std::copy(prompt_hidden.begin(), prompt_hidden.end(),
                  merged.begin() + unit_floats);
        prompt_hidden.swap(merged);
        n_prompt_tokens += unit_count;
    }
}
```

Notes / contract:

- Applies to `context_units`, `memory_units`, `gnn_units` (same UnitQueryIO
  shape) — one small helper call each, in payload order.
- `n_prompt_tokens` is used below to allocate positions 0..N-1 (server.cpp:
  4480-4507) and for `llama_phx_infer`; no other change needed.
- `pack_prompt` blending then treats unit rows as head rows (grouped mean); the
  existing `ngram_protect_last` still protects the causal tail. If raw (unblended)
  unit rows are required, add `unit_protect` to the `protect_last` computation:
  `protect_last = std::max(protect_last, unit_count + ngram_protect_last)` only
  when units were prepended (they are not at the tail, so the tip is safe
  either way).
- Response: add `"context_units_used": unit_count` next to the other response
  fields for observability.
- `rows` are 4096-d for matrix artifacts (`--ctx-size 2048 --parallel 3` →
  **682 tokens/slot**, `8b.err.log: n_ctx_slot = 682`). 576 rows cannot fit;
  the gateway must either pool/compress to K soft positions (e.g. mean over
  64-row blocks, K ≤ 8–64) or the 8B server needs a larger ctx (server restart).
- 128-d A4 rows need a trained 128→4096 projector: either gateway-side (the
  "tokenizer-like adapter" owns it) or a server-side startup matrix
  (`PHX_UNIT_PROJ_PATH`, `n_embd × 128`), never a per-request 2 MB JSON field.

## 4. Minimal gateway changes required for end-to-end effect (companion patch)

1. Route mission deliberator through the split/unit path when units exist:
   either set `main.inference.llamaUseSplitBackend=true` for the mission path
   (config change, restart) or, in `112_section_before_contexthint.inc:395`,
   call the split pipeline when `inferenceOptions["context_units"]` is
   non-empty (one condition + one call change).
2. Budget accounting: `fitPromptToTokenBudget` (client:770+) counts text tokens
   only; reserve `unit_count` positions too (add to `genReserve`), otherwise
   the server will reject the request at the ctx check.
3. Add the 4096→K pooling (or 128→4096 projection) where matrix artifacts are
   read (`[io-matrix] context-unit` sites, 111/116) so rows fit 682-token slots.
4. Keep flags/env unchanged; this is a wire/payload feature, not a new switch.

## 5. Reproducibility workflow (vendor patch must stay canonical)

1. Edit `outsides/llamacpp` worktree at HEAD `733dd8dfc0b4`.
2. Regenerate canonical patch (README: ordinary `git diff`):
   `git -C outsides/llamacpp diff > llama_server_mods/phoenix_vendor_733dd8df.patch`
3. Update `llama_server_mods/vendor_733dd8df.sha256.json` (per-file sha256 +
   bytes for server.cpp etc.) to the new worktree truth.
4. `pwsh -NoProfile -File tools/vendor_patch_verify.ps1` must print
   **RESULT: PASS** (it re-applies the patch to a pristine temp checkout and
   compares all 10 file hashes; evidence
   `build/tmp/vendor_patch_verify/last_result.json`, exit 0). Only then commit
   the regenerated patch + sha json (+ regenerated/ copies if used).
