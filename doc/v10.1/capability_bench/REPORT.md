# W5 / I12 capability bench - assembly report

**Date:** 2026-11-26 (+08:00)
**Status:** BUILT + VERIFIED. CPU-only local assembly. No production service, database,
config, build, `compile.bat`, or git commit was touched.

## 1. Pre-registration

| field | value |
|---|---|
| path | `doc/v10.1/capability_bench_prereg.md` |
| sha256 | `7519fd4c306f78eb6595dd2887b9eb9aa6b99706f653323417cae901dbe11d2c` |
| hash file | `doc/v10.1/capability_bench_prereg.sha256` |
| sealed | before any item was generated; the builder refuses to run on a hash mismatch |
| master seed | `20261126` |

## 2. Item table

| stratum | modality | dev | test | total |
|---|---|---:|---:|---:|
| `text_year` | text | 75 | 75 | 150 |
| `text_first_author` | text | 75 | 75 | 150 |
| `text_domain` | text | 75 | 75 | 150 |
| `text_comparison` | text | 75 | 75 | 150 |
| `image_tiny_val` | image | 300 | 300 | 600 |
| `audio_command` | audio | 100 | 100 | 200 |
| `audio_music` | audio | 50 | 50 | 100 |
| `audio_noise` | audio | 50 | 50 | 100 |
| `video_hmdb_unselected` | video | 200 | 200 | 400 |
| **total** | | **1,000** | **1,000** | **2,000** |

Sampling and leakage controls:

- **Text:** `doc/v10.1/paper_library.json` (182 papers, 10 domains). 150 year, 150 first
  author, 150 domain, 150 three-paper earliest/latest comparison. 13-gram audit against
  `wikitext2/train.txt` + `tinyshakespeare.txt`: **0 hits**.
- **Image:** Tiny-ImageNet-200 `val`, 3 images x 200 classes = 600. No `train` image is
  used; the local image head trained from `train/` only. Each item has a top-1 checker and
  a caption-style class-presence checker.
- **Audio:** 200 FSC official-test commands (34/34/33/33/33/33 across the 6 actions),
  excluding the 200 test rows used by the local audio-decomposer eval; 100 MUSAN music and
  100 MUSAN noise from the unselected pool outside the local 300/class train+held-out draw.
  Labels are `CLASS=<command|music|noise>; WORD=<yes|no>`.
- **Video:** 400 HMDB51 clips from the 3,766 clips outside the local 3,000-clip video-head
  selection (2,100 train + 900 held-out). 50 classes x 8. 351/400 have a motion-proxy
  temporal question (first/second half); 49 clips fail the 5% margin and get no temporal
  task.
- **Split:** 50/50 stratified by question type / class / action; test frozen.

## 3. Checker self-test

- Primary checkers + secondary checkers: **2,951 / 2,951 pass on their own gold**.
- Breakdown: 2,000 primary checks + 600 image caption checks + 351 video temporal checks.
- No duplicate ids, no duplicate media path, no NaN/Inf.
- 100% of items load from `items/all.jsonl` (2,000) and the four per-modality files.

## 4. Independent verification

`tools/verify_bench.py` re-reads source metadata and re-runs every check independently.
Result: **PASS**.

| check | result |
|---|---|
| prereg hash | PASS `7519fd4c…` |
| load / required fields / ids | PASS 2,000 items, no duplicates |
| counts / split | PASS 600/600/400/400; 1,000 dev / 1,000 test |
| checker self-test | PASS 2,951 / 2,951 |
| no NaN/Inf | PASS |
| source + media sha256 / bytes | PASS (600 image, 400 audio, 400 video) |
| text passage/answer consistency | PASS |
| text 13-gram contamination | PASS 0 hits |
| image labels vs `val_annotations.txt` | PASS |
| audio labels vs FSC CSV / MUSAN dirs | PASS |
| video labels vs HMDB class dirs + temporal recompute | PASS 351 temporal |
| leakage intersections | PASS 0 for FSC eval, MUSAN train+heldout, HMDB train+heldout, image train, FSC train speakers |
| media loadability (PIL/soundfile/OpenCV) | PASS |
| size < 1 GiB | PASS **213,058,009 bytes = 203.19 MiB** |

Full machine-readable report:
`doc/v10.1/capability_bench/provenance/verification_report.json`.

## 5. Power / MDE

Primary metric: binary exact-check pass. Two independent arms, equal n, alpha=0.05
two-sided, power=0.80; `MDE = (z_.975+z_.8)*sqrt(2 p (1-p)/n_arm)`.

| N | n/arm | p=0.50 | p=0.70 | p=0.80 | p=0.90 | rubric-equiv. (sigma=2.4) |
|---:|---:|---:|---:|---:|---:|---:|
| **2,000** | 1,000 | **6.26 pp** | 5.74 pp | 5.01 pp | 3.76 pp | 0.301 |
| 1,000 | 500 | 8.86 pp | 8.12 pp | 7.09 pp | 5.32 pp | 0.425 |
| 600 | 300 | 11.44 pp | 10.48 pp | 9.15 pp | 6.86 pp | 0.549 |
| 400 | 200 | 14.01 pp | 12.84 pp | 11.21 pp | 8.40 pp | 0.672 |

The 2k bench meets the H5 rubric-equivalent 0.30 at N=2,000, but **not at N=1,000**
(0.425). Its primary metric is binary exact-check; the headline is **6.26 pp at N=2,000**.
Per-modality MDEs at p=0.5: text 11.44 pp (600), image 11.44 pp (600), audio 14.01 pp (400),
video 14.01 pp (400). 95% CI plan: Wilson per proportion, Newcombe hybrid score for the
difference; 10k bootstrap as sensitivity; McNemar for paired runs.

## 6. Exact paths

Bench root:

`E:\079\v6.0Alixander\phoenix\doc\v10.1\capability_bench\`

| path | contents |
|---|---|
| `...\capability_bench_prereg.md` | sealed pre-registration |
| `...\capability_bench_prereg.sha256` | sha256 of the prereg |
| `...\capability_bench\manifest.json` | counts, hashes, self-test, MDE, leakage |
| `...\capability_bench\items\text_qa.jsonl` | 600 text QA |
| `...\capability_bench\items\image.jsonl` | 600 image |
| `...\capability_bench\items\audio.jsonl` | 400 audio |
| `...\capability_bench\items\video.jsonl` | 400 video |
| `...\capability_bench\items\all.jsonl` | 2,000 combined |
| `...\capability_bench\labels.csv` | id/modality/stratum/split/gold/source |
| `...\capability_bench\splits\dev_ids.txt` | 1,000 dev ids |
| `...\capability_bench\splits\test_ids.txt` | 1,000 test ids |
| `...\capability_bench\media\images\` | 600 copied Tiny-ImageNet val JPEGs (~1.12 MiB) |
| `...\capability_bench\media\audio\` | 400 copied/trimmed WAVs (~68.3 MiB) |
| `...\capability_bench\media\video\` | 400 copied HMDB51 AVIs (~126.6 MiB) |
| `...\capability_bench\provenance\provenance.json` | datasets, licences, source hashes |
| `...\capability_bench\provenance\exclusions.json` | FSC eval 200, MUSAN 900, HMDB 3000 excluded paths |
| `...\capability_bench\provenance\power_table.json` | MDE table |
| `...\capability_bench\provenance\verification_report.json` | independent verifier output |
| `...\capability_bench\tools\build_items.py` | deterministic builder |
| `...\capability_bench\tools\verify_bench.py` | independent verifier |

Media bytes: image 1,174,068; audio 71,581,882; video 132,768,768; total **205,524,718
bytes = 196.0 MiB**. Total bench including JSON/tools: **203.19 MiB**, well under the
1 GiB rental part-A allowance.

## 7. Licences / provenance

- **FSC: CC BY-NC 4.0** - the bench is **non-commercial research use only**.
  Lugosch, Ravanelli, Ignoto, Tomar, Bengio, arXiv:1904.03670.
- **MUSAN:** CC BY 4.0 per the ModelScope card; per-file CC/public-domain. Snyder, Chen,
  Povey, arXiv:1510.08484.
- **HMDB51:** research-use dataset; the mirror has no explicit licence file. Verify before
  redistribution. Kuehne et al., ICCV 2011.
- **Tiny-ImageNet-200:** ImageNet non-commercial research/education terms. Deng et al.,
  CVPR 2009; Stanford CS231N distribution.
- **Text:** internal `paper_library.json` metadata from arXiv/Crossref; no full-text
  redistribution.

## 8. What remains for a "true 2k"

1. **Video temporal labels are a frame-difference proxy, not human temporal boundaries.**
   351/400 clips have the first/second-half question. A true temporal set needs human
   start/end or action-phase annotations, or clips selected from a dataset that ships
   temporal boundaries.
2. **Audio word presence is command-word presence.** FSC commands are `WORD=yes`; the
   selected MUSAN music/noise are `WORD=no`. This does not test arbitrary word spotting,
   and MUSAN music can contain vocals. A true set needs human word-level labels for
   music/noise.
3. **Text is paper-metadata QA, not open-domain reading comprehension.** It tests exact
   extraction and three-way comparison from a structured local corpus. Add project-doc and
   Wikipedia passages with human-written questions next.
4. **Image captions are label-presence checks, not caption quality.** They verify the class
   word, not fluency, attributes, or relations.
5. **No human IAA study.** Primary labels are deterministic, so IAA is 1.0 by construction
   for those checks; a human IAA study is still needed for subjective secondary metrics.
6. **Separation / null-arm run not done.** The bench has not yet shown it separates a
   known +0.5-effect pair or that a null arm stays null. This is the H5 kill criterion and
   the next step after assembly.
7. **Rental path differs.** `rental_bundle_manifest.md` G2 expects
   `runtime_store/eval/w5/`; this bench is at `doc/v10.1/capability_bench/`. Copy or point
   the generator at the new path when closing G2.
8. **Media licence review before leaving the local/rental research context.** FSC is
   CC BY-NC; HMDB51 has no explicit mirror licence; Tiny-ImageNet is non-commercial.

## 9. Constraints honored

- CPU only: OpenCV/Pillow/soundfile/NumPy on the local CPU venv; no GPU work.
- No production touch: no service start/stop, no database/config write.
- No `compile.bat`, no build.
- No git commit.
- All source files are local; no network fetch.
