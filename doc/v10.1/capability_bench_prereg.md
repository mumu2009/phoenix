# W5 capability bench (roadmap I12) - pre-registration

**Status:** SEALED BEFORE GENERATION. This file is written before any item is built and is
hashed into `doc/v10.1/capability_bench_prereg.sha256`. The item generator records the same
hash. No item, label, checker, split, or metric below may be changed after the hash without a
new pre-registration and a new hash.

**Date:** 2026-11-26 (+08:00). **Owner:** W5/I12 assembly. **Scope:** CPU-only local data
assembly. No production service is started or restarted, no `compile.bat`, no build, no git
commit. The bench is an offline artifact under `doc/v10.1/capability_bench/`.

**Master seed:** `20261126`. **Planned total:** 2,000 items: 600 text QA + 600 image +
400 audio + 400 video. **Planned split:** 1,000 dev / 1,000 test (50/50, stratified).

---

## 1. Purpose

The current mission A/B at n=24 has an MDE of 0.83 rubric / 1,508 chars, larger than any
effect it has measured. I12 replaces that with a 1k-2k real-sample bench whose labels are
deterministic and whose power is stated before the first model run. The bench is the only
shipping gate once it has passed the separation check in section 8.

The bench is not a training set. It is not a leaderboard. It is a pre-registered,
reproducible, local, CPU-evaluable instrument for paired arms.

**Primary question:** can the bench separate two known-different arms by a pre-declared
effect, and does it avoid a false difference on a null arm?

**H5 target (from `capability_roadmap_ideas.md`):** 2,000 samples, MDE <= 0.3 rubric /
500 chars at n <= 1k; per-domain scores; test-retest; IAA kappa >= 0.6; contamination audit.
This bench implements the size, per-domain breakdown, contamination audit, and power table.
Human IAA, test-retest, and the first two-arm separation run are outside this assembly and
are listed as remaining work in section 10.

---

## 2. What is measured

### 2.1 Primary metric (binary exact-check pass)

One item contributes one Bernoulli outcome: `pass = 1` iff its **primary checker** returns
true on the arm's response; otherwise `pass = 0`. The primary checkers are:

| modality | primary check | binary? |
|---|---|---|
| text | exact answer against the gold value (full-match regex) | yes |
| image | top-1 class name (full-match over the class synonyms) | yes |
| audio | exact `CLASS=<...>; WORD=<...>` line (full-match) | yes |
| video | top-1 HMDB51 action class (full-match over the class aliases) | yes |

For text comparison items the gold is the alias `A`, `B`, or `C`; the checker is a
full-match on that letter after case/punctuation normalisation.

**Overall pass rate** = mean over all 2,000 items. **Per-modality pass rate** = mean within
each modality. **Per-stratum pass rate** = mean within each stratum in section 3.

### 2.2 Secondary metrics (reported, not the gate)

- **Image caption presence:** the caption checker searches for the gold class name (or a
  `words.txt` synonym) in a free-form one-sentence caption. This is a deterministic
  label-presence check, not a caption-quality score.
- **Audio component accuracies:** the 3-way class and the `WORD` bit are also reported
  separately (the primary checker requires both).
- **Video temporal probe:** for the subset where the clip has a reliable motion separation,
  the model answers `first` or `second` for the half with larger frame-to-frame motion. The
  gold is derived by the same deterministic optical proxy described in section 4.5; it is
  not a human temporal annotation.
- **Text comparison accuracy:** the comparison subset is also reported on its own.

### 2.3 Confidence intervals

- Per-proportion 95% CI: **Wilson score interval** at z = 1.959963984540054.
- Difference between two independent arms: **Newcombe hybrid score interval (method 10)**,
  built from the two Wilson intervals.
- Sensitivity: 10,000-replicate percentile bootstrap of the difference, seeded with
  `20261126 + 1`. The bootstrap is a sensitivity check; the reported CI is Newcombe.
- Paired arms (same items): **McNemar exact/binomial test** on discordant pairs is the
  secondary test; the primary test is the independent two-proportion test because the
  first separation run uses two separately served arms.

### 2.4 Minimum detectable effect (MDE)

Primary MDE is for the difference between two independent proportions with equal arms,
two-sided alpha = 0.05, power = 0.80:

```
MDE_pp = (z_{1-alpha/2} + z_{1-beta}) * sqrt(2 * p * (1-p) / n_arm) * 100
```

with `n_arm = N/2`, `p` = the assumed arm pass rate. The pre-declared headline is the
worst case `p = 0.5`.

| N | n per arm | p=0.50 | p=0.70 | p=0.80 | p=0.90 |
|---:|---:|---:|---:|---:|---:|
| 2,000 | 1,000 | **6.26 pp** | 5.74 pp | 5.01 pp | 3.76 pp |
| 1,000 | 500 | 8.86 pp | 8.12 pp | 7.09 pp | 5.32 pp |
| 600 | 300 | 11.44 pp | 10.48 pp | 9.15 pp | 6.86 pp |
| 400 | 200 | 14.01 pp | 12.84 pp | 11.21 pp | 8.40 pp |

For a continuous 1-5 rubric score the mean-difference MDE is
`MDE_rubric = (z_{1-alpha/2}+z_{1-beta}) * sigma * sqrt(4/N)`; at N=2,000 this is
`0.1253 * sigma` (0.30 rubric at sigma=2.4; 0.25 at sigma=2.0). At N=1,000 it is
`0.1772 * sigma` (0.425 rubric at sigma=2.4). **The old n<=1k rubric target is not met by a
1k subset; this bench is powered at 2k and its primary metric is binary exact-check.**
The headline MDE of this bench is therefore **6.26 pp at N=2,000, worst case**, with the
per-modality MDEs of 11.44 pp (600-item text and image) and 14.01 pp (400-item audio and
video). Paired McNemar MDE is reported at evaluation time from the observed discordant
fraction `q` as `MDE_paired = z * sqrt(q/N)`; it is not the pre-declared primary.

---

## 3. Strata and planned counts

### 3.1 Text QA - 600 items

| stratum | n | dev | test | source | gold |
|---|---:|---:|---:|---|---|
| `text_year` | 150 | 75 | 75 | `doc/v10.1/paper_library.json` | publication year |
| `text_first_author` | 150 | 75 | 75 | same | first listed author |
| `text_domain` | 150 | 75 | 75 | same | domain string |
| `text_comparison` | 150 | 75 | 75 | same, 3 papers per item | earliest/latest alias A/B/C |

Each text item carries the passage (the three paper records for comparison; one record
otherwise) plus the question. 13-gram contamination audit vs the local training corpora
(`runtime_store/datasets/wikitext2/train.txt`, `runtime_store/datasets/wikitext2/tinyshakespeare.txt`)
must return zero hits; any hit is replaced before the item is written.

### 3.2 Image - 600 items

| stratum | n | dev | test | source |
|---|---:|---:|---:|---|
| `image_tiny_val` | 600 | 300 | 300 | Tiny-ImageNet-200 `val`, 3 images per class x 200 classes |

Every item has a top-1 prompt/checker (primary) and a caption-style prompt/checker
(secondary). Classes are the 200 `val_annotations.txt` wnids; class names and accepted
synonyms come from `words.txt`. No `train` image is used.

### 3.3 Audio - 400 items

| stratum | n | dev | test | source |
|---|---:|---:|---:|---|
| `audio_command` | 200 | 100 | 100 | FSC official test split, 6 actions stratified |
| `audio_music` | 100 | 50 | 50 | MUSAN music, unselected pool |
| `audio_noise` | 100 | 50 | 50 | MUSAN noise, unselected pool |

Every item asks for the exact line `CLASS=<command|music|noise>; WORD=<yes|no>`. `WORD=yes`
means a spoken command word from the FSC action set (activate, deactivate, change language,
increase, decrease, bring) is present. FSC command items are `command`/`yes`; MUSAN music
and noise items are `music`/`no` and `noise`/`no`. The label is the source class and the
word-presence rule, not an ASR hypothesis.

### 3.4 Video - 400 items

| stratum | n | dev | test | source |
|---|---:|---:|---:|---|
| `video_hmdb_unselected` | 400 | 200 | 200 | HMDB51 clips outside the 3,000-clip local protocol, 8 per class x 50 classes |

Every item has an action-class prompt/checker (primary). A temporal probe is added only when
the clip's first-half and second-half frame-difference energies differ by a relative margin
of at least 5% and both are finite and non-zero; the gold is `first` or `second` from that
proxy. The item records the two energies, the margin, and `temporal_available`. The build
reports the temporal count rather than manufacturing labels for clips that fail the margin.

---

## 4. Sampling rules

### 4.1 Global rules

- One master seed `20261126`; per-stratum RNG is
  `random.Random("<master>:<modality>:<stratum>")` (Python's string-seeded Mersenne
  Twister), except where an existing local split must be reproduced exactly (4.5, 4.6).
- Sampling is without replacement within a stratum.
- Every item has a stable id: `w5-txt-0001..0600`, `w5-img-0001..0600`,
  `w5-aud-0001..0400`, `w5-vid-0001..0400`. Ids are allocated after stratification in
  deterministic stratum order, not in file order.
- A candidate is rejected if its source file is missing, unreadable, zero-length, or if its
  label cannot be verified from the source metadata. The next seeded candidate is drawn.
- No item is written twice. No media file is shared by two items.

### 4.2 Text sampling

- Load `doc/v10.1/paper_library.json` (182 entries, 10 domains). Require non-empty `title`,
  `year`, `authors`, `domain`; titles are unique.
- `text_year`: sample 150 papers; question names the title, asks for the year. Reject a
  candidate if the year string occurs in the title (leakage).
- `text_first_author`: sample 150 papers (a different seeded draw); gold = the first
  comma-separated author, e.g. `J. J. Bull`. Checker accepts the full first author, the last
  token (`Bull`), or the last two tokens for names such as `C. El Mouden`.
- `text_domain`: sample 150 papers; gold = the `domain` field. Reject if the domain words
  occur in the title.
- `text_comparison`: draw triples of distinct papers until 150 valid triples. A triple is
  valid only if the requested extremum (earliest in 75 items, latest in 75) is unique among
  the three years. Aliases A/B/C are assigned in draw order; gold is the extremal alias.
- Passage format for one paper: `Title / Authors / Year / Venue / Domain / Tags / arXiv /
  DOI / Evidence verified / One-line`. For comparison, three such records are prefixed
  `Paper A:`, `Paper B:`, `Paper C:`.
- Consistency: the gold must occur in the passage (case-insensitive) and must not occur in
  the question. Comparison items are checked by recomputing the unique extremum.

### 4.3 Image sampling

- Read `runtime_store/datasets/tiny-imagenet-200/val/val_annotations.txt` (10,000 labelled
  val images, 200 classes) and `words.txt`.
- For each of the 200 classes, sample exactly 3 val images. Each image is verified with
  Pillow (64x64 RGB JPEG) and copied to `media/images/img_XXXX.JPEG`.
- The class label is the wnid's first `words.txt` name; accepted answers are all comma
  synonyms for that wnid. No `train` image and no `test` image (test has no labels) is used.
- `source.split = "val"`; the local image head trained on `train` only, so these val images
  are disjoint from the local train/held-out set.

### 4.4 Audio sampling

- FSC: read `test_data.csv` (3,793 rows). The local audio decomposer evaluated on 200 test
  rows; reproduce that exact draw with `random.Random(20261123).shuffle(rows)[:200]` and
  exclude those 200 row paths. Sample 200 remaining test rows stratified by `action`:
  34/34/33/33/33/33 for the six actions in the order
  `activate, deactivate, change language, increase, decrease, bring`. This uses the official
  speaker-independent test split (10 unseen speakers) and excludes the local eval rows.
- MUSAN: reproduce the audio decomposer's per-class split with
  `random.Random(20261121)`, class order `["speech","music","noise"]`, `os.walk`, shuffle,
  take `fs[:300]`, shuffle, `n_train = int(0.8*900)`. The selected 900 files are the local
  train+held-out pool; exclude all 900. Sample 100 music and 100 noise from the remaining
  music (372) and noise (634) files. This is disjoint from the local train and held-out
  splits.
- Copy is 16 kHz mono PCM-16. FSC utterances are copied in full. MUSAN files are copied as
  a random 10-second excerpt (or the whole file if shorter); the original duration, excerpt
  start, and transform are recorded. All source and copied files are sha256-recorded.
- Label rules are in 3.3. The FSC `action` field supplies `meta.action`; `transcript`,
  `object`, `location`, and `speakerId` are recorded for audit.

### 4.5 Video sampling

- Reproduce the local video-head protocol exactly: sort class dirs by
  `(-number_of_avi, class_name)`, take the first 50 classes, and for each class draw
  `np.sort(np.random.RandomState(20261118).permutation(n)[:60])` (60 clips per class, 3,000
  total). This reproduces the recorded `clip_features.npz` selection. Exclude all 3,000
  selected clips. The bench draws from the remaining 3,766 clips only, so it is disjoint
  from the local train (2,100) and held-out (900) splits.
- For each of the 50 classes, sample 8 clips from its unselected pool (400 total). Copy the
  full `.avi` to `media/video/vid_XXXX.avi`.
- Temporal proxy: decode 8 equally spaced frames with OpenCV, resize to 64x64 grayscale,
  and compute the mean absolute difference between consecutive frames in the first four
  frames (`motion_first`) and the last four (`motion_second`). The temporal gold is `first`
  if `motion_first > motion_second`, else `second`. It is included only if
  `max(motion_first, motion_second) > 1e-6` and
  `abs(motion_first - motion_second) / max(motion_first, motion_second) >= 0.05`.
- Action label is the parent directory name. Accepted answers are the class name with
  `_`/space/hyphen normalisation plus the aliases listed in the generator (e.g.
  `brush_hair` / `brush hair` / `brushing hair`).

### 4.6 Dev/test split

- Seed `20261126`. After all items are created, each modality is split separately.
- Within each stratum, shuffle with `random.Random("20261126:<modality>:<stratum>:split")`.
  Assign `n//2` to dev and the rest to test. Then distribute the remaining slots (one per
  odd-sized stratum, chosen by the same RNG) so every modality is exactly half dev and half
  test: text 300/300, image 300/300, audio 200/200, video 200/200.
- `splits/dev_ids.txt` and `splits/test_ids.txt` list the ids; each item also carries
  `split`. The test split is frozen for the gate. Dev may be used to debug the loader,
  prompts, or checkers; any checker or label change requires a new pre-registration.

### 4.7 Leakage exclusions (must be audited to zero overlap)

| modality | train/eval source of truth | exclusion | bench pool |
|---|---|---|---|
| text | no local training corpus; 13-gram audit vs wikitext2 train + tinyshakespeare | any 13-gram hit | paper_library.json, audit-clean |
| image | `io_train/20261117_2220/image/manifest.json`: train split only (5,400 train + 600 internal val + 2,000 held-out, all from `train/`) | no `train/` image | Tiny-ImageNet `val/` |
| audio FSC | `audio_env_decomp_train_v2.py`: official train split for training, official test for held-out; 200 test rows in `env_cmd4_20261122` | 200 eval rows, all train rows | remaining FSC test rows |
| audio MUSAN | `audio_env_decomp_train_v2.py` + `decomp_20261121`: 720 train + 180 held-out from a 300/class draw | all 900 selected files | unselected music/noise |
| video HMDB | `video_20261118_195541`: 3,000 clips, 2,100 train + 900 held-out per seed | all 3,000 selected clips | 3,766 unselected clips |

The build writes the exclusion sets to `provenance/exclusions.json` and the verifier
re-checks intersection = 0. The FSC speaker intersection with the official train speakers
must also be 0 (official test = 10 unseen speakers).

---

## 5. Item schema (JSONL)

One item per line. UTF-8, `json.dumps(..., ensure_ascii=False, allow_nan=False)`. Common
fields:

```json
{
  "id": "w5-img-0001",
  "modality": "text|image|audio|video",
  "stratum": "text_year|text_first_author|text_domain|text_comparison|image_tiny_val|audio_command|audio_music|audio_noise|video_hmdb_unselected",
  "split": "dev|test",
  "prompt": "the exact user/model prompt",
  "gold": "the exact gold answer string",
  "checker": {
    "type": "regex",
    "match": "fullmatch|search",
    "pattern": "...",
    "flags": "i"
  },
  "secondary_tasks": [
    {
      "name": "caption|temporal",
      "prompt": "...",
      "gold": "...",
      "checker": {"type": "regex", "match": "fullmatch|search", "pattern": "...", "flags": "i"}
    }
  ],
  "source": {
    "path": "path relative to the Phoenix root",
    "sha256": "sha256 of the source file",
    "dataset": "Tiny-ImageNet-200|Fluent Speech Commands|MUSAN|HMDB51|paper_library",
    "split": "val|test|unused_pool|paper_library",
    "annotation": "path and/or row identity used to derive the label"
  },
  "media": {
    "path": "path relative to the bench root, e.g. media/images/img_0001.JPEG",
    "sha256": "sha256 of the copied file",
    "bytes": 12345
  },
  "meta": {
    "passage": "text only: the passage; also in prompt",
    "question": "text only: the question",
    "wnid": "image only",
    "class_index": "image/video only",
    "class_name": "image only",
    "synonyms": ["image only"],
    "gold_caption": "image only",
    "audio_class": "audio only",
    "word_present": "audio only",
    "action": "audio/video only",
    "transcript": "audio FSC only",
    "speaker_id": "audio FSC only",
    "duration_s": "audio only",
    "motion_first": "video only",
    "motion_second": "video only",
    "temporal_margin": "video only",
    "temporal_available": "video only"
  }
}
```

`media` is `null` for text. `secondary_tasks` is `[]` when there is no secondary task.
The exact per-modality meta keys are produced by the generator and checked by the verifier;
extra keys are allowed. `gold` is always the answer the primary checker must accept.

### 5.1 Checker semantics

Checkers are Python `re` patterns. `match = "fullmatch"` means `re.fullmatch(pattern,
response, flags)`; `match = "search"` means `re.search(pattern, response, flags)`.
`flags = "i"` means `re.IGNORECASE`; no other flags are used. Patterns are stored as
strings, compiled with `re.compile`, and may not contain backreferences to untrusted input.
The evaluator must apply the checker to the raw response after stripping a trailing newline
only. It must not lowercase, stem, or otherwise rewrite the response; the patterns already
allow case, surrounding quotes, and terminal punctuation where appropriate.

---

## 6. Checker definitions by modality

### 6.1 Text

- `text_year`: fullmatch on the four-digit year, optional surrounding whitespace and
  punctuation.
- `text_first_author`: fullmatch on the full first-author name or its last token / last two
  tokens, with `.` and `-` allowed inside initials and whitespace flexible.
- `text_domain`: fullmatch on the domain with `_`, space, or `-` accepted between words.
- `text_comparison`: fullmatch on `A`, `B`, or `C` (case-insensitive, optional period).

### 6.2 Image

- Primary top-1: fullmatch on any `words.txt` synonym for the wnid, with spaces or
  underscores accepted, optional surrounding quotes/backticks and terminal punctuation.
- Caption: search for any synonym in the caption; `gold` is the template
  `A photo of a <class>.` and must pass its own checker.

### 6.3 Audio

- Fullmatch on the exact line
  `CLASS=<command|music|noise>; WORD=<yes|no>`, case-insensitive, whitespace flexible,
  optional terminal period.
- The prompt states the format and the definition of `WORD=yes`; the gold is the exact line
  for the source class.

### 6.4 Video

- Primary action: fullmatch on the HMDB51 class name with `_`/space/hyphen normalisation,
  plus the generator's alias list (e.g. `ride_bike` / `ride bike` / `riding a bike`).
- Temporal: fullmatch on `first` or `second`, case-insensitive, optional period, only for
  `temporal_available = true`.

---

## 7. Provenance and licences

Every item records `source.path` and `source.sha256`; every copied media file records
`media.sha256` and `media.bytes`. `provenance.json` records dataset-level source URLs,
archives, licences, and the exclusion sets.

| dataset | local path | licence / terms | attribution |
|---|---|---|---|
| Tiny-ImageNet-200 | `runtime_store/datasets/tiny-imagenet-200` | ImageNet terms of access: non-commercial research/education; not for commercial use | Deng et al., ImageNet, CVPR 2009; Stanford CS231N distribution |
| Fluent Speech Commands | `runtime_store/datasets/audio/fluent_speech_commands` | **CC BY-NC 4.0** (`https://creativecommons.org/licenses/by-nc/4.0/`) | Lugosch, Ravanelli, Ignoto, Tomar, Bengio, arXiv:1904.03670, 2019 |
| MUSAN | `runtime_store/datasets/musan_extracted/musan` | CC BY 4.0 per the ModelScope card; each file is under a Creative Commons licence or US public domain, with per-subset LICENSE/ANNOTATIONS. No commercial-use-forbidden content included per the corpus README | Snyder, Chen, Povey, MUSAN, arXiv:1510.08484, 2015 |
| HMDB51 | `runtime_store/datasets/video/hmdb51` | research-use dataset; the mirror has no explicit licence file. Treat as academic/research use and verify before redistribution | Kuehne, Jhuang, Garrote, Poggio, Serre, HMDB51, ICCV 2011 |
| text | `doc/v10.1/paper_library.json` | internal project metadata; arXiv/Crossref factual metadata, no full-text redistribution | paper_library.json provenance fields |

Because FSC is CC BY-NC, the bench is **non-commercial research use only**. The bench README
repeats this. MUSAN attribution and HMDB/Tiny-ImageNet terms are repeated there too. The
media copies are local benchmark copies, not a redistribution grant.

---

## 8. Validation gates (must all pass before the bench is usable)

1. **Load:** 100% of lines parse as JSON; every item has the required fields; 2,000 items.
2. **Ids:** no duplicate ids; no duplicate media path.
3. **Gold self-test:** 100% of primary checkers pass on their own `gold`; 100% of secondary
   checkers pass on their own gold (`gold_caption` or temporal gold).
4. **No NaN/Inf:** every numeric value in every item is finite; `allow_nan=False` on write.
5. **Passage/answer consistency:** text gold occurs in the passage and not in the question
   (comparison items recompute the unique extremum); image class matches the val annotation;
   audio label matches FSC action / MUSAN directory; video action matches the parent dir and
   temporal gold matches the recorded motion comparison.
6. **Leakage:** intersection of selected source paths with each exclusion set is 0; FSC
   selected speakers intersect official train speakers at 0; text 13-gram audit hits = 0.
7. **Split:** exactly 1,000 dev / 1,000 test; each modality exactly half.
8. **Size:** total bytes of the bench root < 1 GiB (1,073,741,824 bytes), so it fits rental
   part A.
9. **Separation (not part of this assembly):** run two known-different arms and a null arm
   on the test split. The bench is not a shipping gate unless the known-different pair shows
   the pre-declared +0.5 effect and the null arm does not show a difference. This is the H5
   kill criterion and remains open.

---

## 9. Analysis plan

- Report overall and per-modality `pass` counts, pass rates, and Wilson 95% CIs on the test
  split. Report dev only as a diagnostic.
- Report the difference between arms with the Newcombe interval and the McNemar test for
  paired runs; report the bootstrap as sensitivity.
- Report the per-stratum table. Text comparison, image caption, audio components, and video
  temporal are secondary and are not substituted for the primary metric after seeing
  results.
- Report MDE at the observed pass rate and at p=0.5. The headline power is the p=0.5 row at
  N=2,000.
- Do not pool modalities without also reporting the per-modality rows; a text gain cannot
  hide an audio loss.
- Do not tune the test split. Any item/checker change after the first run requires a new
  pre-registration hash and a new split; otherwise the result is exploratory.

---

## 10. What remains for a "true 2k"

This assembly is a complete 2,000-item deterministic bench, but the following are honest
gaps against a fully human-annotated 2k capability suite:

1. **Video temporal labels are a motion-energy proxy, not human temporal boundaries.** The
   primary action labels are real HMDB51 class labels; the first/second-half question is
   derived from frame differences. A true temporal set needs human start/end or action-phase
   annotations (or clip selection from a dataset that ships them).
2. **Audio word presence is command-word presence, not full ASR.** The `WORD` bit is true
   for FSC commands and false for the selected MUSAN music/noise; it does not test arbitrary
   word spotting or lyrics. A true set needs human word-level transcripts for music/noise
   (MUSAN music can contain vocals).
3. **Text is paper-metadata QA, not open-domain reading comprehension.** It tests exact
   extraction and three-way comparison from a local structured corpus. Adding project-doc
   and Wikipedia passages with human-written questions is the next step.
4. **Image captions are label-presence checks, not caption quality.** The caption checker
   only verifies the class word; it does not score fluency, attributes, or relations.
5. **No human IAA yet.** H5 asks for kappa >= 0.6. The labels here are deterministic by
   construction, so IAA is 1.0 by definition for the primary checks; a human IAA study is
   still needed for any subjective secondary metrics added later.
6. **Separation and null-arm runs are not done.** The bench has not yet shown it separates
   a known +0.5-effect pair or that a null arm stays null.
7. **The rental bundle path differs.** `rental_bundle_manifest.md` G2 expects
   `runtime_store/eval/w5/`; this assembly lives in `doc/v10.1/capability_bench/` per the
   task. Copy or point the generator at the new path when closing G2.
8. **Media licensing review.** FSC is CC BY-NC (non-commercial); HMDB51 is research-use with
   no explicit mirror licence; Tiny-ImageNet is non-commercial research. A redistribution
   review is required before the bench leaves the local/rental research context.

---

## 11. Change control

- The hash of this file at seal time is stored in
  `doc/v10.1/capability_bench_prereg.sha256` and in the bench manifest.
- Any change to strata, sampling, schema, checkers, split seed, or metrics invalidates the
  hash. Re-run the generator and verifier with a new prereg hash and a new `createdUtc`.
- The generated item files are immutable for a given hash. The verifier writes its report
  without modifying items.
- No production service, database, config, or build artifact is touched by this assembly.
