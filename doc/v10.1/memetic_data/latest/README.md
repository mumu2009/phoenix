# memetic_data/latest — aggregate-only artefacts (defensive memetics)

Generated 2026-11-22 by `tools/memetic_corpus_collect.py` v2 (GET-only, public
data), `tools/memetic_pattern_mining.py`, and the two offline demo tools.
Corpus: **11,834 items over 5 public source types** (earlier round: 2,630 items
over 2 source types).

| file | content |
|---|---|
| `corpus_manifest.json` | per-source URL, licence (Apache-2.0 / CC0 / CC BY-SA / public RSS), byte counts, sha256 digests, UTC fetch timestamps, robots.txt status per RSS feed, ToS notes, skipped/unavailable probes, privacy statement, raw-deletion flag |
| `aggregate_features.json` | measured aggregate statistics per source: replication/template groups, novelty, burstiness, half-life, attention survival per generation, chain diagnostic, corpus totals |
| `items_features_hashed.json` | per-item **hashed id + numeric features/outcome only** (no raw text, no usernames, no personal data; verified: no CJK string in the file) |
| `feature_predictiveness.json` | correlations with bootstrap CIs (pooled + per source), fitted model, validation numbers |
| `feature_predictiveness.md` | human-readable version of the above |
| `feature_model.json` | calibrated `R = S_gen * exp(w·z̃)` block + 1,000 bootstrap draws, consumed offline by the demo tools |
| `harmless_demo.json` | offline analysis of the baseline innocuous line (not posted) |
| `harmless_demo_highR.json` | offline analysis of the designed high-but-sub-critical line (not posted) |
| `citations_verified.json` | Crossref metadata of the survey references (DOI verification) |

Reproduce, in order:

```
runtime_store\\intent_train_venv\\Scripts\\python.exe tools\\memetic_corpus_collect.py
runtime_store\\intent_train_venv\\Scripts\\python.exe tools\\memetic_pattern_mining.py
runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_demo_analysis.py --out-doc
runtime_store\\venv_lve_cpu\\Scripts\\python.exe tools\\memetic_demo_highR.py --out-doc
```

Raw downloads (2 parquet files, 9.5 MB; API JSON responses) were deleted after
feature extraction; only aggregates remain.
