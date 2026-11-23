# Next moves — 2026-11-24 (48 h)

> Doc-only. No build, no product code, no production touch, no git.
> Read: `capability_roadmap_ideas.md`, `metric_integrity_ideas.md`, `rsi_ideas.md`,
> `arch_backlog.md`, `three_fixes_20261122.md`, `gpu_efficiency_and_rsi_trial.md`,
> `build/tmp/window5_backup/20261122_134825/rollback.md`, `unit_rows_signal_tracing.md`,
> `append_before_tip_impl.md`, `unit_row_utility_rig.md`. `signal_trace_audit.md` does not
> exist; the trace evidence is `unit_rows_signal_tracing.md`, superseded on placement by
> the n=200 gate.

## What changed since those docs were written (verified read-only today, 19:0x)

- **The hint cache is not live.** The running `phoenix_main.exe` is still `D6CA9051…`
  (2026-11-21) and contains neither `hint-cache` nor `ctx-truncated`. HEAD `095dd59`
  was committed but never deployed; 92 % hint traffic continues.
- **`:8082` cannot consume rows.** It runs `6E2E86F8…` (pre-window-5; no `unit_position`/`context_units_used`);
  the capability exists only in `llama-server-units2.exe` (`19c5dc4f…`).
- **The card has 253 MiB free** (5891/6144) at 96 % util, one compute tenant (`:8082`),
  and another agent's CPU-only server on `:5102`. The 27.6 h TDR is one unguarded
  `--n-gpu-layers` command away.
- **Window 5 was a 12-semantic-key config diff** (`config_diff.md`), not one experiment.
  Attribution was impossible by construction.

## The 3 moves

### M1 — Replay and bisect the window-5 request shape (unblock the only proven channel)

**Why.** Rows at the tip are the only positive causal result in the stack: rows-only
**55.0 % / 46.0 %** (K=16/8) vs **0/100** for `no_units`, `shuffled`, `zero` and
`random_scaled`; +38/+28 pp overall; norm 0.55 preserves it (53.0/46.0). Window 5 failed
acceptance item 5 because **5/5 gateway media-row requests returned empty text** (server
EOS at `speculative_draft=1` → fallback `/completion`) while a **direct 8-row tip POST
returned text**. The delta is the payload, not the server. `append_before_tip_impl.md`
§6.1 item 5 predicted it: the Jacobi/pack path blends rows toward group means and protects
only the last `ngram_protect_last` rows — *"do not enable both without a dedicated test."*
That test never ran; window 5 was that test, in production.

**Experiment (≤3 h, CPU, private port, no build).** `llama-server-units2.exe` on `:8103`
(`--ctx-size 2048 --parallel 1 --threads 8`), the frozen 200-item rig plus real 576×4096
matrix rows gist-pooled to K=16 at 0.55. n=20/arm, temp 0. Arms: full production flags
(`pack_prompt=true, group_n=2, parallel_mode=jacobi, n_parallel=4, speculative=1,
loop_mode=unit`), then drop one at a time — −speculative, −jacobi, −pack_prompt,
−all three, pack-only, jacobi-only, plus raw-64-rows.

**Pre-registered.** A0 (full flags) must reproduce empty text. Find a shape with text
≥19/20 **and** `context_units_used=16, unit_position=tip, tip_repeated=1`; then, in that
shape only, rows-only gold−shuffled ≥ **+30 pp** at n=100. Prefer the shape that changes the
fewest production flags.

**Falsify.** A0 does not reproduce empty text → the cause is not the payload (stale capture
or model state); stop and re-read the evidence. Every arm empty → the culprit is the pooled
rows or the gateway budget, not pack/jacobi; next test raw vs gist and `dedupCos=0.99`
collapse.

### M2 — Deploy the hint cache as a ladder with a far-side counter (recover ~90 % of GPU busy time)

**Why.** 320/348 requests (92 %) are the 3.2 s hint regeneration, ~90 % of GPU busy time.
The harness proves **−89.4 %** model calls (94→10) and byte-identical temp-0 hints; the kill
switch is `frontend.hintCacheMs=0` with no rebuild; build is 22 min, and window 5 proved a
sha-verified rollback in **~2 min**.

**Experiment.** (1) Build HEAD `095dd59`, record sha. Declare the confound: the same binary
carries Fix 2 (slot budget) with no flag; for clean attribution, build a hint-only variant
by reverting the 3 budget files. (2) Install with `hintCacheMs=0`; 10 min health + 20 fixed
temp-0 prompts A/A vs the current binary; any byte diff = a Fix 2 behaviour change, record
it separately. (3) Set 30000, restart, measure 30 min.

**Pre-registered.** Hint model calls/1000 polls −≥80 %; 20/20 fixed conversations byte-equal
a fresh temp-0 hint; mission tick p95 ≤1.05×; 0 5xx; GPU util mean 43 % → ≤20 %. Any miss →
`hintCacheMs=0`; A/A diff → binary rollback by sha.

**Falsify.** Hit rate ≈0 → the external poller hashes a changing nonce; TTL is the wrong
lever and the next fix is the endpoint contract (version/304). "92 % waste" is then a caller
defect, not a server one.

### M3 — One-tenant GPU rule + pre-flight guard, proven on the 27.6 h fixture

**Why.** A TDR during an oversized VRAM probe cost **27.6 h** — more than any capability
experiment has earned. The card is 6 GB with 5837 MiB held by the 8B model; the smallest
viable slice needs ~614 MiB vs **131 MiB free** measured; the RSI guard's 2048 MB floor can
never open while production runs. Free VRAM today is 253 MiB. The RSI supervisor enforces
its guard now (Fix 3), but ad-hoc agents and probes do not.

**Experiment (3–4 h).** `tools/gpu_preflight.ps1` (read-only): tenant inventory
(pid/cmdline/util/free) → `gpu-tenants.jsonl`; refuse `-NeedMB` when free < 1.5× or a
production tenant exists, unless `-AllowShare`. Validate on three fixtures: historical
oversized probe → refuse; normal `:8082` restart (0 new VRAM) → allow; CPU probe
(`-ngl 0 -dev none`) → allow. Then a 10-min restart rehearsal on a private port with the
window-5 rollback script.

**Pre-registered.** 3/3 fixture classification; rehearsal MTTR ≤3 min with sha-verified
restore; 0 production restarts; tenant log continuous 24 h.

**Falsify.** If the driver event log shows a WDDM 2 s TDR from long prefill rather than VRAM
exhaustion, the guard is bookkeeping — the lever is a prefill-chunk / `n-gpu-layers` cap.

**Order.** M1 is independent (today). M3's rehearsal precedes M2's install; M2's build runs
in parallel.

## Do not do yet

| # | Not now | Why (our evidence) |
|---|---|---|
| 1 | Re-open window 5 with the same 12-key config diff | no attribution; one artifact + one config per window |
| 2 | Turn on `append-before-tip` in production before M1 + a gateway-pooled A/B | rig sent raw repeated rows; gateway dedups (0.99), gist-pools, rescales; pack interaction untested; old servers silently prepend |
| 3 | Re-run the 102-min rows A/B | MDE 0.83 rubric / 1,508 chars > observed 0.375 / 115.8; mechanism gate first; "more reps" is not a follow-up |
| 4 | Any new CUDA/VRAM probe on the production card | 253 MiB free; 27.6 h precedent |
| 5 | Route the hint to CPU granite, or cap keywords as the fix | 3.3–4.1 s vs 1.15 s + mid-sentence truncation; cap = −11…−25 % for fidelity loss vs −89 % cache |
| 6 | `cache_prompt` on the hint path | 0 consecutive prompt repeats in 420 samples |
| 7 | Call an RSI frozen-trace KEEP an "active lever" | every queued task is a gate over frozen evidence; T000 is a 170 s sleep; no-op scores 0.80; scorer editable. First real lever = M2's live hint counter, human-approved |
| 8 | Code-axis RSI / selfmod rounds | score range 0.2 on a 1.0 scale; no-op 0.80; verifier not hash-locked |
| 9 | GPU-days for extraction / 0.1B pretraining / projector | n-limited and consumer-less; A4 ~52 distinct rows, R² −0.028; only H2 T=32/64 with `-vsync 0` after a duplicate audit |
| 10 | Ship temp 0.05 / variant C / image head | CI lower 18.0 % < 20 % gate; head default OFF; live endpoint returns dim 0 |

## Contrarian bet — "The hint is the product."

92 % of GPU requests and ~90 % of busy time go to a one-sentence UI hint regenerated every
3.2 s; the judged mission artifact is produced by 6.9 % of requests, and the GPU generates
less text than the CPU coder on `:8093`. If the hint is what a human actually reads, the
"waste" *is* the product and the mission is the sidecar: priorities flip to hint
quality/stability/grounding and the poll contract, and every mission-quality experiment
(I1, I12, the window-5 push) is optimising the wrong endpoint. If the deliverable is what
humans consume, the 90/7 split is indefensible and the hint should be nearly free (M2) or
deleted.

**Falsifier:** 48 h of consumption telemetry — hint renders/polls per session vs deliverable
opens/copies/completions (`frontend_server.httpLog` is off; enable a scoped log). Cost ~1 day
read-only. If deliverable consumption dominates, the bet is false and M2 is the whole hint
story.

## Cross-domain — one conversation-epoch token: hint cache × tip-row bank × audio-env gate

The audio env decomposer's real contribution is a **gate shape**: an 880-byte, 0.196 ms/frame
model that decides whether an expensive path runs (true-word 0.703 vs music 0.414; keeps
89.9 % of true words, suppresses 75.9 % of music). The hint poll needs exactly that shape.
Instead of a TTL, compute the window's hidden row (embedding lookup only) and compare it to
the cached epoch row (centered cosine). Δ < τ → return the cached hint **and** the cached tip
rows; Δ ≥ τ → regenerate both and bump the epoch. One token then keys the hint cache, the
tip-row bank (M1's delivery) and the KV prefix cache (A14), so the three can never disagree.
This is the first use of the row channel that is **discrimination, not copying** — the
mechanism the row data actually supports (coherent low-rank direction; 0.55 preserves
content). Evaluate it with the audio gate's own protocol: AUC of Δ separating "same
conversation" from "new turn" on 200 real pairs; kept-true-change ≥0.85,
suppressed-non-change ≥0.75 (audio reference 0.899/0.759). Cost: 1 day CPU, no new model.
**Falsifier:** AUC ≤0.70 → the row cosine cannot separate change from noise; keep the TTL.

## One-line decision

Run M1 and the M3 rehearsal today; build M2 but do not install until the rehearsal passes;
touch neither the card nor window 5 until M1 passes.
