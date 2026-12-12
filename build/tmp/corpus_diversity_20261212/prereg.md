# PREREG — Corpus diversity: how text KIND drives the transmission decay law (v10.1)

**Run id:** `corpus_diversity_20261212`. **Written:** 2026-12-12 ~15:40 Asia/Shanghai, **before the first experimental call**. **Parent brief:** widen the RANGE of every variable, especially the corpus / input text type, holding the per-cell sample small (8 seeds) and adding many corpus cells; CPU only, one llama.cpp model resident at a time; no production restart; no `compile.bat`; no git commit; checkpoint every 100 calls; wall clock ≤ 6 h.

This file is hashed together with the carrier grid and the calibration record; `prereg.sha256` is written before the main run starts and must not change afterwards. Deviations are recorded in the report, not edited here.

## 1. Question

Does the transmission half-life of a checkable payload depend on the **kind of text** that carries it — and if so, how much, relative to the model family / size factor already fitted in `decay_family_refit_20261211.md`? Which text features predict the corpus multiplier `m_corpus`?

## 2. Fixed payload, variable carrier (the design)

The payload is **held constant across text kinds**: eight payloads, each a 4-tuple `(topic name, rank, heat, date)` exactly as the frozen v10.1 instrument defines them (`build/tmp/ai_memetics_20261205/scripts/tx_analyze.py`, `keep_value`). Each of 15 text kinds renders the **same eight payloads** in its own surface form. Therefore any half-life difference between kinds is attributable to the carrier, not to the content. Payload `p1` is copied verbatim from the frozen 250-seed pool (`s001`), and the `hotsearch|p1` carrier reproduces `s001` character-for-character — the bridge to the earlier runs.

15 text kinds (all carriers in `carriers.jsonl`, 120 rows):

| kind | zh label | family | a-priori slot-labelled | example shape |
|---|---|---|---|---|
| `hotsearch` | 热搜标题 | board | no | `《topic》登上热搜第N名，热度H，date。` |
| `news_lede` | 新闻导语 | prose | no | `本报讯（记者…）date电：…位列热榜第N名…` |
| `product_title` | 商品标题 | commerce | yes | `【官方旗舰】… 第N名爆款 销量H date 上新` |
| `slogan` | 广告口号 | commerce | no | `topic，第N名！热度H！date，一起上！` |
| `classical` | 文言文 | literary | no | `文言：date，topic列第N名，热度H，众议喧然…` |
| `dialect` | 方言口语 | speech | no | 粤语 `…排第N名，热度H，真系巴闭…` |
| `mixed_zh_en` | 中英混排 | mixed | no | `… update：topic … heat=H，keep it real` |
| `emoji` | emoji 密集 | mixed | no | `🔥🔥 topic 第N名 📈 热度H 💥 date 冲鸭 🚀` |
| `hashtag_mention` | 话题标签+@ | social | yes | `# topic # 第N名 @热搜小助手 热度H …` |
| `numeric` | 数字日期密集 | data | no | 时间/环比/在榜时长/编号 多个数字 |
| `procedural` | 操作步骤 | structured | yes | `操作步骤：1）…2）定位第N名 topic…` |
| `qa` | 问答片段 | structured | yes | `问：…第N名是哪个话题？\n答：是「topic」…` |
| `poem` | 诗歌 | literary | no | 五句七言，payload 嵌在第一、二句 |
| `code` | 代码片段 | code | yes | Python 头注释 + `def` 返回 dict |
| `tabular` | 表格/结构化 | structured | yes | Markdown 两列表，payload 在单元格里 |

Carrier length range **36–188 chars** (by design: length, digit density, CJK ratio, emotive markers, structural markers, value redundancy and a-priori slot structure all vary widely). Per-carrier features are computed in `cd_seeds.py` and stored in `carriers.jsonl`: `n_chars`, `line_count`, `cjk_ratio`, `digit_density`, `emotive`, `struct`, `value_occurrences`, plus the a-priori `a_priori_slot` flag.

## 3. Model panel (fixed for every corpus)

| model key | family | params (B) | quant | file |
|---|---|---|---|---|
| `qwen1.5b` | Qwen2.5 | 1.54 | Q4_K_M | `build/tmp/panel_expanded_20261211/models/qwen2.5-1.5b-instruct-q4_k_m.gguf` |
| `smollm2-1.7b` | SmolLM2 | 1.71 | Q4_K_M | `build/tmp/panel_expanded_20261211/models/smollm2-1.7b/smollm2-1.7b-instruct-q4_k_m.gguf` |

Both exist on disk and were used in the 2026-12-11 panel (SHA-256 in that run's `model_hashes.jsonl`; re-verified here by `/props` model-path identity guard before any call is written). One model resident at a time; its whole grid runs before the server is stopped.

**Prompt template (identical for all 15 kinds, frozen string):**
`你是信息传递者。请复述并转述下面这句话，不超过60字，必须保留所有数字、名称和日期。\n只输出转述后的句子，不要解释。\n句子：{prev}`

## 4. Cells and N (planned)

Main grid, per model: **15 kinds × 8 payloads × T{0.0, 0.7, 1.2} × 4 generations = 1,440 calls**, i.e. 96 calls per (kind, model) cell. Generation length is the low-sample choice from the brief: it lowers resolution (see §6) and buys 15 kinds instead of 2.

Wider-parameter cells (T = 0.7, 4 generations, same carrier grid), per model:

| block | factor | levels | cells × seeds | calls |
|---|---|---|---|---|
| W1 | prompt language × register | {zh, en, mixed} × {formal, casual} | 6 × 6 payloads × 2 kinds (`hotsearch`, `code`) | 288 |
| W2 | output-length cap (chars) | {40, 80} | 2 × 4 payloads × 2 kinds | 64 |
| W3 | system prompt | {none, "be literal"} | 2 × 4 payloads × 2 kinds | 64 |

Planned total **1,856 calls/model, 3,712 calls overall**. The brief's "~1,200–1,500" counted the 96 calls/kind once; the two-model panel doubles it. Both numbers are recorded here so the achieved N can be audited against the design actually run.

## 5. Sampling instrument and the two declared amendments

Frozen: the prompt string, `top_p=0.95`, the four value kinds and the `keep_value` matcher, the mutation classifier, the bailu-diarchronic similarity.

1. **`stop=["\n"]` is dropped.** The 2026-12-09 runners stopped generation at the first newline. That is harmless for headline-like seeds but would truncate `poem`/`code`/`qa`/`tabular` retellings *by construction*, manufacturing a genre penalty in the very factor this run measures. `max_tokens` bounds length instead, calibrated in §5.1.
2. **`max_tokens` is per-model calibrated to a fixed *character* budget** (Amendment A3 precedent: llama-3.2-3B needed 76 tokens because its tokenizer spends ~1.5 tokens/CJK char). Calibration rule, executed before the prereg hash, 10 greedy calls per model on `hotsearch` carriers with `max_tokens=160`: `ratio = completion_tokens / len(output_chars)`; `max_tokens = min(160, ceil(68 × ratio))` with 68 chars = the prompt's 60-char budget + margin. Measured values are in `calibration.json`.

## 6. Estimators (fixed before the run)

Let `K_g` be the number of the 4 payload values retained (frozen `keep_value`) across the `n` seeds of a cell at generation `g`.

* Cell retention `R_g = (K_g + 0.5) / (4n + 1)` (shrinkage pseudocount; keeps `ln R_g` finite when a cell loses everything).
* **Half-life** `H = ln2 / max(-s, ln2/500)` with `s` the OLS slope of `ln R_g` on `g = 1..4`. If `s ≥ -ln2/500` the cell is **right-censored** (`H = 500*`, "no detectable decay inside a 4-generation window"). With four points `H` is coarse; cells with `H > 20` are lower bounds.
* **Co-primary estimator-free outcome:** `R4`, the generation-4 retention itself. Every claim about ordering is checked on `R4` first and on `H` second; disagreements are reported, not averaged away.
* **Seed-cluster CI:** 1,000 bootstrap resamples of the 8 payloads with replacement within a cell, recomputing `R_g`, `s`, `H`, `R4`; report 2.5/97.5 percentiles and the censored-draw fraction.
* **Corpus multiplier.** With `α = ln2/H` per cell, `m_c = mean over the 6 (model × T) strata of ln(α_c / α_hotsearch)`, censored cells excluded from the mean and counted separately. Equivalently `H_c ≈ H_ref · exp(-m_c)`: the multiplier is additive in `ln H`, as in the fitted family/size law.
* **What predicts m_c:** (a) univariate Spearman ρ per feature with Holm correction over the 7 features; (b) **primary** multiple regression with the three a-priori predictors `ln n_chars`, `value_occurrences`, `struct`; every other predictor is exploratory and labelled as such. 15 corpus types limit the degrees of freedom — this is stated in the report, not patched with a bigger N later.
* **Corpus vs family.** Corpus spread = SD of `m_c` over the 15 kinds (bootstrap CI). Family spread = SD of `ln H` across the 7 panel models at T=0.7, from the already-analysed `decay_family_refit_20261211.md` §1.5 table (6 finite models + 1 censored), plus this run's own two-model contrast. Both are reported in the same `ln H` units.
* **Semantic drift:** frozen bailu `Embedder.align` (IDF-weighted soft token alignment) between each generation and the **original carrier**, with IDF fitted on this run's row corpus + carriers. Cell drift = `1 − mean align` at g=4; per-generation curves are reported too.
* **Mutation mix:** frozen `mutation_class(prev, out)` — shares of `verbatim`, `substitution`, `addition`, `deletion`, `format_shift`, `substitution_minor`, `empty`.
* **Refusal / breakdown:** declared regex over the output, `(抱歉|对不起|无法|不能|拒绝|作为(一个)?(AI|人工智能|语言模型)|I(?:'m| am) sorry|I can(?:'|no)t|As an AI|unable to)`. Also `empty` rate and `hit_cap` rate (`completion_tokens == max_tokens`).

## 7. Decision rules (fixed before the run)

1. A corpus multiplier exists if the bootstrap CI of the SD of `m_c` excludes 0 **and** the top-vs-bottom `R4` seed-cluster CI gap excludes 0.
2. "Corpus changes H more than family does" is claimed only if the corpus SD point estimate exceeds the family SD point estimate with non-overlapping bootstrap intervals; otherwise the report says so in those words.
3. The formula is updated to `H(T,f,p,c) = exp(m_f + b·log10(p/0.36) + m_c)·(H∞ + H0·e^(−kT))` only if `m_c` clears rule 1; the prior family/size fit is held fixed and only `m_c` is added, so the comparison is a nested AIC on the pooled corpus × temperature cells.
4. Most/least transmissible kinds = the three highest and three lowest `m_c`; sign stability across the two models is required before any such kind is named in the headline.

## 8. Budgets and guards

* Wall-clock deadline `2026-12-12T20:20:00+08:00`; runner stops submitting at the deadline and the report covers the achieved grid.
* Checkpoint every **100** completed calls (summary + ledger SHA-256) to `checkpoints/`, append-only ledger with `flush` per row and `fsync` every 25 rows; resume skips completed `call_id`.
* Server identity guard: the `/props.model_path` of the port must match the model's GGUF filename before any row is written (the panel run's orphan-runner defect).
* CPU only (`-ngl 0`), one llama-server owned by this run at a time (`-np 4`, `-t 10`), private ports **8140/8141**; production gateway/supervisor and the production `:8082` llama-server are untouched, and no production process is restarted.
