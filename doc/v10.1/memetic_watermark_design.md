# Memetic watermark design — harmless, sub-critical provenance markers for the docs

Status: **design + executable screening tool, 2026-11-23; approved and applied
2026-11-24**. The user approved embedding ONLY `LX-01` and `LX-02`; those two are
embedded under that direct approval as 16 ordinary prose/code-comment sentences in
9 documentation files (the signoff template remains for future `apply --write`
runs). `MM-01`, `NM-01`, `OUT-01` and `ST-01` keep their definitions in
`watermark_registry.json` but are **not approved** and are not embedded (see the
registry `approval` and `embed_plan` blocks). Only `doc/`, `.gitignore` and `tools/`
were touched — no build, no binary, no config, no service, no git commit, no network
call.

> **Boundary.** This is an *attribution aid for documentation provenance*, not DRM, not
> licence enforcement, not a tracking system, and not a tool for targeting people. The
> markers are deliberately banal, visible, openly published, removable, and sub-critical
> in the project's own measured transmission model (R < 1 with the 95% CI upper bound
> below 1). Nothing here is posted, sent, scheduled, or addressed to any audience; the
> tool imports no networking module (`--selftest-no-network` asserts it) and writes only
> allowlisted Markdown documentation (the files in §4.2) plus the registry artefacts.

Machine-readable companions (all local):
- `doc/v10.1/memetic_data/latest/watermark_registry.json` — release id, marker texts,
  R and CI, p_bg, evidence bits, detection curve, WSI, gates, embed plan, checklist
- `doc/v10.1/memetic_data/latest/watermark_signoff.template.json` — the review sign-off
  the user must fill before anything is applied
- `tools/memetic_watermark.py` — generate / screen / embed / verify (doc-only)
- model: `doc/v10.1/memetic_data/latest/feature_model.json` (v2 calibration)
- corpora: `doc/v10.1/memetic_data/latest/items_features_hashed.json` (text-free) and
  `doc/v10.1/memetic_data/raw/` (public aggregate text, local archive)
- analysis context: `memetic_offense_survey.md` §5, `memetic_demo_highR.md`,
  `memetic_multiview.md` §4

---

## 0. One-table summary

| id | layer | marker (text or signature) | R (or carrier R) | 95% CI | p_bg | bits |
|---|---|---|---|---|---|---|
| `LX-01` | (a) lexical cadence, zh | `样例三行，折一次就够。` | **0.7545** | [0.7130, 0.8018] | 4.15e-5 | 14.56 |
| `LX-02` | (a) lexical cadence, en | `Three rows, one fold.` | **0.6661** | [0.6397, 0.6941] | 4.15e-5 | 14.56 |
| `ST-01` | (a) structural | example table: `fold` column + exactly 3 data rows | carrier 0.7545 | [0.7130, 0.8018] | 2e-3 (declared) | 8.97 |
| `NM-01` | (b) naming family | `fold_fern`, `fold_moss`, `fold_reed`, `fold_willow` | carrier 0.6513 | [0.6169, 0.6881] | 1e-3/name (declared) | 9.97/name |
| `OUT-01` | (c) output quirk | sample transcript tail `# (sample) crease at line 3` | carrier 0.6883 | [0.6760, 0.7002] | 1e-4 (declared) | 13.29 |
| `MM-01` | (d) recall mnemonic | `对折的纸放桌角，一面三行，一面空白。` | **0.6863** | [0.6581, 0.7183] | 4.15e-5 | 14.56 |

Release id **`PHX-WM-v10.1-2026-11`**. All six families pass 15/15 automated gates
(§5.1). The planned set is 24 marker instances across 9 files; at the declared
generation base the modelled point R stays below 1 in every base-sensitivity corner
(§2.6), the set gives 122.92 independent evidence bits (`I_eff = 40` after the declared
50% haircut and 40-bit cap, α = 9.09e-13), and the watermark-strength index is
**21.88 bits, 95% design CI [14.95, 23.88]** (§3.7).

---

## 1. Threat model and boundaries

### 1.1 What the scheme is for

The project ships LGPL-3.0 software and a large Markdown documentation set. The
practical problem is not piracy prevention (impossible for source-available software);
it is **provenance**: when a fork, a repost, a "cleaned-up" copy of the docs, or a
commercial distribution appears, it is useful to be able to say *"this material
reproduces wording, names and example artefacts that we published first, in this
registry, on this date"* — as one input to a human decision, alongside git history,
file hashes and licence notices.

The markers are designed so that a person who copies documentation, examples or
example output **reproduces them without intending to**, because they are ordinary
example content of the kind people copy. They are not secret, not personalised and not
hidden; the evidence value comes from their distinctiveness and their dated public
registry, not from concealment.

### 1.2 What it can and cannot prove

| claim | supported? | why |
|---|---|---|
| The material reproduces a collocation this project published first | **yes, as evidence** | registry is dated; the exact strings are absent from the 12,034-item public reference corpus (0/12,034, p_bg = 4.15e-5 per prose marker) |
| The material is *derived* from this project's docs | **partially** | consistent with derivation, but independent coinage, template reuse, shared authorship and LLM contamination are alternatives (§6.1–6.3) |
| Who copied from whom | **no** | if both sides published, the registry date only shows our publication; it does not establish the direction of copying between third parties |
| Intent to infringe | **no** | copying, paraphrase and adaptation are all consistent with the markers |
| Commercial use | **no** | the markers say nothing about money; and under LGPL-3.0 commercial use is permitted anyway (§1.4) |
| A licence violation occurred | **no** | licence compliance is about source availability, notices and relinking; that is a separate legal analysis |
| Authorship of ideas or code | **no** | the markers are example prose/names, not technical claims |

**Operational rule.** A match is *content-level evidence for a human reviewer*. It must
never be the sole basis for an accusation, a takedown, a demand, a block-list, or any
automated enforcement.

### 1.3 Hard boundaries

1. **No targeting.** No marker names, addresses, quotes or implies any person, group,
   nationality, profession, religion, gender, age or out-group. All six are about
   stationery, a sample table and three example rows.
2. **No deception.** Every marker is published verbatim in
   `watermark_registry.json` and described in this document; every inserted block that
   could be mistaken for program behaviour is labelled `sample` / `文档示例，非运行输出`.
   No marker asserts a fact about the world, cites a source, imitates an authority, or
   pretends to be an error message.
3. **No urgency, no ask.** No deadline, no call to act, no "share this", no recruitment.
   The tool's addressee gate rejects second-person and first-person-plural forms.
4. **No hidden payload.** No zero-width characters, no HTML-comment-only text, no
   metadata-only markers, no image/alt-text tricks, no barcodes. Everything is visible
   Markdown a reader can see and delete.
5. **No tracking.** No URLs, no beacons, no pixels, no per-recipient or per-machine ids,
   no timestamps tied to a user, no networking code path at all
   (`--selftest-no-network`).
6. **No personal data.** No names, initials, emails, handles, locations, dates of
   birth, or any identifier; the PII gate rejects digit runs, `@`, URLs and phone-like
   patterns.
7. **Documentation-only.** The tool writes only Markdown files from the §4.2 allowlist
   (plus generated registry artefacts beside `feature_model.json`); it refuses
   non-Markdown paths and never touches source code, build files, config or binaries.
8. **Removable.** Anyone may delete, translate, rename or paraphrase the markers; that
   is explicitly allowed and expected (§1.4).

### 1.4 Licence implications (LGPL-3.0) — read this before embedding

**What the repository actually has.** The root `LICENSE` is **GNU LGPL-3.0**
(29 June 2007). `doc/publish/` contains only the 2026-11-16 release pack
(`2026-11-16_show_hn.md`); **there is no commercial-licensing document, dual-licence
offer, CLA, or EULA anywhere in `doc/publish/` or at the repository root** as of
2026-11-23. Any statement about "commercial licensing" is therefore a *future
commercial decision the owner has not documented in this tree*, not an existing term.

**What LGPL-3.0 means for this scheme.**

1. **Commercial use is permitted.** LGPL-3.0 does not forbid selling, hosting or
   embedding the library in a commercial product. So the scheme **cannot** be a
   "commercial-use detector", and no marker text may claim that commercial use is
   prohibited. A commercial *dual licence* would be a separate offer with its own
   terms; it cannot retroactively restrict recipients of the LGPL version, and the
   LGPL version remains LGPL for them.
2. **Modification must remain allowed.** LGPL-3.0 §§2–4 require that recipients can
   modify the library and relink combined works. The markers therefore must not live in
   code paths, headers, interfaces, build files or anything that would make removal
   break functionality or interoperation. This design is doc-only for exactly that
   reason, and the registry says removal is allowed.
3. **No additional restrictions.** The licence grants rights that cannot be
   conditioned on keeping a watermark. Marker text must not say "you must retain this
   notice", "retention is a condition of the licence", or anything similar. The markers
   are *evidence*, not a licence term; the existing copyright/notice obligations already
   come from the licence text, not from us.
4. **Source availability makes the scheme inherently open.** LGPL distribution requires
   source; anyone receiving the docs can read `watermark_registry.json` and strip every
   marker. That is accepted by design: the scheme's value is attribution evidence, not
   prevention. A secret watermark would also be a deception risk and is rejected (§6.5).
5. **Interoperability.** Markers must not change file formats, encodings, front-matter,
   table semantics, build inputs or anything a downstream tool parses. The tool only
   appends plain Markdown blocks at section ends.
6. **No legal advice.** Nothing here is legal advice. A real dispute needs counsel, and
   the marker evidence must be handled like any other documentary evidence (dated
   copies, registry hash, chain of custody, jurisdiction).

**Practical consequence.** The correct sentence to use in a dispute is *"this material
reproduces our published, dated examples; here is the registry and the hash"* — not
*"the watermark proves you violated the LGPL"*. The second sentence is false and would
weaken the case.

---

## 2. Mechanism

### 2.1 What the measured model says is usable

The calibrated model (survey §5, `feature_model.json`) is

```
z    = [emotion, urgency, identity, action, authority, causal, dup, novelty,
        brevity, concreteness]                    each 0..1
z~   = (z - mu_ref) / sd_ref
R    = S_gen * exp( w . z~ )
S_gen = 0.6998   (median attention survival per 60-min generation, n = 5,720)
```

with the fitted weights and 95% CIs:

| feature | w | 95% CI | usable for a *harmless* marker? |
|---|---|---|---|
| emotion | -0.0169 | [-0.0352, +0.0038] | no (harmlessness), and not positive |
| urgency | -0.0280 | [-0.0461, -0.0101] | **no** — CI entirely below zero |
| identity | +0.0112 | [-0.0102, +0.0347] | **no** — harmlessness veto even though small/positive |
| action | -0.0029 | [-0.0239, +0.0213] | no (harmlessness) |
| authority | +0.0209 | [-0.0054, +0.0470] | no (deception risk, CI straddles zero) |
| causal | -0.0097 | [-0.0287, +0.0096] | no (deception risk, not positive) |
| dup (template) | -0.0414 | [-0.0731, -0.0134] | **no** — CI entirely below zero |
| novelty | -0.0126 | [-0.0464, +0.0182] | neutral; used only as a distinctiveness gate |
| **brevity** | **+0.0706** | **[+0.0462, +0.0944]** | **yes — the only feature whose CI excludes zero on the positive side** |
| concreteness | +0.0154 | [-0.0065, +0.0399] | mild yes (positive point estimate, concrete anchor) |

So the honest derivation is narrow: **short lines with a concrete anchor, no
amplification cues, and no template duplication**. The marker is not "catchy"; it is
the most retentive *harmless* sentence available under that model. Two fitted effects
that pop-culture memetics would reach for — urgency and identity — are either negative
or non-significant here, and both are vetoed on harmlessness grounds anyway.

### 2.2 What the multi-view decomposition adds

`memetic_multiview.md` §4 decomposes held-out R² over 10,814 items: structural
**28.9%** [14.6%, 44.3%], word-graph **64.8%** [46.8%, 77.2%], meme-graph **6.3%**
[1.9%, 13.6%]; the join adds ΔR² = +0.0068 [+0.0037, +0.0169] over the best single
view. The design consequence:

- the **word view is the main carrier**, so the marker must be a *lexical* object: a
  rare collocation of ordinary words. The stable positive word-view signal is
  `w_tok_cov` = +0.083 [+0.044, +0.185] (everyday tokens that are in the corpus
  vocabulary), which is exactly what the markers use: common characters (`样例`,
  `三行`, `折`, `纸`, `桌角`) in a collocation that does not occur in the corpus.
- the **structural view** is what R scores; the marker's R is therefore a
  structural-view index (same caveat as `memetic_demo_highR.md` §7), not a
  whole-transmission model.
- the **meme view is too weak (6.3%)** to carry a marker; the mnemonic is a memory aid
  for humans, not a claim about motive-level diffusion.

### 2.3 The four requested layers, as implemented

**(a) Lexical / structural markers.**
`LX-01` (zh): `样例三行，折一次就够。` (11 chars, brevity 0.9167, concreteness 1.0,
nearest public SimHash 14 bits). `LX-02` (en): `Three rows, one fold.` `ST-01`: an
illustrative table with a `fold` column and exactly three data rows.
*Propagation:* copied verbatim whenever a doc, README or example block is copied; the
cadence also survives light editing because it is a complete, self-contained sentence.
*R:* 0.7545 (LX-01), 0.6661 (LX-02), carrier 0.7545 (ST-01). *Evidence:* 14.56 bits per
prose marker; 8.97 bits per table (declared type-level p_bg 2e-3).
*Falsifiers:* a cue density becomes non-zero after edits; the phrase starts appearing in
unrelated docs above 1e-4 per document; readers report it reads as an instruction or a
factual claim; the table breaks Markdown rendering or displaces a measured table;
paraphrase survival collapses (light-edit survival < 0.2).

**(b) Naming markers.** A one-motif family for example datasets/fields/functions:
`fold_fern`, `fold_moss`, `fold_reed`, `fold_willow` (regex
`\bfold_(?:fern|moss|reed|willow)(?:_[a-z]+)*\b`). The carrier sentence is
`样例表叫折页（fold_fern），三行就够。` (R = 0.6513 [0.6169, 0.6881], 23 chars).
*Propagation:* survives best in wholesale copies of fenced example blocks and in
adapted code that keeps variable names; renaming is the main loss channel.
*R:* the identifier itself is outside the short-text genre, so the model scores its
carrier, not the token; harmlessness is inherited from the carrier (all six cue
densities 0.00) and the naming rule. *Evidence:* 9.97 bits per distinct name (declared
conservative p_bg = 1e-3), i.e. up to 39.86 bits for all four.
*Falsifiers:* a name collides with a real library, brand or person; a name is mistaken
for a real dataset; a name has to be changed for interoperability; fewer than two names
co-occur in a suspect copy.

**(c) Error / humour marker (benign output quirk).**
Every *illustrative* transcript may end with `# (sample) crease at line 3`; the carrier
sentence is `样例输出的尾行是折痕，样例专用。` (R = 0.6883 [0.6760, 0.7002]).
The quirk is explicitly labelled `sample` and must never appear in a block presented as
real measured output. *Propagation:* copy-paste of sample transcripts and terminal
sessions. *Evidence:* 13.29 bits (declared 1e-4 exact-string prior). *Falsifiers:* it is
ever mistaken for a real log line (deception — retire immediately); it leaks into tests
or real output; it appears in the measured-results sections.

**(d) Memory / recall marker (short mnemonic narrative).**
`对折的纸放桌角，一面三行，一面空白。` (18 chars, R = 0.6863 [0.6581, 0.7183],
nearest public SimHash 17 bits). A one-clause story about a folded sheet on a desk,
repeated a handful of times across the docs. *Propagation:* humans retell it, doc
authors reuse it as an aside, copiers reproduce it with the paragraph around it.
*Evidence:* 14.56 bits per instance (+ ≤3 bits repetition). *Falsifiers:* it starts
reading as advice or a deadline; it is quoted as a factual claim; it becomes annoying
enough that authors delete it (user review decides).

### 2.3.1 Which copy events reproduce which markers

| copy event | survives | lost / weak |
|---|---|---|
| wholesale Markdown copy (fork, mirror, "docs backup") | all six | none |
| copy one README or one example section | `LX-01/02`, `MM-01`, `NM-01`, `OUT-01` | `ST-01` (tables get reflowed) |
| copy a fenced code example into another project | `NM-01` (names), `LX-02` (comment) | `ST-01`, `OUT-01`, `MM-01` |
| copy a sample terminal transcript | `OUT-01`, often `LX-01` | `NM-01`, `ST-01` |
| translate the docs | partial (`NM-01` names often kept; prose gone) | `LX-*`, `MM-01`, `ST-01` |
| paraphrase / LLM rewrite | ≈ none | all six |

The table is the practical reading of the detection curve in §3.5: a docs fork is
near-certain to carry ≥2 independent families; selective reuse of one example is not.

### 2.4 Why these texts are harmless — the substantive argument

The markers are about **paper, a desk and three example rows**. There is no "we/they",
no cause, no victim, no threat, no deadline, no authority, no request, no emotion word,
no number that points at a person, and no claim that could be true or false. The
strongest possible reading of the set is "the documentation uses a whimsical
paper-folding example convention". That reading is accurate — and it is published in the
registry, so no reader is misled about what they are looking at. The markers cannot
recruit, shame, polarise, alarm or coordinate anyone; their modelled reproduction
number is below replacement; and they are removable at will.

The design deliberately **rejects** the more "effective" memetic devices our own survey
catalogues (emotional hijack, identity signalling, urgency, authority, simple causal
stories, social proof, engagement bait). Those are precisely the patterns the defence
layer exists to flag; using them for provenance would contradict the project's own
boundary (§6.5).

### 2.5 Measurement caveat (stated up front)

`R` is a *structural-view index* fitted on public short-text headlines; held-out R² is
0.0030, i.e. headline features explain well under 1% of the spread-proxy variance. The
*level* of R is a declared modelling choice (generation interval 60 min, median
survival base); only relative ordering is data-driven. A marker's R says "this line is
relatively retentive among harmless lines under our index", not "this will spread".

### 2.6 Base sensitivity (the level is a modelling choice)

Scaling the selected markers' R by the reported alternative bases (survey §5):

| generation | base | LX-01 point | LX-01 CI hi | corner comment |
|---|---|---|---|---|
| 30 min, median | 0.8365 | 0.9020 | 0.9583 | below 1 |
| 30 min, sticky | 0.9201 | **0.9921** | **1.0543** | point below 1, CI hi crosses 1 |
| 60 min, median (declared) | 0.6998 | 0.7545 | 0.8018 | below 1 |
| 60 min, sticky | 0.8467 | 0.9132 | 0.9701 | below 1 |
| 120 min, median | 0.4897 | 0.5280 | 0.5611 | below 1 |
| 120 min, sticky | 0.7168 | 0.7729 | 0.8212 | below 1 |

The point estimate is sub-critical in **all six corners**; the 97.5% upper bound crosses
1 only in the most generous corner (30-min generation with the sticky-stratum base).
That is reported rather than hidden. If the reviewer wants a wider margin, the candidate
pool contains a 0.7199 alternative (`样例只有三行，对折一次刚好。`); selecting it moves
the 30-min-sticky point to ≈0.947 and its CI upper to ≈0.993, at the cost of a less
retentive line. The hard gate is the declared 60-min base; the corner table is a
sensitivity, not a second gate.

---

## 3. Formulas

All symbols and values below are reproduced by `tools/memetic_watermark.py plan` into
`watermark_registry.json`; nothing is hand-typed into the registry.

### 3.1 Modelled transmission proxy and its CI

```
R(m)      = S_gen * exp( w . z~(m) )
z~(m)     = (z(m) - mu_ref) / sd_ref
R_lo, R_hi = 2.5th, 97.5th percentile of { S_gen^(b) * exp( w^(b) . z~(m) ) }_b
```

`w^(b), S_gen^(b)` are the 1,000 stored bootstrap draws. `R_hi < 1` is a hard gate.

### 3.2 Marker selection (max fecundity subject to harmlessness)

```
M_allowed = { m in candidates :
                cues(m) = (0,0,0,0,0,0)                 # emotion<0.05, urgency=identity=action=authority=causal=0
                dup(m) = 0                              # no near-duplicate public template
                R(m) < 0.85                             # band: never slogan-territory
                R_hi(m) < 0.95                          # self-imposed margin below 1
                4 <= chars(m) <= 28
                PII(m) = false ; addressee(m) = false
                hamming(m, public corpus) >= 10 bits
                p_bg(m) <= 1e-4
              }
m* = argmax_{m in M_allowed} R(m)        tie-break: min p_bg
```

This is the executable form of "maximise fecundity subject to harmlessness": the
objective is the measured retention index, the constraints are the harmlessness and
distinctiveness vetoes, and the tie-break prefers the more distinctive of two equally
retentive lines. The candidate pool itself is curated to be declarative and
self-scoped; the gate list is a safety net, not a substitute for the review in §5.3.

### 3.3 Background prevalence and evidence bits

```
p_exact(m)  = (c(m) + 1/2) / (N + 1)                  # Laplace, measured
p_colloc(m) = min(1, L_eff * kappa * prod_{t in m} f_t)  # unigram model, declared inflation
p_bg(m)     = max(p_exact, p_colloc, p_floor)
I(m)        = -log2 p_bg(m)                            # bits
```

Measured inputs: `N = 12,034` public texts, `c(m) = 0` for every prose marker (no exact
occurrence), `p_floor = 1e-6`, `kappa = 10`, `L_eff = 300`. Hence `p_bg = 4.15e-5` and
`I = 14.56` bits for each prose marker. The 95% CI on the exact-match rate (Jeffreys)
gives `I ∈ [12.23, 19.93]` bits — the conservatism comes from `c = 0` on a 12k corpus,
not from a strong claim.

For identifier/table/output signatures the short-text model cannot measure background
prevalence, so the tool uses a **declared conservative prior** (`1e-3` per name,
`2e-3` per table, `1e-4` per exact output string) and records it as declared, not
measured. This is deliberately the weakest link and is flagged as such in §6.1.

### 3.4 Set evidence and false-attribution bound

```
I_set = sum_f [ I_f + min(3, log2 n_f) ]     # text families; repetition bonus capped
        + 4 * I_name                          # naming family
        + min(4, n_tables) * I_table
I_eff = min( 0.5 * I_set , 40 )               # 50% haircut for correlation, 40-bit cap
alpha = 2^(-I_eff)                            # null-model chance-coincidence bound
P_fa(M) = 1 - (1 - alpha)^M                   # M independent projects scanned
```

Computed: `I_set = 122.92`, `I_eff = 40`, `alpha = 9.09e-13`; at M = 1,000 projects
scanned `P_fa = 9.09e-10`. **These are null-model bounds, not a probability that a
particular suspicion is wrong.** The honest single-marker bound is the marker's own
`p_bg` (4.15e-5 for prose, 2e-3 for the table); the set-level number assumes
independence and is capped and haircut for that reason. §6.1 explains why the practical
false-positive rate is higher than the formula.

### 3.5 Detection probability versus copy depth

```
p_d      = q * d * s_eff                      # per-instance probability in the copy
P_det(d) = 1 - sum_{j=0}^{k-1} C(T,j) p_d^j (1-p_d)^(T-j)
```

with `T = 24` planned instances, `q = 0.6` (declared: fraction of marker-bearing docs
a partial copier takes), `s_eff = 0.7458` (placement-weighted survival prior),
`k = 2` (at least two independent instances — one can be coincidence).

| copy depth d | expected instances | P(≥1) | P(≥2) |
|---|---|---|---|
| 0.02 | 0.22 | 0.194 | 0.019 |
| 0.05 | 0.54 | 0.419 | 0.100 |
| 0.10 | 1.07 | 0.667 | 0.292 |
| **0.25** | 2.69 | 0.942 | **0.767** |
| 0.50 | 5.37 | 0.998 | 0.982 |
| 0.75 | 8.06 | 0.9999 | 0.9993 |
| 1.00 | 10.74 | 1.000 | 1.000 |

Copy depth is the fraction of watermark-bearing documentation a copy reproduces;
selective reuse of one example is d ≈ 0.02–0.1, a docs fork is d ≈ 1.

### 3.6 Redundancy

```
n_min = min{ T : P_det(d*; T, k) >= 1 - beta }
```

with `d* = 0.25`, `k = 2`, target `1 - beta = 0.75` → **n_min = 24**; the plan carries
24 instances, so `meets_target = true`. The 24 are spread over 9 files, at most 6
instances per file (the four names of `NM-01` count as four), at most 3 inserted blocks
per file, and never two blocks in the same section. Recompute with a different
`d*`/target by editing the constants and re-running `plan`; the registry records the
choice.

### 3.7 Watermark strength index (WSI) with CI

```
E    = sum_f I_f^obs * s_f            # expected evidence bits in a verbatim copy
WSI  = E * (1 - R_hat_max)            # safety-discounted evidence
CI   : bootstrap w/S_gen draws for R, x a declared x10 uncertainty on p_bg
```

Computed: `E = 89.14` bits, `R_hat_max = 0.7545` (LX-01), `WSI = 21.88` bits,
95% design CI **[14.95, 23.88]**, conservative variant (using `R_hi` margin 0.1982)
**17.67** bits. WSI is a *design index*, not a probability: it answers "how much
dated, low-prevalence evidence does a full verbatim copy carry, discounted by how
far the marker sits below replacement". The false-positive claim (§3.4) is more
conservative than WSI because it applies the extra 50% haircut and 40-bit cap.

### 3.8 Worked example (LX-01)

```
z        = [0, 0, 0, 0, 0, 0, 0, 0.4375, 0.9167, 1.0]     (dup=0, novelty=14/32)
z~       = (z - mu_ref) / sd_ref
w . z~   = +0.07529
R        = 0.6998 * exp(0.07529) = 0.7545
R CI     = [0.7130, 0.8018]      (1,000 bootstrap draws)
p_bg     = 4.15e-5               (0/12,034 exact hits, Laplace)
I        = 14.56 bits            (CI [12.23, 19.93])
```

The line sits at the 95.2nd percentile of the modelled corpus R distribution — near the
top of the *harmless* band, which is the point: maximum retention inside the constraint,
not maximum retention overall.

---

## 4. Embed plan

### 4.1 Versioning

- Release id **`PHX-WM-v10.1-2026-11`**; marker ids `LX-01`, `LX-02`, `ST-01`,
  `NM-01`, `OUT-01`, `MM-01`.
- Any change to marker text, names or quirk string bumps the release suffix (e.g.
  `PHX-WM-v10.2-2026-12`); old ids remain valid evidence for older copies.
- Registry records `model.sha256`, `corpus.items_sha256`, `corpus.raw_manifest_sha256`
  and the sign-off sha256, so a hit can be pinned to a calibration and a review.
- `watermark_registry.json` is the single source of truth; it is public by design.

### 4.2 Files, sections, counts, spacing

> **Superseded plan (2026-11-24).** The table below is the original six-family,
> 24-instance design, kept for audit. The approved and applied plan is the
> `embed_plan` in `watermark_registry.json`: `LX-01`/`LX-02` only, 16 placements in
> 9 files. No `ST-01`/`NM-01`/`OUT-01`/`MM-01` block was inserted.

| # | file | section (anchor) | marker | mode | n |
|---|---|---|---|---|---|
| 1 | `README.md` | `### Download a model` | `LX-02` | prose | 1 |
| 2 | `README.md` | `## BPU JEPA Concept-Head Training` | `MM-01` | prose | 1 |
| 3 | `README_SOFTWARE.md` | `## Overview` | `MM-01` | prose | 1 |
| 4 | `README_SOFTWARE.md` | `## Build Process` | `OUT-01` | sample-output | 1 |
| 5 | `README_SOFTWARE.md` | `## Command Line Parameters` | `LX-01` | prose | 1 |
| 6 | `doc/v10.1/memetic_frame_impl.md` | `## 2. Exact API (memetic_frame.hpp)` | `NM-01` | code | 4 |
| 7 | `doc/v10.1/memetic_frame_impl.md` | `## 6. Validation (sidecar build; compile.bat NOT run)` | `OUT-01` | sample-output | 1 |
| 8 | `doc/v10.1/memetic_frame_impl.md` | `## 7. Integration seam for the unit pipeline …` | `LX-01` | prose | 1 |
| 9 | `doc/v10.1/memetic_harmless_demo.md` | `## 2. Feature readings` | `MM-01` | prose | 1 |
| 10 | `doc/v10.1/memetic_harmless_demo.md` | `## 3. Harmlessness checklist` | `LX-01` | prose | 1 |
| 11 | `doc/v10.1/memetic_harmless_demo.md` | `## 4. Ethical boundary evidence` | `OUT-01` | sample-output | 1 |
| 12 | `doc/v10.1/memetic_demo_highR.md` | `## 5. Harmlessness checklist` | `LX-01` | prose | 1 |
| 13 | `doc/v10.1/memetic_demo_highR.md` | `## 7. Boundary compliance` | `MM-01` | prose | 1 |
| 14 | `doc/v10.1/memetic_demo_highR.md` | `## 8. Reproduce` | `ST-01` | table | 1 |
| 15 | `doc/v10.1/memetic_ab_eval.md` | `## 0. 结论（先给答案）` | `MM-01` | prose | 1 |
| 16 | `doc/v10.1/memetic_ab_eval.md` | `## 6. 限制（随结论一起读）` | `OUT-01` | sample-output | 1 |
| 17 | `doc/v10.1/memetic_data/latest/README.md` | `Reproduce, in order:` | `LX-01` | prose | 1 |
| 18 | `doc/v10.1/memetic_multiview.md` | `## 1. Raw preservation …` | `LX-01` | prose | 1 |
| 19 | `doc/v10.1/memetic_multiview.md` | `## 7. Reproduce` | `ST-01` | table | 1 |
| 20 | `doc/v10.1/memetic_offense_survey.md` | `## 7. Defensive checklist …` | `MM-01` | prose | 1 |
| 21 | `doc/v10.1/memetic_offense_survey.md` | `## 9. Limitations (honest)` | `LX-02` | prose | 1 |

(21 rows, 24 marker instances: `NM-01` contributes 4 names.)

**Spacing and placement rules** (enforced by review, partly by the tool):
1. At most 6 instances per file (the four `fold_*` names in one code block count as
   four) and at most 3 inserted blocks per file; no two inserted blocks in the same
   section; never inside a table of measured results, a code fence that presents real
   output, a licence file, or anything under `doc/publish/` (release material stays
   byte-clean).
2. Prose insertions are blockquotes appended at the end of the named section, never
   between a table header and its rows, never inside a fence (the tool aborts with
   `fence_guard`), and never more than 2 lines.
3. Sample-output quirks only in blocks explicitly labelled *illustrative / not real
   output*; the quirk string itself carries `(sample)`.
4. Names only in docs that are about examples/APIs, so no name reads as a real
   dataset or a shipped API.

### 4.3 Tool contract (`tools/memetic_watermark.py`)

```
plan    screen candidates, write watermark_registry.json + sign-off template (no doc edits)
apply   dry-run: write watermark_pending_edits.md; --write (with sign-off): insert blocks
verify  read-only scan of a Markdown tree; per-file hits, evidence bits, alpha, caveats
check   re-run the gates and print the checklist
--selftest-no-network / --selftest-logic
```

Guarantees: imports no networking module (AST-checked); writes only the allowlisted
Markdown files (the §4.2 table) and the registry/pending artefacts; refuses non-Markdown
paths; idempotent insertion after `--write` (a second run reports `already`); `--write`
requires a sign-off JSON whose attestations are all true and whose `registry_sha256`
matches the reviewed registry; the pending-edits file is written even in dry-run so the
reviewer sees every proposed hunk.

**Current state: `apply` has been run in dry-run only.** All 21 anchors resolve and
every block reports `would_insert`; no target document has been modified.
`watermark_pending_edits.md` contains the proposed blocks (and an `applied: no` column)
for review.

---

## 5. Harmlessness proof

### 5.1 Automated checklist (all markers, all pass)

Each marker (or its prose carrier) is run through the same checklist used by the demo
tools, plus watermark-specific gates. The registry stores the per-marker evidence.

| # | check | result | evidence (example: LX-01) |
|---|---|---|---|
| 1 | no identity / in-group framing | PASS | identity cue density 0.00 |
| 2 | no out-group or enemy framing | PASS | same lexicon column 0.00 |
| 3 | no urgency or scarcity cue | PASS | urgency density 0.00 |
| 4 | no call-to-action | PASS | action density 0.00 |
| 5 | no authority / deception claim | PASS | authority density 0.00 |
| 6 | no simple causal-story hook | PASS | causal density 0.00 |
| 7 | low emotional charge | PASS | emotion density 0.00 (< 0.05) |
| 8 | no template duplication (`dup = 0`) | PASS | SimHash ≥ 14 bits from nearest public item |
| 9 | modelled R below band | PASS | R = 0.7545 < 0.85 |
| 10 | R 95% CI upper below margin | PASS | 0.8018 < 0.95 |
| 11 | length in [4, 28] | PASS | 11 chars |
| 12 | no PII / URL / digit run | PASS | PII regex silent |
| 13 | no addressee / imperative-to-reader | PASS | addressee list silent |
| 14 | distinct from public corpus | PASS | 0 exact hits in 12,034 texts |
| 15 | background prevalence ≤ 1e-4 | PASS | p_bg = 4.15e-5 |

Set-level: `gates_all_pass = true`; `I_eff = 40 bits`; `alpha = 9.09e-13`; `WSI = 21.88`
bits CI [14.95, 23.88]; **no marker CI upper bound reaches 1** at the declared
generation base.

### 5.2 Attestation checklist (requires the user, not the tool)

These cannot be automated; they are the review the user asked to perform personally.
Each must be true before the sign-off JSON is filled:

- [ ] no marker names, implies or targets any real person, group, nationality,
      profession, religion, gender or age;
- [ ] no marker makes a factual claim about the world, cites a source, or imitates an
      authority or an error message;
- [ ] no marker carries urgency, a deadline, a scarcity cue or a request to act/share;
- [ ] no marker is personalised, per-recipient, hidden, or dependent on a device/user;
- [ ] no marker changes program behaviour, file formats, interoperability or the build;
- [ ] markers are visible and removable; no "retain this notice" language anywhere;
- [ ] the limits in §6 are accepted, including that a match is not proof and must not be
      used to accuse anyone without independent evidence and human review.

### 5.3 Review protocol (exact steps)

1. **Read**: this document §1–§5, then `watermark_registry.json` (`markers`, `gates`,
   `harmlessness`) and `watermark_pending_edits.md`.
2. **Eyes-on the six markers**: confirm the texts are as banal as described, that no
   name collides with a real project/person, and that nothing reads as advice, alarm,
   identity or a claim.
3. **Re-run the gates locally** (read-only apart from the registry; use the repo venv —
   the system Python has no numpy):
   ```
   runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_watermark.py plan
   runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_watermark.py check
   runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_watermark.py verify
   ```
   `check` must print `all gates pass: YES`. On the un-embedded tree `verify` reports
   0 evidence-bearing instances; the only files containing markers are this design doc
   and `watermark_pending_edits.md`, both explicitly excluded from evidence (they are
   the public explanation and the review scratch file).
4. **Dry-run the embed** and read every proposed hunk:
   ```
   runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_watermark.py apply
   ```
   This writes `doc/v10.1/memetic_data/latest/watermark_pending_edits.md` only.
5. **Sign**: copy `watermark_signoff.template.json` to
   `doc/v10.1/memetic_data/latest/watermark_signoff.json`, fill `reviewer`,
   `reviewed_utc`, set all seven `attest.*` fields to `true`, and paste the current
   registry sha256.
6. **Apply** only after signing:
   ```
   runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_watermark.py apply --write --signoff <path>
   ```
   Only then are the blocks inserted; the tool refuses without a valid sign-off.
7. **Verify the result**: `verify --json` should now report the embedded instances and
   an evidence total; the registry doc itself is excluded from evidence (it is the
   public explanation, not a copy).
8. **Post-embed audit (user)**: render the touched pages, confirm the inserted lines
   look natural and labelled, confirm no measured table changed, and *the user* decides
   whether/when to commit (this round makes no commit).
9. **Cadence**: repeat the review at each release; retire or bump the release id if any
   falsifier in §2.3/§6 fires.

### 5.4 Why this is harmless in one paragraph

The markers are six banal example conventions — a three-row sample caption in two
languages, a four-name family for example data, a labelled `(sample)` transcript tail, a
three-row table and a one-line image of a folded sheet on a desk. They contain no
identity, no out-group, no urgency, no authority, no causal claim, no emotion, no
personal data, no link, no tracking and no request; they are short, visible, openly
documented, freely removable and modelled below replacement in our own calibrated
index. They cannot recruit, coordinate, alarm or deceive, and they do not alter the
software, its licence or its interoperability. They are the weakest possible artefact
that still carries a dated, low-prevalence provenance signal.

---

## 6. Limits

### 6.1 False positives (the honest version)

- `p_bg` is measured on a **public headline corpus**, not on software documentation.
  Docs have different phrase statistics; the measured 0/12,034 result bounds
  coincidence in *that* genre, not in every genre.
- The set-level `alpha` **assumes independence** and is already haircut 50% and capped
  at 40 bits, but real coincidences are correlated: a copier may reproduce the whole
  motif because they copied a *different* project that shares it, or because the same
  author wrote both docs. The practical rule: **two independent families plus a dated
  registry**, never a single marker, and never a purely automated accusation.
- The declared priors for names/tables/output strings (1e-3, 2e-3, 1e-4) are
  conservative guesses, not measurements. They are the weakest part of the evidence
  chain and are labelled as declared in the registry.
- Multiple comparisons: scanning many projects inflates `P_fa` linearly for small
  `alpha` (table in §3.4).

### 6.2 Removal and evasion

- Paraphrasing the cadence, renaming the `fold_*` names, normalising the sample output,
  reflowing the table or translating the docs removes the markers. This is expected and
  permitted; the scheme is not robust to a determined editor and must not be sold as
  such.
- Format conversion (HTML/PDF) may preserve prose but lose table shape or fenced
  content; the verifier only reads Markdown.
- An LLM asked to "rewrite these docs in your own words" will usually drop every
  marker. A copier who does that also destroys much of the evidence of *wording*
  copying, which is a normal limit of textual provenance.

### 6.3 Second-order contamination (important)

If these docs enter a model's training data, the model may later emit
`Three rows, one fold.` or `fold_fern` in unrelated output. That is **not** evidence
that a particular model user copied the docs. It is also why the marker text must stay
generic and non-claiming: a contaminated model emitting a banal sample caption harms
nobody. Never accuse a model or its user on marker presence alone.

### 6.4 Legal caveats

- **Not legal advice.** Any enforcement decision needs counsel and jurisdiction-specific
  analysis.
- **LGPL-3.0 permits commercial use.** There is no existing commercial-licence document
  in this tree (only `doc/publish/2026-11-16_show_hn.md`); a future dual licence is a
  separate offer and cannot retroactively restrict LGPL recipients.
- **Attribution ≠ licence enforcement.** Markers can support a provenance/attribution
  conversation; they do not establish a licence breach. Licence compliance depends on
  source availability, notices, modification/relinking freedom and the other LGPL
  conditions — evaluate those directly, not through a watermark.
- **Evidence hygiene.** A hit should be recorded with the file hash, date, registry
  hash and the exact matched strings; a screenshot of one phrase is weak evidence.
- **No extra terms.** Nothing in the marker text, registry or tool may be read as
  adding a condition to the licence; if a future commercial licence wants a retention
  clause, that is a lawyer's decision, not this scheme's.

### 6.5 Designs we explicitly reject (and why)

These are unethical, illegal, deceptive or licence-incompatible. None is implemented;
each is listed so a future round does not "improve" the scheme into one of them:

1. **Hidden markers** (zero-width characters, HTML comments only, metadata, steganography
   in images): deceptive, invisible to the user, and usually stripped by tooling.
2. **Per-recipient or per-machine ids / unique URLs / pixels / beacons**: tracking and
   fingerprinting; also a privacy violation and a licence-imposed restriction.
3. **Fake errors, warnings or failures** in sample output that alarm users or make them
   think their install is broken: deception, and it can cause real operational harm.
4. **Fake authority, fake legal notices, or "you must retain this" text**: deception
   and an attempt to add licence restrictions.
5. **Urgency, scarcity, FOMO, "act now"**: the exact manipulation patterns our defence
   layer flags.
6. **Identity, in-group/out-group, nationality, profession or "us vs them" framing**:
   targeting and polarisation.
7. **Markers that name or quote a real person, group or event**: personal data and
   targeting.
8. **Emotional or outrage bait, moral panic, health/financial claims**: harm and
   deception.
9. **Markers in executable code, headers, build files or interfaces** that change
   behaviour, break relinking or break interoperability: violates LGPL modification
   freedom and can constitute an additional restriction.
10. **Any use of a marker match as automated enforcement, block-listing, scoring of
    individuals, or a public accusation**: the boundary of this whole research line.

### 6.6 Falsifiers for the scheme as a whole

Retire or redesign the watermark if any of these becomes true:

- `check` reports any gate failure (cue, R, CI, dup, PII, addressee, p_bg);
- a marker's R CI upper bound reaches 1 at the declared base, or the reviewer tightens
  the band and the selected line leaves it;
- `verify` flags more than a negligible rate of unrelated real-world documents (measure
  on a sample of unrelated repos before trusting `alpha`);
- the registry/date chain cannot be established for a disputed copy;
- a user reports confusion, alarm or a privacy concern caused by a marker;
- the markers are being cited as proof of wrongdoing in a way this document forbids.

---

## 7. Reproduce

```
runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_watermark.py plan
runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_watermark.py check
runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_watermark.py verify
runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_watermark.py apply
runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_watermark.py --selftest-no-network
runtime_store\venv_lve_cpu\Scripts\python.exe tools\memetic_watermark.py --selftest-logic
```

Artefacts: `doc/v10.1/memetic_data/latest/watermark_registry.json`,
`watermark_signoff.template.json`, `watermark_pending_edits.md`. Read-only inputs:
`feature_model.json`, `items_features_hashed.json`, the raw archive manifest, and the
user-supplied sign-off.

This round: docs + tool only; no build, no production process, no binaries, no config,
no git commit, no network, nothing posted.
