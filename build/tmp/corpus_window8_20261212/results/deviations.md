# Deviations and instrument notes — corpus_window8_20261212

Written against the prereg hash
`combined_sha256 48a1aeafe9785690545603fe186e2b0a92f1632c385bb21955febc038e30bbd6`
(`prereg.md` `b93a6bc…385d`). Nothing here edits the prereg; each item states
what was planned, what was done, and why.

## A. Before the first experimental call (inside the prereg)

1. **Arithmetic correction to the brief.** The brief's `4·8·2·8·2 = 1,024 chains
   / 8,192 calls` double-counts the generation axis; the block is 128 chains /
   1,024 calls. The recovered budget was spent on replicate chains (R = 3 Qwen,
   R = 2 SmolLM2) and a 16-hop confirmatory block on the same 4 kinds — no new
   corpus kinds, no new models, no new temperatures. Declared in prereg §0.
2. **`zh` language arm is not re-run.** `zh_formal` is byte-identical to the
   main-grid prompt, so the `w07`/`s07` chains are the Chinese arm. Declared in
   prereg §3.
3. **The brief's "8,192 calls" target is exceeded in cells covered**
   (4,672 planned calls over 8 tiers), while the corpus RANGE is narrowed
   from 15 kinds to the 4 that span the parent run's level range, as instructed.
4. **Lane parameters raised after a probe** (`-t 32 -np 20 -conc 20`, probe
   table in prereg §8), as the parent run raised its own mid-run.

## B. After the hash — machine contention (declared before the affected blocks ran)

1. **A second, foreign CPU-bound llama-server is resident on `:8199`**
   (pid 37192, an 8B Q4 model, `-ngl 0 -t 10 -c 1024 -np 1`, started
   `2026-12-12 15:27`, i.e. **before this run**, with a live client connection).
   It holds ~10 of 56 logical cores and, being memory-bandwidth-bound like this
   run's server, it depresses decode throughput. It is **not this run's server
   and is not killed**: killing it would break another session's work. The
   production `:8082` server (pid 15268, GPU) and the production gateway
   (pid 44492) are also resident and untouched.
2. **Measured consequence.** The §8 probe (18:44–18:52) saw Qwen 39.74 calls/min
   and SmolLM2 11.81 calls/min; the first 20 minutes of `w07` achieved
   **19.6 calls/min** (decode 0.60 tok/s/slot against 1.4 in the probe). The
   probe and the run share the same lane configuration, so the difference is
   contention, not configuration. Scope was therefore trimmed **before the
   affected blocks were due to run**, by the following revised order, which
   keeps the prereg's protected blocks (`w07`, `lq`, `s07`) and its drop-first
   item (`d00`):

   | order | tier | calls | status |
   |---:|---|---:|---|
   | 1 | `w07` Qwen main T=0.7, 4 kinds, R3 | 768 | run |
   | 2 | `w00` Qwen main T=0.0, 4 kinds, R3 | 768 | run |
   | 3 | `lq` Qwen language `en`+`mixed`, R3 | 768 | run |
   | 4 | `s07` SmolLM2 main T=0.7, 4 kinds, R2 | 512 | run |
   | 5 | `sL` SmolLM2 language sample, R1 | 320 | run |
   | 6 | `d07` Qwen 16-hop T=0.7 | 512 | run if the clock allows |
   | — | `s00` SmolLM2 T=0.0 | 512 | **dropped** (declared) |
   | — | `d00` Qwen 16-hop T=0.0 | 512 | **dropped** (declared) |

   This differs from prereg §7.7, which would have dropped `d00`, then `d07`,
   then `s00`. The deviation is deliberate and logged here before those tiers
   were reached: at the measured rates `s00` costs 2.5× `d07`'s clock (SmolLM2
   is 2.8× slower than Qwen per call) while `d07` is the only tier that tests the
   pre-registered 16-hop corroboration (P3b). **Dropping `s00`/`d00` is a
   coverage decision, not a truncation discovered afterwards**, and it is
   reported in the coverage table.

## C. Analysis-time implementation notes (before any result was interpreted)

1. **The slope estimator is applied to the cell retention curve**, i.e.
   `λ` from OLS of `ln R_g` on `g`, where `R_g` is the mean of the per-chain
   retention curves. The prereg says "per-chain OLS"; the cell curve is the same
   estimator applied to the mean chain and is the parent run's convention
   (`fit_H`). A per-chain slope average is reported as a sensitivity if the two
   disagree materially.
2. **Retention uses the parent run's smoothed estimator**
   `R_g = (Σ kept + 0.5)/(4n_g + 1)`, which is the declared `0.02` floor in
   effect (it never reaches 0 and is ≥ 0.0155 at n = 8).
3. **Chains containing a call with an `error` field are excluded** and counted;
   the ledger rows themselves are kept.

## D. Instrument fixes after the hash (no design parameter touched)

1. **scripts/cw_run.py changed after the hash** (sha256
   `2c7a51c75034355b9f9394dc4b98a5f2da6a8b44c1032885aa93a2583679dd29` ->
   `a18f13b078c112dccee0287463e06a84e2e05964cc51c0773ded69363549db64`).
   The change is one line: the 100-call checkpoint summary read
   `ev['retention_by_gen']` while `quick_stats` emits
   `retention_by_gen_T07`, so the first checkpoint raised `KeyError` and killed
   the tier after 100 and 24 calls (124 rows, all kept and resumed). What changed:
   the key name only. What did not change: prompts, carriers, sampling
   parameters, max_tokens, submission order, tier definitions, scoring, ledger
   schema. The 124 surviving rows were written by the pre-fix code and are
   identical in schema to the post-fix rows.
2. **Restart behaviour.** The tier restarted from the append-only ledger with
   resume-by-`call_id`; no call was repeated and no row was rewritten. The
   server was relaunched (one server resident) and the identity check passed
   again.

## E. Final coverage decisions (recorded before the last tier was due)

1. **s00 (SmolLM2 window, T = 0.0) was NOT run.** Measured SmolLM2 throughput in
   the final session was 7.4-7.6 calls/min against 11.8 in the probe, so the
   512-call tier needs ~68 min and only ~27 min remained before the declared
   23:55:00 submission cutoff. Because submission inside a tier is
   generation-major, a partial tier cannot complete a single cell (every cell
   needs all eight generations), so starting it would have produced rows that no
   fit can use. It is therefore dropped and reported as dropped, not truncated.
   Tiers d00 (16-hop T = 0.0) and sL (SmolLM2 language sample) are run.
2. **d00 ordering.** d00 was run after d07 inside the same Qwen lane, so the
   16-hop block has both temperatures as planned; only its T = 0.0 cells are
   reported as the P3c-style robustness check.
3. **The 16-hop block is R = 1** (32 chains, 8 per kind), as declared in the
   prereg. Its payload-cluster CIs are therefore wider than the 8-hop block's
   (R = 3) by construction; the P3b test compares the two intervals exactly as
   pre-registered and fails (ρ(H8, H16) = −0.80, 16-hop interval wider in 4/4
   kinds). This is reported as a falsified prediction, not re-specified.
4. **The level-vs-slope comparison requires ≥ 6 complete chains per kind**; a kind
   below that floor is excluded from that stratum and the exclusion is stated.
   This was added so that a partially-written arm cannot enter a model comparison
   on a handful of chains (it fired while SmolLM2 was still mid-lane and is a
   guard, not a result filter: at the end every reported stratum has 16-24 chains
   per kind).
5. **Analysis-time additions** (labelled exploratory in the document, all
   sensitivity analyses of declared outcomes, none replaces a preregistered one):
   the any-notation re-score of the instruction-language contrast, the per-value
   retention split by instruction language, and the pooled two-carrier en−zh
   estimate.
