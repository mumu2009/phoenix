# Memetics through tensors: what is the rest of embedding space, and do memes live there?

**Status:** research round, 2026-12-01. Offline, **CPU only**, read-only w.r.t. production —
no `compile.bat`, no gateway/supervisor restart, no `git commit`. The only network use is
**141 HTTP calls** (cap 160) to the already-running local 8B judge on `127.0.0.1:8082`.
**Pre-registration hash:** `305d844f8edaf110c56bc9703403f1d570849672d962f52c9547ffea87e2a4a5`
(`prereg.md`, hashed before any residual/density/outcome statistic was computed; every test
script asserts it).
**Artifacts:** `build/tmp/memetics_tensor_20261201/` (paths below are relative to it).

---

## 0. The question

The frozen memetics line (
[memetics_freeze_20261201.md](memetics_freeze_20261201.md)) treated memes as nodes and
edges: word graphs, meme co-occurrence graphs, hub adjacency, bridging. The owner's reframing
is tensor-first: in a word-embedding space every word is a vector, so **what is the rest of
the space — the points with no words — and do memes live in, or move toward, those empty
regions** (composition, subtext)?

This is a different object. A graph asks *who is adjacent to whom*; a tensor asks *where the
mass is*. "Empty" can then be defined three ways, and the report uses all three:

1. **Residual energy** — the fraction of a phrase vector that lies outside the word manifold
   (the PCA subspace of word vectors).
2. **Density** — the k-nearest-neighbour density at a point, relative to the word cloud.
3. **Interpolation gaps** — the density along straight lines between words and between
   cluster centroids.

Three pre-registered tests follow from the owner's question: are meme-bearing phrases more
off-manifold (A), are void-decoded phrases judged more meme-like (B), and does the
residual/density feature predict propagation better than the platform+history baseline (C)?

**The answer up front.** The empty space is real and it is most of the space — but memes are
**not** in it. Under additive composition a phrase vector cannot leave the word span, and the
points that *are* in the void decode to word salad that a fixed judge scores as **less**
meme-like, not more. On prediction, the tensor feature is **negative for growth** and only
**weakly positive for 7-day persistence** (+0.0027 AUC, larger than the graph's +0.0008 but
below the pre-registered threshold and not Holm-significant). **The tensor view does not add
beyond the graph view** except for that one small persistence lead, which is a reopen item,
not a result.

---

## 1. Data

All from the existing archive; nothing was bought or scraped for this round (GET-only
provenance in `doc/v10.1/memetic_data/raw/manifest.json`).

| source | n docs | licence / provenance |
|---|---|---|
| hot-search event topics recovered from `event_id = <date>_<topic>` in `生命周期_合并v2.parquet` (108,809 events) | 105,259 | Apache-2.0, ModelScope `xys12356/weibo-hotsearch-decay-corpus` |
| archived public texts (`raw/<source>/*.jsonl.gz`: hot-search, RSS, OpenAlex, HN, StackExchange) | 11,906 unique | per-source: Apache-2.0 / CC0 / CC BY-SA / public RSS |
| propagation panel texts (fanqie / douyin / modelscope boards) | 2,639 unique | Apache-2.0, ModelScope `zuiqingfeng6/data-factory` |
| **corpus used** | **119,622 docs / 1,013,420 tokens** | `corpus/stats.json`, `corpus/docs.jsonl` |

Tokenisation: jieba for CJK runs, `[a-z]{2,}` for Latin runs (`build_corpus.py`). 99,518 raw
types; **24,304 types with count ≥ 5** enter the embedding.

**Domestic-mirror search (recorded; not used).** The ModelScope dataset-search API was
reachable and returned two licence-clear candidates within the 2 GB cap:

| dataset | what it is | licence | size | status |
|---|---|---|---|---|
| `Nickshen239/w2v-light-tencent-chinese.bin` | "轻量版腾讯中文词向量" — pretrained Tencent Chinese word vectors | Apache-2.0 | ≈ 406 MB | file endpoint returns **HTTP 403** without an authenticated session; not downloaded |
| `bailu427510/llm-semantic-shift-data` | Chinese-Wikipedia diachronic word2vec (2021 / 2022 / 2026) | Apache-2.0 | multi-GB | same 403 gate; not downloaded |

The owner's ModelScope session file exists, but downloading 400 MB with their account was
outside the "cheap, no-touch" bar. Consequence: the study uses a **corpus-trained space**,
and a pretrained-space replication is the first item in §8. This is a real limitation: a
1.01 M-token skip-gram is a small-data embedding.

**No synthetic phrases were generated** by the 8B: the archived corpus supplies the phrase
sets, so the 8B was used only as a judge (test B) and the 30-minute synthetic budget was not
needed.

---

## 2. The space: embedding, manifold, and what "empty" means quantitatively

Method frozen in `embed.py` / `common.py` before any test:

- **Word vectors:** gensim `Word2Vec`, skip-gram (`sg=1`), `dim=128`, `window=5`,
  `min_count=5`, `negative=10`, `sample=1e-4`, `epochs=8`, `workers=8`, seed `20261201`.
  Realised vocabulary 24,304; median word count 11.
- **Word manifold:** unit-normalise word vectors, PCA to **k = 64** components
  (**98.76 %** of variance). Basis `U` (128×64).
- **Residual energy:** `e(x) = 1 − ||Uᵀx||²` for a unit vector `x`.
- **Density:** in the whitened 64-d PC space (PC scores ÷ √eigenvalue),
  `d(x) = −mean log(kNN-10 distance)`. Higher = denser.
- **Phrase vector:** SIF-weighted mean of content tokens (stopwords dropped),
  `a/(a+p(w))` with `a = 1e-3`, L2-normalised. SIF weights are computed on the corpus.

### 2.1 Geometry: the void is real, and it is not between clusters

`geometry.py` → `results/geometry.json`, `results/geometry.png` (6,000 random directions,
2,000 word-pair midpoints, 120 centroid-pair midpoints).

| set | density p05 | median | p95 | share below word p05 |
|---|---|---|---|---|
| words (24,304) | −2.507 | **−1.454** | −0.177 | — |
| random unit directions (6,000) | −3.692 | **−3.542** | −3.383 | **100 %** |
| word–word midpoints (2,000) | — | **−1.412** | — | **1.2 %** |
| cluster-centroid midpoints (120 pairs) | — | **−0.822** | — | **0 %** |

Three readings, all quantitative:

1. **The rest of the space is most of it.** Every one of 6,000 random directions is less
   dense than the 5th-percentile word — the word cloud occupies a thin, dense shell.
2. **Composition does not create void.** Midpoints between two words are as dense as words
   themselves (median −1.41 vs −1.45); midpoints between cluster centroids are *denser*
   (−0.82). Interpolating in embedding space lands on the manifold, not in a gap. Whatever
   composition/subtext is, it is not a geometric hole between clusters.
3. **Off-manifold energy is a near-degenerate measure for additive phrases.** Words sit at
   `e ≈ 0.0016` (PCA truncation only); random directions sit at `e ≈ 0.50` (64 of 128
   dimensions are outside the basis); **phrases sit at `e ≈ 0.006–0.012`**. A mean of word
   vectors is *by construction* in the word span, so phrase residual energy can only measure
   truncation. This is a structural ceiling on test A, stated here and again in §8.

![geometry](../../build/tmp/memetics_tensor_20261201/results/geometry.png)

---

## 3. Pre-registration and execution

Frozen in [`prereg.md`](../../build/tmp/memetics_tensor_20261201/prereg.md), SHA-256
`305d844f…a4a5`, before any test ran. Frozen phrase strata (`corpus/sets.json`):

| stratum | rule | n |
|---|---|---|
| **S1** high-R demo lines | the 8 internal, never-posted candidates in `latest/harmless_demo_highR.json` | 8 |
| **S2** observed viral phrases | archived hot-search topics ranked by `out_peak` (top 150 of 5,783) | 150 |
| **S3** formula-derived candidates | archived items ranked by the v2 formula `R = S_gen·exp(w·z̃)`, top 150 | 150 |
| **controls** | all other corpus docs, matched on token length (±1) and mean log word frequency (±0.5), 50 per meme phrase | 118,983 pool |

Overlaps: S1∩S2 = 0, S1∩S3 = 0, S2∩S3 = 5. S2 is outcome-defined and is **descriptive
only** — never used in test C.

**Deviations (all recorded; none changes a hypothesis):**

- **D1 — judge harness repair.** 13/60 filled-arm replies were unparseable in the first pass
  (a differential-missingness risk). The 13 were re-asked **once** with an explicit reply
  contract (`"Reply with one integer 0-10 and nothing else"`), raw text captured, same
  prompt content, T = 0. Call budget 141/160. Anchors (8 S1 lines) were scored in the same
  repair step.
- **D2 — C1 baseline alignment.** The pre-registration named `Xall` (79 cols); the published
  `auc_base` design is `C+cal+cats+X+H+S[:,10:12]` (81 cols) with the last 7 days of test
  rows dropped as right-censored. The exact published design was used so the ΔAUC is
  directly comparable to the graph increment.
- **D3 — C4 subset.** C4 was pre-registered as "douyin next-day persistence"; the published
  endpoint is the `douyin_hot` board (n = 2,354), not all boards. Restricted accordingly.
- **D4 — geometry figure** is descriptive, not pre-registered.

---

## 4. Test A — are meme-bearing phrases more off-manifold?

`test_a.py` → `results/test_a.json`. Outcome `e` (primary), `d` (secondary); 2,000-draw
bootstrap CIs; 1,000 within-block label permutations.

| stratum | n | `e` meme | `e` ctrl | **Δe** | `d_z` | 95 % CI (Δe) | Cliff δ | perm p | Δd [95 % CI] |
|---|---|---|---|---|---|---|---|---|---|
| **S1** high-R demo | 8 | 0.01185 | 0.00604 | **+0.00581** | **+0.68** | [−0.00037, +0.01371] | +0.555 | 0.062 | **−0.111 [−0.224, −0.014]** |
| **S2** observed viral | 150 | 0.00825 | 0.00747 | +0.00078 | +0.09 | [−0.00063, +0.00238] | +0.053 | 0.146 | −0.027 [−0.067, +0.009] |
| **S3** formula-derived | 150 | 0.00640 | 0.00701 | **−0.00062** | −0.09 | [−0.00150, +0.00037] | −0.043 | 0.850 | −0.022 [−0.060, +0.015] |
| **S1+S3** confirmatory | 158 | — | — | **−0.00029** | **−0.04** | [−0.00125, +0.00079] | −0.013 | — | — |

Reading:

- The **pre-registered confirmatory pool (S1+S3) is null and slightly negative** (`d_z =
  −0.04`, CI spans 0). The formula's own highest-R candidates are *not* more off-manifold.
- **S1 alone trends positive** (`d_z = 0.68`, p = 0.062, CI touches 0) — but n = 8, and its
  OOV rate is 42 % (the whimsical lines use words absent from the hot-search vocabulary), so
  the density secondary is confounded: with 42 % of content tokens dropped, the phrase
  vector is built from fewer, rarer words. The `Δd = −0.111 [−0.224, −0.014]` (lower density)
  is consistent with the hypothesis but **cannot be separated from the OOV/length confound**
  at n = 8. It is a reopen lead, not evidence.
- The metric's narrow dynamic range (§2.1, reading 3) means test A had little room to detect
  anything even if the hypothesis were true. This is the main reason to treat the A null as
  "phrases do not leave the word span" rather than "memes are not special".

**Verdict A: NOT SUPPORTED (confirmatory). S1: REOPEN as descriptive only.**

---

## 5. Test B — are void-decoded phrases judged more meme-like?

`test_b.py` → `results/test_b.json`. 4,000 random unit directions, scored by `d`; void arm =
lowest-density decile, filled arm = highest-density decile; each point decoded to its 3
nearest content words by cosine; 60 phrases per arm; fixed judge
(`Llama-3.1-8B-Instruct Q4_K_M`, T = 0, top_k = 1).

| arm | n | mean score (0–10) | sd | P(score ≥ 7) |
|---|---|---|---|---|
| **void** (lowest-density decile) | 60 | **3.10** | 2.34 | 18.3 % |
| **filled** (highest-density decile) | 60 | **4.95** | 3.21 | 45.0 % |
| **difference (void − filled)** | | **−1.85** | | **CI [−2.82, −0.80]**, Welch p = 4.7e-4 |
| adjusted for decoded-word frequency | | **−1.97** | | CI [−3.00, −0.93] |
| anchors: 8 S1 high-R lines | 8 | **8.9** (7×9, 1×8) | | — |

Examples (void): `陈绮杨`, `取消高铁星河`, `提高性能材料`, `dna诱导式`.
Examples (filled): `全员你好星期六`, `演唱会鹿晗门票`, `海底身亡 icu`, `价格美元相思`.

Reading:

- The direction is **opposite to the hypothesis, and significant**: void-decoded phrases are
  judged *less* meme-like than dense ones (−1.85 points, CI excludes 0, adjusted −1.97).
- The judge is not broken: it scores the constructed high-R lines at 8–9 while scoring the
  decoded word salad at 3–5, so it does discriminate "catchy line" from "random string".
- **Caveat:** the judge cannot separate "not meme-like" from "not fluent". Void phrases are
  incoherent word triples; a fluency-controlled design (§8) is needed to know whether void
  structure *per se* is anti-memetic or merely unreadable.
- Also note that in absolute terms **both** arms are void relative to the word cloud: every
  random direction is below the word 5th-percentile density (§2.1). The contrast is therefore
  "far void vs near void", not "void vs occupied". Even the densest random decile is outside
  the word cloud.

**Verdict B: NOT SUPPORTED (significant in the reversed direction).**

---

## 6. Test C — does residual/density add predictive value?

`test_c.py`, `c4_and_null.py` → `results/test_c.json`. Baselines reproduce the published
protocols (ridge α = 1 for rates, logistic C = 1 for AUC, train-only standardisation).
Residual features are `e` and `d` only (2 columns).

| id | endpoint | baseline | base | +residual | **Δ** | 95 % CI | verdict |
|---|---|---|---|---|---|---|---|
| **C1** | 7-day event persistence AUC (`y7`) | published `auc_base` (81 cols) | 0.9045 | 0.9071 | **+0.00267** | **[+0.00088, +0.00468]** | REOPEN |
| C2 | 2026 fanqie growth rate R² (EP1) | `P+F` (34) | 0.4196 | 0.4161 | **−0.00347** | [−0.00470, −0.00138] date · [−0.0102, +0.0021] item | NOT SUPPORTED |
| C3 | 3-board growth rate R² (EP2) | `P+F` (34) | 0.0550 | 0.0291 | **−0.0258** | [−0.0889, +0.0128] | NOT SUPPORTED |
| C4 | douyin next-day persistence AUC | `C+cal+P+F` (37) | 0.5673 | 0.5634 | **−0.0039** | [−0.0165, +0.0046] | NOT SUPPORTED |

Controls and comparisons:

- **C1 permutation null** (30 refits with `e,d` shuffled across rows): mean −0.00005, 95th
  percentile **+0.00028**, maximum +0.00031. Observed **+0.00267** → **p = 0.032**; the
  increment is ~9× the null's 95th percentile.
- **Graph comparison on the same endpoint:** the published structure block gives
  **+0.00079 [−0.00158, +0.00316]** on `y7`. The tensor increment (+0.00267) is ~3.4× larger
  and its CI excludes 0 while the graph CI includes 0.
- **C1 with OOV and length added:** ΔAUC falls to **+0.00118** — part of the increment is
  carried by word coverage/length, and the effect is not robust to that control.
- **Multiplicity:** three primary tests. Holm at α = 0.05: B (p = 4.7e-4) passes the first
  step; **C1 (p = 0.032) fails the second step (0.032 > 0.025)**; A fails. C1 is therefore
  a *reopen*, not a confirmed effect, on the pre-registered rule (it also misses the
  ΔAUC ≥ 0.005 threshold).
- Marginal rank correlations on test rows are small: `ρ(e, y7) = +0.069`,
  `ρ(d, y7) = −0.019`; for EP1 `ρ(e, r) = −0.055`, `ρ(d, r) = +0.042`.
- The reproduced C1 baseline is 0.9045 (published 0.9028); the 0.0017 gap is the 1,585
  events without a usable phrase vector, which are dropped from both arms of the contrast.

**Verdict C: REOPEN on 7-day persistence (positive, beyond the graph increment, but below
the pre-registered threshold, Holm-failing, and OOV/length-sensitive). NOT SUPPORTED on
2026 panel growth and on panel persistence (both negative).**

---

## 7. Honest verdicts

| test | question | verdict | key numbers |
|---|---|---|---|
| **A** | meme phrases more off-manifold than matched ordinary phrases | **NOT SUPPORTED** (confirmatory); **S1 REOPEN** (n = 8) | S1+S3 `d_z = −0.04` [−0.0012, +0.0008]; S1 `d_z = 0.68`, p = 0.062; S1 density Δ = −0.111 [−0.224, −0.014] but 42 % OOV |
| **B** | void-decoded phrases judged more meme-like | **NOT SUPPORTED** (reversed) | void 3.10 vs filled 4.95, diff **−1.85** [−2.82, −0.80], p = 4.7e-4; anchors 8–9 |
| **C** | residual/density adds over platform+history | **REOPEN** on persistence; **NOT SUPPORTED** on growth | C1 ΔAUC **+0.00267** [+0.00088, +0.00468], perm p = 0.032, drops to +0.00118 with OOV/len; C2 **−0.0035**, C3 **−0.0258**, C4 **−0.0039** |

**Does the tensor view add anything beyond the graph view?** On **growth prediction, no**:
the tensor features are negative on both 2026 panel endpoints, exactly like the graph's
content blocks (the frozen line's full text block is `ΔR² = −0.0581`). On **7-day
persistence, a small
yes**: +0.00267 AUC, ~3.4× the graph structure block's +0.00079, with a CI that excludes 0
where the graph's does not — but the effect is below the pre-registered 0.005 threshold,
fails Holm, and shrinks by more than half when word coverage and length are added. The
honest sentence is: **the tensor view produces one small persistence lead that the graph did
not, and nothing else.**

**On the owner's specific picture** — memes as points in, or moving toward, the empty regions:
the evidence says the opposite. The void is real (100 % of random directions sit below the
word cloud's 5th-percentile density), but (i) additive phrase vectors cannot leave the word
span, so composition does not create off-manifold energy; (ii) interpolation between words
and between clusters lands in *dense* regions, so subtext is not a geometric hole; and
(iii) what actually sits in the void decodes to word salad that the judge scores **lower**
than dense-region phrases. If anything, in this corpus, **the empty regions are anti-memetic**.

---

## 8. What data / experiment would settle it

1. **A pretrained Chinese embedding.** Replicate test A in the Tencent light vectors (or the
   diachronic wiki vectors) once authenticated access is available. If the S1 density lead is
   an artifact of a 1 M-token corpus embedding, it will vanish. This is the cheapest decisive
   check.
2. **A phrase-level manifold, not a word-level one.** Fit the manifold on **attested n-grams**
   (corpus bigrams/trigrams and their SIF composites) and measure a phrase's residual against
   *that* manifold. With additive composition the word-span residual is structurally ~0; an
   attested-phrase manifold is the only version of "off-manifold" with dynamic range.
3. **A composition model with subtext.** Train a small predictor of a phrase vector from its
   words (e.g., a linear map plus a context term) on ordinary phrases, then measure the
   residual of meme-bearing phrases against that predictor. Subtext, if it exists, is the
   part of the meaning not recoverable from the words — a supervised residual, not a PCA one.
4. **Human ratings.** The 8B judge is a proxy; 3 raters × 200 phrases (void, filled, S1, and
   real hot-search phrases) would validate or kill the test-B reversal.
5. **Fluency-controlled void sampling.** Decode void points to *attested* short phrases that
   are merely rare (e.g., low-frequency trigrams), so "rare/novel composition" is separated
   from "unreadable word salad". This is the version of test B that could actually detect
   "memes live in the sparse regions".
6. **The frozen line's own reopen conditions** still gate test C: exposure denominator and
   per-event series at ≤ 1 h, without which the growth endpoints remain proxies.

---

## 9. Artifacts and reproduction

Under `build/tmp/memetics_tensor_20261201/` (CPU only, seed `20261201`):

| file | content |
|---|---|
| `prereg.md`, `prereg.sha256` | frozen pre-registration and hash (`305d844f…a4a5`) |
| `build_corpus.py`, `corpus/` | corpus (119,622 docs, 1,013,420 tokens), `docs.jsonl`, `stats.json`, `sets.json`, `control_pool.json` |
| `embed.py`, `emb/` | `w2v.model`, `space.npz` (W, U, whitened coords, kNN), `space_summary.json` |
| `common.py` | phrase encoder, residual energy, density, batch features, prereg check |
| `extract_sets.py` | frozen strata S1/S2/S3 (data prep only) |
| `test_a.py` → `results/test_a.json` | test A, 158 meme phrases + 118,313 controls |
| `test_b.py`, `fix_test_b.py` → `results/test_b.json` | test B, 120 + 21 judge calls, raw replies cached |
| `test_c.py`, `c4_and_null.py` → `results/test_c.json` | test C, four endpoints, bootstrap CIs, 30-refit permutation null |
| `geometry.py` → `results/geometry.json`, `geometry.png` | the void geometry |
| `test_c.log`, `c4_null.log`, `embed.log` | run logs |

Reproduce, in order (≈ 25 min total on 8 CPU cores; the judge needs `llama-server` on 8082):

```
python -m venv venv --system-site-packages       # Python 3.13.5
venv\Scripts\pip install gensim==4.4.0 jieba polars
python build_corpus.py && python embed.py && python extract_sets.py
python test_a.py
python test_b.py && python fix_test_b.py
python test_c.py && python c4_and_null.py
python geometry.py
```

Environment: Python 3.13.5 (Anaconda), numpy 2.1.3, pandas 2.2.3, scikit-learn 1.6.1,
scipy 1.15.3, polars 2.2.0, gensim 4.4.0, jieba 0.42.x. The temporary venv used for the run
was removed after the fact to keep the artifact directory small (109 MB); recreate it with
the two lines above. `results/test_*.json` and `emb/space.npz` contain everything needed to
audit the numbers without re-running the embedding.

Reading, in this order: §2.1 (the void is real but not between clusters) → §5 (void is
anti-memetic to the judge) → §6 C1 (the one positive, small persistence lead).
