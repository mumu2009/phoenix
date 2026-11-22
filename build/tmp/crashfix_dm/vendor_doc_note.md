
---

## 9. 2026-11-22 update — PHOENIX_EXCLUSIVE_GATE (process_token crash fix)

The `/phx/*` handlers decoded on the same `llama_context` as
`update_slots()`/`process_token()`: `phx_mutex` was taken per individual
`llama_phx_*` call (not per request) and the slot loop never took it at all.
Mixed `/phx/generate` + `/completion` traffic aborts the server
(`GGML_ASSERT(missing result_output tensor)` / `GGML_ASSERT(backend_embd !=
nullptr)`; WER records the abort as 0xC0000409 in `ucrtbase.dll` at offset
0x7286e — that offset is NOT `process_token`).

`examples/server/server.cpp` now carries an exclusive gate: `/phx` requests own
the context for the whole request (bounded 30 s wait, otherwise 503), and
`update_slots()` parks while a `/phx` request is active.  Reproduced before the
fix (3/3 crash in ~1–30 s) and clean after it (2/2 60 s mixed-traffic runs).

Regenerated truth (see `doc/v10.1/crash_and_test_fixes.md` for the repro and
before/after evidence):

| item | value |
|---|---|
| canonical patch | 78,143 B, sha256 `d7fd279d25be2ee033090cf50a7b537e67f1198f35a9b057e388c65be8c13459` |
| `examples/server/server.cpp` | 228,736 B, sha256 `47cebf64148f4343575d82c79fe5853afa07b4fb29a136eab4ee430654672020` |
| acceptance | `pwsh tools/vendor_patch_verify.ps1` → PASS (10/10 files byte-identical) |

No runtime was rebuilt or restarted; the live llama-servers still run the
pre-gate binary until the next sanctioned server build.
