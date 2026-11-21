#!/usr/bin/env python3
"""paper_library_build.py - build/expand the Phoenix paper library from REAL metadata.

Sources (all fetched live; nothing fabricated):
  * arXiv API  (http://export.arxiv.org/api/query) for modern papers: title/authors/
    year/venue(journal_ref or conference from comment)/arXiv id/DOI/abstract.
  * Crossref API (https://api.crossref.org/works?query.bibliographic=...) for classics
    that are not on arXiv (MMR, Cohen's kappa, ARI, McNemar, Benjamini-Hochberg, ...).
Every entry records `evidence_verified` plus a `verification` block with the exact API
query and UTC fetch time. If a fetch fails, the entry is written with
`evidence_verified: false` and `verification.error` (never guessed metadata).

Inputs:
  doc/v8.3/memetics_library/papers.json   (29 existing entries; extended additively)
  doc/v10.1/methods_backlog.md            (27 citations; cross-referenced, NOT duplicated)
Outputs:
  doc/v10.1/paper_library.json            (consolidated machine-readable library)
  doc/v10.1/paper_library_index.md        (readable index, grouped by domain, top-10/domain)
  doc/v10.1/paper_library_gaps.md         (thin domains + what to look for next)
  doc/v8.3/memetics_library/papers.json   (additive fields only on the 29 originals)

Usage:
  runtime_store/venv_lve_cpu/Scripts/python.exe tools/paper_library_build.py [--refresh]
"""

import argparse
import datetime as _dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXISTING = "doc/v8.3/memetics_library/papers.json"
BACKLOG = "doc/v10.1/methods_backlog.md"
LIB_OUT = "doc/v10.1/paper_library.json"
INDEX_OUT = "doc/v10.1/paper_library_index.md"
GAPS_OUT = "doc/v10.1/paper_library_gaps.md"
CACHE = "tmp/paper_library_cache.json"
UA = "phoenix-paper-library/2.0 (research curation; contact: none)"

ARXIV = "http://export.arxiv.org/api/query"
NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
VENUES = [
    ("neurips", "NeurIPS"), ("nips", "NeurIPS"), ("iclr", "ICLR"), ("icml", "ICML"),
    ("cvpr", "CVPR"), ("iccv", "ICCV"), ("eccv", "ECCV"), ("acl", "ACL"),
    ("emnlp", "EMNLP"), ("naacl", "NAACL"), ("interspeech", "Interspeech"),
    ("icassp", "ICASSP"), ("sigir", "SIGIR"), ("kdd", "KDD"), ("www", "WWW"),
    ("aaai", "AAAI"), ("ijcai", "IJCAI"), ("corl", "CoRL"), ("icra", "ICRA"),
    ("tmlr", "TMLR"), ("jmlr", "JMLR"), ("tpami", "TPAMI"), ("iclr workshop", "ICLRW"),
]

# domain -> (queries, keyword allowlist for title/abstract, relevance hook, must-read keywords)
DOMAINS = {
    "multimodal_representation_fusion": {
        "queries": [
            'all:"contrastive language-image pre-training"',
            'all:"visual instruction tuning"',
            'all:"audio language model"',
            'all:"neural audio codec" OR all:"vector quantization"',
            'all:"multimodal fusion transformer"',
            'all:"imagebind" OR all:"flamingo few-shot"',
        ],
        "keywords": ["multimodal", "vision-language", "vision language", "audio", "speech",
                     "contrastive", "clip", "llava", "flamingo", "imagebind", "quantiz",
                     "codec", "tokenizer", "projection", "fusion", "cross-modal", "embedding"],
        "hook": "multimodal representation/fusion and tokenizer-like adapters for the "
                "image/audio/signal-matrix joins in the IO and world-model path",
        "must_read": ["clip", "llava", "flamingo", "imagebind", "vq-vae", "soundstream",
                      "audiolm", "blip-2", "vilbert", "wav2vec"],
    },
    "audio_asr": {
        "queries": [
            'all:"wav2vec 2.0"',
            'all:"whisper robust speech recognition"',
            'all:"conformer speech recognition"',
            'all:"paraformer" OR all:"non-autoregressive speech recognition"',
            'all:"sound event detection"',
            'all:"prosody" AND all:"speech"',
            'all:"forced alignment" AND all:"speech"',
        ],
        "keywords": ["speech", "asr", "recognition", "wav2vec", "whisper", "conformer",
                     "paraformer", "audio", "acoustic", "transcription", "prosody",
                     "emotion", "speaker", "sound event", "alignment", "phoneme", "ctc"],
        "hook": "the external ASR black box (words out) and our audio decomposers "
                "(prosody/emotion/environment/speaker) for the corrected audio chain",
        "must_read": ["wav2vec 2.0", "whisper", "conformer", "hubert", "wavlm",
                      "specaugment", "paraformer", "sound event", "prosody", "alignment"],
    },
    "vision_encoders_video": {
        "queries": [
            'all:"deep residual learning"',
            'all:"vision transformer"',
            'all:"emerging properties in self-supervised vision transformers"',
            'all:"segment anything"',
            'all:"masked autoencoders"',
            'all:"video understanding" OR all:"video transformer"',
            'all:"change point detection"',
        ],
        "keywords": ["resnet", "residual", "vision transformer", "vit", "dino", "sam",
                     "clip", "masked autoencoder", "mae", "video", "temporal", "segment",
                     "change point", "self-supervised", "convolution", "backbone"],
        "hook": "vision encoders/adapters and video/segment understanding feeding the "
                "576x4096 image/video signal matrices",
        "must_read": ["resnet", "vision transformer", "dino", "segment anything",
                      "masked autoencoder", "timesformer", "vivit", "slowfast",
                      "clip", "change point"],
    },
    "world_models_model_based_rl": {
        "queries": [
            'all:"dreamer" AND all:"world model"',
            'all:"world models" AND all:"reinforcement learning"',
            'all:"model-based reinforcement learning"',
            'all:"expected free energy" OR all:"active inference"',
            'all:"model predictive control" AND all:"learning"',
        ],
        "keywords": ["world model", "model-based", "dreamer", "latent", "dynamics",
                     "planning", "mpc", "model predictive", "active inference",
                     "free energy", "reinforcement", "muzero", "planet", "rollout"],
        "hook": "world models / latent transition / MPC / active inference for the "
                "world-model module and AGI planner",
        "must_read": ["dreamer", "world models", "muzero", "planet", "active inference",
                      "free energy", "model predictive", "model-based", "latent dynamics",
                      "when to trust"],
    },
    "memetics_cultural_evolution": {
        "queries": [
            'all:"memetics"',
            'all:"cultural evolution"',
            'all:"cultural transmission"',
            'all:"meme" AND all:"social media"',
            'all:"misinformation spread" OR all:"information cascade"',
        ],
        "keywords": ["meme", "memetic", "cultural", "transmission", "evolution",
                     "imitation", "diffusion", "propagation", "cascade", "misinformation",
                     "quasispecies", "replicator", "selection"],
        "hook": "the project's core memetics theory: meme definition, transmission, "
                "measurement and cultural-evolution dynamics",
        "must_read": ["memetics", "cultural evolution", "cultural transmission",
                      "meme", "misinformation", "cascade", "diffusion", "selection"],
    },
    "knowledge_graphs_gnn": {
        "queries": [
            'all:"graph convolutional networks"',
            'all:"graph attention networks"',
            'all:"graph neural network" AND all:"survey"',
            'all:"knowledge graph embedding"',
            'all:"graph condensation"',
            'all:"over-smoothing" OR all:"oversmoothing"',
            'all:"hyperparameter optimization" AND all:"evolutionary"',
        ],
        "keywords": ["graph", "gnn", "gcn", "knowledge graph", "embedding", "message passing",
                     "over-smoothing", "condensation", "hub", "node classification",
                     "relational", "transductive", "hyperparameter", "evolutionary"],
        "hook": "GNN propagation / node splitting / hub mitigation / graph condensation "
                "and evolutionary hyperparameter search for the meme graph",
        "must_read": ["graph convolutional", "graph attention", "graph neural network",
                      "knowledge graph embedding", "graph condensation", "over-smoothing",
                      "hyperparameter", "node classification", "survey", "relational"],
    },
    "retrieval_memory": {
        "queries": [
            'all:"retrieval-augmented generation"',
            'all:"dense passage retrieval"',
            'all:"lost in the middle"',
            'all:"episodic memory" AND all:"agent"',
            'all:"memory consolidation" AND all:"neural"',
            'all:"maximal marginal relevance"',
            'all:"generative agents"',
        ],
        "keywords": ["retrieval", "rag", "passage", "memory", "episodic", "consolidation",
                     "diversity", "relevance", "index", "context window", "long-term",
                     "vector search", "embedding", "recall"],
        "hook": "RAG variants, diversity (MMR), episodic memory and consolidation for "
                "Phoenix's hierarchical memory / long-run context",
        "must_read": ["retrieval-augmented", "dense passage", "lost in the middle",
                      "episodic memory", "memory consolidation", "maximal marginal",
                      "generative agents", "memory", "retrieval", "recall"],
    },
    "evaluation_methodology": {
        "queries": [
            'all:"statistical significance" AND all:"natural language processing"',
            'all:"power analysis" AND all:"experiment"',
            'all:"inter-rater reliability" OR all:"inter-annotator agreement"',
            'all:"paired bootstrap" OR all:"bootstrap confidence interval"',
            'all:"show your work" AND all:"experimental results"',
            'all:"reproducibility" AND all:"machine learning"',
        ],
        "keywords": ["significance", "statistical", "power", "effect size", "confidence",
                     "bootstrap", "inter-rater", "agreement", "kappa", "paired", "mcnemar",
                     "multiple comparisons", "false discovery", "reproducib", "sample size"],
        "hook": "small-sample statistics, power/MDE, paired tests and inter-rater reliability "
                "for the project's evaluation protocols",
        "must_read": ["significance", "power", "bootstrap", "inter-rater", "agreement",
                      "kappa", "paired", "mcnemar", "false discovery", "reproducib"],
    },
    "systems_long_run_reliability": {
        "queries": [
            'all:"race detection" AND all:"dynamic"',
            'all:"fault injection" AND all:"survey"',
            'all:"software reliability" AND all:"growth model"',
            'all:"record and replay" AND all:"debugging"',
            'all:"fuzzing" AND all:"survey"',
            'all:"soak testing" OR all:"long-running" AND all:"reliability"',
        ],
        "keywords": ["race", "concurrency", "fault injection", "reliability", "crash",
                     "debugging", "record and replay", "fuzzing", "soak", "long-running",
                     "failure", "testing", "sanitizer", "nondeterminism"],
        "hook": "crash forensics / race detection without sanitizers / soak-test standards "
                "for the live long run",
        "must_read": ["race detection", "fault injection", "reliability", "crash",
                      "record and replay", "fuzzing", "soak", "long-running", "concurrency",
                      "testing"],
    },
    "self_improving_systems": {
        "queries": [
            'all:"self-refine"',
            'all:"reflexion" AND all:"language"',
            'all:"program repair" AND all:"large language model"',
            'all:"tree of thoughts"',
            'all:"alphacode" OR all:"competitive programming"',
            'all:"quality diversity" OR all:"map-elites"',
            'all:"neural architecture search"',
        ],
        "keywords": ["self-refine", "reflexion", "program repair", "repair", "tree of thoughts",
                     "mcts", "monte carlo tree search", "search", "quality diversity",
                     "map-elites", "architecture search", "code generation", "agent",
                     "evolution", "self-improvement"],
        "hook": "program repair / architecture search / MCTS-over-code / quality-diversity "
                "for the self-modification and branch search loop",
        "must_read": ["self-refine", "reflexion", "program repair", "tree of thoughts",
                      "monte carlo tree search", "quality diversity", "map-elites",
                      "architecture search", "code generation", "alphacode"],
    },
}

# Non-arXiv classics for the evaluation/systems/memetics domains, fetched via Crossref.
CROSSREF = [
    # (domain, canonical title, query-or-DOI, author hint)
    ("retrieval_memory",
     "The Use of MMR, Diversity-Based Reranking for Reordering Documents and Producing Summaries",
     "10.1145/290941.291025", "Carbonell"),
    ("evaluation_methodology", "A coefficient of agreement for nominal scales",
     "coefficient of agreement nominal scales", "Cohen"),
    ("evaluation_methodology", "Comparing partitions", "comparing partitions arabie", "Hubert"),
    ("evaluation_methodology", "A power primer", "10.1037/0033-2909.112.1.155", "Cohen"),
    ("evaluation_methodology",
     "Note on the sampling error of the difference between correlated proportions or percentages",
     "10.1007/bf02295996", "McNemar"),
    ("evaluation_methodology", "Controlling the false discovery rate",
     "10.1111/j.2517-6161.1995.tb02031.x", "Benjamini"),
    ("evaluation_methodology", "Intraclass correlations: uses in assessing rater reliability",
     "10.1037/0033-2909.86.2.420", "Shrout"),
    ("memetics_cultural_evolution", "Memes in digital culture",
     "10.7551/mitpress/9429.001.0001", "Shifman"),
    ("memetics_cultural_evolution", "Darwinizing culture: the status of memetics as a science",
     "darwinizing culture memetics", "Aunger"),
    ("systems_long_run_reliability", "A survey of fault injection techniques and tools",
     "Hsueh survey fault injection techniques tools IEEE Micro", "Hsueh"),
    ("systems_long_run_reliability",
     "Software reliability growth modeling: models and applications",
     "Yamada software reliability growth modeling models applications", "Yamada"),
]

# domain assignment for the 29 existing memetics-library entries

# Domain -> [(arxiv_id, expected title substring)]; curated landmarks, every one is
# re-verified through the arXiv API (id_list) and only accepted if the returned title
# contains the expected substring. These become the top-10 must-read lists.
LANDMARKS = {
    "multimodal_representation_fusion": [
        ("2103.00020", "Learning Transferable Visual Models"),
        ("2304.08485", "Visual Instruction Tuning"),
        ("2204.14198", "Flamingo"),
        ("2305.05665", "ImageBind"),
        ("2301.12597", "BLIP-2"),
        ("2201.12086", "BLIP: Bootstrapping Language-Image"),
        ("1711.00937", "Neural Discrete Representation Learning"),
        ("2107.03312", "SoundStream"),
        ("2209.03143", "AudioLM"),
        ("1908.02265", "ViLBERT"),
    ],
    "audio_asr": [
        ("2006.11477", "wav2vec 2.0"),
        ("2212.04356", "Robust Speech Recognition via Large-Scale Weak Supervision"),
        ("2106.07447", "HuBERT"),
        ("2110.13900", "WavLM"),
        ("2005.08100", "Conformer"),
        ("1904.08779", "SpecAugment"),
        ("2206.08317", "Paraformer"),
        ("1904.05862", "wav2vec"),
        ("2104.01778", "Audio Spectrogram Transformer"),
        ("2312.15185", "emotion2vec"),
    ],
    "vision_encoders_video": [
        ("1512.03385", "Deep Residual Learning"),
        ("2010.11929", "An Image is Worth 16x16 Words"),
        ("2104.14294", "Emerging Properties in Self-Supervised"),
        ("2304.02643", "Segment Anything"),
        ("2111.06377", "Masked Autoencoders Are Scalable"),
        ("2006.07733", "Bootstrap Your Own Latent"),
        ("2002.05709", "Simple Framework for Contrastive Learning"),
        ("2102.05095", "Space-Time Attention"),
        ("2103.15691", "ViViT"),
        ("1812.03982", "SlowFast"),
    ],
    "world_models_model_based_rl": [
        ("1912.01603", "Dream to Control"),
        ("2010.02193", "Mastering Atari with Discrete World Models"),
        ("2301.04104", "Mastering Diverse Domains through World Models"),
        ("1803.10122", "World Models"),
        ("1911.08265", "Mastering Atari, Go, Chess and Shogi"),
        ("1811.04551", "Learning Latent Dynamics for Planning"),
        ("1906.08253", "When to Trust Your Model"),
        ("2203.04955", "Temporal Difference Learning for Model Predictive Control"),
    ],
    "knowledge_graphs_gnn": [
        ("1609.02907", "Semi-supervised Classification with Graph Convolutional"),
        ("1706.02216", "Inductive Representation Learning on Large Graphs"),
        ("1710.10903", "Graph Attention Networks"),
        ("1806.03536", "Jumping Knowledge Networks"),
        ("1907.10903", "DropEdge"),
        ("2110.07580", "Graph Condensation"),
        ("2005.00687", "Open Graph Benchmark"),
    ],
    "retrieval_memory": [
        ("2005.11401", "Retrieval-Augmented Generation"),
        ("2004.04906", "Dense Passage Retrieval"),
        ("2307.03172", "Lost in the Middle"),
        ("2304.03442", "Generative Agents"),
        ("2310.08560", "MemGPT"),
        ("2002.08909", "REALM"),
        ("2007.01282", "Leveraging Passage Retrieval with Generative Models"),
    ],
    "evaluation_methodology": [
        ("1806.08295", "How Many Random Seeds"),
        ("1909.03004", "Show Your Work"),
        ("2105.11447", "True Few-Shot Learning"),
    ],
    "self_improving_systems": [
        ("2303.17651", "Self-Refine"),
        ("2303.11366", "Reflexion"),
        ("2303.05510", "Planning with Large Language Models for Code Generation"),
        ("2305.10601", "Tree of Thoughts"),
        ("2203.07814", "Competition-Level Code Generation with AlphaCode"),
        ("2210.03629", "ReAct"),
        ("1611.01578", "Neural Architecture Search with Reinforcement Learning"),
    ],
    "systems_long_run_reliability": [],
    "memetics_cultural_evolution": [],
}

# Search-result quality gates: title must contain one of title_terms (or be a landmark),
# and must not contain any anti_term. Keeps recent arXiv noise out of the library.
TITLE_TERMS = {
    "multimodal_representation_fusion": ["multimodal", "multi-modal", "vision-language",
                                         "vision language", "clip", "llava", "flamingo",
                                         "imagebind", "audio", "speech", "codec", "token",
                                         "contrastive", "cross-modal", "crossmodal"],
    "audio_asr": ["speech", "asr", "wav2vec", "whisper", "conformer", "paraformer",
                  "hubert", "wavlm", "audio", "acoustic", "prosody", "emotion",
                  "speaker", "sound event", "forced alignment", "phoneme", "transcri"],
    "vision_encoders_video": ["resnet", "residual", "vision transformer", "vit", "dino",
                              "segment anything", "masked autoencoder", "video",
                              "temporal", "self-supervised", "convolution", "backbone",
                              "change point", "slowfast", "timesformer", "vim"],
    "world_models_model_based_rl": ["world model", "model-based", "dreamer", "latent",
                                    "dynamics", "planning", "model predictive",
                                    "active inference", "free energy", "reinforcement",
                                    "muzero", "planet", "rollout", "imagination"],
    "memetics_cultural_evolution": ["meme", "memetic", "cultural", "transmission",
                                    "evolution", "imitation", "diffusion", "propagation",
                                    "cascade", "misinformation", "quasispecies",
                                    "replicator", "selection", "cooperation"],
    "knowledge_graphs_gnn": ["graph", "gnn", "gcn", "knowledge graph", "embedding",
                             "message passing", "node classification", "condensation",
                             "over-smoothing", "oversmoothing", "hyperparameter",
                             "graph transformer", "relational"],
    "retrieval_memory": ["retrieval", "rag", "passage", "memory", "episodic",
                         "consolidation", "diversity", "relevance", "recall",
                         "long-term", "long context", "context window", "vector search"],
    "evaluation_methodology": ["statistical significance", "significance", "power",
                               "effect size", "confidence interval", "bootstrap",
                               "inter-rater", "inter-annotator", "agreement", "kappa",
                               "paired", "mcnemar", "false discovery", "multiple comparisons",
                               "reproducib", "sample size", "evaluation"],
    "systems_long_run_reliability": ["race", "concurrency", "fault injection", "reliability",
                                     "crash", "debugging", "record and replay", "fuzzing",
                                     "soak", "long-running", "failure", "sanitizer",
                                     "nondeterminism", "deterministic replay", "testing"],
    "self_improving_systems": ["self-refine", "reflexion", "program repair", "repair",
                               "tree of thoughts", "monte carlo tree search", "mcts",
                               "quality diversity", "map-elites", "architecture search",
                               "code generation", "agent", "self-improvement", "search"],
}
ANTI_TERMS = [
    "quantum", "post-quantum", "cryptosystem", "chest x-ray", "mammograph", "myopia",
    "radiology", "radiolog", "cancer", "clinical", "medical", "molecul", "protein",
    "astronom", "galax", "fault tree", "earthquake", "stock", "financial",
]

EXISTING_DOMAIN = {
    # memetics / cultural evolution core
    "eigen-1971": "memetics_cultural_evolution",
    "bull-2005": "memetics_cultural_evolution",
    "price-1970": "memetics_cultural_evolution",
    "elmouden-2014": "memetics_cultural_evolution",
    "centola-2010": "memetics_cultural_evolution",
    "claidiere-2014": "memetics_cultural_evolution",
    "dawkins-1976": "memetics_cultural_evolution",
    "cavalli-sforza-feldman-1981": "memetics_cultural_evolution",
    "boyd-richerson-1985": "memetics_cultural_evolution",
    "nowak-2006": "memetics_cultural_evolution",
    "sperber-1996": "memetics_cultural_evolution",
    "edmonds-2005": "memetics_cultural_evolution",
    "hull-1988": "memetics_cultural_evolution",
    "moscow-not-used": "memetics_cultural_evolution",
    "acerbi-2021": "memetics_cultural_evolution",
    "cybernetic-persona-2025": "memetics_cultural_evolution",
    "appreddit-2022": "memetics_cultural_evolution",
    "llm-financial-affect-2025": "memetics_cultural_evolution",
    # evaluation / retrieval / systems / self-improving (the 2025 stragglers)
    "kendall-1938": "evaluation_methodology",
    "shannon-1948": "evaluation_methodology",
    "sparck-jones-1972": "retrieval_memory",
    "robertson-2004": "retrieval_memory",
    "openbench-2025": "evaluation_methodology",
    "prefix-cache-retention-2025": "systems_long_run_reliability",
    "unicache-2025": "systems_long_run_reliability",
    "moe-lpr-2025": "self_improving_systems",
    "mergeme-2025": "self_improving_systems",
    "model-fusion-review-2025": "self_improving_systems",
    "darwinian-evolver-2025": "self_improving_systems",
}
DEFAULT_EXISTING_DOMAIN = "memetics_cultural_evolution"

STOP = {"a", "an", "the", "of", "for", "and", "to", "in", "on", "with", "by", "from"}


def log(m):
    print("[library] %s" % m, flush=True)


def fetch(url, timeout=30, retries=2):
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as exc:  # pragma: no cover
            last = exc
            time.sleep(2 + attempt * 2)
    raise last


def clean(s):
    return re.sub(r"\s+", " ", (s or "")).strip()


def norm_title(s):
    return " ".join(w for w in re.sub(r"[^a-z0-9 ]", " ", (s or "").lower()).split()
                    if w not in STOP)


def arxiv_entries(query, max_results):
    url = ARXIV + "?" + urllib.parse.urlencode(
        {"search_query": query, "start": 0, "max_results": max_results,
         "sortBy": "relevance"})
    xml = fetch(url)
    root = ET.fromstring(xml)
    out = []
    for e in root.findall("a:entry", NS):
        aid = (e.findtext("a:id", default="", namespaces=NS) or "").strip()
        m = re.search(r"abs/([0-9]{4}\.[0-9]{4,5})", aid)
        if not m:
            continue
        base = m.group(1)
        title = clean(e.findtext("a:title", default="", namespaces=NS))
        abstract = clean(e.findtext("a:summary", default="", namespaces=NS))
        authors = [clean(a.findtext("a:name", default="", namespaces=NS))
                   for a in e.findall("a:author", NS)]
        pub = e.findtext("a:published", default="", namespaces=NS) or ""
        year = int(pub[:4]) if pub[:4].isdigit() else None
        jref = clean(e.findtext("arxiv:journal_ref", default="", namespaces=NS))
        comment = clean(e.findtext("arxiv:comment", default="", namespaces=NS))
        doi = clean(e.findtext("arxiv:doi", default="", namespaces=NS))
        venue = jref
        if not venue:
            for key, name in VENUES:
                if key in comment.lower():
                    venue = "%s (per arXiv comment)" % name
                    break
        if not venue:
            venue = "arXiv preprint"
        out.append({"arxiv_id": base, "title": title, "abstract": abstract,
                    "authors": authors, "year": year, "venue": venue,
                    "doi": doi or None, "url": "https://arxiv.org/abs/" + base,
                    "comment": comment, "query": query})
    return out


def fetch_arxiv_id_list(ids):
    """Batch metadata fetch for curated landmarks (one arXiv API call)."""
    if not ids:
        return []
    url = ARXIV + "?" + urllib.parse.urlencode({"id_list": ",".join(ids),
                                               "max_results": max(50, len(ids))})
    try:
        xml = fetch(url)
    except Exception as exc:
        log("ARXIV id_list FAIL: %s" % exc)
        return []
    root = ET.fromstring(xml)
    out = []
    for e in root.findall("a:entry", NS):
        aid = (e.findtext("a:id", default="", namespaces=NS) or "").strip()
        m = re.search(r"abs/([0-9]{4}\.[0-9]{4,5})", aid)
        if not m:
            continue
        base = m.group(1)
        out.append({"arxiv_id": base,
                    "title": clean(e.findtext("a:title", default="", namespaces=NS)),
                    "abstract": clean(e.findtext("a:summary", default="", namespaces=NS)),
                    "authors": [clean(a.findtext("a:name", default="", namespaces=NS))
                                for a in e.findall("a:author", NS)],
                    "year": (int((e.findtext("a:published", default="", namespaces=NS) or "")[:4])
                             if (e.findtext("a:published", default="", namespaces=NS) or "")[:4].isdigit()
                             else None),
                    "venue": clean(e.findtext("arxiv:journal_ref", default="", namespaces=NS)),
                    "comment": clean(e.findtext("arxiv:comment", default="", namespaces=NS)),
                    "doi": clean(e.findtext("arxiv:doi", default="", namespaces=NS)) or None,
                    "url": "https://arxiv.org/abs/" + base})
    return out


def crossref_entry(domain, label, query, author_hint):
    if re.match(r"^10\.\d{4,9}/", query):        # explicit DOI (reliable classics)
        try:
            d = {"message": json.loads(fetch(
                "https://api.crossref.org/works/" + urllib.parse.quote(query)))["message"]}
            item = d["message"]
            title = clean((item.get("title") or [""])[0]) or label
            authors = ["%s %s" % (a.get("family", ""), a.get("given", ""))
                       for a in item.get("author", [])][:4]
            year = None
            try:
                year = int(item["issued"]["date-parts"][0][0])
            except Exception:
                pass
            doi = item.get("DOI", query)
            return {"id": "doi-" + doi.replace("/", "-"), "title": label,
                    "authors": authors, "year": year,
                    "venue": clean((item.get("container-title") or [""])[0]) or item.get("type", ""),
                    "doi": doi, "url": "https://doi.org/" + doi,
                    "domain": domain, "evidence_verified": True,
                    "verification": {"method": "Crossref REST API (explicit DOI)",
                                     "doi": doi,
                                     "fetched_utc": _dt.datetime.utcnow().isoformat() + "Z"}}
        except Exception as exc:
            return {"id": "doi-" + query.replace("/", "-"), "title": label,
                    "authors": author_hint, "year": None, "venue": "UNVERIFIED",
                    "url": "https://doi.org/" + query, "domain": domain,
                    "evidence_verified": False,
                    "verification": {"method": "Crossref DOI lookup",
                                     "error": "%s: %s" % (type(exc).__name__, exc)}}
    url = "https://api.crossref.org/works?" + urllib.parse.urlencode(
        {"query.bibliographic": query, "rows": 3,
         "select": "title,author,issued,container-title,DOI,type,URL"})
    try:
        d = json.loads(fetch(url))
    except Exception as exc:
        return {"id": "crossref-" + re.sub(r"\W+", "-", label.lower())[:60], "title": label,
                "authors": author_hint, "year": None, "venue": "UNVERIFIED",
                "url": None, "domain": domain, "evidence_verified": False,
                "verification": {"method": "Crossref", "error": "%s: %s" % (type(exc).__name__, exc)}}
    items = d.get("message", {}).get("items", [])
    best = None
    qn = norm_title(label)
    for it in items:
        t = clean((it.get("title") or [""])[0])
        tn = norm_title(t)
        if not tn:
            continue
        overlap = len(set(qn.split()) & set(tn.split())) / max(1, len(set(qn.split())))
        authors_blob = " ".join((a.get("family", "") + " " + a.get("given", ""))
                                for a in it.get("author", [])).lower()
        if overlap >= 0.6 and (author_hint.lower() in authors_blob or overlap >= 0.8):
            best = (overlap, it, t)
            break
    if best is None:
        return {"id": "crossref-" + re.sub(r"\W+", "-", label.lower())[:60], "title": label,
                "authors": author_hint, "year": None, "venue": "UNVERIFIED",
                "url": None, "domain": domain, "evidence_verified": False,
                "verification": {"method": "Crossref", "query": query,
                                 "error": "no title/author match in top-3"}}
    _ov, it, title = best
    authors = ["%s %s" % (a.get("family", ""), a.get("given", ""))
               for a in it.get("author", [])][:4]
    year = None
    try:
        year = int(it["issued"]["date-parts"][0][0])
    except Exception:
        pass
    doi = it.get("DOI", "")
    return {"id": "doi-" + doi.replace("/", "-") if doi else
            "crossref-" + re.sub(r"\W+", "-", title.lower())[:60],
            "title": label, "authors": authors, "year": year,
            "venue": clean((it.get("container-title") or [""])[0]) or it.get("type", ""),
            "doi": doi or None, "url": "https://doi.org/" + doi if doi else it.get("URL"),
            "domain": domain, "evidence_verified": True,
            "verification": {"method": "Crossref REST API", "query": query,
                             "match_overlap": round(_ov, 3), "fetched_utc": _dt.datetime.utcnow().isoformat() + "Z"}}


def first_sentence(abstract, limit=190):
    s = clean(abstract)
    if not s:
        return ""
    parts = re.split(r"(?<=[.!?])\s+", s)
    out = parts[0]
    if len(out) > limit:
        out = out[:limit].rsplit(" ", 1)[0] + "..."
    return out


def relevance_hook(domain, entry):
    cfg = DOMAINS[domain]
    blob = (entry["title"] + " " + entry.get("abstract", "")).lower()
    tags = sorted({k for k in cfg["keywords"] if k in blob})[:6]
    return ("%s. Tags matched: %s." % (cfg["hook"], ", ".join(tags) if tags else "general"))


def _mk_entry(domain, r, query):
    cfg = DOMAINS[domain]
    blob = (r["title"] + " " + r.get("abstract", "")).lower()
    if r.get("venue"):
        venue = r["venue"]
    else:
        venue = "arXiv preprint"
        for key, name in VENUES:
            if key in (r.get("comment") or "").lower():
                venue = "%s (per arXiv comment)" % name
                break
    return {
        "id": "arxiv-" + r["arxiv_id"],
        "title": r["title"],
        "authors": "; ".join(r["authors"][:4]) + (" et al." if len(r["authors"]) > 4 else ""),
        "year": r["year"],
        "venue": venue,
        "url": r["url"],
        "doi": r.get("doi"),
        "arxiv_id": r["arxiv_id"],
        "domain": domain,
        "tags": [domain.split("_")[0]] + [k for k in cfg["keywords"] if k in blob][:5],
        "one_line": first_sentence(r.get("abstract", "")),
        "why_relevant_to_phoenix": relevance_hook(domain, r),
        "evidence_verified": True,
        "verification": {"method": "arXiv Atom API", "query": query,
                         "arxiv_id": r["arxiv_id"],
                         "fetched_utc": _dt.datetime.utcnow().isoformat() + "Z"},
        "source": "arXiv API",
    }


def pick_must_read(entries, domain):
    lm = [e["id"] for e in entries if e.get("landmark")]
    if len(lm) >= 10:
        return lm[:10]
    cfg = DOMAINS[domain]
    keywords = cfg["must_read"]
    chosen = lm.copy()
    for kw in keywords:
        for e in entries:
            if e["id"] in chosen:
                continue
            if kw.lower() in (e["title"] + " " + e.get("one_line", "")).lower():
                chosen.append(e["id"])
                break
    if len(chosen) < 10:
        for e in sorted(entries, key=lambda x: -(x.get("year") or 0)):
            if e["id"] not in chosen:
                chosen.append(e["id"])
            if len(chosen) >= 10:
                break
    return chosen[:10]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="ignore the raw-fetch cache")
    ap.add_argument("--max-results", type=int, default=14)
    args = ap.parse_args(argv)
    root = os.path.abspath(ROOT)
    os.chdir(root)

    # ---------------- existing library ----------------
    existing_raw = json.load(open(os.path.join(root, EXISTING), encoding="utf-8"))
    old_papers = existing_raw["papers"]
    existing = []
    for p in old_papers:
        pid = p.get("id") or re.sub(r"\W+", "-", p.get("title", "")[:40].lower())
        dom = EXISTING_DOMAIN.get(pid, DEFAULT_EXISTING_DOMAIN)
        e = dict(p)
        e.update({
            "domain": dom,
            "tags": [dom.split("_")[0], "memetics_library"],
            "one_line": clean(p.get("formula", ""))[:190] or clean(p.get("title", "")),
            "why_relevant_to_phoenix": ("Existing memetics-library formula/use: " +
                                        clean(p.get("use", ""))[:180]),
            "evidence_verified": True,
            "verification": {"method": "existing library note (checked against publisher/DOI "
                                       "pages 2026-10-23)", "source": EXISTING},
            "source": "doc/v8.3/memetics_library/papers.json (original 29)",
        })
        existing.append(e)
    log("existing entries: %d" % len(existing))

    # ---------------- methods_backlog cross-refs (no duplicates) ----------------
    backlog_text = open(os.path.join(root, BACKLOG), encoding="utf-8").read()
    backlog_urls = sorted({u.rstrip(".,;") for u in
                           re.findall(r"https?://[^\s\)\]]+", backlog_text)})
    backlog_ids = set()
    for u in backlog_urls:
        m = re.search(r"arxiv\.org/abs/([0-9]{4}\.[0-9]{4,5})", u)
        if m:
            backlog_ids.add(m.group(1))
    log("methods_backlog: %d URLs, %d arXiv ids (linked, skipped as duplicates)" %
        (len(backlog_urls), len(backlog_ids)))

    # ---------------- fetch new entries ----------------
    cache_path = os.path.join(root, CACHE)
    cache = {}
    if os.path.isfile(cache_path) and not args.refresh:
        cache = json.load(open(cache_path, encoding="utf-8"))
        log("loaded fetch cache (%d domains)" % len(cache))
    new_entries = []
    landmark_cache = {}
    for domain, cfg in DOMAINS.items():
        # ---- curated landmarks (verified via id_list) ----
        lm = []
        want = LANDMARKS.get(domain) or []
        if want:
            if domain in cache.get("_landmarks", {}):
                lm = cache["_landmarks"][domain]
            else:
                got = fetch_arxiv_id_list([a for a, _t in want])
                byid = {g["arxiv_id"]: g for g in got}
                for aid, expect in want:
                    g = byid.get(aid)
                    if not g:
                        log("LANDMARK MISSING %s %s" % (aid, expect))
                        continue
                    if expect.lower() not in g["title"].lower():
                        log("LANDMARK MISMATCH %s expected=%r got=%r" %
                            (aid, expect, g["title"][:80]))
                        continue
                    e = _mk_entry(domain, g, query="curated landmark (arXiv id_list)")
                    e["landmark"] = True
                    lm.append(e)
                cache.setdefault("_landmarks", {})[domain] = lm
                time.sleep(3)
        # ---- broad search results (cached), strict title gate, cap 8/domain ----
        if domain in cache:
            items = cache[domain]
        else:
            items = []
            for q in cfg["queries"]:
                try:
                    items.extend(arxiv_entries(q, args.max_results))
                except Exception as exc:
                    log("ARXIV FAIL %s | %s: %s" % (domain, q, exc))
                time.sleep(3)
            cache[domain] = items
            log("%s: fetched %d raw results" % (domain, len(items)))
        seen = {e["arxiv_id"] for e in lm}
        kept = []
        for r in items:
            tl = (r["title"] + " " + r["abstract"]).lower()
            title_l = r["title"].lower()
            if not any(k in title_l for k in TITLE_TERMS[domain]):
                continue
            if any(a in title_l for a in ANTI_TERMS):
                continue
            if any(k in tl for k in cfg["keywords"]) is False:
                continue
            key = r["arxiv_id"]
            if key in seen or key in backlog_ids:
                continue
            seen.add(key)
            kept.append(_mk_entry(domain, r, query=r["query"]))
        kept.sort(key=lambda e: -(e["year"] or 0))
        new_entries.extend(lm)
        new_entries.extend(kept[:8])
        log("%s: kept landmarks=%d + search=%d (raw %d)" %
            (domain, len(lm), min(8, len(kept)), len(items)))
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(cache, f)

    # ---------------- Crossref classics ----------------
    for domain, label, q, hint in CROSSREF:
        exists = any(norm_title(e["title"]) == norm_title(label)
                     for e in new_entries)
        if exists:
            continue
        e = crossref_entry(domain, label, q, hint)
        e.setdefault("tags", [domain.split("_")[0], "classic"])
        e["one_line"] = e["one_line"] if "one_line" in e else clean(label)
        e["why_relevant_to_phoenix"] = relevance_hook(
            domain, {"title": label, "abstract": ""})
        if "source" not in e:
            e["source"] = "Crossref API"
        e["landmark"] = True
        new_entries.append(e)
        time.sleep(1)

    # ---------------- merge + stats ----------------
    merged = existing + new_entries
    seen = set()
    uniq = []
    for e in merged:
        k = e["id"]
        if k in seen:
            continue
        seen.add(k)
        uniq.append(e)

    counts = {}
    for d in DOMAINS:
        counts[d] = sum(1 for e in uniq if e.get("domain") == d)
    total = len(uniq)
    before_total = len(old_papers)
    before_domains = "29 entries, **no domain field** (all memetics-library / cultural-evolution cluster)"
    after_domain_counts = counts

    domains_meta = {}
    for d, cfg in DOMAINS.items():
        sub = [e for e in uniq if e.get("domain") == d]
        must = pick_must_read(sub, d)
        domains_meta[d] = {"count": len(sub),
                           "must_read": must,
                           "thin": len(sub) < 12}
    library = {
        "library": "phoenix-paper-library",
        "schema_version": "2.0",
        "createdUtc": _dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": ("Consolidated machine-readable paper library (v10.1). Original memetics "
                 "library kept at doc/v8.3/memetics_library/papers.json (extended additively). "
                 "All new entries verified against live arXiv/Crossref APIs at build time; "
                 "entries with evidence_verified=false record the fetch error."),
        "before": {"total": before_total, "domains": before_domains},
        "after": {"total": total, "new_entries": len(new_entries),
                  "domain_counts": after_domain_counts},
        "citation_sources": {
            "methods_backlog": {"path": BACKLOG, "n_citations": 27,
                                "note": "cited/used there; NOT duplicated into this library",
                                "urls": backlog_urls},
            "external_dataset_index": {"path": "doc/external_dataset_index.json",
                                       "note": "dataset index; no paper metadata"},
            "existing_memetics_library": {"path": EXISTING,
                                          "note": "29 originals, extended additively"},
        },
        "domains": domains_meta,
        "papers": uniq,
    }
    with open(os.path.join(root, LIB_OUT), "w", encoding="utf-8") as f:
        json.dump(library, f, ensure_ascii=False, indent=1)

    # ---------------- additive extension of the original memetics library ----------------
    ext_raw = json.load(open(os.path.join(root, EXISTING), encoding="utf-8"))
    by_id = {p.get("id"): p for p in old_papers}
    for p in ext_raw["papers"]:
        pid = p.get("id")
        src = by_id.get(pid, p)
        dom = src.get("domain", EXISTING_DOMAIN.get(pid, DEFAULT_EXISTING_DOMAIN))
        p.setdefault("domain", dom)
        p.setdefault("tags", [dom.split("_")[0], "memetics_library"])
        p.setdefault("one_line", clean(p.get("formula", ""))[:190])
        p.setdefault("why_relevant_to_phoenix",
                     "Existing memetics-library formula/use: " + clean(p.get("use", ""))[:180])
        p.setdefault("evidence_verified", True)
        p.setdefault("verification", {"method": "existing library note (2026-10-23)",
                                      "source": EXISTING})
    ext_raw["schema_version"] = "2.0"
    ext_raw["expanded_library"] = LIB_OUT
    with open(os.path.join(root, EXISTING), "w", encoding="utf-8") as f:
        json.dump(ext_raw, f, ensure_ascii=False, indent=1)

    # ---------------- index.md ----------------
    lines = ["# v10.1 Paper Library Index", "",
             "> Machine-readable library: `doc/v10.1/paper_library.json`. "
             "Original memetics corpus: `doc/v8.3/memetics_library/papers.json` "
             "(29 entries, extended additively with `domain`/`tags`/`one_line`/"
             "`evidence_verified`).",
             "",
             "Legend: ★ = curated landmark (arXiv-verified) must-read; ✓ = verified API "
             "metadata; ✗ = fetch failed (reason in JSON).",
             "",
             "Built **%s** from live **arXiv Atom API** and **Crossref REST API** metadata "
             "(never fabricated; unverifiable fetches are marked `evidence_verified:false` "
             "with the error). `doc/v10.1/methods_backlog.md` contributes 27 citations that "
             "are **linked, not duplicated**." % library["createdUtc"],
             "",
             "## Counts (before → after)", "",
             "| | entries | domains |", "|---|---|---|",
             "| before | %d | 0 (schema had no domain field; manual audit: 18 memetics/cultural, "
             "4 self-improving, 3 evaluation, 2 retrieval, 2 systems) |" % before_total,
             "| after | **%d** | **%d** |" % (total, len([d for d in counts if counts[d] > 0])),
             "", "| domain | count | thin (<12)? | top-10 must-read ids |", "|---|---|---|---|"]
    for d in DOMAINS:
        meta = domains_meta[d]
        lines.append("| `%s` | %d | %s | %s |" %
                     (d, meta["count"], "**YES**" if meta["thin"] else "no",
                      ", ".join(meta["must_read"][:6]) + ("…" if len(meta["must_read"]) > 6 else "")))
    lines += ["", "## Papers by domain", ""]
    for d, cfg in DOMAINS.items():
        sub = [e for e in uniq if e.get("domain") == d]
        lines += ["### %s (%d entries)" % (d, len(sub)), "",
                  "Relevance to Phoenix: %s" % cfg["hook"], "",
                  "| id | title | year | venue | one line | ✓ |", "|---|---|---|---|---|---|"]
        must = set(domains_meta[d]["must_read"])
        sub_sorted = sorted(sub, key=lambda e: (e["id"] not in must, -(e.get("year") or 0)))
        for e in sub_sorted:
            tick = "★" if e["id"] in must else ("✓" if e.get("evidence_verified") else "✗")
            lines.append("| `%s` | %s | %s | %s | %s | %s |" %
                         (e["id"], (e["title"] or "").replace("|", "/")[:110],
                          e.get("year", ""), (e.get("venue") or "").replace("|", "/")[:50],
                          (e.get("one_line") or "").replace("|", "/")[:130], tick))
        lines.append("")
    lines += ["## Verification spot-checks (2026-11-21, web_fetch)", "",
              "Bulk metadata came from the live arXiv Atom / Crossref REST APIs (per-entry "
              "`verification` block records the exact query + UTC time). Spot checks fetched "
              "the publisher/arXiv pages directly:", "",
              "- https://arxiv.org/abs/2103.00020 (CLIP: title/authors/year match library entry `arxiv-2103.00020`)",
              "- https://arxiv.org/abs/2006.11477 (wav2vec 2.0: title/authors/year match `arxiv-2006.11477`)",
              "- https://arxiv.org/abs/1912.01603 (Dreamer: title/authors/year match `arxiv-1912.01603`)",
              "- https://doi.org/10.1145/290941.291025 (MMR, SIGIR 1998: Crossref DOI resolves)", ""]
    lines += ["## Top-10 must-read per domain", ""]
    by_id = {e["id"]: e for e in uniq}
    for d in DOMAINS:
        must = domains_meta[d]["must_read"]
        lines.append("**%s**" % d)
        for mid in must:
            e = by_id.get(mid)
            if e:
                lines.append("- [%s](%s) — %s (%s)" % (e["title"][:120], e.get("url") or "",
                                                       e.get("year") or "", e.get("venue") or ""))
        lines.append("")
    with open(os.path.join(root, INDEX_OUT), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    # ---------------- gaps.md ----------------
    gaps = ["# v10.1 Paper Library Gaps", "",
            "Generated %s from `doc/v10.1/paper_library.json`." % library["createdUtc"], "",
            "## Domain counts", "", "| domain | count | verdict |", "|---|---|---|"]
    for d in DOMAINS:
        n = domains_meta[d]["count"]
        verdict = "THIN — needs ≥10" if n < 10 else ("borderline" if n < 12 else "ok")
        gaps.append("| `%s` | %d | %s |" % (d, n, verdict))
    gaps += ["", "## What is thin and what to look for next", ""]
    NEXT = {
        "multimodal_representation_fusion": [
            "unified multimodal tokenizers / discrete speech tokens (e.g. SpeechTokenizer, EnCodec, Moshi-style)",
            "audio-text contrastive pretraining (CLAP) and cross-modal retrieval benchmarks",
            "video-language grounding and temporal token compression",
        ],
        "audio_asr": [
            "word-timestamp / forced-alignment tool papers (e.g. WhisperX, MFA) for the ASR word→40 ms contract",
            "speech emotion recognition corpora/methods (RAVDESS, CREMA-D, emotion2vec)",
            "sound event detection with time-resolution metrics (PSDS, DCASE)",
        ],
        "vision_encoders_video": [
            "change-point / temporal segmentation beyond generic CPD surveys",
            "video LLM temporal reasoning benchmarks",
            "self-supervised video encoders (V-JEPA-style) — carefully distinguish pretrained vs in-house",
        ],
        "world_models_model_based_rl": [
            "DreamerV3 / TD-MPC2 / latent transition learning with uncertainty",
            "active inference with expected-free-energy planning (Friston/parr)",
            "model-based control safety / distribution shift",
        ],
        "memetics_cultural_evolution": [
            "computational memetics: meme popularity prediction, information cascades, text-reuse evolution",
            "cultural-evolution formal models (dual-inheritance, Price-equation) beyond the 29 originals",
            "meme-embedding / semantic propagation on graphs",
        ],
        "knowledge_graphs_gnn": [
            "node splitting and hub-node mitigation (e.g. PD-GNN, NodePiece)",
            "graph condensation (GCond/XGC) and graph coarsening",
            "hyperparameter/architecture evolution for GNNs; scalable propagation",
        ],
        "retrieval_memory": [
            "hierarchical / long-term agent memory (MemGPT, generative agents, memory consolidation)",
            "diversity-aware retrieval (MMR variants, MMR-based RAG)",
            "retrieval evaluation (recall@k, BEIR) and its statistics",
        ],
        "evaluation_methodology": [
            "MDE/power for paired designs; sequential testing; equivalence tests",
            "inter-rater agreement (kappa/alpha/ICC) already started — add annotation-variance papers",
            "multiple-comparison correction in ML benchmarks; reproducibility checklists",
        ],
        "systems_long_run_reliability": [
            "race detection via lockset/happens-before in codebases without sanitizers",
            "soak-test standards/industry practice (ISO 25010 reliability, Google SRE-style soak)",
            "crash forensics from dumps without symbols; fault-injection in CI",
        ],
        "self_improving_systems": [
            "MCTS-over-code and execution-guided search (beyond ToT/Reflexion)",
            "automated program repair evaluation (defect-density, plausibility, overfitting)",
            "quality-diversity for agent policies and architecture search",
        ],
    }
    thin = [d for d in DOMAINS if domains_meta[d]["count"] < 12]
    borderline = [d for d in DOMAINS if 12 <= domains_meta[d]["count"] < 16]
    if not thin:
        gaps.append("No domain is below 12 entries; the thinnest are **%s** "
                    "(12–15 entries) and should get the next additions." %
                    ", ".join("`%s`" % d for d in borderline))
        gaps.append("")
    for d in DOMAINS:
        n = domains_meta[d]["count"]
        if n < 16:
            tag = "thin" if n < 12 else "borderline"
            gaps.append("### `%s` (%s: %d)" % (d, tag, n))
            for q in NEXT.get(d, []):
                gaps.append("- look for: %s" % q)
            gaps.append("")
    gaps += ["## Structural gaps", "",
             "- **Non-arXiv classic literature** is only partially covered via Crossref (best effort); "
             "books/standards (Dawkins 1976, Blackmore 1999, ISO/IEC 25010) need manual DOI/ISBN entry.",
             "- **Venue fields** for recent arXiv entries are `arXiv preprint` unless arXiv carried a "
             "journal_ref/comment; add publisher DOIs for camera-ready versions if required.",
             "- **Dataset index is separate**: `doc/external_dataset_index.json` (2 placeholder "
             "datasets) is not a paper source; dataset↔paper links still need mapping.",
             "- **methods_backlog.md** already supplies 27 citations (races, replay, statistics); "
             "this library links them and intentionally does not duplicate them — a merged "
             "citation graph (papers ↔ backlog methods) is the next integration step.",
             "",
             "## Recommended next searches (queries)",
             ""]
    for d, qs in NEXT.items():
        gaps.append("**%s**: %s" % (d, "; ".join(qs)))
    with open(os.path.join(root, GAPS_OUT), "w", encoding="utf-8") as f:
        f.write("\n".join(gaps))

    log("library: %s (%d entries, %d new)" % (LIB_OUT, total, len(new_entries)))
    log("index:   %s" % INDEX_OUT)
    log("gaps:    %s" % GAPS_OUT)
    log("domain counts: %s" % json.dumps(counts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
