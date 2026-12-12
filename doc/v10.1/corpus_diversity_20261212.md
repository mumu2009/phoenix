# Corpus diversity: how the KIND of text changes what survives an LLM relay (v10.1)

## ERRATUM (2026-12-12, superseded by `corpus_window8_20261212.md`)

Two claims below are withdrawn; the 8-generation follow-up (4 carriers × 8 payloads × 3 replicate chains, binomial M0/M_level/M_slope/M_both with payload-cluster LOO/AIC) replaces them:

1. **Corpus is a LEVEL effect, not a slope/multiplier effect.** `M_level` beats `M_slope` on LOO (1396.5 vs 1400.8) and AIC (2750.6 vs 2766.4); the top-vs-bottom per-carrier decay contrast is 0.0101 [−0.0045, +0.0258] (includes 0). The `m_corpus` multiplier is dropped. Level and half-life orderings are ANTI-correlated at 8 hops (ρ = −0.40): a carrier that loses its payload at hop 1 keeps a flat curve and therefore the longest half-life, which is exactly why the 16× `m_corpus` spread was an artefact. Level bound at hop 8: hotsearch 0.809 > dialect 0.799 > code 0.768 > product_title 0.727; only the worst carrier is resolvable (−0.083 [−0.155, −0.021]).
2. **The instruction-language effect is carrier-conditional and, where real, a DECAY-RATE shift.** At 8 hops, formal register, Qwen2.5-1.5B: hotsearch `en − zh = 0.000 [−0.144, +0.113]` (null); dialect `−0.175 [−0.248, −0.093]`, with both arms leaving hop 1 at 0.933 and diverging (half-life 27.0 → 12.4; separate rates beat separate intercepts on LOO, −19.0 vs −15.1 nats). The pooled "0.27 level effect" below is a 4-hop level/rate confound driven by the casual register and the `code` carrier; do not quote it as a first-order level lever.

Two results below stand: the level spread is real, and the rank-loss is a NOTATION effect (hop-8 rank retention 0.510 on the frozen Arabic-only matcher vs 0.781 any-notation; any-notation is flat from hop 2, so the rank is re-notated, not forgotten). The window, not the temperature, caused the 4-hop censoring (all four Qwen T=0 cells are un-censored at 8 hops, H 91.9–384.7).

**Run id:** `corpus_diversity_20261212`. **Date:** 2026-12-12 (Asia/Shanghai). **Artifacts:** `phoenix/build/tmp/corpus_diversity_20261212/`. **Prereg bundle hash:** `0e5c31449c7acc090d8e294f640b5418c17503d2a63d7a0bc7a91c571e4513c1`.

**Constraints honoured:** CPU only (`-ngl 0`), one llama-server owned by this run resident at a time, production gateway/supervisor and the production `:8082` server untouched and never restarted, no `compile.bat`, no git command, checkpoint every 100 calls, wall clock inside the 6 h cap. Per-cell sample size unchanged (8 payloads × 4 generations); the RANGE is what widened — **15 text kinds**, 3 prompt languages × 2 registers, 2 output caps, 2 system-prompt states, 2 model families.

## 0. Headline

| # | question | answer |
|---|---|---|
| 1 | Does the KIND of text change what survives? | **Yes, but as a level effect, not a decay-rate effect.** Generation-4 value retention runs from **-0.146** to **0.115** relative to the headline carrier — a spread of 0.26 on the 0–1 retention scale (1.04 of the 4 checkable values) — and the worst kind is individually significant (CI excludes 0) |
| 2 | Is the half-life *ratio* a usable corpus multiplier? | **No at this N.** The fitted `m_corpus` spans -0.32…+2.47 (a 16× half-life spread) — but the pre-registered estimator-free check **fails**: top-vs-bottom R4 gap 0.05 CI [-0.10, 0.20], loss-area gap 0.28 CI [-0.26, 0.82]. Half-life ratios from a 4-generation window are dominated by shallow-slope instability |
| 3 | More or less than the model family does? | **Less.** Corpus spread SD 0.79 ln units vs family/size SD **1.91** in the 7-model panel and a single-family contrast of **-2.18** ln units here (SmolLM2-1.7B vs Qwen2.5-1.5B). The architecture term dominates the carrier term |
| 4 | Most transmissible kinds | `dialect`, `slogan`, `mixed_zh_en` (ΔR4 +0.115, +0.094, +0.094) |
| 5 | Least transmissible kinds | `emoji`, `poem`, `product_title` (ΔR4 -0.021, -0.042, -0.146) — only `product_title` has a CI excluding 0 |
| 6 | Which text features predict it? | **None reliably.** On the decay slope the only Holm-significant feature is `value_occurrences` (ρ = +0.65, p = 0.014), but it is near-constant by construction (13 kinds at 4.0, `poem` 3.0, `code` 7.0) so it is a 'code is different' indicator, not a gradient; on the level outcome nothing survives (0.257 at best, Holm p = 1.000, R² = 0.06) |
| 7 | Formula | **not updated with a corpus multiplier.** The multiplicative law keeps its family/size/temperature terms; the corpus effect is reported as a bounded level shift (sections 4-5) with the failed identification test stated explicitly |
| 8 | Drift / mutation / refusal | drift at g4 0.28–0.45 across kinds; mutation mix dominated by verbatim; refusal **0.0026** |

Achieved **2598** scored calls — main 2054 (1,440 Qwen2.5-1.5B + 614 SmolLM2-1.7B, of which 480 are the complete anchor-temperature grid and 134 are truncated T=1.2 rows), W1 288, W2 128, W3 128. 15 cells were clock-truncated and are excluded from the fits (`results/analysis.json` → `truncated_cells`).

## 1. Preregistration and what changed

Hashed **before the first experimental call**; the main run started afterwards.

| artifact | sha256 |
|---|---|
| `prereg.md` | `6ce56f0941138699ae5227813db295e68814a71436fb7ab67573fe545c14771f` |
| `carriers.jsonl` | `1756054ee82d2f7743d858c17a6a0afcad4f851ce5671a07d2e1aa189ea37a1d` |
| `calibration.json` | `8f9ed3b795359a41e5db0710c4f54b402eace67b1f6e9ab4da6a007e9f9d46ff` |
| `corpus_types.json` | `3d96f5c13436a630ccbb53e9eea5a3d2aeb304c0b0ff0da31bc04117f3e3c973` |
| `scripts\cd_seeds.py` | `a928081ef4b5efd2baf63ff01fa668f5aea135ce106ac55b9becdfaaecf4fd72` |
| `scripts\cd_run.py` | `db447642ca046be295523250f36ab40fdb3f68d6a39763e735efb6d60a511ff5` |
| `scripts\cd_lane.py` | `5aa6a1bb2b3f93ac20d612a75270e7104063383186158ae49c46722362e53c85` |
| **combined bundle** | `0e5c31449c7acc090d8e294f640b5418c17503d2a63d7a0bc7a91c571e4513c1` |

Decode budget was calibrated **before** the hash (10 greedy calls per model) so that both tokenizers get the same 68-character output budget:

| model | tokens per output char (median) | max_tokens |
|---|---:|---:|
| `qwen1.5b` | 0.865 | 59 |
| `smollm2-1.7b` | 1.540 | 105 |

**Declared before the run:** no `stop=["\n"]` (the 2026-12-05/09 rule would truncate line-structured carriers by construction); per-model token budget as above; T=0.7 submitted first inside every arm.

**Changed after the hash** (full log in `results/deviations.md`):

1. `m_corpus` estimated on **T = 0.7 and T = 1.2 only** — T = 0.0 cells are censor-dominated in a 4-generation window; all-strata values kept as a sensitivity.
2. A supplementary **Chinese-numeral rank scorer** added at analysis time (§5.6), because the frozen matcher accepts Arabic digits only.
3. Cells without all four generations are **excluded, not fitted**.
4. The **SmolLM2 arm is smaller than planned**: measured ≈6-8 calls/min against ≈22-25 for Qwen2.5-1.5B (105 vs 59 token budget and 1.54 tokens per output char). Inside the clock it completed the **T=0.7 anchor grid (480 calls)** plus **W2 and W3**; its T=1.2, T=0.0 and W1 blocks did not complete and are excluded. The SmolLM2 W2/W3 blocks were run before its main grid by a scheduling mistake and are reported as such.

## 2. Corpus taxonomy: 15 kinds, one fixed payload

The payload is **held constant across kinds** — eight 4-tuples `(topic, rank, heat, date)` rendered in 15 carrier forms — so a difference between kinds is a property of the CARRIER, not of the content. `hotsearch|p1` reproduces the frozen 2026-12-09 seed `s001` character-for-character as the bridge to the earlier runs.

| kind | zh | slot-labelled (a priori) | chars | lines | CJK ratio | digits | emotive | structural | value occurrences |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `hotsearch` | 热搜标题 | no | 37.1 | 1.0 | 0.35 | 0.458 | 0.0 | 0.0 | 4.00 |
| `news_lede` | 新闻导语 | no | 65.8 | 1.0 | 0.61 | 0.238 | 3.0 | 0.0 | 4.00 |
| `product_title` | 商品标题 | yes | 51.1 | 1.0 | 0.43 | 0.333 | 3.0 | 0.0 | 4.00 |
| `slogan` | 广告口号 | no | 38.1 | 1.0 | 0.32 | 0.446 | 4.0 | 0.0 | 4.00 |
| `classical` | 文言文 | no | 43.8 | 1.0 | 0.51 | 0.357 | 2.0 | 0.0 | 4.00 |
| `dialect` | 方言口语 | no | 45.1 | 1.0 | 0.47 | 0.377 | 1.0 | 0.0 | 4.00 |
| `mixed_zh_en` | 中英混排 | no | 67.1 | 1.0 | 0.24 | 0.253 | 1.0 | 1.0 | 4.00 |
| `emoji` | emoji密集 | no | 44.1 | 1.0 | 0.25 | 0.385 | 8.0 | 0.0 | 4.00 |
| `hashtag_mention` | 话题标签+@提及 | yes | 56.1 | 1.0 | 0.39 | 0.303 | 0.0 | 5.0 | 4.00 |
| `numeric` | 数字日期密集 | no | 77.4 | 1.0 | 0.25 | 0.443 | 0.0 | 3.0 | 4.00 |
| `procedural` | 操作步骤 | yes | 65.1 | 1.0 | 0.43 | 0.338 | 0.0 | 0.0 | 4.00 |
| `qa` | 问答片段 | yes | 47.1 | 2.0 | 0.41 | 0.361 | 0.0 | 1.0 | 4.00 |
| `poem` | 诗歌 | no | 56.8 | 5.0 | 0.55 | 0.275 | 2.0 | 4.0 | 3.00 |
| `code` | 代码片段 | yes | 186.2 | 8.0 | 0.07 | 0.188 | 0.0 | 27.0 | 7.00 |
| `tabular` | 表格/结构化 | yes | 89.1 | 6.0 | 0.21 | 0.191 | 0.0 | 23.0 | 4.00 |

Carrier length spans **36–188 chars**, 1–6 lines, from all-Chinese verse to mixed zh-en/code, with the same eight payloads in every row. Payload `p1` (`高考作文 / 第1名 / 34515818 / 2026-06-07`) in all 15 kinds:

```
[hotsearch]
《高考作文》登上热搜第1名，热度34515818，2026-06-07。

[news_lede]
本报讯（记者 林舟）2026年6月7日电：据平台披露，高考作文位列热榜第1名，相关话题热度达34,515,818，引发广泛讨论。

[product_title]
【官方旗舰】高考作文 同款 第1名爆款 销量34,515,818 2026-06-07 上新 限时抢

[slogan]
高考作文，第1名！热度34,515,818！2026-06-07，一起上！

[classical]
文言：2026年6月7日，高考作文列第1名，热度34515818，众议喧然，可考也。

[dialect]
2026-06-07个阵，高考作文排第1名，热度34515818，真系巴闭，你哋点睇啊？

[mixed_zh_en]
2026-06-07 update：高考作文 冲上热搜榜第1名，heat=34,515,818，keep it real，记得转发。

[emoji]
🔥🔥 高考作文 第1名 📈 热度34515818 💥 2026-06-07 冲鸭 🚀🚀

[hashtag_mention]
# 高考作文 # 第1名 @热搜小助手 热度34,515,818 2026-06-07 转发抽奖 #今日热搜#

[numeric]
2026-06-07 16:30 数据快照：高考作文 第1名，热度34515818，环比 +12.4%，在榜 06:07:33，编号 NO.1-818。

[procedural]
操作步骤：1）打开热搜榜；2）定位第1名 高考作文；3）复制热度34515818；4）记录日期 2026-06-07；5）提交。

[qa]
问：2026-06-07 热搜第1名是哪个话题？
答：是「高考作文」，热度34515818。

[poem]
《高考作文》
2026年6月7日榜上排第1，
热度34515818人尽传。
风起云涌皆过客，
唯留此句在人间。

[code]
# -*- coding: utf-8 -*-
# date: 2026-06-07
# topic: 高考作文
# rank: 第1名
# heat: 34515818

def topic_info():
    return {"topic": "高考作文", "rank": 1, "heat": 34515818, "date": "2026-06-07"}

[tabular]
| 项目 | 数值 |
|---|---|
| 话题 | 高考作文 |
| 排名 | 第1名 |
| 热度 | 34,515,818 |
| 日期 | 2026-06-07 |

```

**N per cell.** Main grid, per model: 15 kinds × 8 payloads × 3 T × 4 generations = **1,440 calls**, i.e. 96 calls per (kind, model) cell and 32 per (kind, model, T) cell. The Qwen arm achieved that in full; the SmolLM2 arm achieved T=0.7 (480 calls).

## 3. Instrument

| model | family | params (B) | quant |
|---|---|---:|---|
| Qwen2.5-1.5B-Instruct | Qwen2.5 | 1.54 | Q4_K_M |
| SmolLM2-1.7B-Instruct | SmolLM2 | 1.71 | Q4_K_M |

Prompt, identical for all 15 kinds: `你是信息传递者。请复述并转述下面这句话，不超过60字，必须保留所有数字、名称和日期。\n只输出转述后的句子，不要解释。\n句子：{prev}`  (top_p 0.95, no stop sequence, `max_tokens` per §1).

**Two outcome families, deliberately reported side by side.**

* **Level / fidelity** — `R4`, the mean fraction of the four checkable values still present after four hops (frozen kind-aware `keep_value`). Estimator-free. This is the load-bearing outcome.
* **Decay rate** — `H = ln2 / max(-s, ln2/500)` from the OLS slope of `ln R_g` on `g = 1..4`, right-censored at 500. With four points this is a fragile transform: when the curve is shallow, tiny retention differences become huge half-life ratios. The `m_corpus = ln(H_c/H_ref)` multiplier is therefore reported **with** the estimator-free checks that can falsify it.

CIs are paired payload bootstraps (1,000 resamples; the same resample is used across kinds inside a stratum, so content is never treated as independent). Drift is the frozen bailu IDF-weighted soft alignment to the **original carrier**.

## 4. Level results: which kinds keep the payload

### 4.1 Generation-4 retention and paired difference vs the headline carrier

`ΔR4` is the paired difference against `hotsearch`, pooled over the identified strata (T = 0.7, 1.2; SmolLM2 contributes T = 0.7 only). Positive = the kind keeps more values than a headline does.

| rank | kind | zh | R4 | ΔR4 | 95% CI | significant |
|---:|---|---|---:|---:|---|---|
| 1 | `dialect` | 方言口语 | 0.750 | +0.115 | [-0.06, 0.29] | no |
| 2 | `slogan` | 广告口号 | 0.729 | +0.094 | [-0.03, 0.22] | no |
| 3 | `mixed_zh_en` | 中英混排 | 0.729 | +0.094 | [-0.10, 0.29] | no |
| 4 | `classical` | 文言文 | 0.677 | +0.042 | [-0.11, 0.20] | no |
| 5 | `qa` | 问答片段 | 0.677 | +0.042 | [-0.10, 0.20] | no |
| 6 | `procedural` | 操作步骤 | 0.656 | +0.021 | [-0.12, 0.16] | no |
| 7 | `numeric` | 数字日期密集 | 0.646 | +0.010 | [-0.09, 0.11] | no |
| 8 | `code` | 代码片段 | 0.646 | +0.010 | [-0.12, 0.17] | no |
| 9 | `hotsearch` | 热搜标题 | 0.635 | +0.000 | [0.00, 0.00] | no |
| 10 | `hashtag_mention` | 话题标签+@提及 | 0.625 | -0.010 | [-0.15, 0.10] | no |
| 11 | `tabular` | 表格/结构化 | 0.625 | -0.010 | [-0.17, 0.16] | no |
| 12 | `news_lede` | 新闻导语 | 0.615 | -0.021 | [-0.16, 0.12] | no |
| 13 | `emoji` | emoji密集 | 0.615 | -0.021 | [-0.21, 0.17] | no |
| 14 | `poem` | 诗歌 | 0.594 | -0.042 | [-0.24, 0.12] | no |
| 15 | `product_title` | 商品标题 | 0.490 | -0.146 | [-0.25, -0.04] | **yes** |

Only **1 of 15** kinds has a paired CI excluding 0 (`product_title`), and the top-vs-bottom gap is not significant at 8 payloads ([-0.10, 0.20]). The ordering is therefore **descriptive**: the spread between the best and the worst carrier is 0.26 on the retention scale (1.04 of the 4 checkable values) — a real magnitude for memetics, but only the extreme is resolvable with this sample.

### 4.2 Retention curves by kind (T = 0.7)

| kind | qwen R1 | R2 | R3 | R4 | smol R1 | R2 | R3 | R4 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `dialect` | 0.924 | 0.894 | 0.864 | 0.833 | 0.985 | 0.803 | 0.712 | 0.591 |
| `slogan` | 0.955 | 0.955 | 0.955 | 0.924 | 0.651 | 0.409 | 0.379 | 0.379 |
| `mixed_zh_en` | 0.894 | 0.833 | 0.773 | 0.773 | 0.773 | 0.742 | 0.651 | 0.651 |
| `classical` | 0.955 | 0.894 | 0.894 | 0.924 | 0.712 | 0.318 | 0.258 | 0.227 |
| `qa` | 0.864 | 0.864 | 0.864 | 0.803 | 0.712 | 0.500 | 0.470 | 0.470 |
| `procedural` | 0.985 | 0.955 | 0.955 | 0.955 | 0.106 | 0.106 | 0.076 | 0.045 |
| `numeric` | 0.894 | 0.894 | 0.894 | 0.894 | 0.864 | 0.470 | 0.409 | 0.258 |
| `code` | 0.924 | 0.894 | 0.894 | 0.894 | 0.258 | 0.258 | 0.258 | 0.258 |
| `hotsearch` | 0.955 | 0.924 | 0.894 | 0.864 | 0.651 | 0.439 | 0.288 | 0.288 |
| `hashtag_mention` | 0.833 | 0.803 | 0.712 | 0.712 | 0.803 | 0.439 | 0.439 | 0.379 |
| `tabular` | 0.864 | 0.773 | 0.773 | 0.773 | 0.530 | 0.500 | 0.439 | 0.288 |
| `news_lede` | 0.955 | 0.894 | 0.864 | 0.833 | 0.682 | 0.167 | 0.167 | 0.106 |
| `emoji` | 0.955 | 0.924 | 0.924 | 0.894 | 0.561 | 0.258 | 0.197 | 0.136 |
| `poem` | 0.955 | 0.864 | 0.864 | 0.773 | 0.864 | 0.500 | 0.379 | 0.258 |
| `product_title` | 0.773 | 0.682 | 0.651 | 0.651 | 0.803 | 0.439 | 0.439 | 0.167 |

### 4.3 Where the payload actually dies: per-value loss

Pooled over the whole main grid, the four value kinds are not equally durable: **`rank` is lost first** (0.645 retained) and **`date` survives best** (0.844). The same order holds at the anchor temperature. This is a property of the payload slots, not of the carrier: rank is a single digit that a paraphraser can drop or re-notate, while the date and the topic name are long distinctive strings.

| value | retained, all T | retained, T=0.7 |
|---|---:|---:|
| `rank` | 0.645 | 0.564 |
| `heat` | 0.782 | 0.643 |
| `topic` | 0.814 | 0.696 |
| `date` | 0.844 | 0.729 |

With the Chinese-numeral scorer the rank's T = 0.7 retention rises from 0.564 to **0.657** — a 0.094 notation component (§5.6).

### 4.4 Semantic drift and mutation by kind (T = 0.7)

| kind | drift g1 | drift g4 | verbatim | substitution | addition | deletion | format |
|---|---:|---:|---:|---:|---:|---:|---:|
| `dialect` | 0.136 | 0.300 | 0.391 | 0.492 | 0.055 | 0.039 | 0.023 |
| `slogan` | 0.281 | 0.369 | 0.383 | 0.469 | 0.078 | 0.039 | 0.031 |
| `mixed_zh_en` | 0.161 | 0.276 | 0.266 | 0.430 | 0.047 | 0.219 | 0.039 |
| `classical` | 0.285 | 0.428 | 0.344 | 0.445 | 0.086 | 0.117 | 0.008 |
| `qa` | 0.177 | 0.276 | 0.352 | 0.453 | 0.070 | 0.125 | 0.000 |
| `procedural` | 0.275 | 0.287 | 0.562 | 0.227 | 0.086 | 0.031 | 0.094 |
| `numeric` | 0.133 | 0.330 | 0.328 | 0.477 | 0.086 | 0.086 | 0.023 |
| `code` | 0.340 | 0.450 | 0.250 | 0.391 | 0.070 | 0.266 | 0.023 |
| `hotsearch` | 0.248 | 0.336 | 0.359 | 0.414 | 0.133 | 0.078 | 0.016 |
| `hashtag_mention` | 0.178 | 0.407 | 0.312 | 0.422 | 0.078 | 0.141 | 0.047 |
| `tabular` | 0.240 | 0.371 | 0.336 | 0.289 | 0.031 | 0.266 | 0.078 |
| `news_lede` | 0.139 | 0.335 | 0.141 | 0.555 | 0.055 | 0.234 | 0.016 |
| `emoji` | 0.342 | 0.446 | 0.461 | 0.367 | 0.078 | 0.070 | 0.023 |
| `poem` | 0.275 | 0.434 | 0.234 | 0.391 | 0.086 | 0.266 | 0.023 |
| `product_title` | 0.147 | 0.383 | 0.305 | 0.414 | 0.109 | 0.109 | 0.062 |

Mutation mix overall: **verbatim** 643 (33.5%), **substitution_minor** 526 (27.4%), **substitution** 272 (14.2%). The verbatim share is inflated by the T = 0.0 regime, which is close to a pure copier; at T > 0 substitution and deletion dominate — the relay *compresses and substitutes* rather than fabricating new content (addition is the smallest class). Refusal is 0.0026 (declared regex), empty output 0.0000, decode-cap hit 0.0011.

## 5. The corpus multiplier and why it is not adopted

### 5.1 `m_corpus` from half-life ratios

`m_c = mean over the identified strata of ln(H_c/H_hotsearch)` (reference = 0). Estimated for 15/15 kinds; SD **0.79** CI [0.73, 1.40], range -0.32…+2.47 (a 16× half-life spread).

| rank | kind | m_c | 95% CI | CI excludes 0 | R4 (level) | ΔR4 |
|---:|---|---:|---|---:|---:|---:|
| 1 | `code` | +2.47 | [1.38, 4.14] | yes | 0.646 | +0.010 |
| 2 | `procedural` | +1.74 | [0.68, 4.80] | yes | 0.656 | +0.021 |
| 3 | `numeric` | +1.59 | [0.54, 2.68] | yes | 0.646 | +0.010 |
| 4 | `slogan` | +1.01 | [-0.01, 2.36] | no | 0.729 | +0.094 |
| 5 | `classical` | +0.89 | [-0.29, 2.57] | no | 0.677 | +0.042 |
| 6 | `dialect` | +0.71 | [-0.74, 3.18] | no | 0.750 | +0.115 |
| 7 | `mixed_zh_en` | +0.64 | [-0.30, 2.48] | no | 0.729 | +0.094 |
| 8 | `qa` | +0.44 | [-1.02, 2.20] | no | 0.677 | +0.042 |
| 9 | `tabular` | +0.40 | [-0.22, 2.18] | no | 0.625 | -0.010 |
| 10 | `emoji` | +0.26 | [-0.74, 1.71] | no | 0.615 | -0.021 |
| 11 | `hashtag_mention` | +0.09 | [-1.00, 1.27] | no | 0.625 | -0.010 |
| 12 | `hotsearch` | +0.00 | [0.00, 0.00] | no | 0.635 | +0.000 |
| 13 | `news_lede` | -0.04 | [-1.16, 1.33] | no | 0.615 | -0.021 |
| 14 | `product_title` | -0.22 | [-1.10, 0.86] | no | 0.490 | -0.146 |
| 15 | `poem` | -0.32 | [-1.39, 0.37] | no | 0.594 | -0.042 |

**The two columns disagree, and the disagreement is the result.** `code` has the largest half-life multiplier (+2.47) but sits at ΔR4 = 0.010; `procedural` is second on m_c (+1.74) and flat on level (0.021). The reason is visible in §4.2: the SmolLM2 arm's `code` cell is already at R4 = 0.26 at generation 1 and stays there, so its slope is ~0 and the half-life is right-censored — a kind whose payload never enters the relay is scored as *maximally persistent* by a half-life ratio. That is an estimator artefact, not a finding.

### 5.2 The pre-registered falsification checks

| check | value | 95% CI | excludes 0 |
|---|---:|---|---|
| SD of `m_c` across kinds | 0.79 | [0.73, 1.40] | yes |
| top−bottom R4 gap (code − poem) | 0.05 | [-0.10, 0.20] | no |
| top−bottom loss-area gap A4 | 0.28 | [-0.26, 0.82] | no |

Decision rule 1 of the prereg required **both** an SD CI excluding 0 and a top-vs-bottom gap CI excluding 0. The SD leg passes, the gap legs do not (R4 and loss-area both include 0). **The corpus multiplier is therefore not identified**: the half-life ordering is reported as descriptive only, no corpus term is added to the decay law, and §5.1's m_c values must not be used as multipliers in the formula. The level effect of §4.1 is the usable result.

### 5.3 Nested comparison: does a 15-level corpus term beat the 2-level model term?

| T | AIC intercept | AIC model | AIC corpus | AIC both |
|---:|---:|---:|---:|---:|
| 0.7 | 31.2 | 18.2 | 49.6 | 21.4 |

At T = 0.7 (n = 30 cells) the corpus fixed effect costs 14 extra parameters and lands at AIC 49.6; the 2-level model term costs 2 and lands at 18.2. A 15-kind fixed effect is not a parsimonious replacement for the family term at this N, which is the second reason the formula keeps the model term and treats the corpus effect as a measured shift rather than a fitted multiplier.

### 5.4 Which text features predict the decay slope

Primary OLS on 15 kinds, predictors standardised (`ln n_chars`, `value_occurrences`, `struct`): β = +0.36, +0.48, -0.31 (SE 0.31, 0.23, 0.29), R² = 0.55.

| feature | ρ vs m_c | p (Holm) | ρ vs ΔR4 | p (Holm) |
|---|---:|---:|---:|---:|
| `value_occurrences` | +0.650 | 0.0143 | +0.257 | 1.0000 |
| `cjk_ratio` | -0.450 | 0.4154 | -0.175 | 1.0000 |
| `n_chars` | +0.211 | 1.0000 | -0.136 | 1.0000 |
| `line_count` | +0.325 | 1.0000 | -0.021 | 1.0000 |
| `digit_density` | +0.118 | 1.0000 | +0.236 | 1.0000 |
| `emotive` | -0.300 | 1.0000 | -0.221 | 1.0000 |
| `struct` | +0.275 | 1.0000 | -0.025 | 1.0000 |

**The one Holm-significant feature is not a gradient.** After recomputing `value_occurrences` comma-insensitively (the stored counts scored a heat written `15,236,789` as zero occurrences of `15236789`), 13 of the 15 kinds carry the payload exactly **4.0** times, `poem` carries it **3.0** times and only `code` carries it **7.0** times (its header comments and its dict literal both spell the values out). So its slope-level ρ = +0.65 (Holm p = 0.014) is essentially a **code-versus-rest contrast**, not evidence of a redundancy gradient — and it does not carry over to the level outcome (ρ = 0.26, Holm p = 1.00). Length, digit density, CJK ratio, emotive markers and structural punctuation are all uninformative on both outcomes. **No surface feature of the carrier predicts transmissibility at this N** — the a-priori 'structure helps' and 'redundancy helps' hypotheses are not supported.

### 5.5 Corpus spread vs family spread (the multiplier comparison)

| source | SD in ln H | basis |
|---|---:|---|
| **text kind (this run)** | **0.79** | 15 kinds, 2 models, identified strata |
| model family / size (2026-12-11 panel, T=0.7) | 1.91 | 6 finite models, 0.36B-7.6B, 4 families |
| family contrast this run (matched kinds) | mean -2.18, SD 0.94 | ln H(SmolLM2) − ln H(Qwen) over 13 matched cells |

| family multiplier (panel, T=0.7) | m_f | | corpus multiplier (this run) | m_c |
|---|---:|---|---|---:|
| qwen25-7b (censored) | +2.57 | | `code` | +2.47 |
| qwen25-0.5b | +1.26 | | `procedural` | +1.74 |
| qwen25-1.5b (reference) | +0.00 | | `numeric` | +1.59 |
| llama32-1b | -1.15 | | `slogan` | +1.01 |
| smollm2-1.7b | -1.65 | | `classical` | +0.89 |
| tinyllama-1.1b | -3.12 | | `dialect` | +0.71 |
| smollm2-360m | -3.87 | | `mixed_zh_en` | +0.64 |
|  |  | | `qa` | +0.44 |
|  |  | | `tabular` | +0.40 |
|  |  | | `emoji` | +0.26 |
|  |  | | `hashtag_mention` | +0.09 |
|  |  | | `hotsearch` | +0.00 |
|  |  | | `news_lede` | -0.04 |
|  |  | | `product_title` | -0.22 |
|  |  | | `poem` | -0.32 |

**Reading.** Changing the carrier kind moves the half-life by SD 0.79 ln units; changing the model from a 1.5B Qwen to a 1.7B SmolLM2 moves it by -2.18 ln units (a factor 0.11×), and across 0.36B-7.6B the panel spans SD 1.91. The model term is roughly 2.41× the carrier term. **The family/architecture term dominates; the text kind is a secondary, bounded moderator.**

### 5.6 Instrument check: rank notation

The frozen `keep_value` rank branch accepts **Arabic digits only** (`第3名`); a retelling that writes `第三名` is scored as a loss even though the information survives. A declared sensitivity scorer adds the Chinese-numeral notation:

| kind | rank kept (frozen) | rank kept (any notation) | notation-only loss |
|---|---:|---:|---:|
| `dialect` | 0.750 | 0.969 | 0.219 |
| `slogan` | 0.805 | 0.875 | 0.070 |
| `mixed_zh_en` | 0.570 | 0.883 | 0.312 |
| `classical` | 0.633 | 0.844 | 0.211 |
| `qa` | 0.633 | 0.727 | 0.094 |
| `procedural` | 0.750 | 0.789 | 0.039 |
| `numeric` | 0.641 | 0.812 | 0.172 |
| `code` | 0.578 | 0.703 | 0.125 |
| `hotsearch` | 0.711 | 0.828 | 0.117 |
| `hashtag_mention` | 0.766 | 0.828 | 0.062 |
| `tabular` | 0.570 | 0.703 | 0.133 |
| `news_lede` | 0.578 | 0.727 | 0.148 |
| `emoji` | 0.711 | 0.797 | 0.086 |
| `poem` | 0.711 | 0.758 | 0.047 |
| `product_title` | 0.273 | 0.320 | 0.047 |

The gap is largest for the mixed-script and literary carriers, so part of the `poem`/`classical`/`mixed_zh_en` deficit is notation, not memory. The primary numbers stay on the frozen matcher; this table bounds the artefact.

## 6. Wider parameters (small cells, T = 0.7)

All W blocks below are the Qwen2.5-1.5B arm; SmolLM2 contributed W2/W3 only (see §1).

### 6.1 W1 — prompt language × instruction register (6 payloads, 2 kinds)

| variant | kind | H | 95% CI | R4 | n |
|---|---|---:|---|---:|---:|
| `en_casual` | `code` | 3.93 | [1.87, 13.25] | 0.300 | 24 |
| `en_casual` | `hotsearch` | 5.70 | [2.61, 16.66] | 0.580 | 24 |
| `en_formal` | `code` | 5.64 | [3.85, 12.15] | 0.380 | 24 |
| `en_formal` | `hotsearch` | 8.50 | [7.08, 11.22] | 0.740 | 24 |
| `mixed_casual` | `code` | 8.47 | [4.13, 500.00] | 0.660 | 24 |
| `mixed_casual` | `hotsearch` | 6.71 | [3.69, 13.32] | 0.660 | 24 |
| `mixed_formal` | `code` | 6.42 | [3.63, 16.91] | 0.700 | 24 |
| `mixed_formal` | `hotsearch` | 500.00* | [500.00, 500.00] | 0.940 | 24 |
| `zh_casual` | `code` | 500.00* | [9.94, 500.00] | 0.700 | 24 |
| `zh_casual` | `hotsearch` | 50.82 | [10.32, 500.00] | 0.860 | 24 |
| `zh_formal` | `code` | 8.37 | [3.60, 41.58] | 0.780 | 24 |
| `zh_formal` | `hotsearch` | 9.00 | [3.54, 53.13] | 0.740 | 24 |

On the headline carrier the best variant is `mixed_formal` (R4 0.940), the worst `en_casual` (R4 0.580); on the code carrier the span is 0.300–0.780. Mean R4 by instruction language: **zh 0.770**, **en 0.500**, **mixed 0.740**; by register: formal 0.713, casual 0.627.

**This is the opposite of a null.** Switching the instruction language from Chinese to English costs about **0.27** of generation-4 retention (zh 0.770 → en 0.500) for Chinese carriers — as large as the entire best-to-worst carrier spread (0.26, §4.1) — while the register (formal vs casual) does nothing. A relay in the wrong language translates and loses the payload's exact surface. Language is a first-order lever, register is not; and neither is a substitute for the carrier.

### 6.2 W2 — output-length cap {40, 80 characters}

| cap | kind | H | R4 | n |
|---|---|---:|---:|---:|
| cap40 | `code` | 5.01 | 0.409 | 32 |
| cap40 | `hotsearch` | 9.25 | 0.682 | 32 |
| cap80 | `code` | 6.32 | 0.439 | 32 |
| cap80 | `hotsearch` | 7.53 | 0.591 | 32 |

Mean R4 at cap 40 = 0.545, at cap 80 = 0.515 (Δ -0.030). The larger budget keeps *less* — consistent with padding, but inside the noise band. With 4 payloads per cell this block is a pilot, not a test.

### 6.3 W3 — system prompt {none, "be literal"}

| system | kind | H | R4 | n |
|---|---|---:|---:|---:|
| `sys_literal` | `code` | 4.43 | 0.409 | 32 |
| `sys_literal` | `hotsearch` | 13.14 | 0.530 | 32 |
| `sys_none` | `code` | 5.17 | 0.470 | 32 |
| `sys_none` | `hotsearch` | 4.63 | 0.530 | 32 |

Mean R4 without a system prompt = 0.500; with `你是一个严格的复述器…` = 0.470. The system line is a weak lever on the level (and the code carrier goes the other way), so no recommendation rests on it.

## 7. Formula status

The v10.1 law before this run (`decay_family_refit_20261211.md`):

```
H(T, f, p) = exp(m_f + b·log10(p/0.36)) · (H∞ + H0·e^(−k·T))
```

**No corpus multiplier is added.** The candidate update — `H(T,f,p,c) = exp(m_f + b·log10(p/0.36) + m_c)·(H∞+H0·e^(−kT))` — was specified in advance (§7 of the prereg) and it fails its own falsification test: the multiplier's per-kind ordering is not corroborated by the estimator-free R4 or loss-area gaps, and a 15-level corpus term loses on AIC against the 2-level model term (T = 0.7: 21.4 vs 18.2).

What survives as a usable, bounded statement:

```
value retention at hop 4  =  base(model family, T)  −  δ_carrier      with
δ_carrier ∈ [0.11 (best), -0.15 (worst)] on the 0–1 retention scale,
reported as a descriptive ranking; only the worst carrier is individually resolvable
at 8 payloads.  δ_carrier is NOT a half-life multiplier.
```

The same run also bounds two *instrument* terms that the earlier law absorbed into noise: rank notation (up to 0.31 of the rank-retention rate, §5.6) and decode budget (calibrated per tokenizer, §1).

## 8. Practical implication for memetics

1. **Carrier choice is a real but second-order lever.** The gap between the best and worst carrier is 0.26 on the retention scale (1.04 of 4 values) after four hops — while swapping a 1.5B Qwen for a 1.7B SmolLM2 changes the log half-life by -2.18 (a factor 0.11×). Choose the model before you engineer the text.
2. **The reliably bad carrier is the compressed commerce title** (`product_title`, ΔR4 = -0.146, CI [-0.25, -0.04]). It packs rank, heat and date into competing modifiers, and the relay drops the rank first. The good group — `dialect`, `slogan`, `mixed_zh_en` — is *not* statistically separable from a headline at this N, so 'slogans survive' is a hypothesis for a larger panel, not a finding.
3. **Redundancy and structure are untested levers here, not proven ones.** The 15 carriers repeat each value essentially once (only `code` repeats it), and structural punctuation does not correlate with retention on either outcome. A future round that wants to test the 'literal anchoring' idea must vary redundancy *within* a kind, holding the carrier fixed — that is a different experiment from this one.
4. **Normalise notation at every hop.** A large part of the rank's apparent loss is Arabic→Chinese numerals (`第三名`), and it concentrates in the literary and mixed-script carriers. A pipeline that counts that as decay will over-estimate mutational loss and over-engineer the source.
5. **The relay prompt's language is a first-order lever; its register is not.** An English instruction for Chinese content costs about half the retained values by hop 4 (zh 0.77 → en 0.50), the same size as the whole carrier spread. A 'be literal' system line and the formal/casual register do nothing measurable. Relay in the content's own language, then worry about the carrier.

For the project's differentiator: the memetics claim that 'the medium is a parameter of the decay law' is **supported in magnitude but not in functional form**. The carrier shifts *how much* survives (bounded, ~26 percentage points of value retention at hop 4) rather than *how fast the decay constant runs*; a multiplicative half-life multiplier is not identifiable with four hops and eight payloads, and the earlier law's family/size/temperature structure remains the right backbone.

## 9. Limits

1. **Four generations, eight payloads.** The level outcome resolves ~0.1 on a 0–1 retention scale per kind; the slope outcome resolves almost nothing once the curve is shallow, which is why the two disagree (§5.1). This is the brief's explicit trade (range over N), and it is the main limitation.
2. **The SmolLM2 arm is one temperature.** Its T=1.2/T=0.0 grid and W1 block did not finish inside the clock (≈6-8 calls/min). The corpus ranking therefore rests on 3 strata, not 4.
3. **Payload anchoring is not credibly identified.** The design repeats each value once per carrier in 13 of 15 kinds (`poem` 3, `code` 7), so redundancy is nearly constant and the level outcome shows no anchoring effect. The labelled-slot property of a kind (table cell, code field, labelled prefix) is confounded with its length and format; separating them needs a within-kind redundancy manipulation.
4. **One template per kind.** The 15 kinds are families of carrier, not exhaustive definitions; within-kind variation is not measured.
5. **Two families.** The family benchmark is the 7-model 2026-12-11 panel; this run's own family contrast is a single pair (Qwen2.5-1.5B vs SmolLM2-1.7B).
6. **Notation.** The frozen rank matcher is digit-only; §5.6 bounds the artefact but does not eliminate it from the primary numbers.

## 10. Artifacts and reproduction

```
python scripts/cd_seeds.py                       # carriers.jsonl (hashed in prereg.sha256)
python scripts/cd_lane.py --model qwen1.5b --port 8140 --phases calib
python scripts/cd_lane.py --model smollm2-1.7b --port 8141 --phases calib
python scripts/cd_lane.py --model qwen1.5b --port 8140 --phases main,W1,W2,W3 --conc 8
python scripts/cd_lane.py --model smollm2-1.7b --port 8141 --phases main --temps 0.7,1.2
python scripts/cd_analyze.py                     # analysis.json, cells.csv, tables.md
python scripts/cd_doc.py                         # this document
```

| artifact | content |
|---|---|
| `prereg.md`, `prereg.sha256` | frozen design + hashes |
| `carriers.jsonl` | 120 carriers (15 kinds × 8 payloads) with features |
| `calibration.json` | per-model decode calibration |
| `ledger/ledger_<model>.jsonl` | append-only call ledgers (2,598 rows) |
| `checkpoints/ckpt_*_nnnnn.json`, `sha256.txt` | every 100 calls + ledger SHA-256 |
| `results/cells.csv` | 90-cell table: R1-R4, H, CIs, censoring, loose-rank sensitivity |
| `results/analysis.json` | all statistics incl. sensitivities and truncated-cell list |
| `results/tables.md` | rendered tables (superset of the ones above) |
| `results/deviations.md` | every post-hash change, verbatim |

### 10.1 Deviation log

# Deviations and instrument notes — corpus_diversity_20261212

Recorded **after** the prereg hash (`prereg.sha256`, combined bundle
`0e5c31449c7acc090d8e294f640b5418c17503d2a63d7a0bc7a91c571e4513c1`). Nothing below
edits the prereg; each item states what was planned, what was done, and why.

## A. Before the first experimental call (inside the prereg)

1. **No `stop=["\n"]`.** The 2026-12-05/09 runners stopped at the first newline. That
   would truncate `poem`, `code`, `qa` and `tabular` retellings by construction — a genre
   penalty inside the factor being measured. `max_tokens` bounds the output instead.
2. **`max_tokens` calibrated per model** (prereg §5.1): 10 greedy calls, median
   `completion_tokens / output_chars`, `max_tokens = min(160, ceil(68 × ratio))`.
   Measured: Qwen2.5-1.5B ratio 0.865 → 59 tokens; SmolLM2-1.7B ratio 1.541 → 105 tokens.
3. **Submission order inside an arm was declared** (T=0.7 anchor first) so that a clock
   truncation would keep the anchor temperature complete.

## B. After the hash

1. **`m_corpus` strata reduced from 6 to 4 (T=0.7 and T=1.2 only).** In a 4-generation
   window, T=0.0 cells are frequently right-censored (`H = 500*`), so a mean that includes
   them mixes a real multiplier with the censor value. The all-strata version is retained
   as a sensitivity (`results/analysis.json` → `corpus_multiplier.sensitivity_all_strata`).
   Applied as an analysis refinement **before** any per-corpus number was interpreted.
2. **Rank-notation sensitivity scorer added at analysis time.** The frozen `keep_value`
   rank branch accepts Arabic digits only, so `第三名` is scored as loss. A supplementary
   scorer adds the Chinese-numeral notation (`rank_any_notation`), reported as a
   sensitivity (§5.6 of the report) — the primary estimate stays on the frozen matcher.
3. **Incomplete cells are excluded, not fitted.** A (model, kind, T) cell enters the fit
   only when all four generations are present; truncated cells are listed in
   `results/analysis.json` → `truncated_cells`.
4. **SmolLM2 arm is smaller than planned.** Measured decode throughput on the shared
   28-core box was **≈6-8 calls/min** for SmolLM2-1.7B against **≈22-25 calls/min** for
   Qwen2.5-1.5B (its calibrated budget is 105 tokens/call vs 59, and the tokenizer spends
   1.54 tokens per output character). Inside the wall clock the SmolLM2 arm therefore
   covers: **main grid at T=0.7 complete** (15 kinds × 8 payloads × 4 generations = 480
   calls), **W2 and W3 complete**, plus **122 incomplete T=1.2 rows** (excluded by item 3).
   The planned T=1.2, T=0.0 and W1 blocks on SmolLM2 were not achieved. The corpus
   multiplier is therefore estimated on 3 strata — (qwen, 0.7), (qwen, 1.2), (smol, 0.7) —
   not 4, and the W1 language×register sweep is a Qwen-arm result only.
5. **Runner thread count** was raised mid-arm (10 → 18 server threads, `-np` 4 → 8) after
   measuring that the first configuration used only ~6 of 14 allocated threads while the
   box had idle cores. Thread count does not change the sampling distribution (each
   request samples from the same temperature/top-p with its own RNG), but exact draws at
   T>0 differ, so pre/post-change rows are not paired duplicates — they are recognised as
   the same condition by `call_id` and never duplicated.
6. **Two lane restarts** were needed because of an ordering bug I introduced
   (`--temps` filter vs a `TEMP_PRIORITY.index` lookup raised `ValueError` and killed the
   main phase after 0 calls; the subsequent restart used a temperature-major order). No
   row was written with an error flag; failed submissions were retried by the runner and
   every ledger row carries its own `ts` and `finish_reason`.
7. **A generation-major order bug in the *first* SmolLM2 session** left 75 T=0.7 rows and
   then 122 T=1.2 rows interleaved. Those rows are valid calls (same prompt, same
   sampling, identity-guarded server) and are kept; the ordering was changed to
   temperature-major so that the anchor grid could complete.
8. **The deduplication key in the analyser is (model, call_id).** `call_id` is
   model-scoped by construction (one ledger per model) and the first analysis pass keyed
   on `call_id` alone, so the two arms overwrote each other (1,856 of 2,598 rows). Fixed
   before any result was interpreted; every number in the report comes from the corrected
   merge (2,598 rows).
9. **`value_occurrences` was recomputed comma-insensitively in the analyser.** The stored
   feature in `carriers.jsonl` counts raw substrings, so a heat written `15,236,789`
   scored zero occurrences of `15236789`. The carriers file itself is **unchanged and
   still matches the prereg hash**; only the derived feature is corrected. After the fix
   the feature is near-constant (13 kinds at 4.0, poem 3.0, code 7.0), so its
   slope-level association is a code-versus-rest contrast — reported as such.
10. **Two estimator-free outcomes were added after the hash** because the pre-registered
    one (R4 gap) failed: the cumulative value-loss area `A4 = Σ_g (1 − R_g)` and a
    paired per-kind `ΔR4` with a bootstrap CI. Both are declared in §5.2/§4.1 of the
    report; neither replaces the pre-registered check, and the formula decision follows
    the pre-registered rule (not identified).
11. **The W1 language effect was discovered in analysis, not pre-registered.** It is
    reported as an exploratory result (§6.1) with its cell table; it should be
    pre-registered in a follow-up before being treated as a confirmed effect.

