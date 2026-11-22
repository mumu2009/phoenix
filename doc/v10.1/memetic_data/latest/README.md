# memetic_data/latest — aggregate artefacts + preserved raw corpus (defensive memetics)

Generated 2026-11-22 by `tools/memetic_corpus_collect.py` v3 (GET-only, public
data), `tools/memetic_word_gnn.py`, `tools/memetic_meme_gnn.py`,
`tools/memetic_join_share.py`, and (v2 snapshot) `tools/memetic_pattern_mining.py`.
Corpus: **12,034 collected records / 11,906 unique public texts over 5 source
types** (v2 was 11,834 items over 5 types); **10,814 outcome-bearing items** join
across all three analysis views.

**v3 change:** raw public text is now KEPT locally with provenance
(`raw/<source>/<sha256>.jsonl.gz` + `raw/manifest.json`) instead of being deleted
after feature extraction, because public endpoints rot and new analysis views need
the actual text. The archive is local only, never uploaded, and contains no
usernames/user ids/comments.

| file | content |
|---|---|
| `corpus_manifest.json` | v3 manifest: per-source URL, licence, byte counts, sha256, UTC fetch timestamps, robots.txt status per RSS feed, skipped/unavailable probes, and a `raw_archive` block (root, files, per-source records/bytes, verify/restore commands) |
| `aggregate_features.json` | measured aggregate statistics per source: replication/template groups, novelty, burstiness, half-life, attention survival per generation, chain diagnostic, corpus totals |
| `items_features_hashed.json` | per-item hashed id + numeric structural features/outcome only (no raw text, no usernames, no personal data) |
| `../raw/manifest.json` | **raw archive provenance + integrity**: source, licence, url, `fetched_utc`, sha256 of the uncompressed payload, bytes, stored bytes, record count, file digest. Verified with `--verify-raw`, restored with `--restore-raw` |
| `../raw/<source>/*.jsonl.gz` | preserved public text (one JSONL record per item: text, item_hash, outcome numerics, fetch time, url). Original ModelScope parquet source files are archived too (`source_file` entries) |
| `multiview_word.json` | word-graph view: graph statistics per source + pooled, 13 predictive per-item graph features and their correlations (item + source-cluster bootstrap CIs), a separate descriptive "distance to high-propagation seed words" table (outcome-defined seeds → circular for prediction), cross-view overlap with the structural view, audit note |
| `multiview_word_items.json` | per-item word-graph feature matrix used by the join (`X`, `X_pooled`, `X_descriptive`) |
| `multiview_meme.json` | meme-graph view: meme extraction contract, graph statistics, 15 per-item meme features + correlations, per-source r, top diffusion-potential memes, cross-view overlap |
| `multiview_meme_items.json` | per-item meme-graph feature matrix used by the join |
| `multiview_join.json` | join coverage, held-out CV comparison over all 8 view subsets, exact Shapley shares with bootstrap CIs, partial R², stacked view weights, per-source shares, pooled-graph sensitivity, raw-archive report |
| `multiview_word_preleakfix_mincount2.json`, `multiview_meme_mincount2.json` | audit snapshots of the first-pass graph runs (sparse graphs, median-q communities, and for the word view the later-removed outcome-defined seed leakage); kept so the corrections in `doc/v10.1/memetic_multiview.md` §2.1 are auditable |
| `feature_predictiveness.json` / `.md` | **v2** structural feature correlations, fitted model + validation (kept for audit of the v2 documents) |
| `feature_model.json` | **v2** calibrated `R = S_gen * exp(w·z̃)` block + bootstrap draws, consumed offline by the demo tools. It is a v2 calibration: the v3 items were re-collected, so re-fitting on v3 is a possible (not required) next step |
| `harmless_demo.json`, `harmless_demo_highR.json` | offline analyses of the two internal, never-posted example lines |
| `citations_verified.json` | Crossref metadata of the survey references (DOI verification) |
| `../v2_hashed_snapshot/` | frozen copy of the v2 hashed corpus (no raw), so earlier documents remain reproducible |

Reproduce, in order:

```
runtime_store\\intent_train_venv\\Scripts\\python.exe tools\\memetic_corpus_collect.py
runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_corpus_collect.py --verify-raw
runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_word_gnn.py
runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_meme_gnn.py
runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_join_share.py --out-doc
runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_pattern_mining.py   # optional v2-style refit
runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_demo_highR.py --out-doc
```

Notes:
- `--keep-raw` is the default; `--no-keep-raw` only stops new archiving and never
  deletes an existing archive.
- Raw text is stored **only** for public aggregate items (hot-search topics, RSS
  headlines, OpenAlex titles/abstracts, HN story titles, SE question titles);
  no usernames, user ids, profiles or comments.
- The raw archive is a snapshot: endpoints, licences and robots rules change, so
  each file records what was legally fetchable at its `fetched_utc`.
