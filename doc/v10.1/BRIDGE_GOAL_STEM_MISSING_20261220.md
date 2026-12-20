# Bridge goal referred to a nonexistent feature — 2026-12-20 18:01

## Detection

- `tr-2-3` started 17:40:55 with goal
  `document the tokenizer stem fallback in emotion_system.hpp`.
- By 18:01 it had **26 LLM calls / 20 min / 0 edits**, still searching for a
  stem/fallback path.
- Source check: `emotion_system.cpp` and `.hpp` contain **no `stem` token**;
  the tokenizer has no stem fallback. The goal was not grounded in code.

## Fix

- Stopped `tr-2-3` at 18:01:57; partial preserved at
  `runtime_store/long_run/code_bridge/tr-2-3.partial-20261220_180157`.
- Replaced the short goal with the grounded source edit
  `make tokenizeText reserve its token vector in emotion_system.cpp`
  (`build/tmp/supervisor.ps1` and its byte-identical mirror).
- Committed `f3673ef`; restarted **only the supervisor** (new PID 69392) to
  load the corrected list. Gateway `:5096`, A5 `:5185`, and the stability run
  were untouched. A5-ON r2 and the stability sampler continued.
- No provider pause was involved; no 8B.

## Status

- A5-OFF r2 was valid (17:57:27): assigned 8/8, outline_ok 8/8, a5_gate=0,
  producer=220, outline_in_prompt=109, outline_marker=81, delivered 8/8.
- A5-ON r2 started 17:57:27.
- Supervisor restarted into `code-bridge tr-1-0` with the corrected list.
