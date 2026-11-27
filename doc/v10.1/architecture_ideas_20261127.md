# Architecture ideas — round 2: five targets, ranked by a decisive cheap experiment each

Status: **ideas document only, plus one measurement taken for it.** Read-only on
production: no `compile.bat`, no `compile_gtest.bat`, no restart, no process
stopped, no git commit. The only command that ran against the box was a private
CPU probe of the shipped ONNX encoder (a few seconds of compute, no production port contacted, no
VRAM allocated) — it is labelled as *measured here* wherever it appears.
Everything else is a re-read of existing v10.1 artefacts. Round date:
2026-11-27 (+08:00).

**The rule this round is built on.** Every proposed change carries the one
experiment that could **prove its superiority before adoption, or kill it**, and
that experiment is costed. A change with no such experiment is not proposed; it
goes to §7 (*not cheaply testable*) with the reason and the restart condition.
Ideas whose only evidence is "it sounds better" are absent by construction.

### How to read the tables

- **EV** 1–5: 5 = changes a product decision, unblocks a channel, or closes a
  three-round item; 3 = useful; 1 = nice-to-have.
- **Cost** = the cost of **the decisive experiment**, not of the full
  implementation: `1` = ≤ half a day with caches/tools that exist (or one
  restart), `2` = 1–3 days including one small source change or one new
  extraction, `3` = >3 days / new population / new hardware.
- **Impl** = cost to implement if the experiment passes (same scale), reported
  so a cheap test of an expensive change is visible as such.
- **Score** = EV ÷ Cost. Ties break toward the idea that unblocks others.
- **Kill** is the pre-registered failure that ends the idea; a middle band that
  settles nothing is written as a sequential escalation, never as a pass.

---

## 0. Top 5 of round 2 (the answer first)

| # | idea | target | EV | cost | score | decisive experiment (named) |
|---|---|---|---|---|---|---|
| **1** | **Mission-clustered re-analysis of the rows A/B — does the +18.75 pp survive the deployment statistic?** | T2 | 5 | 1 | **5.0** | re-bootstrap the frozen 72 paired mission-runs **by mission** (8 clusters, 10k draws): CI lower on Δ_add > 0 ⇒ default-on is already justified at rig grade; CI lower ≤ 0 ⇒ the recorded KEEP is not a default-on result and §3.2 (96/arm) must run first |
| **2** | **Paired multi-action falsification (H2′): same encoder, same prototypes, 3-action clip vs its own 3 segments** | T1 | 5 | 1 | **5.0** | 24 composite clips (32 frames, 3 known joins) + their 72 segments, cached 128-d extractor + existing `hub_rework_probe.py`; gate 1 B/I ≥ 2.0 on composites; **paired Δdominance ≥ +0.10 with CI lower > +0.05 ⇒ 0.95 is a content property; \|Δ\| ≤ 0.03 ⇒ representation** |
| **3** | **The utilisation ceiling is policy, not hardware: raise the GPU weight sum 0.52 → 0.85 and re-run the 90 s lease demo** | T3 | 5 | 1 | **5.0** | `build/tmp/util_20261125/demo.py --baseline 60 --demo 90 --after 45` with RSI 0.68 / W7 0.17; util ≥ 80 %, GPU-s/window ≥ 72 s, health p95 ≤ 54 ms, 0 TDR, VRAM max ≤ baseline+64 MiB; util < 70 % ⇒ supply-bound, not policy-bound |
| **4** | **Image encode is 94 % per-call fixed cost: warm encoder behind the existing `ServerClient` seam** | T4 | 5 | 1 | **5.0** | 50-image cold index: imports 0.785 s + session load 0.845 s + inference 0.095 s measured here; gate build ≤ 8 s (from 45 s) **and** query p95 ≤ 300 ms (from 1147/1599 ms) **and** 50/50 vectors equal to the one-shot path (max\|Δ\| ≤ 1e-5) |
| **5** | **Memetics: freeze the science line, prove it by power arithmetic, keep only the instrument** | T5 | 5 | 1 | **5.0** | compute, for every remaining candidate claim, the n needed at the pre-registered 80 % power vs the data that exists (panel: 70 positives / MDE 0.0451 at 0.008 effect ⇒ ~32× the data = ~1,500 days of collection); if no candidate is affordable, the freeze is the *measured* decision, not a preference |

Six items tie at 5.0. The tie-break (unblocks others) puts the status-endpoint
fix **out** of the list only because it costs nothing extra: it rides the same
single restart as #1 (§9 day 4) and is ranked **#1 by risk** even though it is #6 by
score. Do not read the top-5 order as "the status endpoint can wait".

**Not in the top 5, and deliberately so:** the hub *representation* experiments
(clip-local prototypes, H1 two-channel, capacity routing) are dead or
near-dead — H1 failed its own B/I gate this week (§2.1) and every prototype
variant has now failed twice. The only hub item worth money is #2.

---

## 1. What changed since round 1, and what it invalidates

| # | round-1 statement | fact on 2026-11-27 | consequence for round 2 |
|---|---|---|---|
| 1 | "rows in production today: **zero effect** — split path off, `context_units` ignored" (`architecture_ideas_20261125.md:34`) | **false in the current tree and in the live log**: split on, `splitWhenUnits=true`, live production shows **0** `text_path=completion`, **10** `pack_prompt=true`, **10** dispatches `sent=16 used=16` (`rows_producer_and_path.md:34,261`) | round-1 idea #1 (delivery gate) is **done**; the live loss is now **budget**, not routing |
| 2 | "one mission on the memo rig must show `context_units_used=16`" | it does, on 48/48 row-bearing mission-runs (`:288-291`) | the cheap test of T2 #1 is spent; re-aim T2 at default-on, not delivery |
| 3 | producer emits a rank-1 payload | **confirmed**, and now bounded: 16 positions `PR 1.746/16`, max cos 0.984, 5 distinct vocab ids at mean nearest-cosine 0.032 (`:59-67`) | the producer pathology is real but *not* the channel's current killer |
| 4 | "producer gates + distinct vs repeated rows" | **implemented in the tree** and non-destructive: matrix packet `reduce-k from=8 to=4`, `rowsDiversityShortfall=4`, adaptive budget `rowsBudget=188`, fail-closed on unit-path failure, golden 39/39 (`rows_loss_fix_20261125.md:13-22`) | the gate is no longer a hypothesis; only **activation** is untested in production |
| 5 | distinct vs rank-1 rows is a cosmetic constraint | **measured**: strict facts **0.875 vs 0.000**, paired Δ +0.875 [+0.708,+1.000], reply level 0.958 vs 0.000, readability 3/3 full code vs 0/3 (`rows_producer_and_path.md:159-165,219-221`) | the *payload* contract is settled: ordered, distinct, tip, norm 0.55 |
| 6 | H1 two-channel emit is "the only untested representation variant" | **FAIL**: dominance 0.933→0.272 (−70.9 %) but B/I 1.330→1.026 = **0.772×** vs the ≥0.90 gate; held-out 0.743× (`:362-390`) | remove H1 from the board; the static direction *is* the boundary direction on single-action clips |
| 7 | rows effect +18.75 / +21.88 pp ⇒ KEEP | unchanged, but the population is 8 missions × 3 reps, **MDE 22.8 pp**, pseudo-replicated, post-hoc reply-head rescue (`why_reconsiderations.md:35-38,55`) | the *decision* (default-on) is not yet supported; that is T2's job |
| 8 | hub 0.95 might be content | still untested on multi-action clips; all prior work is 2 s single-action HMDB whose own segmentation fails B/I ≥ 2.0 (`hub_dominance_rework.md:289-301`) | T1 = one paired, minimum-power experiment and then close the item either way |
| 9 | "GPU is under-used" | **measured**: 1.48 % mean util in a quiet 59 s window, 98.3 % of samples < 10 %, longest idle 41.3 s; **109 MiB free vs 512 MiB** for the smallest slice; leases took it to **53.76 %** with 0 TDR (`memory_and_scheduler.md:57-75,182-198,352-366`) | the gap to >80 % is now a **policy** gap (weight sum 0.52), not a capacity gap |
| 10 | 12 GB is the minimum useful tier | unchanged, and now the reason: at 8 GB only a 512 MiB W1 slice coexists with the 8B (`:305-316`) | a purchase decision, not an experiment (§7) |
| 11 | hint cache unproven | **A/A on the cache-bearing build**: 1000 → **19.6** summary calls/1000 polls (−98.04 %), p95 **2840.9 → 4.16 ms**, 20/20 byte-equal; UI 10-poll: 8 cached, 0 summary calls (`why_reconsiderations.md:67`; `ui_i3_consumer_20261124.md:179-198`) | the cache works; what remains is activation + a cold-path budget (T4) |
| 12 | status endpoints are fine | **not fine**: `/api/system/status` took `stateMu_` and could hold a drogon worker for seconds; 4 workers ⇒ 4 blocked handlers starve *every* route incl. `/api/health`; isolated: unfixed 4 s timeout vs fixed **15 ms**, report **12.15 s → 1.05 s** (`system_status_hang.md:11-31`; `thread_and_wait_idle.md:13-31`) | fixes are in the tree, **not in the running image** (`pid 44680`, image `AF7E93F7…`) — the risk is live |
| 13 | deployment: 216 false-ready | **fixed**: honest-ready **649/649**, false-ready **0**, strict-mode 325/649 (`deployment_ready_completion.md:14-30`); but real GPU/BPU paths **still unverified** (ORT providers `Azure,CPU`; free VRAM **85 MiB** vs 309+1024 needed; 10-image GPU gate *skipped*) | stop treating deployment as an architecture gap; treat "GPU acceleration" as unproven everywhere |
| 14 | image head misses +5 pp | **two heads, two answers**: linear +3.40 pp [+1.6,+5.2] **fails**; MLP end-to-end **+9.35 pp [7.15,11.55]** on the 2,000 held split, McNemar p=1.1e−16 (`image_head_mlp_loader.md:27,375`) — but `io.imageHead.enabled=false` | the quality gate is met; the remaining decision is a production flip with a concept-space hazard (§5.3), not new modelling |
| 15 | memetics: meme view 6.3 %, multiview R² 0.03 | **the structure question is now answered**: hub null (OR 0.96 [0.74,1.24]; 24 h heat 0.81–1.08×), bridge only **+0.0080 [+0.0032,+0.0128]** on first-time topics, 30 d +0.0013, **not transported** to the 2026 panel (+0.0073 [−0.0311,+0.0318]); LSA unit replication ≈ 0 (`meme_hub_transmission.md:30-37,429-435`; `memetics_report_increment.md`) | T5 is an **exit** decision, not a research plan |
| 16 | frontend: panel not served | still out of scope for round 2 (not one of the five targets); the new bundle exists in isolation (`ui_i3_consumer_20261124.md`) | only T4.4's status contract touches it |

Two of round 1's "cheap decisive tests" were already spent this week (#1, the
producer gate), and one of its hypotheses died (H1). Round 2 therefore does not
repeat them; it aims at the three things the week's evidence left undecided —
**default-on**, **>80 %**, **latency** — and at the two decisions that only need
arithmetic and a paired test: **hub** and **memetics**.

---

## 2. T1 — HUB DOMINANCE 0.95: content property or representation?

### 2.1 The board after H1

Three facts are settled: the hub is the clip's **static direction**; every
prototype-layer variant fails forward (clip-local k-means/FPS/per-segment all
move dominance the wrong way, `hub_dominance_rework.md:210-223`); 4096-d does not
disperse it (0.9469 vs 128's 0.9625 with 2.06× boundary contrast,
`representation_variants_results.md:74-78`). H1 (static + residual two-channel)
is now **dead on its own pre-registered gate**: dominance −70.9 % but B/I
0.772× (<0.90), held-out 0.743× (`rows_producer_and_path.md:362-390`). Static
energy is **74 %** of frame energy, so on single-action clips the static
direction and the boundary signal are the *same* direction — that is why every
variant trades one for the other.

So exactly one question remains: **does 0.95 survive when the clip genuinely
contains more than one thing?** Round 1 proposed multi-action T≥32 as a
*population* change. That test is unpaired — a critic can answer "composite
clips are harder/dirtier and that alone lowers dominance". Round 2 makes it
paired, which is what makes it definitive.

### 2.2 Proposals

| rank | proposal | change | EV | cost | impl | score | decisive experiment | kill / pass |
|---|---|---|---|---|---|---|---|---|
| **1** | **Paired multi-action falsification (H2′)** | measurement only: 24 composite 3-action clips (32 frames, 3 *known* joins) built from local HMDB51, **and** their 72 constituent segments, encoded by the same 128-d extractor, scored by the same K=16/τ=0.10/js_p75 probe | 5 | 1 | 0 | **5.0** | pre-register Δ = dominance(composite) − mean dominance(its 3 segments). Gate 1: pooled B/I ≥ 2.0 **and** ≥2 of 3 known joins recovered ±1 frame. Gate 2 (paired bootstrap, 2 000): **Δ ≥ +0.10 with CI lower > +0.05 ⇒ content property**; **\|Δ\| ≤ 0.03 with CI inside ±0.05 ⇒ representation**; 0.03–0.10 ⇒ escalate to 40 clips (cost 2), do not report a verdict | Gate 1 fails ⇒ the metric cannot be measured on multi-action clips at this cost ⇒ **close the hub item** and keep dominance as a single-action diagnostic; Gate 2 content ⇒ stop all representation work, adopt the KPI reframe (#2); Gate 2 representation ⇒ the encoder is the problem and the next lever is the encoder, not the vocabulary |
| **2** | **Dominance-vs-distinct-action-count regression + KPI reframe** | no code: definition change only — corpus distinct-id coverage and per-segment novelty become the product KPI; per-clip top-1 stays a diagnostic | 3 | 1 | 0 | **3.0** | regress per-clip dominance on the number of distinct mapped ids / js_p75 segments over 96 clips (24 composite + 72 segment, from #1). Slope CI < 0 **and** R² ≥ 0.3 ⇒ dominance is content-coupled by construction | slope ≈ 0 ⇒ dominance is *not* explained by content diversity and the reframe is not justified; keep the metric and go back to #1's Gate 2 |
| **3** | **Hub as the product: static-direction scene key (dedupe)** | stop fighting the hub: emit the static row (clip mean) as an explicit `sceneKey`; dedupe/novelty uses `sceneKey` for "same source", the residual channel only for "new content" | 3 | 1 | 2 | **3.0** | 60 source videos × 4 clips from HMDB51 (1 297 stems have >1 clip; verified here), 16 frames each = 3 840 frames at 0.03 s/frame (`video_meme_segmentation.md:96`). AUC of clip-mean cosine for **same-stem** pairs vs different-stem pairs; negative control = same action class, different stem | same-stem AUC ≥ 0.85 **and** same-action/diff-stem ≤ 0.65 ⇒ the static direction is a genuine source fingerprint → ship `sceneKey`; both high ⇒ it is action identity, not uniqueness → no dedupe value, close |
| **4** | **Capacity-balanced segment routing (Sinkhorn) with a purity guard** | replace global argmax with balanced assignment so no id wins every segment; dominance becomes bounded by construction | 2 | 1 | 2 | **2.0** | offline on cached `P_t` (120 clips): uniform-marginal Sinkhorn; report dominance **and** action-class purity. Pass = dominance ≤ 0.8·baseline **and** purity ≥ 0.767 (the measured baseline) **and** B/I unchanged | dominance drops with purity ≤ 0.608 ⇒ it is a relabelling, not a fix; kill. (This is the last metric-side lever; if it only relabels, the metric is closed.) |

### 2.3 Why #1 is cheap enough to be decisive

- The cached extractor runs at **0.03 s/frame** in-process; 24×32 + 72×16 = 1 920
  frames ≈ **58 s** of encoding. ffmpeg concat of 24 clips and the segment cuts
  is ~15 min. The probe and its definitions already exist
  (`tools/hub_rework_probe.py`, `tools/video_meme_segmentation.py`, and the H1
  probe which imports both). **Half a day, one operator, no model, no GPU.**
- Power: the paired difference has sd ≈ 0.10 (per-clip dominance sd is ~0.10 on
  the cached set), n = 24 ⇒ SE ≈ 0.020 ⇒ the CI can separate 0.8 from 0.9 and
  even ±0.04. The escalation to 40 clips is for the ambiguous middle band only.
- **Honest limit (pre-registered):** composites are concatenations, so they lack
  real within-clip dynamics; if Gate 1 fails, the honest answer is "the metric
  is not measurable on multi-action clips at this cost", not "0.95 is content".

### 2.4 What not to do here

Do not re-run clip-local/per-segment prototypes (failed twice,
`hub_dominance_rework.md:210-223`), do not retest H1 with a different threshold
(it failed at 0.77× when 0.90 was required), and do not run any hub experiment on
single-action clips — that population makes the metric near-tautological.

---

## 3. T2 — ROW CHANNEL PRODUCTISATION: from a rig effect to a default policy

### 3.1 What is actually true on 2026-11-27

- The channel **works end-to-end**: 10 live dispatches, `sent=16 used=16`, 0
  `/completion` fallbacks; and the payload contract is measured (ordered,
  distinct, tip, norm 0.55, `rows_readability.md:190-216`).
- The effect is **completeness/instruction-following**, not knowledge: add-on
  **+18.75 pp** [+3.12,+34.38], substitute **+21.88 pp** [+9.38,+37.50], on
  **8 missions × 3 reps** (MDE 22.8 pp), reply-level, post-hoc rescue
  (`why_reconsiderations.md:35-38,55`).
- The **live loss is budget**: 56 `budget-none` drops with `slotCtxTokens=682`
  and 256 tokens reserved (`rows_producer_and_path.md:314-320`). The fix
  (real `n_ctx` from `/props`, shrink K, never all-or-nothing) is in the tree and
  isolated-verified (`rows_loss_fix_20261125.md:18-22`) — **not in the running
  image**.
- **Where rows come from is a policy, not a default:** mission-own ordered text
  reads 6/6 full codes; the A/B's foreign gist-pooled media rows read 0/9 with
  12/12 confabulations (`rows_readability.md:190-216,244-267`).

**Gating precondition (not a proposal, because it is already written and
tested):** the activation bundle of §9 (day 4) must be in the running image before any
of the experiments below can be read — otherwise `used` is starved by the 682-token
slot and the arms measure budget, not rows.

### 3.2 Proposals

| rank | proposal | change | EV | cost | impl | score | decisive experiment | kill / pass |
|---|---|---|---|---|---|---|---|---|
| **1** | **Does the rig effect survive the deployment statistic?** | none — a re-analysis of the frozen data with the mission as the unit (the fix for the pseudo-replication) | 5 | 1 | 0 | **5.0** | re-bootstrap the **72 paired mission-runs by mission** (8 clusters, 10 000 draws, strict-fact rate as primary, reply-level as secondary). CI lower > 0 ⇒ default-on is already justified at rig grade; **CI lower ≤ 0 ⇒ the recorded +18.75 pp is not a default-on result** and the 96/arm run (#2) is mandatory | the default-on gate (in #2 below) cannot be met by the 8-mission population either way; the outcome sets whether the next spend is a one-day confirmation or a three-day powered run |
| **2** | **Enable-by-default decision with a CI lower bound** | policy: `rows.mode = add-on` for the *reference-grounded extraction* class only (see #3), everywhere else off; log `rowsMode` per tick | 5 | 2 | 1 | **2.5** | **288 runs** = 3 arms (PROMPT / BOTH=add-on / ROWS=substitute) × **96 missions** (24 missions × 4 reps; the mission is the cluster). Primary = reply-level field completeness; cluster bootstrap by mission. **Gate: Δ ≥ +10 pp AND CI lower > 0 AND decode cost ≤ +15 %** (the first A/B cost +28.5 %) | any one of the three fails ⇒ stay opt-in and publish the honest number; if substitute wins with the same CI, ship substitute (it is also cheaper: no text cost) |
| **3** | **Reference-source policy: attachments first, retrieval barred; parser frozen** | rows may be built **only** from (i) the mission's `attachments.json` matrix artifacts or (ii) a workspace `reference.*` memo span, in token order; `graphContext`/gist rows are barred until they pass a 6/6 readback gate; the fence-strip + decimal-join + list-marker parser fixes are frozen before the arms | 4 | 1 | 1 | **4.0** | (a) 3 sources × 2 texts through the shipped tip interface: expect attachment **6/6**, memo **6/6**, retrieval-gist **0/9**; (b) replay the frozen 24 ROWS replies through the **fixed** parser: as-shipped strict-fact rate must move 0.708 → **≥ 0.94** | (a) any source below the expected readback ⇒ that source is barred, not rescued; (b) replay < 0.94 ⇒ the fence guard is still wrong and no arm may be read at as-shipped level |
| **4** | **Budget: reserve, shrink K, never drop silently** | reserve `K` positions in `fitPromptToTokenBudget`; on insufficient room shrink K (8→4→2) and log `rowsBudgetDropped`; if K=0, annotate the reply (not a silent text answer) | 4 | 1 | 0* | **4.0** | on the live slot (`n_ctx_slot=682`): 20 row-bearing mission ticks on a ≥400-token prompt must show `rowsBudgetDropped=0` and `sent==used` on ≥ 20/20; the 512-token sidecar already shows `rowsBudget=188 … sent=16 used=16` | any silent drop or `sent=16 used<16` ⇒ the counter patch is incomplete and the row arms are unreadable in production |
| **5** | **Section-boundary refresh** | rebuild the row packet once per `## ` section from *that section's* reference span (the GNN outline already supplies sections), envelope unchanged (tip + 1-char cue — the only envelope that read phrase rows 3/3) | 4 | 2 | 2 | **2.0** | one 6-section mission × 5 reps × 3 arms (per-tick / per-section / none): primary per-section field recall; secondary `/phx/enc` calls (expect 6 vs ~60) and decode tokens | recall(per-section) < recall(per-tick) − 2 pp ⇒ per-tick content is doing real work and refresh must be dropped; `/phx/enc` calls > 10 on a 6-section mission ⇒ the refresh trigger is firing per tick and is a no-op |
| defer | Draft gate (rows draft, text verifies) | accept a tick only if all fields are present **and** the rows-only 1-token forward's draft matches the emitted first value | 4 | 2 | 2 | **2.0** | 24 rig runs, Δ exact-match split by accept/reject: accepted ≥ 90 %, Δ(accepted) ≥ +15 pp, Δ(rejected) ≈ 0 ± 5 pp | accepted < 70 % ⇒ the draft is noise and the gate is a cost, not a filter. **Deferred**: it needs #2's arms first to have a baseline to beat |

\* #4 is already written and sidecar-verified; its "impl" cost is the restart in
§9 (day 4), not new code.

### 3.3 The default-on policy, in one paragraph

`rows.mode=add-on` **only** when all six hold: (1) mission class is
reference-grounded extraction (memo fields, incident log, config delta, clause
table — where "list all N" is the failure mode); (2) the reference is an
attachment or a workspace memo span, never retrieval-derived; (3) the producer
gates pass (PR ≥ K/4, max pair cos ≤ 0.90, ≥3 shared-vocab ids, each row
0.55 ± 10 %, no row repeated ×K); (4) the rows fit the real slot after
shrink-K, with `rowsBudgetDropped=0`; (5) on any unit-path failure the request
**fails closed** — a text answer may never stand in for a rows run; (6) the
counters are visible in `window5.unitPipeline`. Any violation ⇒ rows off for
that tick, with a counter. The evidence for this shape is #1–#4 above, not the
rig point estimate.

### 3.4 What changed about round 1's T2 table

Round-1 #1 (delivery gate) is **shipped/verified** — re-running it would waste a
day. Round-1 #2 (attachments-first) survives as #3 but with a new job: it is no
longer a hypothesis, it is the *source policy* plus the parser freeze that every
arm depends on. Round-1 #4 (draft gate) and #5 (section refresh) are unchanged
and still unrun — both are cost 2 and now rank below the default-on decision.

---

## 4. T3 — UTILISATION: >80 % of the box without a TDR

### 4.1 What is measured, and what it means

- The card is **idle, not saturated**: 1.48 % mean util in a quiet 59 s window;
  98.3 % of samples < 10 %; longest idle **41.3 s**; `/health` p95 27.1 ms
  (`memory_and_scheduler.md:62-75`).
- A second model **cannot fit**: 8B resident 5 858 MiB of 6 143; free **109 MiB**
  vs **512 MiB** for the smallest useful slice. The correct answer is a **lease**
  on the resident model (0 MiB) plus a RAM model (`-ngl 0`, 15.5 tok/s)
  (`:182-198,453-454`).
- Leases took the same card to **53.76 %** mean util (+52.3 pp), VRAM max
  5 884 MiB (**+15 MiB**, no new allocation), **0 TDR**, production health p95
  **24.1 ms vs 27.1 ms** — i.e. *better* than off-load (`:352-366`).
- The demo delivered **49.01 GPU-s = 54.5 %** of a 90 s window against a declared
  GPU-weight sum of **0.52**. The other 48 % was **deliberate headroom**
  (`:368-379`). Prefill is **71 %** of busy time (105 tok/s), decode 29 %
  (32.1 tok/s); CPU jobs on 6 threads lost only **6.8 %** (26.54 vs 28.47 GFLOPS).
- The hard guard: `free − need ≥ 1024 MiB`, and **never** managed-memory
  oversubscription or "just fits" `-ngl` on the production card (the test *is*
  the TDR, `:158-165`).

Therefore: the distance from 53.76 % to >80 % is **the weight table and the work
supply**, not the hardware. The experiments below are ordered by how directly
they test that sentence.

### 4.2 Proposals

| rank | proposal | change | EV | cost | impl | score | decisive experiment | kill / pass |
|---|---|---|---|---|---|---|---|---|
| **1** | **Raise the GPU-weight sum 0.52 → 0.85 (and 0.95)** | policy only: RSI 0.40→0.68, W7 0.12→0.17 (run A), then 0.85→0.95 (run B); classes, guard, admission unchanged | 5 | 1 | 0 | **5.0** | the exact run-A protocol (`demo.py --baseline 60 --demo 90 --after 45`), same lease workload, weights changed. Pass: util mean ≥ **80 %**, GPU-s/window ≥ 72 s, health p95 ≤ **54 ms** (2× baseline), VRAM max ≤ baseline + 64 MiB, 0 TDR/failures | util < 70 % at 0.85 ⇒ the ceiling is **supply/queueing**, not the weight table → go to #2/#3 and stop tuning weights; health p95 > 2× ⇒ 0.85 is not free and the shipped default must be the highest weight that passes |
| **2** | **Concurrent leases + coarser unit granularity** | issue 3 leases in flight (the server already runs `--parallel 3`) and raise the RSI unit from 1.1 s to ~8 s; batch decode/prefill across slots | 4 | 2 | 1 | **2.0** | same 3 652 prompt / 456 gen tokens as run A, delivered serial vs 3-in-flight: **GPU-s per 1 000 prompt tokens ≤ 0.85× serial**, util ≥ 80 %, health p95 ≤ 3× baseline | no GPU-s/token gain ⇒ the 8B's single-sequence path is already the bottleneck (not batching), and the only lever left is a bigger card (#4); health p95 > 3× ⇒ concurrency eats the production margin |
| **3** | **Productise the scheduler: job classes + admission + WDRR as a resident service with a work backlog** | the demo's logic (`scheduler.py`/`demo.py`) becomes a service: 5 declared classes, per-tier caps, `free−need` admission, weighted deficit round robin, an always-available next unit, idle-as-first-class | 4 | 3 | 3 | **1.33** | 30-min soak at weight 0.85 with a real backlog (RSI drill + W1 extraction): util ≥ 80 % **sustained**, longest idle ≤ 1 s, RSI share 68 % ± 3 pp, 0 health failures | longest idle stays > 3 s with a non-empty queue ⇒ the unit size or the lease path is the limit; fairness outside ±3 pp ⇒ WDRR accounting is wrong. **Marked cost 3: the experiment is cheap but the service is not** |
| **4** | **CPU–GPU overlap contract at 80 % occupancy** | pin tokenizer/extraction to a 6-thread CPU pool while GPU leases run; declare the thread budget per class | 3 | 1 | 1 | **3.0** | piggyback on #1: same 90 s window with the CPU matmul job at 6 threads. Pass: CPU ≥ 90 % of the 28.47 GFLOPS control **and** util ≥ 80 % simultaneously (today: −6.8 % at 54 % util) | CPU drops > 10 % ⇒ the "28-thread box" claim does not hold at high GPU occupancy and the per-class thread budget must be re-derived (the W2/W3 6-thread class is then wrong) |
| **5** | **TDR/admission guard as code, fault-injected** | enforce in the scheduler: `free < 64 MiB` ⇒ pause leases; `VRAM used` jumps > 256 MiB without a grant ⇒ abort all slices; util > 95 % for 60 s **and** free < 500 MiB ⇒ drop the lowest class | 3 | 2 | 1 | **1.5** | 3 fault injections (poisoned free-VRAM reading via env override; simulated jump; sustained-load + low-free): abort within **2 s**, 0 TDR, production health unaffected, and the abort is logged with numbers | any injection not caught within 2 s ⇒ the guard is advisory, not a guard; do not ship the service (#3) without it |

### 4.3 The two honest limits

1. **>80 % needs work supply.** The demo's 3.0 s longest idle was *designed*
   headroom. A scheduler with an empty queue idles by design; the 80 % claim is a
   claim about a backlog (RSI drills, extraction jobs), i.e. a product decision
   about what the box is for. #1 measures the *ceiling*; #3 measures the *supply*.
2. **12 GB is a purchase, not an experiment.** The tier matrix says an 8 GB card
   cannot host the W2/W3 2 048 MiB slice next to the 8B (only a 512 MiB W1
   slice), and only 12 GB lets all classes run on the GPU
   (`memory_and_scheduler.md:305-316`). Testing that requires renting a 12 GB
   box: §7, cost 3.

---

## 5. T4 — INFERENCE LATENCY: four surfaces, five decisive p95 experiments

### 5.1 The numbers, and the one that is a defect rather than a cost

| surface | measured today | source |
|---|---|---|
| hint cache (warm) | **4.16 ms p95**, 19.6 summary calls/1000 polls (−98.04 %), 20/20 byte-equal | `why_reconsiderations.md:67`; `ui_i3_consumer_20261124.md:179-198` |
| hint cold path | ~3.2 s of 8B GPU time per generated hint | `ui_i3_consumer_20261124.md:196-198` |
| image index build | **1 037.9 s / 1 000 images = 1.04 s/image** ⇒ 50 images ≈ **45–52 s** | `ui_i3_consumer_20261124.md:216-217` |
| image query | p50 **1 147.5 ms**, p95 **1 599.4 ms** | same |
| `/api/system/status` | unfixed: 4 s timeout under a 15 s lock hold; fixed: **15 ms**; health **2 ms**; 3 concurrent chats ⇒ status **12 ms** | `system_status_hang.md:23-31` |
| `/api/mission/report` | base **12.15 s** → fixed **1.05 s**; 4 concurrent reports 12.4 → 1.4 s | `thread_and_wait_idle.md:33-39` |

**Measured here (private, a few seconds of CPU, no production contact):** the shipped encoder
`runtime_store/models/additive_jepa/vision_encoder/best.onnx` (54 612 965 B) has
input `pixel_values [1,3,224,224]` (batch **statically 1**), and its call path is
a **one-shot Python subprocess per call** (`local_onnx.cpp:564` `_popen`;
`tools/local_onnx_runner.py:86` one `InferenceSession`; `:139-146` single
`--input`). Breakdown on this host:

```
import numpy 0.200 s + import onnxruntime 0.585 s = 0.785 s   (per process)
InferenceSession load                             = 0.845 s   (per process)
session.run, batch 1                              = 0.095 s   (per image)
```

So ~**94 %** of per-image time is per-call fixed cost, and the encoder itself is
fast. Batching cannot be switched on (static batch axis); a **warm, persistent
encoder** gets the same effect without a re-export. The 45 s cold index is
therefore not an encoder cost — it is an architecture cost, which is why it is
the top latency item.

### 5.2 Proposals

| rank | proposal | change | EV | cost | impl | score | decisive experiment | kill / pass |
|---|---|---|---|---|---|---|---|---|
| **1** | **Warm encoder behind the existing `ServerClient` seam** | serve `/vision/analyze` from a persistent local encoder (one session, loop over images) selected by the existing `ModelPlacement::ServerClient` priority in `createVideoModel`; the one-shot runner stays as the fallback | 5 | 1 | 2 | **5.0** | 50-image gallery, cold index build, head off: **build ≤ 8 s** (from ~45 s; p95/img ≤ 0.15 s) **and** query p95 ≤ **300 ms** (from 1 599 ms) **and** 50/50 vectors equal to the one-shot path (max\|Δ\| ≤ 1e-5) | vectors differ ⇒ preprocessing diverged (the PIL-vs-`cv::resize` gap is already 0.5 pp of top-1) and the warm path is a different model → fix or abandon; build > 15 s ⇒ the fixed cost is not where the breakdown says and the encoder itself is the limit |
| **2** | **Warm the index at boot + content-hash cache** | build the index in the background at process start; key each vector by file sha256 so a restart re-encodes only changed files | 4 | 1 | 2 | **4.0** | restart test ×2: first `/vision/search` after boot answers ≤ 2 s (background warm) or ≤ 5 s (blocking), and the **second** restart's build is ≤ 1 s with **0 re-encodes** of unchanged files | second restart re-encodes > 5 % of files ⇒ the hash key is not the file content or the cache is not persisted; first search > 10 s ⇒ warm-at-boot is not finished before the first user |
| **3** | **Hint cache production soak (activate + bound the cold path)** | ship the cache in the served binary and poll it with `refresh:false` only; generate on the cold miss in the background; TTL 30 s | 3 | 1 | 0* | **3.0** | 200 polls at the UI cadence: summary calls after the cold miss = **0** (≤ 1 total), warm p95 ≤ **10 ms**, cold p95 ≤ **1.5 s** with the 1B RAM model | any `refresh:true` timer in the shipped UI ⇒ the cache is defeated by the client (the measured 3.2 s/poll failure mode); warm p95 > 50 ms ⇒ the cache is behind a lock |
| **4** | **Activate the bounded-status + worker-count fix, with an SLO soak** | in the running image: status never takes `stateMu_` (atomics + immutable params), 1 000 ms budget with `degraded=true`, `main.httpThreads=8`, report wait-idle bounded to 1 s and detached | 5 | 1 | 0* | **5.0** | 10-min soak: 4 concurrent chats + 4 concurrent `/api/mission/report` + 2 Hz status polling. Pass: status p95 ≤ **50 ms**, health p95 ≤ **20 ms**, 0 timeouts, report p95 ≤ 1.5 s | any timeout ⇒ the worker count or the budget is wrong; status p95 > 50 ms under load ⇒ a lock remains on the status path |
| **5** | **Take the summary/hint generation off the 8B** | generate hints/summaries on the 1B RAM model (`-ngl 0`, 15.5 tok/s, 0 MiB VRAM) and asynchronously; keep the 8B for leases | 3 | 2 | 2 | **1.5** | 100 hint polls: 8B GPU-seconds ≤ **10 %** of today's, p95 ≤ 1.5 s, and hint quality not worse on a frozen 20-item rubric (or ≥ 0.9 token agreement with the 8B hint) | quality collapse (the 1B hint is boilerplate) ⇒ keep the 8B and rely on #3's cache; GPU-s > 30 % ⇒ the 1B path is falling back to the 8B |

\* #3/#4 are activation, not new code: they ride the single restart in §9 (day 4).

### 5.3 The image-head flip is *not* in this list, and why

The MLP head meets the quality gate end-to-end (`+9.35 pp [7.15,11.55]`, LOO,
2 000 held, McNemar p=1.1e−16, `image_head_mlp_loader.md:27,375`) while the
linear head does not (+3.40 [+1.6,+5.2], `why_reconsiderations.md:157-170`). That
is a **quality** decision, and it has a named hazard: arming the head is
process-wide and an existing `ConceptMatrix` would mix baseline-space and
head-space prototypes (`image_head_mlp_loader.md:445-450`). It belongs in the
same maintenance window as #4 with a *fresh store* and a 2 000-image A/B; until
then it must not be described as live. It does not affect the latency numbers
above (the head is 16 512 MACs; the recorded ON/OFF p95 ratio 0.78 reflects host
load, not a speedup).

---

## 6. T5 — MEMETICS: exit

### 6.1 What the line has, in one table

| claim | measured | status |
|---|---|---|
| hub proximity is a transmission lever | **OR 0.96 [0.74,1.24]**; 24 h heat 0.81–1.08× over P10–P90; MDE 0.0035 | **null with a useful upper bound** |
| bridging position | +0.0019 [+0.0007,+0.0034] all topics; **+0.0080 [+0.0032,+0.0128]** first-time topics (permutation p=0.0033); 30 d +0.0013; panel +0.0073 [−0.0311,+0.0318] | **small, horizon- and population-specific, does not transport** |
| meme units (LSA/SVD, 256 units) | ΔAUC −0.0004 / +0.0005 / +0.0000 | **does not strengthen** |
| multiview | join R² 0.0299; structural/word/meme Shapley 28.9 / 64.8 / **6.3 %** | weak, as recorded |
| watermark instrument | p_bg 4.15e-5; 14.56 bits/marker; I_eff 40 bits; WSI 21.88 [14.95,23.88]; detection 0.292 @10 % copy, 0.767 @25 %; defeated by paraphrase | **a working instrument** |
| power available | E1b 232 positives, MDE 0.0069; panel 70 positives, MDE **0.0451**; panel ≈ 15 test rows/day | the binding constraint |

Owner's read ("memetics is likely at its limit") is consistent with the data.
The question round 2 must answer is not "is there more to find" but **"what is
the cheapest experiment that could still change a sentence in the report — and
is it affordable?"**

### 6.2 Proposals

| rank | proposal | change | EV | cost | impl | score | decisive experiment | kill / pass |
|---|---|---|---|---|---|---|---|---|
| **1** | **Freeze the science line, justified by power arithmetic** (recommended) | no new data, no new estimators; freeze header + a one-page decision record; the printed report and increment stand as the artifact | 5 | 1 | 0 | **5.0** | for each remaining candidate claim, compute n at the pre-registered 80 % power and compare with the data on disk: (a) panel bridge at +0.008 needs MDE 0.008 ⇒ ~32× the positives (2 226 vs 70) ⇒ ~23 000 test item-days vs 735 ⇒ **~1 500 days** at 15/day; (b) events replication needs ≥460 first-time-topic positives (2× today) from a **different** corpus (the current one is fixed); (c) the only representation lever left (pretrained Chinese encoder) needs network. If (a)-(c) are all unaffordable, **no experiment can move the headline** | any candidate whose required n is ≤ 1.5× available data **and** whose effect would change a report sentence ⇒ do that one instead of freezing (nothing on the list qualifies as of today) |
| **2** | **Pivot to attribution/watermark tooling with a scope test** | ship the detector as an audit tool (`/api/memetic/watermark/verify` style), claim scope fixed by the paraphrase curve, not by the lab numbers | 4 | 2 | 2 | **2.0** | 60 texts × 5 paraphrase levels (verbatim, light, medium, heavy, structure-only), detector and threshold fixed, FPR ≤ 1 %: report TPR per level. **Pass for a "provenance audit" claim: TPR ≥ 0.7 at levels 0–1**; the level where TPR < 0.5 is published as the scope boundary | TPR at level 1 < 0.5 ⇒ the tool is verbatim-only; still shippable, but the claim must say "verbatim/near-verbatim provenance", never "AI-text detection". Paraphrase generates locally on the 8B (≈10 s × 300 ≈ 50 min) |
| **3** | **One last high-information experiment: mark-vs-unmarked as a treatment** | the only association→causation step available: same content, marked vs unmarked, in a channel the team may publish to; outcome = detector + spread | 3 | 3 | 3 | **1.0** | **Not cheaply testable.** Requires a controlled channel with ethics clearance and ≥1 000 exposures; cost 3 and a permission we do not have. Keep **sealed** | restart condition: a channel with ≥1 000 exposures and clearance. Do not start before then |
| **4** | **Replicate bridge on a new corpus with adequate power** | a second time-stamped event corpus, pre-registered, ≥460 first-time-topic positives | 3 | 3 | 3 | **1.0** | **Not cheaply testable**: no second corpus on disk; collection is a multi-week network job and the 2026 panel is 32× under-powered for +0.008 | restart condition: a second corpus with dates and ≥460 first-time positives. Until then any "bridge replication" would be a coin flip sold as a result |

### 6.3 The decision rule (write it down, then obey it)

1. Run **#1** (one hour). If it returns "no affordable experiment can move the
   headline" — the expected outcome — **freeze the science line now**: change the
   document header to `CLOSED (negative)`, keep the report as the published
   artifact, and stop new memetics datasets/estimators.
2. Run **#2** once (~1 day). If it passes the scope test, the line continues as
   **tooling with a bounded claim**; if it fails, publish the instrument as a
   method result and end. Either way the *science* stays frozen.
3. **#3/#4 stay sealed** until their restart conditions exist. They are the only
   two experiments that could produce a new positive claim, and both are
   unaffordable now — which is exactly what the freeze records.

This is not "giving up on a differentiator"; it is converting an unpublishable
maybe into (a) a clean negative result with tight CIs and 13 pre-registered
refutations, and (b) one working instrument with a measured scope. Both are
assets; another underpowered panel run is not.

---

## 7. Not cheaply testable (named, costed, and sealed)

| idea | why it cannot be tested cheaply | what would reopen it |
|---|---|---|
| **>80 % sustained on a 12 GB / 24 GB tier** | requires renting the box; the tier matrix is arithmetic, not measurement (`memory_and_scheduler.md:305-316`) | a rental with ≥12 GB VRAM; then the same run-A protocol at weight 0.85 |
| **Managed-memory oversubscription safety** | the test *is* the TDR; on the production card one thrash resets every CUDA context (`:158-165`) | a dedicated (non-production) card, tier ≥ 12 GB, pool ≤ 25 %, never on the production card |
| **Real GPU kernels for the vision/audio encoder** | no CUDA provider in the shipped onnxruntime (providers `Azure,CPU`), free VRAM 85 MiB; the 10-image GPU gate *skips* (`deployment_ready_completion.md:172-203`) | a box with a CUDA/DirectML provider and ≥1 333 MiB free; then the 10-image isolation gate must **PASS**, not skip |
| **Real BPU execution (RDK X5 hbDNN)** | 324 strict-mode cells are declared-bpu/gpu on an x86 host with no hbDNN runtime; they are honest cpu fallbacks (`:240-250`) | an X5 with the compiled `.bin` + runtime; then run the strict-mode matrix |
| **Hub T ≥ 64 with 5+ real boundaries** | superseded by T1 #1 unless the paired test lands in the ambiguous band; cost 3 | T1 #1 middle band, or a real multi-action dataset |
| **Memetics causal treatment / second corpus** | §6.2 #3/#4: channel/permissions and a corpus that does not exist | as stated there |
| **The image-head flip's production effect** | the model quality is proven, but the process-wide concept-space switch needs a fresh store and a maintenance window; it is a *quality* decision with a known hazard | one maintenance window with a fresh store + the 2 000-image A/B |

---

## 8. Master ranking (all 24 proposals, one deferred)

| score | idea | target | EV | cost | one-line decisive test |
|---|---|---|---|---|---|
| **5.0** | Rows: mission-clustered re-analysis | T2 | 5 | 1 | re-bootstrap 72 runs by mission (8 clusters) |
| **5.0** | Hub: paired multi-action falsification | T1 | 5 | 1 | Δdominance composite vs its own segments |
| **5.0** | Util: weight sum 0.52 → 0.85 | T3 | 5 | 1 | 90 s lease demo, util ≥ 80 %, health ≤ 54 ms |
| **5.0** | Latency: warm encoder via `ServerClient` | T4 | 5 | 1 | 50-image index ≤ 8 s, query p95 ≤ 300 ms |
| **5.0** | Status/report activation + SLO soak | T4 | 5 | 1 | status p95 ≤ 50 ms under 4 blocked reports |
| **5.0** | Memetics: freeze by power arithmetic | T5 | 5 | 1 | required-n vs available-n for every candidate |
| **4.0** | Reference-source policy + parser freeze | T2 | 4 | 1 | 6/6 / 6/6 / 0/9 readback; replay 0.708 → ≥0.94 |
| **4.0** | Budget reserve + shrink-K + no silent drop | T2 | 4 | 1 | 20/20 ticks `rowsBudgetDropped=0`, sent==used |
| **4.0** | Warm index at boot + content-hash cache | T4 | 4 | 1 | 2nd restart ≤ 1 s, 0 re-encodes |
| **3.0** | Dominance vs distinct-action-count regression | T1 | 3 | 1 | slope < 0, R² ≥ 0.3 |
| **3.0** | Hub as `sceneKey` (dedupe product) | T1 | 3 | 1 | same-stem AUC ≥ 0.85, same-action ≤ 0.65 |
| **3.0** | CPU–GPU overlap at 80 % occupancy | T3 | 3 | 1 | CPU ≥ 90 % control **and** util ≥ 80 % |
| **3.0** | Hint cache soak (200 polls) | T4 | 3 | 1 | 0 summary calls, warm p95 ≤ 10 ms |
| **2.5** | Rows enable-by-default (96 missions/arm) | T2 | 5 | 2 | Δ ≥ +10 pp, CI lower > 0, decode ≤ +15 % |
| **2.0** | Section-boundary refresh | T2 | 4 | 2 | recall not worse, enc calls ≤ 10 |
| **2.0** | Draft gate (deferred) | T2 | 4 | 2 | accept ≥ 90 %, Δ(acc) ≥ +15 pp |
| **2.0** | Concurrent leases + coarser units | T3 | 4 | 2 | GPU-s/token ≤ 0.85× serial |
| **2.0** | Watermark scope test | T5 | 4 | 2 | TPR ≥ 0.7 at paraphrase levels 0–1 |
| **2.0** | Capacity-balanced routing (Sinkhorn) + purity guard | T1 | 2 | 1 | dominance ≤ 0.8·base with purity ≥ 0.767 |
| **1.5** | TDR/admission guard, fault-injected | T3 | 3 | 2 | 3/3 injections abort in 2 s, 0 TDR |
| **1.5** | Summary/hint off the 8B (1B RAM model) | T4 | 3 | 2 | 8B GPU-s ≤ 10 %, quality not worse |
| **1.3** | Resident scheduler service + backlog | T3 | 4 | 3 | 30-min soak, util ≥ 80 %, idle ≤ 1 s |
| **1.0** | Memetics mark-vs-unmarked treatment | T5 | 3 | 3 | **sealed** (needs a channel) |
| **1.0** | Memetics bridge replication on a new corpus | T5 | 3 | 3 | **sealed** (needs 2× positives) |

---

## 9. One week, in the order the scores imply

| day | work | cost | why here |
|---|---|---|---|
| 1 | T2.1 clustered re-analysis · T2.3 parser replay + source control · T5.1 power audit | 1+1+1 | three answers in one day; two of them can kill a planned spend |
| 1 | T4.1 fixed-cost probe (§5.1, **done here**) + warm-encoder build and 50-image test | 1 | the probe is already conclusive; the build is half a day |
| 2 | T1.1 extraction (24 composites + 72 segments) and the paired probe | 1 | one afternoon, closes or reopens the hub item |
| 2 | T1.3 same-stem extraction (240 clips) reusing the same extractor | 1 | piggybacks on day 2's pipeline |
| 3 | T3.1 weight 0.85/0.95 runs · T3.4 CPU overlap piggyback | 1 | the only >80 % question that is cheap |
| 4 | **maintenance window**: T2.4 budget activation + T4.4 status/workers + T4.3 hint (+ image-head flip if a fresh store is ready) · then the 10-min soak and one 16-token memo mission | 1 | one restart for everything already tested in isolation; run the row golden 39/39 after it |
| 5–6 | T2.2 96-missions/arm (288 runs) · T5.2 paraphrase scope test | 2+2 | the two decisions that need powered data |
| 7 | pre-register the next round from what passed; write the T5 decision record | 0 | keeps the rule: no adoption without its experiment |

Not this week: T3.2/T3.3/T3.5 (need a client change or a service), T2.5/draft
gate (need the 96/arm baseline first), T4.2/T4.5 (depend on T4.1).

---

## 10. Do-not-do list (earned this round)

1. Do not re-run the rows **delivery** gate — it passed in the live log
   (10/10 `sent=16 used=16`); the live loss is budget.
2. Do not default-on rows on the strength of +18.75 pp from 8 missions; the
   mission-clustered CI decides first.
3. Do not attach retrieval-derived (graphContext/gist) rows to missions; 0/9
   readback, 12/12 confabulation is a measured property of those payloads.
4. Do not re-run H1, clip-local prototypes, or any hub variant on single-action
   clips.
5. Do not quote 0.95 as an encoder defect until T1.1's paired test says so.
6. Do not launch a second GPU model, tune `-ngl` to "just fit", or enable
   managed-memory oversubscription on the production card.
7. Do not claim >80 % utilisation without a work backlog: the demo's 3.0 s idle
   was deliberate headroom.
8. Do not treat the 324 strict-mode deployment reds as a status bug — they are
   the real, unverified BPU/GPU gap; or the 649/649 honest-ready count as proof
   that GPU acceleration exists on this host.
9. Do not describe the image head as live; it is default-off and its flip has a
   process-wide concept-space hazard.
10. Do not spend on a memetics replication before the power arithmetic says it
    can move a sentence.
11. Do not add mission *reps* to raise power; add missions (MDE 22.8 pp at the
    frozen 8-mission population).
12. Do not adopt any change in this document without its §-named experiment;
    the experiment's kill line is part of the proposal.

---

## 11. Evidence and reproduction index

Everything below is a re-read; the only command run for this document is the
encoder probe (§5.1), which touched no production port and allocated no VRAM.

- **Hub**: `doc/v10.1/hub_dominance_rework.md:210-223,281-301,314-316`;
  `representation_variants_results.md:37-38,74-78`;
  `rows_producer_and_path.md:343-397` (H1); caches
  `build/tmp/video_meme_seg/live128_T16_corrected.npz` (120×16×128, keys
  `live128/labels/paths/clips/frame_mode`, verified here),
  `…_heldout60_corrected.npz`; tools `tools/hub_rework_probe.py`,
  `tools/video_meme_segmentation.py`, `build/tmp/hub_h1_20261125/h1_probe.py`;
  dataset `runtime_store/datasets/video/hmdb51` (6 766 avi, 1 297 stems with >1
  clip — counted here).
- **Rows**: `doc/v10.1/rows_ab_relevance.md` (arm definitions, gates);
  `why_reconsiderations.md:27-38,54-55`; `rows_producer_and_path.md:26-37,59-67,
  148-165,190-237,246-291,314-339`; `rows_readability.md:190-216,244-267`;
  `rows_loss_fix_20261125.md:13-22`; code seams
  `module_overrides/llama_split_backend_client.cpp:1023-1213,1689-1716`,
  `main_hub_parts/112_section_before_contexthint.inc:380-394`,
  `row_producer_gates.hpp`, `phoenix_ui_status.hpp`, `mission_attachments.hpp`.
- **Utilisation**: `doc/v10.1/memory_and_scheduler.md:57-75,95-113,158-198,
  280-341,344-397,444-477`; artifacts `build/tmp/util_20261125/{scheduler.py,
  demo.py,vram_tier.exe,results/}`.
- **Latency**: `system_status_hang.md:11-31` (restart procedure in its §9); `thread_and_wait_idle.md:13-39,
  §7`; `ui_i3_consumer_20261124.md:179-198,214-217`; `why_reconsiderations.md:67`;
  code `local_onnx.cpp:420-600` (one-shot `_popen`), `tools/local_onnx_runner.py:86,
  103,139-146`, `video_model.cpp:644-672`, `hint_cache.hpp:77-105`.
  Probe run for this doc (private, a few seconds of CPU): imports 0.785 s, session load 0.845 s,
  `session.run` batch 1 0.095 s, input `[1,3,224,224]` static, providers
  `Azure,CPU`, model `runtime_store/models/additive_jepa/vision_encoder/best.onnx`.
- **Deployment**: `deployment_ready_completion.md:14-30,172-203,240-250`;
  `deployment_ha_audit.md`; `deployment_matrix_oracle_fix.md`.
- **Image head**: `image_head_mlp_loader.md:19-31,362-395,434-459`;
  `why_reconsiderations.md:127-179`.
- **Memetics**: `meme_hub_transmission.md:30-37,225-283,329-346,429-435`;
  `memetics_report_increment.md:13-101,168-178`; `memetic_multiview.md:205-228`;
  `memetic_watermark_design.md:369-417,671-679`.

### One honesty note

Of the **24** items in §8, **three** are activation of code that is already
written and sidecar-verified (row budget/counters/fail-closed, bounded status +
8 workers, hint cache) and the other twenty-one each need their named
experiment; the optional image-head flip (§5.3) is a fourth activation whose
quality gate is met but whose production effect is untested. None of the four
becomes "adopted" because it exists — they become adopted when the one restart
happens and the §9 soak plus the 16-token memo mission pass on the running
image. That is the same rule applied to the other twenty-one.
