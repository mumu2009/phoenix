# Data acquisition round — 2026-12-01 (memetics reopen preparation)

**Scope.** CPU/network only. No production touch (no gateway/supervisor restart), `compile.bat` not run,
no `git commit`. Raw downloads are kept unmodified under `E:\phx_data\memetics_20261201\`; this document
and `registry.json` are the only files written outside that tree.

**Budget.** Cap 8 GB (decimal). Acquired **7,954,620,112 bytes = 7.955 GB = 7.408 GiB** in **3,070 files**
(after the 2026-12-01 LZY repair; see §7.1).
**Licence status:** 8 of 9 datasets are Apache-2.0 / CC BY 4.0 / CC BY-SA 3.0 / CC BY-SA 4.0; one
(LZYFirecn) has **no declared licence** and is flagged research-only; one (xys12356) is Apache-2.0 but its
parquet pages are not readable by the installed Arrow.

**What changed for the frozen line.** The blocking data gap in `memetics_freeze_20261201.md` §2 was
*"per-event time series (≥1 h cadence, ≥2 weeks)"*. That gap is now **closed on the Weibo side**: 641 days
of parsed **1-minute** hot-search snapshots (2024-05-01→2025-07-31 and 2026-05-01→2026-10-31), with
`onboard_time`, `num`, `raw_hot`, `detla` and a stable `word` key. A second platform (bilibili, 557 days,
1-minute, rank-only) and a 27.5-day (24.5 days of data) 20-minute Weibo series **with the actual posts and
comments** are also in hand. A 300d fastText space and a 3-era 200d Chinese wiki word2vec space cover the pretrained-embedding gap.

**What did not change.** **No accessible source carries an impressions/views denominator.** Heat (`num`,
`raw_hot`) is a platform ranking score, not "how many people saw it". Reopen condition #1 (exposure
denominator) is therefore **still blocked**, and the content-vs-algorithm confound the freeze note describes
cannot be resolved with this round alone. §6 lists the three requests that would close it.

---

## 1. Registry — what was downloaded

| # | id | kind | licence | files | bytes | coverage | cadence | key fields | unlocks |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `xiaomo/weibo-hotband-final` | propagation series | Apache-2.0 | 641 | 4,823,332,693 | 2024-05-01→2025-07-31 **+** 2026-05-01→2026-10-31 | 1 min | rank, realpos, word, word_scheme, label_name, onboard_time, num, raw_hot, detla, category[] | reopen #2, #3, #5; EP1 at intraday resolution |
| 2 | `xiaomo/bilibili-hotband-final` | propagation series | Apache-2.0 | 557 | 918,440,528 | 2022-07-28→2024-02-09 | 1 min | position, keyword, hot_id, word_type, resource_id | reopen #5 (second platform) |
| 3 | `LZYFirecn/weibo-hot-search` | series + text | **none declared** | 1,757 | 90,188,975 | 2025-05-12 20:40→2025-06-09 09:20 (27.5-day span, one 3.06-day hole; 24.5 days of data) | 20 min | 话题, 热度, 排名, 时间, 内容(posts+comments) | reopen #2/#3 + meme units with dates |
| 4 | `fastText/wiki.zh.vec` | embedding | CC BY-SA 3.0 | 1 | 861,327,482 | wiki snapshot | — | 332,647 × 300d | reopen #4; tensor test A |
| 5 | `okdataapi/china-hot-search-daily` | series | CC BY 4.0 | 88 | 995,794 | 2026-11-12→2026-11-29 | daily (4 reads/day) | rank, name, heat, url, read_at_utc, name_en | reopen #5 (5 platforms) |
| 6 | `bailu427510/llm-semantic-shift-data` (w2v subset) | embedding | CC BY-SA 4.0 | 7 | 1,175,979,760 | zhwiki 2021-06 / 2022-05 / 2026-06 | — | 433,828 / 452,992 / 526,691 × 200d | reopen #4 + semantic drift |
| 7 | `xys12356/weibo-hotsearch-decay-corpus` | derived corpus | Apache-2.0 | 9 | 26,083,128 | events 2022-07-24→2025-07-31 | event table | event_id, seg, peak, half-life, chains | join keys + reproduction anchor |
| 8 | `chinazlf/Hot-Internet-search-words` | lexicon | Apache-2.0 | 2 | 2,119,792 | keywords to 2024-03-28 | — | 101,327 keywords | meme-unit lexicon |
| 9 | `zenodo/15428610-cascade` | cascade | CC BY 4.0 | 8 | 56,151,960 | Weibo 2016-06-01 + 24 h; APS 1893–2009 | per retweet | cascade_id, root, unix ts, retweet list | cascade method validation |

Totals: **3,070 files / 7,954,620,112 bytes (7.955 GB / 7.408 GiB)**. Per-dataset `sha256_manifest.tsv`
covers every raw file; `DATASET_README.md` in each folder repeats the card below.

Machine-readable registry: `E:\phx_data\memetics_20261201\registry.json`
(`schema_version 1.0`, 9 downloaded datasets, 10 not-downloaded candidates, access log, 3 owner requests).

---

## 2. Access log — exact URLs and status

| url | method | status | note |
|---|---|---|---|
| `https://www.modelscope.cn` | GET | 302 | reachable |
| `https://www.modelscope.cn/api/v1/datasets?PageSize=3&PageNumber=1` | GET | **500** | API needs `Query`; bare list call errors |
| `https://www.modelscope.cn/api/v1/datasets?PageSize=50&PageNumber=1&Query=<kw>` | GET | 200 | 14 keyword sweeps (热搜/微博/舆情/传播/话题/时间序列/社交网络/语料/知乎/B站/抖音/fasttext/词向量/embedding) |
| `.../datasets/xiaomo/weibo-hotband-final/repo/tree?Revision=master&Recursive=true&PageSize=1000` | GET | 200 | 1,528 entries, SHA256 per file; 2 pages |
| `.../datasets/xiaomo/weibo-hotband-final/repo?Revision=master&FilePath=2024/07/01.zip` | GET | 200 | 302 → `cdn-lfs-cn-1.modelscope.cn` signed URL; ~7.5 MB/day |
| `.../datasets/xiaomo/bilibili-hotband-final/repo?Revision=master&FilePath=...` | GET | 200 | same pattern; ~1.6 MB/day |
| `.../datasets/Nickshen239/w2v-light-tencent-chinese.bin/repo/tree?Revision=master` | GET | **403** | anonymous: `无权访问该数据集` |
| same, `Authorization: Bearer <token>` | GET | **403** | code 10020101037 `无权访问该数据集` |
| `https://www.modelscope.cn/datasets/Nickshen239/w2v-light-tencent-chinese.bin.git` | git ls-remote/clone | **auth denied** | `HTTP Basic: Access denied`; card `ProtectedMode=1`, `ApprovalMode=2` |
| `https://modelscope.cn/api/v1/datasets/133274/repo/tree` | SDK after login | **403** | `PermissionDeniedError E3002`; login itself succeeded (`m_session_id`) |
| `https://hf-mirror.com` | GET | 200 | mirror reachable |
| `https://huggingface.co` | GET | **000** | direct HF times out (15 s) |
| `https://hf-mirror.com/api/datasets?search=weibo` | GET | 200 | ID-substring search only (50 hits); `search=hot search` → 3 |
| `https://hf-mirror.com/api/datasets/LZYFirecn/weibo-hot-search/parquet` | GET | 200 | returns `huggingface.co/...parquet` URLs |
| `https://hf-mirror.com/api/datasets/LZYFirecn/weibo-hot-search/parquet/default/train/0.parquet` | GET | **403** | converted parquet not proxied; used per-file CSV resolve |
| `https://hf-mirror.com/datasets/LZYFirecn/weibo-hot-search/resolve/main/weibo/<file>.csv` | GET | 307→200 | 1,756 CSVs; the 307 goes to `/api/resolve-cache/...` and **must be followed** (a no-`-L` retry saved the 307 bodies — §7.1) |
| `https://hf-mirror.com/datasets/LZYFirecn/weibo-hot-search` (git partial clone) | `git cat-file blob` | 200 | repair path: 1,676 missing blobs fetched by SHA-1 (8 parallel `cat-file`), 0 failures; used after the resolve endpoint returned **429** (`Retry-After: 37`) |
| `https://hf-mirror.com/datasets/okdataapi/china-hot-search-daily/resolve/main/data/<board>/<date>.csv` | GET | 200 | 88 CSVs |
| `https://github.com/okdataapi/china-trends` | git clone | **connection reset** | github.com root 200, git transport blocked |
| `https://gitee.com` | GET | 200 | reachable; no suitable dataset found |
| `https://tianchi.aliyun.com` | GET | 200 | reachable |
| `https://tianchi.aliyun.com/competition/entrance/231513/information` | GET | 200 | Weibo interaction competition exists (login-gated) |
| `https://dl.fbaipublicfiles.com/fasttext/vectors-wiki/wiki.zh.vec` | GET | 200 | 861,327,482 B complete |
| `https://dl.fbaipublicfiles.com/fasttext/vectors-wiki/wiki.zh.bin.gz` | HEAD | 403 | binary skipped; `.vec` used |
| `https://dl.fbaipublicfiles.com/fasttext/vectors-crawl/cc.zh.300.vec.gz` | HEAD | 200 | 1.36 GB; not downloaded (wiki.zh smaller) |
| `https://ai.tencent.com/ailab/nlp/zh/download.html` | GET | 200 | 24,762-byte Yuanbao shell, **no download links** |
| `https://ai.tencent.com/ailab/nlp/zh/data/tencent-ailab-embedding-zh-d100-v0.2.0-s.tar.gz` | HEAD | 200 | same HTML shell → dead link |
| `https://zenodo.org/records/15428610/files/data.zip?download=1` | GET+resume | 200 | throttled; 6 resume attempts to 10,172,023 B |
| `https://snap.stanford.edu/seismic/seismic_dataset.tar.gz` | HEAD | **404** | not available |

**Notes.** ModelScope anonymous git (`ls-remote`) works for public repos (`xys12356/...`,
`AI-ModelScope/...`) but **not** for `Nickshen239/...`; file endpoints return signed CDN URLs without auth
for public datasets. HF mirror works for file resolution but not for auto-converted parquet.

---

## 3. Schema samples (5 rows each)

### 3.1 `xiaomo/weibo-hotband-final` — parsed per-minute Weibo hot search

`raw/2024/07/01.zip` → `01/20240701_0000.min.json`: **1,402–1,440 minute files/day**, **50 entries/snapshot**.
Fields: `rank, realpos, word, word_scheme, label_name, onboard_time (unix), num, raw_hot, detla, url,
category[], subject_label, more{}`.

| rank | word | num | raw_hot | detla | onboard_time |
|---|---|---|---|---|---|
| 0 | 业主砍断高空作业工人绳索 | 1087178 | 1087178 | 0 | 1719759081 |
| 1 | B太 上海打车去新疆 | 717881 | 717881 | 0 | 1719755060 |
| 2 | 中国式现代化是干出来的 | 639738 | 38716 | 601022 | 1719754099 |
| 3 | 恋爱兄妹 | 588554 | 588554 | 0 | 1719759380 |
| 4 | 鬼灭之刃 | 480982 | 480982 | 0 | 1719760878 |

Series statistics on 2024-01-01 (probe day): **392 unique topics**, 84 topics with **≥300 minute
snapshots in that single day**, 258 with ≥60. The target of reopen #2 (≥300 snapshots) is met by a single
day; the 641-day window gives 457 pre-split + 184 post-corpus days.

### 3.2 `xiaomo/bilibili-hotband-final` — parsed per-minute B站 hot search

`raw/2024/01/01.zip` → `01/20240101_0000.min.json`: **1,440 minute files/day**, **20 entries/snapshot**.
Fields: `position, keyword, show_name, word_type, hot_id, resource_id, show_live_icon, is_commercial`.

| position | keyword | hot_id | word_type | is_commercial |
|---|---|---|---|---|
| 1 | B站跨年晚会 | 137620 | 7 | 0 |
| 2 | 央视跨年晚会 | 137630 | 7 | 0 |
| 3 | 许嵩大型表白现场 | 137689 | 4 | 0 |
| 4 | 上海迪士尼致歉 | 137637 | 5 | 0 |
| 5 | 香港跨年烟花 | 137700 | 7 | 0 |

**No heat column** — position/rank only. It supports rank-order and persistence tests, not growth-rate
levels.

### 3.3 `LZYFirecn/weibo-hot-search` — 20-minute Weibo board with posts

`weibo_data_2025-05-14_18-40.csv`; header `话题,热度,排名,时间,内容`.

| 话题 | 热度 | 排名 | 时间 | 内容 (truncated) |
|---|---|---|---|---|
| 歌手首发阵容官宣 | 1114237 | 1 | 2025-05-14 18:40 | `[]` |
| 中方对美芬太尼反制仍然有效 | 486250 | 2 | 2025-05-14 18:40 | `[{'topic': ..., 'author': '开心滚雪球呀', ...}]` |
| 我国成功发射太空计算卫星星座 | 432039 | 3 | 2025-05-14 18:40 | `[]` |
| 男子14.8万卖金条后银行卡被冻结 | 425510 | 4 | 2025-05-14 18:40 | `[{'topic': ..., 'author': '这是一只史努...'}]` |
| 陈梦回应没拿到大满贯 | 424711 | 5 | 2025-05-14 18:40 | `[{'topic': ..., 'author': '中网传播', ...}]` |

`内容` is a **Python-repr list of dicts** (single quotes) — parse with `ast.literal_eval`, not JSON. Each
post has `author`, relative `time`, `content`, `comments[]`, `comments_count`. `visited_topics.json`
(4.2 MB) maps **13,921 topics** to their appearance timestamps + count (max 153 appearances across the
1,756 snapshots).

**Repaired inventory (2026-12-01).** 1,756 snapshots / 87,800 topic-snapshot rows, 13,921 topics,
178,640 posts and 317,560 comments. Range 2025-05-12 20:40 → 2025-06-09 09:20 is a **27.53-day span with
24.5 days of data**: one upstream hole 2025-05-19 14:20 → 2025-05-22 15:40 (3.06 days) plus eight
40-minute gaps; 1,756 of 1,983 possible 20-min slots (88.6 %). The source embeds posts only for
**ranks 1–25** (ranks 26–50 have an empty `内容` cell): 43,900 / 87,800 rows carry a `内容` cell,
17,929 rows carry real post text, 6,668 topics have content at least once, and 189 snapshots have none.
Series coverage for the H7 test: 1,302 topics with an exact 6 h pair (15,891 rows), 1,061 topics with a
contiguous run of ≥19 snapshots (6 h; 1,122 have ≥18 snapshots = 5 h 40 min).

### 3.4 `fastText/wiki.zh.vec` — 300d Chinese word vectors

Header `332647 300`; text format `<word> <300 floats>`.

```
</s> 2.6678 5.4073 -0.057711 4.4372 -0.60107 0.75343 -0.30141 -0.62832
， -0.11755 1.1515 -0.63657 0.40555 0.72595 -0.3355 -0.72812 0.14587
的 -0.16391 1.0639 -0.72269 0.38855 0.80669 -0.39772 -0.64854 -0.02034
。 -0.11135 1.0647 -0.7269 0.40628 0.75967 -0.4395 -0.67445 -0.00068528
- -0.3113 0.76702 -0.57622 -0.047241 1.1086 -0.39628 -0.65508 0.24881
```

### 3.5 `bailu427510/...` — diachronic word2vec (200d)

`w2v_<era>_seed42.kv` + `.kv.vectors.npy`. Matrix shapes: **2021 [433,828 × 200]**, **2022
[452,992 × 200]**, **2026 [526,691 × 200]**. First 5 rows × 5 dims of the 2026 matrix:

```
-0.2302 -0.0727  0.2397 -0.0950  0.0646
-0.1666 -0.1555  0.2446  0.0683  0.1068
-0.0016  0.0438  0.1873  0.1189 -0.2050
-0.2538 -0.1122  0.1949  0.1369  0.1155
-0.3047  0.2804  0.1706 -0.1312 -0.0170
```

### 3.6 `okdataapi/china-hot-search-daily` — daily board, 5 platforms

`data/weibo/2026-11-12.csv`; header `rank,name,heat,url,read_at_utc,name_en`.

| rank | name | heat | url |
|---|---|---|---|
| 1 | 黄仁勋辞职 | 7465714 | `https://s.weibo.com/weibo?q=%23...%23` |
| 2 | 刘欢已安葬 | 3242548 | same pattern |
| 3 | 传承中山精神的时代价值 | 1426978 | same |
| 4 | 马化腾 危机感 | 951360 | same |
| 5 | 官方通报母女点豆芽吃7碗饭摆拍 | 886959 | same |

88 files: weibo/douyin/kuaishou/bilibili × 18 days + xiaohongshu × 16 days (2026-11-12→11-29).

### 3.7 `xys12356/weibo-hotsearch-decay-corpus` — field dictionary (no raw series)

5 parquet tables: 事件表 109,932 rows, 生命周期 108,809, 三口径 104,200, L47 58,507, L49 49,156
(per upstream README; L47 verified 58,507 rows / 8 columns `seg_id,subj,date,act,n_act,cid,half_exp,word`).
**Reader caveat:** files have valid `PAR1` footers and Arrow metadata reads, but page decode fails with
`Repetition level histogram size mismatch` (pyarrow 19.0.0) on every table — re-encode with duckdb/polars
before relying on it. The frozen line already has these numbers.

### 3.8 `chinazlf/Hot-Internet-search-words` — 101k keyword lexicon

Single-sheet xlsx, **101,327 rows × 1 column**, e.g. 天气预报 / 台风实时路径 / 百度 / 百度热搜 / 天气.

### 3.9 `zenodo/15428610-cascade` — Weibo 2016 cascades

Tab-separated: `cascade_id, root_id, unix_time, size, "root:user:k ..."` (retweet list).

```
76892	4716759	1464772130	42	4716759:2347250:1 4716759:696735:1 ...
76896	4320335	1464772131	10	4320335:4361772:1 4320335:4402245:1 ...
76897	3098866	1464772131	28	3098866:4651972:1 3098866:3098867:1 ...
```

IDs only — no text, no impressions. APS half of the archive is citation cascades (1893–2009).

---

## 4. What each dataset unlocks against the frozen claims

| frozen claim / reopen condition | source | verdict after this round |
|---|---|---|
| **#2** per-event series ≤1 h, ≥2 weeks, ≥300 snapshots | xiaomo weibo (1 min, 641 days); LZY (20 min, 1,756 snapshots / 24.5 days of data); zenodo (24 h cascades) | **Data now exists.** One xiaomo day already has 84 topics with ≥300 minute snapshots. A 6 h / 24 h per-event forecast is identifiable on this data. |
| **#3** stable topic ids / cross-gap re-link >90 % | `word` (xiaomo), `keyword` (bili), `话题` (LZY), `name` (okdata), `visited_topics.json` | **Partial.** Text keys are stable within a board; the corpus's `event_id=<date>_<topic>` can now be joined on `word`, so re-link rate is measurable. Whether >90 % holds is an experiment, not a given. |
| **#4** pretrained Chinese encoder replacing LSA | fastText 300d (332,647 types); bailu 200d × 3 eras | **Data now exists.** Tensor-view test A can be re-run in a pretrained space, and 2021→2026 gives a drift control. |
| **#5** second genre/regime replication | bilibili 557 days; okdata 5 boards × 18 days; xiaomo 2026-05→10 | **Data now exists** for a cross-platform / cross-regime increment check (bilibili is rank-only). |
| **#1** exposure denominator | — | **Still blocked.** No impressions/views field anywhere; `num`/`raw_hot` are ranking scores. |
| **#6** watermark placements | — | No data needed. |

**Frozen finding-by-finding.**

- **Hub adjacency null (OR 0.96).** Now re-testable at 1-minute resolution and on a second platform. A
  precise null should survive; if it does not, cadence (not memetics) was the original limitation.
- **Bridging +0.008 on new topics.** Needs the same word graph; the new series allows a *time-resolved*
  bridging test on 2026 topics, and `visited_topics` gives re-entry events directly.
- **Platform+history R²=0.409 on `r=Δln v/Δt`.** `num` gives a level series, so EP1 can be recomputed at
  1-minute and 1-hour steps within a topic's life. This is the **top experiment unlocked** — but note it is
  `r` of *heat*, not of *exposure*, so the freeze's "what happened yesterday" reading must travel with it.
- **Content effect −0.058 / −0.220 share.** Cannot be separated from algorithmic exposure without #1.
  LZY's embedded posts allow a *text-carrying* content block (meme units from real posts, dated), which is
  a better content representation than the old archive — still not a denominator.
- **108,809 events.** The event table is unchanged; the new 1-minute data attaches a series to the same
  `word` keys, so the existing split (≤2024-06-30 / ≥2024-07-01) can be reused without rebuilding labels.

---

## 5. Not downloaded (and why)

| id | licence | size | access | why not |
|---|---|---|---|---|
| `Nickshen239/w2v-light-tencent-chinese.bin` | Apache-2.0 | 406 MB | **403 / approval-gated** | Owner approval required (see §6.1) |
| `bailu427510/...` full | CC BY-SA 4.0 | 29.6 GB | OK (token) | Cap; 1.18 GB w2v subset taken instead |
| `xiaomo/weibo-hotband` raw | Apache-2.0 | 10.58 GB | OK anonymous | Cap; parsed sibling already carries the series fields |
| `xiaomo/bilibili-rank` | Apache-2.0 | 4.92 GB / 3 months | OK anonymous | ~55 MB/day (35× hotband-final), position-only |
| `StevenZhou0825/Weibo-dataset` | gated | ? | manual review | Opaque TAR media shards with no Weibo ids → no joins |
| `Hieuman/weibo_full` | none | 2.57 GB | OK anonymous | 998,558 zh docs but **no timestamps** |
| Tianchi 微博互动预测 (231513) | competition terms | ~3M posts | login + registration | Not attempted (see §6.2) |
| `Embedding/Chinese-Word-Vectors` | varies | 100s MB | Baidu Pan / Drive | Account-gated |
| Tencent AI Lab official | Tencent terms | 6.6 GB / ~1 GB light | **dead** | Official pages redirect to a Yuanbao shell |
| SEISMIC | research | ? | **404** | URL gone |

---

## 6. Top 3 requests for the owner (exact auth steps)

### 6.1 Tencent light Chinese vectors — `Nickshen239/w2v-light-tencent-chinese.bin`

Why: the only ModelScope hit for 词向量/w2v (Apache-2.0, 406 MB); lets tensor-view test A and reopen #4 run
in Tencent's pretrained space instead of a 1 M-token corpus skip-gram.

1. Log in to <https://www.modelscope.cn> with the account whose token is in `E:\phx_data\.ms_token`
   (SDK login already succeeds; username begins `KyRF`).
2. Open <https://www.modelscope.cn/datasets/Nickshen239/w2v-light-tencent-chinese.bin> and click
   **申请访问 / Agree** to the dataset terms (card says `ProtectedMode=1`, `ApprovalMode=2`).
3. Wait for owner `Nickshen239` to approve. Then:
   ```powershell
   $env:MODELSCOPE_TOKEN = (Get-Content E:\phx_data\.ms_token -Raw).Trim()
   E:\Anaconda\python.exe -m modelscope download --dataset Nickshen239/w2v-light-tencent-chinese.bin `
       --local_dir E:\phx_data\memetics_20261201\tencent-w2v-light
   ```
4. If approval is refused, ask the owner to flip the repo public or hand over the `.bin` out-of-band.

Evidence: anonymous + Bearer tree calls → 403 `10020101037`; SDK `get_dataset_files` →
`PermissionDeniedError E3002 [403]`; git clone → `HTTP Basic: Access denied`.

### 6.2 Tianchi 微博互动预测 — competition entrance 231513

Why: ~3M desensitised Weibo posts with forward / comment / like counts at several horizons — the closest
public substitute for a propagation/denominator series (still not impressions).

1. Register/log in at <https://account.aliyun.com>; complete Tianchi real-name verification.
2. Open <https://tianchi.aliyun.com/competition/entrance/231513/information>, click **报名 / Enter**, accept
   the data agreement.
3. Download from the competition **Data** tab; hand the archive to this round under
   `E:\phx_data\memetics_20261201\tianchi-weibo-interaction\` (no login bypass attempted here).

### 6.3 Weibo exposure denominator — no free public source found

Why: reopen #1 is the only condition no accessible dataset satisfies; every series carries heat/rank, never
impressions. Without it, PF vs PF+C stays unidentified.

1. **Enterprise route:** Weibo Open Platform (<https://open.weibo.com>) developer account → create app →
   apply for 热搜 / 话题 reading endpoints; or a commercial provider (微热点 <https://www.wrd.cn>, 清博
   <https://www.gsdata.cn>) with topic read-count metrics.
2. **Required credential:** app key/secret + paid quota, or provider API token. The endpoint must return
   `(topic_id, timestamp, impressions/reads, discussions)`; give those fields to this round.
3. **Fallback:** the owner's own Weibo analytics export for a small topic set (CSV with date, reads,
   discussions) is enough to identify the content increment.

---

## 7. Verification

- **File counts and sizes** match the source manifests for every dataset; `sha256` comparison against the
  ModelScope API hash succeeded for **641/641** weibo day-zips and **557/557** bilibili day-zips
  (**0 mismatches**). LZY has no upstream SHA-256 list; it is verified by per-file content validation and
  by the **269/269** hash match of the files that survived the first pass (§7.1).
- **Per-dataset `sha256_manifest.tsv`** (`sha256<TAB>bytes<TAB>relative_path`) covers every raw file; it is
  regenerated deterministically and excludes itself and `DATASET_README.md`. For LZY the manifest is written
  **only after content validation** (CSV header, 50 rows, `时间` == filename, parseable `内容`), so a stub
  cannot enter it.
- **Samples**: 5 rows per dataset are printed in §3; columns were checked against intended use
  (timestamp present: `时间`/`onboard_time`/`read_at_utc`/unix ts; count present: `num`/`raw_hot`/`热度`/`heat`
  — but **no impressions column**).
- **Known gaps:** bilibili 2023-09-10/11/12/18/26 are **upstream-empty** (HTTP 200, 0 bytes, repeated) and
  are documented, not silently missing; zenodo needed 6 resume attempts (throttling) and its final size
  matches 10,172,023 B; xys parquet pages are unreadable by pyarrow 19 (see §3.7); LZY `内容` needs
  `ast.literal_eval`; LZY has a **3.06-day upstream hole** 2025-05-19 14:20 → 2025-05-22 15:40 and posts
  only for ranks 1–25 (see §3.3).
- **Duplication note:** a parallel `snapshot_download` of the full `xiaomo/weibo-hotband-final` repo is
  running for the same round. This round's 641-day window overlaps it; keep one copy before joining, and do
  not count both against the cap.

### 7.1 The LZY stub-manifest defect (fixed 2026-12-01)

The first LZY acquisition delivered **1,487 of 1,756 files as 325-byte HTTP 307 bodies**
(`Temporary Redirect. Redirecting to /api/resolve-cache/...`), not snapshots. Only 269 were real,
covering 4.9 days. The `sha256_manifest.tsv` was internally consistent because it hashed the bytes on
disk — **hash verification cannot detect a redirect stub.**

Cause: the primary path used `curl -sL --fail` and got 269 real files; a parallel retry then consumed a
`url`/`output` config **without `-L`/`--fail`**, so curl wrote the 307 body and exited 0, which the wrapper
counted as success. Replayed deterministically: the same config without `-L` produces exactly 325 B and
exit 0; with `-L` it produces the real CSV.

Repair: re-downloaded the 1,487 with a redirect-following path (`requests allow_redirects=True`, then
the git partial clone after a 429); per-file gate on CSV header, numeric
heat/rank, `时间` == filename timestamp, and `ast.literal_eval(内容)`; atomic `os.replace`; a per-file HTTP
429 forced the bulk of the transfer through the git partial-clone endpoint (`git cat-file blob <oid>`),
which was validated identically. Result: **1,756/1,756 real snapshots, 0 stubs, 87,800 rows, 13,921
topics**; the 269 surviving files are **269/269 SHA-256 identical** before and after, cross-checking the
recovered bytes. The old manifest is archived as `sha256_manifest.stub_defect_20261201.tsv`.

**Lesson: verify content, not just hashes.** A manifest proves what was saved, never that it is the
payload. Assert the transport result, the payload shape, the payload semantics and the expected
date-range/file-count before writing a manifest. Full report: `lzy_repair_20261201.md`.
The H7 increment test was re-run on the repaired data under the same pre-registration hash. It now
**passes the gate (CI lower > 0)** with ΔR² = +0.00230 [+0.00032, +0.00431] on 14,665 usable rows /
1,221 topics, but the CI upper bound (+0.0043) is **below the +0.005 materiality bar**, so the
pre-registered vocabulary returns **"no content signal"**: a detectable but immaterial post increment.
The repaired test is powered enough to exclude a material effect, which the damaged data could not do.

### Reproduce

```powershell
# 1. verify a dataset against its manifest
E:\Anaconda\python.exe -c "import hashlib,io,sys; [print(h) for h in []]"
# (see _probe/verify_all.py for the full pass; it rewrites verification.json + manifests)
E:\Anaconda\python.exe E:\phx_data\memetics_20261201\_probe\verify_all.py

# 2. read one xiaomo day
E:\Anaconda\python.exe -c "import zipfile,json; z=zipfile.ZipFile(r'E:\phx_data\memetics_20261201\xiaomo-weibo-hotband-final\raw\2024\07\01.zip'); n=sorted(x for x in z.namelist() if x.endswith('.min.json'))[0]; print(json.loads(z.read(n))[0])"

# 3. parse one LZY snapshot (note literal_eval, not json)
E:\Anaconda\python.exe -c "import csv,ast,io; r=list(csv.reader(io.open(r'E:\phx_data\memetics_20261201\lzy-weibo-hotsearch\raw\weibo\weibo_data_2025-05-14_18-40.csv',encoding='utf-8-sig'))); print(r[0]); print(ast.literal_eval(r[1][4])[:1])"
```

---

## 8. Caveats

1. **Heat ≠ exposure.** This is the single most important caveat. `num`/`raw_hot`/`热度` are platform
   ranking scores; `detla` is their minute delta. None is an impression count.
2. **Parsed, not raw.** The xiaomo "final" set is parsed (50 entries/snapshot). The raw sibling
   (`xiaomo/weibo-hotband`, 10.58 GB) was not downloaded; it may carry unparsed API fields — open item.
3. **Bilibili is rank-only** (no heat), so it cannot carry a growth-rate model.
4. **LZY has no licence.** Do not redistribute; use inside the project only until the uploader declares one.
   Its `内容` is real only for ranks 1–25, 189 snapshots have no posts, and a 3.06-day upstream hole sits at
   2025-05-19 14:20 → 2025-05-22 15:40.
5. **xys parquet is reader-incompatible** with pyarrow 19; do not treat a read failure as data loss.
6. **No production touch, no build, no commit.** Nothing here changes `config/` or binaries.
7. **2 missing bilibili windows are upstream**, not download failures.

---

## 9. Suggested next steps (analysis only, no production)

1. **Join key:** map `event_id = <date>_<topic>` → `word` → `keyword`; build a topic crosswalk and measure
   the re-link rate across gaps (reopen #3).
2. **Intraday panel:** topic × minute for a 30-day slice; targets `heat(t+6h)`, `heat(t+24h)`; baseline =
   platform level + history (lagged `r`), as in EP1. Report that this is heat, not exposure.
3. **EP1 at 1-minute/1-hour:** recompute `r=Δln v/Δt` and the PF vs PF+C increment with the two-window
   split (2024-05→2025-07 vs 2026-05→10) — a genuine out-of-regime test.
4. **Tensor test A in a pretrained space:** fastText 300d now; bailu 200d (2021/2026) as a drift control.
5. **Bridging re-test on 2026 topics** using `visited_topics.json` re-entry events.
6. **Only then** decide whether the freeze can be lifted; #1 (exposure) still needs §6.3.
