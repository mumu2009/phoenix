# Architecture ideas — five targets, ranked with a decisive cheap test each

Status: **ideas document only.** Read-only on production; no build, no git, no
`compile.bat`, no process touched. Every number below is quoted from an existing
v10.1 artefact; nothing was re-run for this document. Round date: 2026-11-25
(+08:00).

Purpose: the project has run three rounds of *measurement* (what fails, why it
failed, is the failure real). This round is about **which representation /
routing / readiness changes would change the outcome**, ranked by expected
value ÷ cost, with the one cheapest test that decides each.

### How to read the tables

- **Cost**: `1` = ≤ half a day using caches/tools that already exist, no
  rebuild; `2` = 1–3 days, one small source change or one new extraction;
  `3` = 1–2 weeks, new population/data or new pipeline.
- **EV**: 1–5, expected value *if the idea works* (5 = changes a product
  decision or unblocks a channel; 1 = nice-to-have).
- **Score** = EV ÷ cost. Ties are broken toward the idea that unblocks others.
- **Decisive test**: the cheapest experiment whose *failure* kills the idea.
  It is deliberately not the full re-run.
- A test that cannot fail is not listed.

### The measurement baseline this document rests on

| fact | number | evidence |
|---|---|---|
| hub dominance, clean frames, discovery / held-out | **0.951 frame / 0.933 segment**; 0.815 / 0.820 | `doc/v10.1/hub_dominance_rework.md:281-286` |
| clip-local & per-segment prototypes | **all fail, and move dominance the wrong way** (−2.0 / −3.2 / −0.2% discovery) | `hub_dominance_rework.md:210-223` |
| remove the static component (A1/A2) | dominance −49% / −56% **but B/I −34% / −38%** | `representation_variants_results.md:37-38` |
| within-clip structure | pairwise cosine 0.919, frame→clip-mean 0.961, local prototypes 0.970 ≈ clip mean | `hub_dominance_rework.md:314-316` |
| rows add-on / substitute (16-token memos) | **+18.75 pp [+3.12,+34.38] / +21.88 pp [+9.38,+37.50]** | `why_reconsiderations.md:35-38` |
| rows in production today | **zero effect** — split path off, `context_units` ignored by the handler | `w4_context_units_design.md:41-54` |
| memetic multiview | join R² **0.0299**, delta +0.0068 [+0.0037,+0.0169]; Shapley 28.9 / 64.8 / **6.3%** | `memetic_multiview.md:205-228` |
| deployment matrix | **216 real false-ready**, 108 probe false-negatives, remote **0/567**, gRPC/WS **no code**, **73** behaviour classes | `deployment_ha_audit.md:52-64,168-171,214`; `deployment_matrix_oracle_fix.md:80-89` |
| served UI bundle | 317,790 B dated **2026-10-18**, **zero** occurrences of `/api/status/panel` or `/context/hint` | `079project_frontend/build/static/js/main.47aa52b5.js` (verified by grep) |

---

## 0. Top 5 ideas overall

Ranked by EV ÷ cost with a tie-break toward unblocking other work.

| # | idea | target | EV | cost | decisive cheap test | failure that kills it |
|---|---|---|---|---|---|---|
| **1** | **Row-channel delivery gate** — route mission calls through the split/unit path when `context_units` is non-empty, reserve unit positions in the token budget, strip trailing code fences in the deliverable parser, and hard-assert `context_units_used == sent` in the reply JSON | T2 | 5 | 1 | one mission on the 16-token memo rig; reply must carry `context_units_used=16` and all four values (today: `text_path=completion`, `used=0`) | `context_units_used` still 0 or the four values are missing → the +18.75 pp was a rig artifact |
| **2** | **Multi-action T≥32 falsification** — 120 concatenated 3-boundary HMDB clips, require segmentation B/I ≥ 2.0 first, then re-run the exact §0.2 hub metric | T1 | 4 | 1 | cached 128-d encoder + `tools/hub_rework_probe.py`; ~3 min extraction + probe | baseline dominance stays ≥0.9 on multi-action clips ⇒ 0.95 is representational, not content |
| **3** | **Honest readiness oracle** — one `ReadinessReport` (requested vs selected, reason), `/api/health` returns 503 until ready; plus a closed connection-method enum that fails unsupported configs at load | T4 | 5 | 2 | honest-oracle matrix re-run: false-ready must go 216 → 0; negative control `localBackend=bpu` on x86 must report `ready=false, reason=fallback` | the oracle still can't distinguish declared from selected for any component → the count is structural, not fixable by a status struct |
| **4** | **Hot-search lifecycle forecasting** — the archived hot-search parquet already holds **108,809** dated events with peak/λ/half-life; predict late-life outcome from content + early-life features, date-split | T3 | 5 | 1 | local parse of the two `parquet.gz` files + existing `item_features()`; train ≤2024-06, test ≥2024-07 | AUC ≈ 0.5 / R² ≤ 0 on the held-out period ⇒ the content→spread direction is dead even with time |
| **5** | **Ship the panel + boot progress** — rebuild the CRA bundle (the panel exists in source and in the exe, not in the served JS) and expose the warmup counter (`i/total`, currently stdout-only) as `boot` in `/api/status/panel` | T5 | 5 | 1 | `grep -c "status/panel" build/static/js/main.*.js` > 0 and a fresh-boot panel shows non-zero live tiles within 30 s | after rebuild the panel shows zeros/absences (e.g. `load` is a hardcoded 0.0 on Windows) ⇒ the "intelligent" feel needs backend metrics first |

Why this order: #1 is the only item that converts the strongest measured effect
into an existing channel and it costs a day. #2 ends a three-round dead end
either way it lands. #3 (readiness) ranks **above its score on purpose**: a
product claim that is currently false outranks a speculative gain, and it is the
item that makes "any configuration" honest. #4 is the differentiator's one shot
at being predictive. #5 is the cheapest *visible* return and is already built —
it is last because its value is perceived, not architectural.

---

## 1. HUB DOMINANCE ≈ 0.95 — break the single-direction bottleneck

### 1.1 What the repo actually established (and what it did not)

Three facts are settled and one is not:

1. **The hub is the clip's static direction, not the prototype set.** Frames
   inside a clean clip are near-collinear (pairwise cosine 0.919, 0.961 to the
   clip mean) and *locally fitted* prototypes sit at 0.970 to that mean
   (`hub_dominance_rework.md:314-316`). Whatever vocabulary you fit, there is one
   direction.
2. **Every prototype-layer change has failed forward.** Clip-local k-means and
   FPS and per-segment prototypes all *increase* dominance on the discovery set
   and are neutral at best on held-out (`:210-223`). Removing the static
   component halves dominance but costs 34–38% of boundary contrast
   (`representation_variants_results.md:37-38`). A larger vocabulary "wins" only
   as a bin-granularity artifact (`hub_dominance_rework.md:241-259`).
3. **The 4096-d path is not the fix**: on the same 40 clips, 4096 gives
   dominance 0.9469 vs 128's 0.9625 while giving 2.06× the boundary contrast
   (`representation_variants_results.md:74-78`). More dimensions does not
   disperse the hub.
4. **Not settled: whether 0.95 is a content property.** All of this was measured
   on 2-second, single-action HMDB clips whose own segmentation fails its
   validity criterion (B/I 1.3 / 1.2 vs the documented ≥2.0,
   `hub_dominance_rework.md:289-301`). On single-action clips, "one dominant
   meme" is *correct*. The metric is close to tautological there.

The brief reports 4,056 emitted rows all pointing at the clip's static direction.
The repo's smaller-K counterpart is the 16-row packet: pooled pairwise cosine
0.753, top Gram eigenvalue 73.6% of variance, **participation ratio 1.76 of 16**,
order-invariant (`unit_rows_signal_tracing.md` §0.4), and the same rows at the
shipped norm (≈24.6) collapse generation into a generic prior while at norm 0.55
they carry only an image-gist prior. That is the same pathology as the clip hub
observed at the *producer* rather than at the encoder — which is why proposal
1.4 matters.

### 1.2 Proposals

| rank | proposal | representation / routing change | why it attacks the bottleneck | EV | cost | score | decisive cheap test |
|---|---|---|---|---|---|---|---|
| **1** | **Content-property falsification (H2)** | none — a measurement change: T=32/64 clips with 3 *known* boundaries, concatenated from local HMDB51 (`runtime_store/datasets/video/hmdb51`) | Separates "one dominant direction because one action" from "one dominant direction because the encoder"; validates the segmentation the hub metric depends on | 4 | 1 | **4.0** | 120 concatenated clips, `-vsync 0` extraction, existing probe; **gate 1: js_p75 B/I ≥ 2.0 and boundaries recovered at known joins; gate 2: baseline dominance**. ≤0.8 ⇒ 0.95 is content; ≥0.9 ⇒ representation |
| **2** | **Two-channel static/dynamic emit (H1)** | emit **one** static/scene row per clip from `x̄`, and **per-segment dynamic rows** from `r_t = normalize(x_t − x̄)` with prototypes refit on residuals; score dominance **on the dynamic channel only**, B/I on that channel | The static component carried both the hub (+49–56%) and 34–38% of B/I; separating it into its own channel is the only untested variant that keeps boundary contrast out of the per-segment competition | 4 | 1 | **4.0** | offline on `build/tmp/video_meme_seg/live128_T16_corrected.npz`: compute residual-channel dominance + B/I in minutes; pass if dominance ≤ 0.8·0.933 **and** B/I ≥ 0.9 |
| **3** | **KPI reframe + dominance-vs-segment-count test** | adopt corpus-level distinct-id coverage and per-segment novelty as the product KPI; keep per-clip top-1 as a diagnostic only | If dominance is (nearly) a function of "how many distinct things happen in the clip", per-clip top-1 was never the right target for a dedupe/novelty layer; the product question is "does the corpus see enough distinct memes", not "does clip i see 2" | 3 | 1 | **3.0** | from the existing per-clip JSON, regress dominance on segment count / distinct mapped ids; if dominance falls monotonically with diversity, the KPI is content-coupled and should be reframed (no code change) |
| **4** | **Row-set diversity constraints at the producer** | before emit, enforce: (a) participation ratio ≥ K/4 (4 at K=16; today 1.76), (b) max pairwise cosine ≤ 0.90, (c) ≥3 distinct shared-vocab ids per packet (today 1), (d) per-row norm pinned to the model's token-embedding scale 0.55 ± 10% (today ≈24.6 destroys generation), (e) one row per position, **no repeated row ×16**, (f) on violation emit `rowsDiversityShortfall` in window5 status | The producer, not the encoder, decides whether 4,056 rows carry 1 direction or 40; (d)+(e) are separately demonstrated failure modes, not hypotheses | 5 | 2 | **2.5** | A2 rig: `gold` rows **repeated ×16** vs `gold` rows **distinct in order**, same content/norm/budget; if distinct-order ≈ repeated-order the constraint is cosmetic; if distinct wins, ship it |
| **5** | **Capacity-balanced segment routing** | replace global argmax with per-segment routing to a top-k prototype subset under a **balanced assignment** (Sinkhorn, uniform marginal) so no single id can win every segment; add a purity gate (clip modal-id vs action-class purity is currently 0.608 / 0.767) | Dominance is partly a *metric* of an unbalanced argmax competition; capacity routing makes the metric bounded by construction, and the purity gate prevents it from being a pure relabelling | 3 | 2 | **1.5** | offline over cached `P_t`: Sinkhorn with uniform marginal; report dominance drop **and** class purity. A dominance drop with purity at/below 0.608 is a relabelling, not a fix |

### 1.3 Reading the ranking

**Do 1 first, and be willing to close the item.** It is the only test that can
turn "0.95" from a failure into a scoping statement, it costs an afternoon, and
it is a prerequisite for 2 and 5 because both need a segmentation that passes
B/I ≥ 2.0. If multi-action clips already show baseline dominance ≤ 0.8, the
correct architecture decision is to **accept dominance as a content property**,
stop all representation-layer work, and move the KPI to corpus coverage (idea 3).
That is a real outcome, not a defeat.

**Do 2 offline before building anything.** H1 is the one untested variant, but
A2 bounds its risk: removing the static component cost 34–38% B/I. The
difference H1 claims is that it *keeps* the static channel for boundary contrast
and measures B/I inside the residual stream. The cached npz decides this in
minutes — no server, no product change.

**Idea 4 is the production lever.** If multi-action clips pass, the remaining
question is why the *emitted rows* are one direction even when the frames are
not. The producer gates are cheap, observable, and directly contradict three
measured degeneracies (PR 1.76, norm 24.6, order-invariance).

**Do not do**: clip-local prototypes (P1/P2/P3, `hub_dominance_rework.md:210-223`),
a larger K (bin artifact, `:241-259`), or the window-5 pilot on the old C result
(void under the shared vocabulary, `:266-275`). Native-vocabulary numbers may not
be quoted (`:241-259`).

---

## 2. ROW CHANNEL PRODUCTIZATION — from the 16-token rig to real missions

### 2.1 What the rig proved

- Rows computed from the mission's **own** reference text, in token order, at
  the tip, at norm 0.55, add **+18.75 pp** over the same text in the prompt and
  substitute for the text at **+21.88 pp** (`why_reconsiderations.md:35-38`;
  `rows_ab_relevance.md` §1–§4).
- The effect is **completeness / instruction-following, not knowledge**: in
  7/24 `PROMPT` runs the model stops after the first of four required values.
  Rows fix "finish the list", not "know the fact" (`why_reconsiderations.md:37-38`).
- The first rows A/B was a **payload** failure (foreign gist-pooled media rows,
  0/9 readback) plus an **instrument** failure (a trailing code fence destroyed
  7/24 deliverables); the KEEP verdict only exists after both were removed
  (`why_reconsiderations.md:27-38,54`).
- The population is 8 missions × 3 reps ⇒ **MDE 22.8 pp**, pseudo-replicated
  (reps of the same 8 memos), with a post-hoc reply-head rescue
  (`why_reconsiderations.md:55`).
- **Today the channel is not wired**: mission calls take
  `llamaTextChat → /completion` (456 `text_path=completion`, 0 `pack_prompt`),
  and even on the split path the vendor handler ignores `context_units`
  (`w4_context_units_design.md:41-54,21-27`).

### 2.2 Proposals

| rank | proposal | design | where it plugs in | EV | cost | score | decisive cheap test |
|---|---|---|---|---|---|---|---|
| **1** | **Delivery gate (must precede everything)** | enable split for mission calls when `context_units` is non-empty; reserve `unit_count` positions in `fitPromptToTokenBudget`; strip trailing code fences in the deliverable parser; return `context_units_used` and *assert used == sent*, failing closed | `main_hub_parts/112_section_before_contexthint.inc:390-395`; `module_overrides/llama_split_backend_client.cpp:770+`; `116_section_tail.inc:721` | 5 | 1 | **5.0** | one mission on the memo rig: reply JSON must show `context_units_used=16` and all four values; today it shows `used=0`/no unit block |
| **2** | **Attachments-first reference, with a readability positive control** | rows come only from the exact text the mission must read: `attachments.json` matrix artifacts (`matrixKey/matrixRows`, atomic RMW already exists) or an explicit memo; retrieval-derived rows (graphContext/gist) are barred until they pass the 6/6 readback gate | `mission_attachments.hpp:98-112`; `rows_readability.md` §7.7; `rows_ab_relevance.md` §4 | 5 | 1 | **5.0** | 3 sources × 2 texts through the shipped tip interface: expect attachment/memo rows **6/6** literal readback, retrieval-gist rows **0/9** (the historical number) |
| **3** | **Pick mission types by the measured mechanism** | first mission class = **format-constrained extraction from a short reference** (memo fields, incident log, config delta, clause table) where "list all N" is the failure mode; defer open-ended writing | selection only | 4 | 1 | **4.0** | 3 task families × 8 missions on the rig: rows should move *completeness* only in the "list all N" family; a uniform lift across families contradicts the stated mechanism |
| **4** | **Draft gate (speculative-decoding shape)** | rows **draft**, text **verifies**: one 1-token rows-only forward gives the draft first token of the required value; the tick is accepted only if (a) all fields are present and (b) the draft token matches the emitted first value; reject ⇒ text-only for that section, log accept/reject | `llama_server_mods/phoenix_vendor_733dd8df.patch:825-863` already counts draft/accept/reject for sampling; this reuses the shape for *content admission* | 4 | 2 | **2.0** | 24 rig runs: report Δ exact-match split by accept/reject. Pass if accepted ≥ 90% and Δ(accepted) ≥ +15 pp while Δ(rejected) ≈ 0 |
| **5** | **Section-boundary refresh** | rebuild the row packet once per deliverable section (on a new `## ` heading), from that section's reference span, instead of per tick; the GNN outline already supplies the sections (`buildMissionOutline`, `outlineSize=12`, cached by goal) | `main_hub_parts/111_class_gatewayserver.inc` deliberator + `114 buildMissionOutline`; `mission_experience.hpp` | 4 | 2 | **2.0** | one 6-section mission: instrument `/phx/enc` calls (must be 6, not 60) and per-section field recall vs per-tick refresh vs no rows |

### 2.3 The evaluation protocol that would justify default-on

The current rig cannot support a default-on decision: 8 missions × 3 reps has
MDE 22.8 pp (`why_reconsiderations.md:55`) and treats reps as independent when
they are not. Three tiers, each with a pre-registered kill:

| tier | population | runs | primary statistic | gate to proceed |
|---|---|---|---|---|
| **T1 rig** (hours) | 24 synthetic memo missions (3 task families × 8) × **4 reps** = 96/arm | 288 | paired per-mission Δ field-completeness, **cluster bootstrap by mission** | Δ ≥ +10 pp and CI lower > 0 |
| **T2 real missions** (1 day) | 24 real missions (extraction / summarization / code-edit) × 3 reps | 144 | field completeness (primary), rubric (secondary), decode tokens | Δ ≥ +10 pp, CI lower > 0, **decode cost ≤ +15%** (first A/B was +28.5%) |
| **T3 default-on soak** (1 week) | 20% traffic | — | parse-fail rate, deliverable length, tool-call failure, decode/token | parse-fail ≤ 2% and decode cost ≤ +20%, else revert |

Rules: the **mission is the unit**, reps are nuisance (this is the fix for the
pseudo-replication); the parser and the fence guard are frozen before T1; every
arm logs `context_units_used`; and the *decision* statistic is the deployment
statistic (reply-level completeness), not the deliverable file.

---

## 3. MEMETICS AS THE LEADING EDGE — three decisive experiments

### 3.1 What is actually there

- 12,034 records / **10,814** in the three-view join; held-out R² 0.0299, join
  delta +0.0068 [+0.0037,+0.0169]; Shapley structural 28.9% / word 64.8% /
  **meme 6.3%** (`memetic_multiview.md:205-228`).
- The pooled number is **not one model**: per-source join R² is OpenAlex
  +0.1642, Stack Exchange +0.1028, Hacker News −0.0095, hot-search +0.0002
  (`:252-257`). Cross-sectional.
- Two handicaps are documented in the doc itself: the graph tables are built on
  all items (word R² is an **optimistic upper bound**, `:297`), and the meme ids
  are **stand-ins** (`cue:*`, `tok:*`), not the product extractor's ids (`:143,299`).
- `R = 0.7699` [0.7299, 0.8195] is an **index**, not an outcome prediction
  (calibration held-out R² 0.0030, `memetic_demo_highR.md:59-76`; labelled as one
  view's index in `memetic_multiview.md:291-293`).
- The watermark is a **measurement instrument**: measured p_bg 4.15e-5, 14.56
  bits/marker, I_eff 40 bits, WSI 21.88 [14.95,23.88], detection 0.292 at 10%
  copy depth and 0.767 at 25% (`memetic_watermark_design.md:369-417`).
- **The data is richer than the analysis used**: the archived
  `modelscope_hotsearch` parquet holds **108,809 dated events** (2022-07-24 →
  2025-07-31) with fitted `peak`, `lambda`, `half_exp`, `r2_exp`, `n_pts` and the
  trend-episode index `seg`; a second table holds **49,156** dated units with
  `subs`/`acts`/`cid` (40,668 communities), `half` and `n_seg` — i.e. a lifecycle
  outcome, a topical community and a date per row, already on disk
  (`doc/v10.1/memetic_data/raw/modelscope_hotsearch/*.parquet.gz`, schema
  verified read-only for this document).

### 3.2 The three decisive experiments

| rank | experiment | question it decides | data it needs (already local?) | EV | cost | score | decisive test |
|---|---|---|---|---|---|---|---|
| **1** | **Lifecycle forecasting** | Does *time* buy predictive power that content does not? Predict late-life outcome (peak bucket / half-life class) from content + early-life features, **date-split** (train ≤ 2024-06, test ≥ 2024-07) | ✅ the two `parquet.gz` files; `event_id` = `date_text`, so `item_features()` joins directly; chain table gives `cid`/`n_seg`/`half` per unit | 5 | 1 | **5.0** | held-out AUC/R² vs the content-only baseline (structural 0.0136 pooled). AUC ≤ 0.5 on the date split ⇒ temporal modelling on this corpus is dead, and the next move is new data, not new features |
| **2** | **Product-meme-id re-score** | Is "meme 6.3%" a property of memetics or of the `cue:`/`tok:` stand-in? Re-run the join/Shapley with the product extractor's ids (`TextMemeProducer` tf/df lattice, hub damping, 1-hop expansion) | ✅ 10,814 archived texts + `meme_producer.cpp:144-337`; CPU only, no network | 5 | 2 | **2.5** | same 5 folds, same y: if meme share stays ≤ 10%, the differentiator's representation is genuinely weak; if it moves ≥ 15%, the headline is an instrumentation artifact and every downstream "memetics doesn't predict" sentence must be requalified |
| **3** | **Prospective 24 h panel + exposure** | Does the model predict *forward*? Freeze it, re-collect after 24 h, join on `item_hash`, y = residualized Δlog(outcome) given age; add exposure = the item's `cid` community activity and cross-platform first-seen time of its memes | ⚠️ needs a second collection (tool exists, single-shot today) + first-seen table from the chain `date` column | 4 | 2 | **2.0** | precision@10% on tomorrow's top decile vs base rate, with a *strictly earlier* feature window. Lift ≤ 1.2× ⇒ the item-level content view cannot forecast; the programme moves to exposure/network or stops |

**Why exactly these three.** (1) fixes the outcome, (2) fixes the representation,
(3) fixes the evaluation — the three independent reasons the current R² is 0.03.
Doing (2) without (3) re-measures a cross-section; doing (3) without (1) predicts
a level that is mostly age; doing (1) without (2) can "win" with word features
and leave the meme track unvalidated forever.

**Not ranked, but the only causal edge available:** use the watermark as a
**treatment variable** — same content, marked vs unmarked, in a channel the team
is allowed to publish to, with the detector as the outcome. It is the only design
that can move from association to causation, but it needs a controlled channel
and is defeated by paraphrase (`memetic_watermark_design.md:671-679`).
Cost 3; keep it behind the three above.

**Do not quote**: Shapley shares as "share of the real cause" (`:230`), the
per-genre shares for HN/hot-search (undefined, `:261-275`), or `R=0.7699` as a
prediction of spread.

---

## 4. DEPLOYMENT / HA — the smallest set of changes that makes "any configuration" true

### 4.1 What the audit proved

- 649 enumerated configs (`3·3·3·3·2·2·2 + 1`) collapse to 61 after port
  normalisation, **3** that run the data path and **1** behaviourally distinct
  (`deployment_ha_audit.md:24,168-171`).
- **216 real false-ready** = 4 cells × 54: the legacy oracle (all four
  `ready=true`) passes, the honest one fails; `ready` for video is *file
  existence* (`video_model.cpp:720-745`), while the factory silently swallows a
  declared bpu/gpu and forgets the request (`:1138-1153`).
- **108** of the old "324 reds" are a stale audio probe, not a runtime failure
  (`why_reconsiderations.md:62`; `audio_model.cpp:1454-1478`).
- **remote 0%**: 567/648 configs carry a remote record, 0 endpoints contacted;
  `ForceLocalGuard` rewrites 487/649 (`deployment_ha_audit.md:52-55,207-208`).
- **gRPC/WebSocket are strings, not transports**: 216 configs each carry them,
  no transport code exists, and `RemoteEndpoint.method` is never branched on
  (`model_deployment.hpp:105`; `deployment_ha_audit.md:214`).
- `/api/health` is `{"ok", true}`, stateless (`main_hub_parts/116_section_tail.inc:2063-2074`);
  the matrix is excluded from the green gate by `-DeploymentMatrix*`
  (`deployment_ha_audit.md:56-60,219`).

### 4.2 Proposals

| rank | proposal | change | EV | cost | score | decisive cheap test |
|---|---|---|---|---|---|---|
| **1** | **Capability-validated configuration** | closed enum for `connection ∈ {inproc, http-json, grpc, ws}` with an implemented-capability registry; a config naming an unimplemented method **fails at load**; the generator only enumerates implemented capabilities | 4 | 1 | **4.0** | regenerate the matrix: expect 216 unsupported cells to become *load errors*, and 0 configs claiming a method that cannot be dialled |
| **2** | **ReadinessReport, one oracle** | `{state: starting\|ready\|degraded, components:[{id, requested, selected, ready, reason, sinceMs}]}`; `ready = ready && selected == requested` unless an explicit fallback policy records the reason; `/api/health` returns 503 while starting; model status reports requested **and** selected | 5 | 2 | **2.5** | honest-oracle matrix re-run: false-ready **216 → 0**; negative control `localBackend=bpu` on x86 must be `ready=false, reason=fallback`; "model not loaded" must be `ready=false` |
| **3** | **Matrix as a CI gate with a behaviour budget** | matrix runs in CI (not `-DeploymentMatrix*`), asserting: schema-valid status per config, one honest oracle per class, **behaviour-class count ≥ 73**, false-ready = 0 | 4 | 2 | **2.0** | run it: the distinct-class count after the oracle fix was 12 (`deployment_matrix_oracle_fix.md:106-146`), not 73 — the gap is the finding |
| **4** | **Supervised restart, readiness-gated** | supervisor probes the readiness doc (not pid/port), reaps the pid tree *and* verifies the port is free, and the wrapper's 5-failure recycle reads the same doc; move WAL checkpoint outside the writer lock (88.1 s boot wedge, `warmup_gate_fix.md:129-183`) and split `stateMu_` off the status path (`system_status_hang.md:11-31`) | 4 | 2 | **2.0** | 10× `SIGKILL -9` during checkpoint: port free < 5 s, `ready` only after warmup, **0** incidents of a killed-but-listening port |
| **5** | **One transport seam (or remove the axis)** | `RemoteEndpoint.method` becomes a dispatch key to `invoke()` implementations (http-json today; grpc/ws as adapters), **or** the axis is deleted from the generator — but it must not remain a free string | 3 | 2 | **1.5** | one remote call per declared method against a loopback stub: 3/3 must work or be rejected at load; 1/3 working with the axis still enumerated is the current state |

### 4.3 The minimum that makes the claim true

The claim is "any module can run on the host, a remote edge box, the X5, or the
client" and "any configuration is honest". The minimum honest architecture is
**#1 + #2 shipped together**:

- #1 makes *impossible configurations impossible* rather than silently
  downgraded (kills 216 cells by construction);
- #2 makes *possible-but-different configurations observable* (requested vs
  selected + reason), which is what the oracle actually needs.

Without #1, #2 just reports more lies honestly; without #2, #1 leaves the
fallback invisible. #3 is what keeps them true (a gate, not a fix); #4 is what
keeps a *restarted* process honest; #5 is the only one that could be deleted
entirely by removing the axis — which is a legitimate option and should be
priced as such (it costs nothing and removes a false claim).

---

## 5. FRONTEND / PRODUCT — intelligent in the first 30 seconds

### 5.1 The finding that dominates this target

The v10.2 status panel, hint strip and vision search **exist in source and in
the running exe, but not in the served bundle**. The file the browser loads,
`079project_frontend/build/static/js/main.47aa52b5.js` (317,790 B, 2026-10-18),
contains **zero** occurrences of `/api/status/panel`, `/context/hint`, or the
panel's labels, while the routes are registered in `frontend_server.cpp:6640-6911`
and the components are dated 2026-11-24. Everything below is therefore about
*shipping and filling* an existing surface, not inventing one.

Data that already exists without backend work: `/api/status/panel` (gateway and
llama liveness, WAL/DB sizes, window-5 row counters
`sent/widthDropped/lastMs/lastAgeMs`, newest S1 verdict, compact mission list,
hint-cache counters), `/api/system/status` (uptime, version, memory, rotation,
`window5`), `hint_cache.hpp` stats (`hits/misses/savedCalls/savedTokens`), and
`mission_lifecycle` (`pressure/state/deliverableChars/children/elapsedSec`).

### 5.2 Proposals

| rank | proposal | change | why it reads as intelligence | EV | cost | score | decisive cheap test |
|---|---|---|---|---|---|---|---|
| **1** | **Ship the panel** | `npm run build`, serve the new bundle; add a hard check that the shipped bundle contains the panel routes | The single biggest perceived gap is a stale build, not a missing feature | 5 | 1 | **5.0** | `grep -c "status/panel" build/static/js/main.*.js` > 0 **and** the panel shows live values on a fresh boot |
| **2** | **Boot progress over HTTP** | publish the warmup counter (already logged `progress i/total` at `116_section_tail.inc:9806-9819`) as an atomic in `phoenix_ui_status.hpp` and a `boot` block in the panel: "warming 7/12 · model · rows" | The first 30 seconds currently show *nothing*; a monotone progress line is the cheapest possible "it is alive" signal | 4 | 1 | **4.0** | poll every 500 ms through a cold start: progress is monotone and the `ready` transition matches `/api/health` |
| **3** | **"Now" strip — four tiles, existing fields only** | (i) selected backend + `reason` (from §4 #2), (ii) rows: `sent / widthDropped / lastMs`, (iii) hint cache: `savedCalls / age`, (iv) mission: `pressure / deliverableChars / children` | Each tile answers "what is it doing right now", which is what people read as intelligence | 4 | 1 | **4.0** | on a fresh boot all four tiles are non-zero and change within one poll after a chat request |
| **4** | **Honest latency / throughput** | p50/p95 from the existing `RequestMeter` (`lastLatencyMs/avgLatencyMs`, `product_ops.hpp:358-414`), queue depth, tokens/s from `unitPipeline.lastMs`; fix Windows `getLoadAvg` returning 0.0 | "Intelligent" is partly "responsive numbers"; several current fields are literally constant (`load` = 0, `heapUsed` == private bytes) | 4 | 2 | **2.0** | one request: `lastMs` moves, p95 > p50, load ≠ 0 on Windows |
| **5** | **Mission view with sections and diff** | show `GET /api/gnn/outline` sections, per-section deliverable growth, pressure curve, child boxes, and "what changed since last poll"; always use `/api/mission/status?compact=1` (the full route has serialised a 3.3 MB deliverable) | The mission loop is the product's most distinctive behaviour; today it is a text box that grows | 4 | 2 | **2.0** | assign a 3-section mission: section transitions appear within one poll, and no response body exceeds ~100 KB |

### 5.3 What to avoid

Do not build a new chart library, a new state manager, or a websocket for this.
The stack is plain CRA + React with no UI framework; every tile above is a
`fetch` on an existing route. The only real dependency is **actually rebuilding
the bundle**, and the only real honesty risk is shipping a tile whose number is
a constant (the current `load` stub is exactly that).

---

## 6. Cross-cutting: the seams this document assumes

| seam | file:function | used by |
|---|---|---|
| row build / pooling | `inference_unit_pipeline.hpp:40 poolUnitRows`, `:115 UnitQueryIO` | T2 #1/#5, T1 #4 |
| unit payload | `main_hub_parts/116_section_tail.inc:721 buildUnitPipelineOptions` | T2 #1 |
| mission call path | `main_hub_parts/112_section_before_contexthint.inc:390` | T2 #1/#5 |
| rows at the tip | `llama_server_mods/phoenix_vendor_733dd8df.patch` (`unit_position=tip`, `speculative`) | T2 #4, T1 #4 |
| meme producer | `meme_producer.cpp:144 TextMemeProducer`, `:389 SignalMemeProducer`, `:649` config | T3 #2, T1 #4 |
| meme frame | `memetic_frame.cpp:149 memeSetToUnitQuery` | T1 #4 |
| multiview stats | `tools/memetic_multiview_common.py:279 cv_r2_subsets`, `:319 shapley_from_subsets` | T3 #1/#2 |
| hub probe | `tools/hub_rework_probe.py` (`--mode baseline/run/reextract`) | T1 #1/#2/#5 |
| readiness | `video_model.cpp:720-745,1138-1153`; `audio_model.cpp:1275,1454-1478`; `116:2063-2074` | T4 #2 |
| status panel | `frontend_server.cpp:6640-6911`; `phoenix_ui_status.hpp`; `hint_cache.hpp:77-105` | T5 #1-#5 |

### Do-not-do list (earned, not inherited)

1. Do not re-run clip-local or per-segment prototypes; they fail on both sets
   (`hub_dominance_rework.md:210-223`).
2. Do not quote K=256 / −22.5% dominance or any native-vocabulary number
   (`:241-275`).
3. Do not run the window-5 pilot on the old C result; it is void under the
   shared vocabulary (`:266-275`).
4. Do not read `R=0.7699` as an outcome prediction (`memetic_multiview.md:291-293`).
5. Do not attribute the rows effect to knowledge; it is completeness
   (`why_reconsiderations.md:37-38`).
6. Do not add mission *reps* to raise power; add missions (MDE 22.8 pp,
   `:55`).
7. Do not add a transport axis without a transport (`deployment_ha_audit.md:214`).
8. Do not add a status tile whose number is a constant.

---

## 7. A two-week sequencing that respects the costs

| day | work | target | why in this order |
|---|---|---|---|
| 1 | row delivery gate + `used == sent` assert | T2 #1 | today the channel does not exist in production |
| 1 | `npm run build` + boot-progress counter | T5 #1-#2 | cheapest visible return; no hidden dependency |
| 2 | multi-action T≥32 extraction + probe | T1 #1 | decides whether any hub work continues |
| 2-3 | attachment/memo readability positive control | T2 #2 | the historical failure mode, made a gate |
| 3-4 | lifecycle forecasting on the local parquet | T3 #1 | decides whether time buys anything |
| 4-6 | ReadinessReport + capability validation | T4 #1-#2 | makes the "any configuration" claim true |
| 6-7 | two-channel offline test on cached npz | T1 #2 | cheap, and it is the last representation hypothesis |
| 7-8 | 24 h prospective memetic panel | T3 #3 | the only forward test; needs the day-7 freeze |
| 8-9 | draft gate on the rig | T2 #4 | turns rows from unconditional to verified |
| 9-10 | matrix CI gate | T4 #3 | keeps the honesty pair true |

---

## 8. Reproduction / evidence index

Everything here is a re-read of existing artefacts; no command was run that
writes outside this file.

- Hub: `doc/v10.1/hub_dominance_rework.md`, `representation_variants_results.md`,
  `build/tmp/video_meme_seg/{hub_rework_results_corrected.json, live128_T16_corrected.npz}`.
- Rows: `doc/v10.1/rows_ab_relevance.md`, `rows_readability.md`,
  `unit_rows_signal_tracing.md`, `unit_row_utility_rig.md`, `w4_context_units_design.md`,
  `build/tmp/rows_relevance_20261125/` (12 runs, 72 paired mission-runs).
- Memetics: `doc/v10.1/memetic_multiview.md`, `memetic_demo_highR.md`,
  `memetic_watermark_design.md`, `memetic_ab_eval.md`; raw
  `doc/v10.1/memetic_data/raw/modelscope_hotsearch/*.parquet.gz` (schema read
  read-only for this document: 108,809 lifecycle rows / 49,156 chain rows,
  2022-07-24 → 2025-07-31).
- Deployment: `doc/v10.1/deployment_ha_audit.md`, `deployment_matrix_oracle_fix.md`,
  `ops_hardening.md`, `warmup_gate_fix.md`, `system_status_hang.md`,
  `build/tmp/dm_audit_20261124/`.
- Frontend: `079project_frontend/` (bundle mtime and grep), `frontend_server.cpp:6640-6911`,
  `doc/v10.1/ui_i3_consumer_20261124.md`.

One honesty note on the brief's "4,056 rows": that row count is from the
requesting brief, not from a v10.1 artefact. The repo's same-scope measurement
is the 16-row packet (PR 1.76/16, pooled cosine 0.753, order-invariant,
`unit_rows_signal_tracing.md` §0.4) plus the 576×4096 matrix artifact. Treat the
4,056 as the larger-population replication of the same pathology; the decisive
tests in §1 do not depend on the exact count.
