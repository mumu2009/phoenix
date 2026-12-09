# Amendment A3 — 2026-12-10T00:20+08:00 (recorded BEFORE any cross-family XF model call)

Run: `ai_memetics_transmission_expanded_20261209`. Frozen prereg sha256
`84070a6778a6d89dd12b2b892197f3cb18f9bfc73e1a7d51dd904d7c210d2ea1` (unchanged; this
amendment is outside the hashed prereg and must be reported under "Deviations").

## A3.1 — tokenizer-equivalent `max_tokens` for the cross-family arm only

The frozen protocol sets `max_tokens = 56`, calibrated on the Qwen tokenizers where a
56-token budget covers the requested ≤60 Chinese characters. The cross-family receiver is
**Llama-3.2-3B-Instruct (Q4)**, whose tokenizer spends roughly 1.5 tokens per CJK
character; with 56 tokens its retellings are cut at about 37 characters, i.e. **below the
60-character request**, which would depress XF length and tail-of-sentence value retention
(heat/date usually sit at the end) for a tokenizer reason rather than a transmission reason.

The base prereg already made exactly this adjustment for Llama-3.1-8B (76 tokens instead of
56). Therefore, from the first XF **generation ≥ 3** call onward:

- `qwen0.5b`, `qwen1.5b`: `max_tokens = 56` (unchanged);
- `llama3.2-3b`: `max_tokens = 76`.

Nothing else changes: same prompt, `top_p = 0.95`, `stop = ["\n"]`, no retry, no system
message. The change is applied per model inside `scripts/tx_run2.py` and is reported in the
final document. The 31 calibration/probe calls made before this amendment are discarded and
are not in the analysed ledger.

## A3.2 — time-cap scheduling decisions (recorded before they bite)

The prereg's ladder is L1 → L2 → L3 → L4 → L5 with a hard stop at 2026-12-10T05:30+08:00.
Measured throughput makes a full L1–L5 run impossible in the window. The following
scheduling decisions are recorded now, before the affected calls are made:

1. Phase B runs L1+L2 to a 03:55 soft deadline, then the selection arm, then L3's
   qwen1.5B portion (XF generations 1–2) and as much of L4 (T=1.0) as fits before 04:40.
2. Phase C (Llama-3.2-3B) receives the remaining clock and runs L3's generation 3–8
   portion, generation-major across the two L3 temperatures, so a truncation leaves both
   temperatures at the same generation.
3. **L5 is not attempted** unless the clock is idle; if it is not reached, XF is reported
   at T ∈ {0.7, 1.2} only.
4. If L4 is truncated, its coverage is reported per generation and no later generation is
   imputed.

These are time-allocation decisions under the prereg's stated stop rule, not changes to the
factors, the protocol, the metrics, or the analysis plan.

## A3.3 — competing local process note (measurement environment)

During phase A a separate llama.cpp server (port 8100, qwen2.5-0.5b, owned by another
workspace process started 22:29) was resident on the same host and used ~12 threads. It is
not part of this run and was not touched. Throughput and per-call latency therefore reflect
a shared CPU; the run's own one-model-at-a-time discipline (ports 8110/8113/8115) was
maintained throughout.
