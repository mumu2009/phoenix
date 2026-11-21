# v10.1 Paper Library Gaps

Generated 2026-11-21T10:38:21Z from `doc/v10.1/paper_library.json`.

## Domain counts

| domain | count | verdict |
|---|---|---|
| `multimodal_representation_fusion` | 18 | ok |
| `audio_asr` | 18 | ok |
| `vision_encoders_video` | 18 | ok |
| `world_models_model_based_rl` | 16 | ok |
| `memetics_cultural_evolution` | 28 | ok |
| `knowledge_graphs_gnn` | 15 | ok |
| `retrieval_memory` | 18 | ok |
| `evaluation_methodology` | 20 | ok |
| `systems_long_run_reliability` | 12 | ok |
| `self_improving_systems` | 19 | ok |

## What is thin and what to look for next

No domain is below 12 entries; the thinnest are **`knowledge_graphs_gnn`, `systems_long_run_reliability`** (12–15 entries) and should get the next additions.

### `knowledge_graphs_gnn` (borderline: 15)
- look for: node splitting and hub-node mitigation (e.g. PD-GNN, NodePiece)
- look for: graph condensation (GCond/XGC) and graph coarsening
- look for: hyperparameter/architecture evolution for GNNs; scalable propagation

### `systems_long_run_reliability` (borderline: 12)
- look for: race detection via lockset/happens-before in codebases without sanitizers
- look for: soak-test standards/industry practice (ISO 25010 reliability, Google SRE-style soak)
- look for: crash forensics from dumps without symbols; fault-injection in CI

## Structural gaps

- **Non-arXiv classic literature** is only partially covered via Crossref (best effort); books/standards (Dawkins 1976, Blackmore 1999, ISO/IEC 25010) need manual DOI/ISBN entry.
- **Venue fields** for recent arXiv entries are `arXiv preprint` unless arXiv carried a journal_ref/comment; add publisher DOIs for camera-ready versions if required.
- **Dataset index is separate**: `doc/external_dataset_index.json` (2 placeholder datasets) is not a paper source; dataset↔paper links still need mapping.
- **methods_backlog.md** already supplies 27 citations (races, replay, statistics); this library links them and intentionally does not duplicate them — a merged citation graph (papers ↔ backlog methods) is the next integration step.

## Recommended next searches (queries)

**multimodal_representation_fusion**: unified multimodal tokenizers / discrete speech tokens (e.g. SpeechTokenizer, EnCodec, Moshi-style); audio-text contrastive pretraining (CLAP) and cross-modal retrieval benchmarks; video-language grounding and temporal token compression
**audio_asr**: word-timestamp / forced-alignment tool papers (e.g. WhisperX, MFA) for the ASR word→40 ms contract; speech emotion recognition corpora/methods (RAVDESS, CREMA-D, emotion2vec); sound event detection with time-resolution metrics (PSDS, DCASE)
**vision_encoders_video**: change-point / temporal segmentation beyond generic CPD surveys; video LLM temporal reasoning benchmarks; self-supervised video encoders (V-JEPA-style) — carefully distinguish pretrained vs in-house
**world_models_model_based_rl**: DreamerV3 / TD-MPC2 / latent transition learning with uncertainty; active inference with expected-free-energy planning (Friston/parr); model-based control safety / distribution shift
**memetics_cultural_evolution**: computational memetics: meme popularity prediction, information cascades, text-reuse evolution; cultural-evolution formal models (dual-inheritance, Price-equation) beyond the 29 originals; meme-embedding / semantic propagation on graphs
**knowledge_graphs_gnn**: node splitting and hub-node mitigation (e.g. PD-GNN, NodePiece); graph condensation (GCond/XGC) and graph coarsening; hyperparameter/architecture evolution for GNNs; scalable propagation
**retrieval_memory**: hierarchical / long-term agent memory (MemGPT, generative agents, memory consolidation); diversity-aware retrieval (MMR variants, MMR-based RAG); retrieval evaluation (recall@k, BEIR) and its statistics
**evaluation_methodology**: MDE/power for paired designs; sequential testing; equivalence tests; inter-rater agreement (kappa/alpha/ICC) already started — add annotation-variance papers; multiple-comparison correction in ML benchmarks; reproducibility checklists
**systems_long_run_reliability**: race detection via lockset/happens-before in codebases without sanitizers; soak-test standards/industry practice (ISO 25010 reliability, Google SRE-style soak); crash forensics from dumps without symbols; fault-injection in CI
**self_improving_systems**: MCTS-over-code and execution-guided search (beyond ToT/Reflexion); automated program repair evaluation (defect-density, plausibility, overfitting); quality-diversity for agent policies and architecture search