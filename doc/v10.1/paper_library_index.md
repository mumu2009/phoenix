# v10.1 Paper Library Index

> Machine-readable library: `doc/v10.1/paper_library.json`. Original memetics corpus: `doc/v8.3/memetics_library/papers.json` (29 entries, extended additively with `domain`/`tags`/`one_line`/`evidence_verified`).

Legend: ★ = curated landmark (arXiv-verified) must-read; ✓ = verified API metadata; ✗ = fetch failed (reason in JSON).

Built **2026-11-21T10:38:21Z** from live **arXiv Atom API** and **Crossref REST API** metadata (never fabricated; unverifiable fetches are marked `evidence_verified:false` with the error). `doc/v10.1/methods_backlog.md` contributes 27 citations that are **linked, not duplicated**.

## Counts (before → after)

| | entries | domains |
|---|---|---|
| before | 29 | 0 (schema had no domain field; manual audit: 18 memetics/cultural, 4 self-improving, 3 evaluation, 2 retrieval, 2 systems) |
| after | **182** | **10** |

| domain | count | thin (<12)? | top-10 must-read ids |
|---|---|---|---|
| `multimodal_representation_fusion` | 18 | no | arxiv-2103.00020, arxiv-2304.08485, arxiv-2204.14198, arxiv-2305.05665, arxiv-2301.12597, arxiv-2201.12086… |
| `audio_asr` | 18 | no | arxiv-2006.11477, arxiv-2212.04356, arxiv-2106.07447, arxiv-2110.13900, arxiv-2005.08100, arxiv-1904.08779… |
| `vision_encoders_video` | 18 | no | arxiv-1512.03385, arxiv-2010.11929, arxiv-2104.14294, arxiv-2304.02643, arxiv-2111.06377, arxiv-2006.07733… |
| `world_models_model_based_rl` | 16 | no | arxiv-1912.01603, arxiv-2010.02193, arxiv-2301.04104, arxiv-1803.10122, arxiv-1911.08265, arxiv-1811.04551… |
| `memetics_cultural_evolution` | 28 | no | doi-10.7551-mitpress-9429.001.0001, doi-10.1093-acprof:oso-9780192632449.001.0001, edmonds-2005, claidiere-2014, elmouden-2014, moscow-not-used… |
| `knowledge_graphs_gnn` | 15 | no | arxiv-1609.02907, arxiv-1706.02216, arxiv-1710.10903, arxiv-1806.03536, arxiv-1907.10903, arxiv-2110.07580… |
| `retrieval_memory` | 18 | no | arxiv-2005.11401, arxiv-2004.04906, arxiv-2307.03172, arxiv-2304.03442, arxiv-2310.08560, arxiv-2002.08909… |
| `evaluation_methodology` | 20 | no | arxiv-1806.08295, arxiv-1909.03004, arxiv-2105.11447, doi-10.1177-001316446002000104, doi-10.1007-bf01908075, doi-10.1037-0033-2909.112.1.155… |
| `systems_long_run_reliability` | 12 | no | doi-10.1109-2.585157, doi-10.1109-tse.1985.232179, arxiv-2506.20127, arxiv-2609.13566, arxiv-2602.02614, arxiv-2512.05555… |
| `self_improving_systems` | 19 | no | arxiv-2303.17651, arxiv-2303.11366, arxiv-2303.05510, arxiv-2305.10601, arxiv-2203.07814, arxiv-2210.03629… |

## Papers by domain

### multimodal_representation_fusion (18 entries)

Relevance to Phoenix: multimodal representation/fusion and tokenizer-like adapters for the image/audio/signal-matrix joins in the IO and world-model path

| id | title | year | venue | one line | ✓ |
|---|---|---|---|---|---|
| `arxiv-2304.08485` | Visual Instruction Tuning | 2023 | NeurIPS (per arXiv comment) | Instruction tuning large language models (LLMs) using machine-generated instruction-following data has improved zero-shot capabili | ★ |
| `arxiv-2305.05665` | ImageBind: One Embedding Space To Bind Them All | 2023 | CVPR (per arXiv comment) | We present ImageBind, an approach to learn a joint embedding across six different modalities - images, text, audio, depth, thermal | ★ |
| `arxiv-2301.12597` | BLIP-2: Bootstrapping Language-Image Pre-training with Frozen Image Encoders and Large Language Models | 2023 | arXiv preprint | The cost of vision-and-language pre-training has become increasingly prohibitive due to end-to-end training of large-scale models. | ★ |
| `arxiv-2204.14198` | Flamingo: a Visual Language Model for Few-Shot Learning | 2022 | NeurIPS (per arXiv comment) | Building models that can be rapidly adapted to novel tasks using only a handful of annotated examples is an open challenge for mul | ★ |
| `arxiv-2201.12086` | BLIP: Bootstrapping Language-Image Pre-training for Unified Vision-Language Understanding and Generation | 2022 | arXiv preprint | Vision-Language Pre-training (VLP) has advanced the performance for many vision-language tasks. | ★ |
| `arxiv-2209.03143` | AudioLM: a Language Modeling Approach to Audio Generation | 2022 | arXiv preprint | We introduce AudioLM, a framework for high-quality audio generation with long-term consistency. | ★ |
| `arxiv-2103.00020` | Learning Transferable Visual Models From Natural Language Supervision | 2021 | arXiv preprint | State-of-the-art computer vision systems are trained to predict a fixed set of predetermined object categories. | ★ |
| `arxiv-2107.03312` | SoundStream: An End-to-End Neural Audio Codec | 2021 | arXiv preprint | We present SoundStream, a novel neural audio codec that can efficiently compress speech, music and general audio at bitrates norma | ★ |
| `arxiv-1908.02265` | ViLBERT: Pretraining Task-Agnostic Visiolinguistic Representations for Vision-and-Language Tasks | 2019 | arXiv preprint | We present ViLBERT (short for Vision-and-Language BERT), a model for learning task-agnostic joint representations of image content | ★ |
| `arxiv-1711.00937` | Neural Discrete Representation Learning | 2017 | arXiv preprint | Learning useful representations without supervision remains a key challenge in machine learning. | ★ |
| `arxiv-2603.19195` | How Auditory Knowledge in LLM Backbones Shapes Audio Language Models: A Holistic Evaluation | 2026 | arXiv preprint | Large language models (LLMs) have been widely used as knowledge backbones of Large Audio Language Models (LALMs), yet how much aud | ✓ |
| `arxiv-2611.04480` | ReListen: Training-Free Evidence Localization in Hour-Long Audio with Frozen Audio Language Models | 2026 | arXiv preprint | Audio language models are meant to answer questions from the audio itself, but an hour-long recording rarely fits in their context | ✓ |
| `arxiv-2607.16967` | An Audio Language Model-Based Voice Concept Bottleneck Framework for Interpretable Health Assessment | 2026 | arXiv preprint | Interpretability is critical in clinical decision support. | ✓ |
| `arxiv-2610.31083` | MQAScore: Fine-Grained Text-Music Alignment Evaluation via Large Audio Language Model | 2026 | ICASSP (per arXiv comment) | Text-to-music alignment is commonly evaluated by the global similarity between text and audio embeddings, which collapses all desc | ✓ |
| `arxiv-2610.33036` | A Benchmark for Controllable Speaking-Style Captioning in Audio-Language Models | 2026 | ACL (per arXiv comment) | Speaking-style captioning (SSC) aims to generate natural language descriptions of how speech is delivered, capturing paralinguisti | ✓ |
| `arxiv-2609.23507` | Detecting Phone-Induced Pedestrian Distraction via a Multimodal Fusion Transformer | 2026 | arXiv preprint | The increasing reliance on mobile phones has made phone-induced pedestrian distraction increasingly prevalent. | ✓ |
| `arxiv-2608.25157` | What Do Audio-Visual Synchronization Metrics Actually Measure? | 2026 | ECCV (per arXiv comment) | Automatic AV-sync metrics are widely used to rank and train audio-visual generators, but they are rarely audited as measurement in | ✓ |
| `arxiv-2511.15411` | D4C: Data-Free Quantization for Contrastive Language-Image Pre-training Models | 2025 | CVPR (per arXiv comment) | Data-Free Quantization (DFQ) offers a practical solution for model compression without requiring access to real data, making it pa | ✓ |

### audio_asr (18 entries)

Relevance to Phoenix: the external ASR black box (words out) and our audio decomposers (prosody/emotion/environment/speaker) for the corrected audio chain

| id | title | year | venue | one line | ✓ |
|---|---|---|---|---|---|
| `arxiv-2312.15185` | emotion2vec: Self-Supervised Pre-Training for Speech Emotion Representation | 2023 | arXiv preprint | We propose emotion2vec, a universal speech emotion representation model. | ★ |
| `arxiv-2212.04356` | Robust Speech Recognition via Large-Scale Weak Supervision | 2022 | arXiv preprint | We study the capabilities of speech processing systems trained simply to predict large amounts of transcripts of audio on the inte | ★ |
| `arxiv-2206.08317` | Paraformer: Fast and Accurate Parallel Transformer for Non-autoregressive End-to-End Speech Recognition | 2022 | Interspeech (per arXiv comment) | Transformers have recently dominated the ASR field. | ★ |
| `arxiv-2106.07447` | HuBERT: Self-Supervised Speech Representation Learning by Masked Prediction of Hidden Units | 2021 | arXiv preprint | Self-supervised approaches for speech representation learning are challenged by three unique problems: (1) there are multiple soun | ★ |
| `arxiv-2110.13900` | WavLM: Large-Scale Self-Supervised Pre-Training for Full Stack Speech Processing | 2021 | arXiv preprint | Self-supervised learning (SSL) achieves great success in speech recognition, while limited exploration has been attempted for othe | ★ |
| `arxiv-2104.01778` | AST: Audio Spectrogram Transformer | 2021 | Interspeech (per arXiv comment) | In the past decade, convolutional neural networks (CNNs) have been widely adopted as the main building block for end-to-end audio  | ★ |
| `arxiv-2006.11477` | wav2vec 2.0: A Framework for Self-Supervised Learning of Speech Representations | 2020 | arXiv preprint | We show for the first time that learning powerful representations from speech audio alone followed by fine-tuning on transcribed s | ★ |
| `arxiv-2005.08100` | Conformer: Convolution-augmented Transformer for Speech Recognition | 2020 | Interspeech (per arXiv comment) | Recently Transformer and Convolution neural network (CNN) based models have shown promising results in Automatic Speech Recognitio | ★ |
| `arxiv-1904.08779` | SpecAugment: A Simple Data Augmentation Method for Automatic Speech Recognition | 2019 | Proc. Interspeech 2019, 2613-2617 | We present SpecAugment, a simple data augmentation method for speech recognition. | ★ |
| `arxiv-1904.05862` | wav2vec: Unsupervised Pre-training for Speech Recognition | 2019 | arXiv preprint | We explore unsupervised pre-training for speech recognition by learning representations of raw audio. | ★ |
| `arxiv-2606.28732` | CTC-Seeded Token Edit Refinement for Non-Autoregressive Speech Recognition | 2026 | arXiv preprint | Non-autoregressive automatic speech recognition (ASR) enables parallel decoding, but many refinement-based methods begin from rand | ✓ |
| `arxiv-2605.03934` | Towards Open World Sound Event Detection | 2026 | Signal Processing, Article 110707, 2026 | Sound Event Detection (SED) plays a vital role in audio understanding, with applications in surveillance, smart cities, healthcare | ✓ |
| `arxiv-2604.07467` | Lexical Tone is Hard to Quantize: Probing Discrete Speech Units in Mandarin and Yorùbá | 2026 | Proc. Speech Prosody 2026, 38-42 | Discrete speech units (DSUs) are derived by quantising representations from models trained using self-supervised learning (SSL). | ✓ |
| `arxiv-2602.21464` | iMiGUE-Speech: A Spontaneous Speech Dataset for Affective Analysis | 2026 | arXiv preprint | This work presents iMiGUE-Speech, an extension of the iMiGUE dataset that provides a spontaneous affective corpus for studying emo | ✓ |
| `arxiv-2607.25581` | Evaluation of forced alignment of code-mixed speech: the case of Hindi-English | 2026 | arXiv preprint | Code-mixed speech poses unique challenges to forced alignment: expanded inventories, orthographic errors, and speaker variation. | ✓ |
| `arxiv-2608.28508` | Phoneme- and Word-Level Metrics Using Self-Supervised Speech Representations for Forced Alignment Evaluation | 2026 | EMNLP (per arXiv comment) | Forced alignment evaluation typically requires manually annotated timestamps, limiting large-scale and multilingual analysis. | ✓ |
| `arxiv-2610.22583` | Noise-Robust Forced Alignment for Spontaneous Speech | 2026 | arXiv preprint | We show that forced aligners degrade on spontaneous, noisy real-world speech, and that fillers, laughter, and disfluencies corrupt | ✓ |
| `arxiv-2601.18220` | LLM-ForcedAligner: A Non-Autoregressive and Accurate LLM-Based Forced Aligner for Multilingual and Long-Form S | 2026 | arXiv preprint | Forced alignment (FA) predicts start and end timestamps for words or characters in speech, but existing methods are language-speci | ✓ |

### vision_encoders_video (18 entries)

Relevance to Phoenix: vision encoders/adapters and video/segment understanding feeding the 576x4096 image/video signal matrices

| id | title | year | venue | one line | ✓ |
|---|---|---|---|---|---|
| `arxiv-2304.02643` | Segment Anything | 2023 | arXiv preprint | We introduce the Segment Anything (SA) project: a new task, model, and dataset for image segmentation. | ★ |
| `arxiv-2104.14294` | Emerging Properties in Self-Supervised Vision Transformers | 2021 | arXiv preprint | In this paper, we question if self-supervised learning provides new properties to Vision Transformer (ViT) that stand out compared | ★ |
| `arxiv-2111.06377` | Masked Autoencoders Are Scalable Vision Learners | 2021 | arXiv preprint | This paper shows that masked autoencoders (MAE) are scalable self-supervised learners for computer vision. | ★ |
| `arxiv-2102.05095` | Is Space-Time Attention All You Need for Video Understanding? | 2021 | ICML (per arXiv comment) | We present a convolution-free approach to video classification built exclusively on self-attention over space and time. | ★ |
| `arxiv-2103.15691` | ViViT: A Video Vision Transformer | 2021 | ICCV (per arXiv comment) | We present pure-transformer based models for video classification, drawing upon the recent success of such models in image classif | ★ |
| `arxiv-2010.11929` | An Image is Worth 16x16 Words: Transformers for Image Recognition at Scale | 2020 | ICLR (per arXiv comment) | While the Transformer architecture has become the de-facto standard for natural language processing tasks, its applications to com | ★ |
| `arxiv-2006.07733` | Bootstrap your own latent: A new approach to self-supervised Learning | 2020 | arXiv preprint | We introduce Bootstrap Your Own Latent (BYOL), a new approach to self-supervised image representation learning. | ★ |
| `arxiv-2002.05709` | A Simple Framework for Contrastive Learning of Visual Representations | 2020 | ICML (per arXiv comment) | This paper presents SimCLR: a simple framework for contrastive learning of visual representations. | ★ |
| `arxiv-1812.03982` | SlowFast Networks for Video Recognition | 2018 | arXiv preprint | We present SlowFast networks for video recognition. | ★ |
| `arxiv-1512.03385` | Deep Residual Learning for Image Recognition | 2015 | arXiv preprint | Deeper neural networks are more difficult to train. | ★ |
| `arxiv-2603.17840` | Video Understanding: From Geometry and Semantics to Unified Models | 2026 | Machine Intelligence Research 2026 | Video understanding aims to enable models to perceive, reason about, and interact with the dynamic visual world. | ✓ |
| `arxiv-2607.17625` | Brain-Aligned Multi-Stream Video Transformers with Sparse Self-Selection | 2026 | arXiv preprint | Modern video transformers typically ignore principles from primate vision and are rarely evaluated against neural data, limiting t | ✓ |
| `arxiv-2509.24732` | Who invented deep residual learning? | 2025 | arXiv preprint | Modern AI is based on deep artificial neural networks (NNs). | ✓ |
| `arxiv-2510.06273` | Vision Transformer for Transient Noise Classification | 2025 | Acta Astronomica Vol. 74 (2024), No. 3 pp. 231-238 | Transient noise (glitches) in LIGO data hinders the detection of gravitational waves (GW). | ✓ |
| `arxiv-2511.16719` | SAM 3: Segment Anything with Concepts | 2025 | arXiv preprint | We present Segment Anything Model (SAM) 3, a unified model that detects, segments, and tracks objects in images and videos based o | ✓ |
| `arxiv-2507.09984` | Latent Diffusion Models with Masked AutoEncoders | 2025 | arXiv preprint | In spite of the remarkable potential of Latent Diffusion Models (LDMs) in image generation, the desired properties and optimal des | ✓ |
| `arxiv-2512.13684` | Recurrent Video Masked Autoencoders | 2025 | arXiv preprint | We present Recurrent Video Masked-Autoencoders (RVM): a novel approach to video representation learning that leverages recurrent c | ✓ |
| `arxiv-2501.03229` | Gaussian Masked Autoencoders | 2025 | arXiv preprint | This paper explores Masked Autoencoders (MAE) with Gaussian Splatting. | ✓ |

### world_models_model_based_rl (16 entries)

Relevance to Phoenix: world models / latent transition / MPC / active inference for the world-model module and AGI planner

| id | title | year | venue | one line | ✓ |
|---|---|---|---|---|---|
| `arxiv-2610.13164` | Grounded-Dreamer: Robot Learning from World Model Synthetic Data with Physical Grounding | 2026 | arXiv preprint | Scaling robot manipulation policies requires large amounts of diverse, action-labeled data, yet collecting such data in the real w | ★ |
| `arxiv-2603.07083` | Dreamer-CDP: Improving Reconstruction-free World Models Via Continuous Deterministic Representation Prediction | 2026 | arXiv preprint | Model-based reinforcement learning (MBRL) agents operating in high-dimensional observation spaces, such as Dreamer, rely on learni | ★ |
| `arxiv-2301.04104` | Mastering Diverse Domains through World Models | 2023 | arXiv preprint | Developing a general algorithm that learns to solve tasks across a wide range of applications has been a fundamental challenge in  | ★ |
| `arxiv-2203.04955` | Temporal Difference Learning for Model Predictive Control | 2022 | arXiv preprint | Data-driven model predictive control has two key advantages over model-free methods: a potential for improved sample efficiency th | ★ |
| `arxiv-2010.02193` | Mastering Atari with Discrete World Models | 2020 | ICLR (per arXiv comment) | Intelligent agents need to generalize from past experience to achieve goals in complex environments. | ★ |
| `arxiv-1912.01603` | Dream to Control: Learning Behaviors by Latent Imagination | 2019 | arXiv preprint | Learned world models summarize an agent's experience to facilitate learning complex behaviors. | ★ |
| `arxiv-1911.08265` | Mastering Atari, Go, Chess and Shogi by Planning with a Learned Model | 2019 | arXiv preprint | Constructing agents with planning capabilities has long been one of the main challenges in the pursuit of artificial intelligence. | ★ |
| `arxiv-1906.08253` | When to Trust Your Model: Model-Based Policy Optimization | 2019 | NeurIPS (per arXiv comment) | Designing effective model-based reinforcement learning algorithms is difficult because the ease of data generation must be weighed | ★ |
| `arxiv-1803.10122` | World Models | 2018 | arXiv preprint | We explore building generative neural network models of popular reinforcement learning environments. | ★ |
| `arxiv-1811.04551` | Learning Latent Dynamics for Planning from Pixels | 2018 | arXiv preprint | Planning has been very successful for control tasks with known environment dynamics. | ★ |
| `arxiv-2607.19719` | Koopman Dreamer: Spectrally Constrained Latent Dynamics for Stable World-Model Imagination | 2026 | arXiv preprint | Latent world models improve sample efficiency in continuous control by optimizing policies over imagined latent trajectories, but  | ✓ |
| `arxiv-2607.19809` | Dreamer-CPC: Message Learning with World Models for Decentralized Multi-agent Reinforcement Learning | 2026 | arXiv preprint | In multi-agent reinforcement learning (MARL), inter-agent communication is effective for improving performance under partial obser | ✓ |
| `arxiv-2601.04686` | Nightmare Dreamer: Dreaming About Unsafe States And Planning Ahead | 2026 | arXiv preprint | Reinforcement Learning (RL) has shown remarkable success in real-world applications, particularly in robotics control. | ✓ |
| `arxiv-2607.26040` | Reinformed Dreamer: An Asymmetric World Model Efficiently Trained through Latent Guidance | 2026 | arXiv preprint | Much like humans benefit from guidance while learning, reinforcement learning algorithms may benefit from additional supervision b | ✓ |
| `arxiv-2608.10386` | Dreamer-SAC: Off-Policy Learning in Latent World Models for Sample-Efficient Autonomous Driving | 2026 | arXiv preprint | Sample-efficient reinforcement learning for autonomous driving is often limited by the trade-off between data efficiency and model | ✓ |
| `arxiv-2604.02911` | Learning Task-Invariant Properties via Dreamer: Enabling Efficient Policy Transfer for Quadruped Robots | 2026 | ICRA (per arXiv comment) | Achieving quadruped robot locomotion across diverse and dynamic terrains presents significant challenges, primarily due to the dis | ✓ |

### memetics_cultural_evolution (28 entries)

Relevance to Phoenix: the project's core memetics theory: meme definition, transmission, measurement and cultural-evolution dynamics

| id | title | year | venue | one line | ✓ |
|---|---|---|---|---|---|
| `arxiv-2610.00430` | Memetic Trojans: Social Contagions as Carriers of Adversarial Payloads in Agent Networks | 2026 | arXiv preprint | Autonomous large language model (LLM) agents increasingly interact in network environments where adversarial content can propagate | ★ |
| `arxiv-2601.00433` | Modelling cultural evolution | 2026 | arXiv preprint | Formal modelling provides a toolkit for understanding cultural dynamics, from individual decisions to recurring patterns of change | ★ |
| `arxiv-2602.14023` | The Impact of Micro-level User Interventions on Macro-level Misinformation Spread | 2026 | arXiv preprint | User interventions such as nudges, prebunking, and contextualization have been widely studied as countermeasures against misinform | ★ |
| `elmouden-2014` | Cultural transmission and the evolution of human behaviour: a general approach based on the Price equation | 2014 | Journal of Evolutionary Biology | Delta z = cov(c, z) + E_c(Delta z). E_c(Delta z) = E(Delta z) + cov(c, Delta z). | ★ |
| `claidiere-2014` | How Darwinian is cultural evolution? | 2014 | Philosophical Transactions of the Royal Society B  | Cultural attraction is the general population process. Selection is the special case in which transmission preserves the variant. | ★ |
| `doi-10.7551-mitpress-9429.001.0001` | Memes in digital culture | 2013 | edited-book | Memes in digital culture | ★ |
| `edmonds-2005` | The revealed poverty of the gene-meme analogy – why memetics per se has failed to produce substantive results | 2005 | Journal of Memetics 9 | Calling a phenomenon a meme does not give it the properties of a replicator. The narrow gene-meme analogy added no predictive powe | ★ |
| `doi-10.1093-acprof:oso-9780192632449.001.0001` | Darwinizing culture: the status of memetics as a science | 2001 | monograph | Darwinizing culture: the status of memetics as a science | ★ |
| `moscow-not-used` | On Evolution, Search, Optimization, Genetic Algorithms and Martial Arts: Towards Memetic Algorithms | 1989 | Caltech Concurrent Computation Program report C3P- | A memetic algorithm is a population search plus local search. | ★ |
| `price-1970` | Selection and covariance | 1970 | Nature 227:520-521 | Delta z_bar = Cov(w, z) / w_bar + E(w Delta z) / w_bar. | ★ |
| `arxiv-2607.24886` | A Neural Network model of Cultural Evolution | 2026 | arXiv preprint | It has been proposed (Richerson and Boyd, 2008) that human intelligence is underpinned by a ratchet-like process called Cultural E | ✓ |
| `cybernetic-persona-2025` | The Cybernetic Persona and the Algorithmic Selector: Revisiting Memetic Science in the Age of Generative AI | 2025 | Zenodo (December 2025) | memetic transmission re-examined with the generative-AI selector as the algorithmic environment | ✓ |
| `llm-financial-affect-2025` | How LLM financial agents respond to stated affect depends on their assigned role | 2025 | (paper.pdf, NTU LOPE) | classifier-based affect on top of the VAD lexicon (the lexicon cannot distinguish alarm from urgency) | ✓ |
| `arxiv-2502.16612` | MemeIntel: Explainable Detection of Propagandistic and Hateful Memes | 2025 | arXiv preprint | The proliferation of multimodal content on social media presents significant challenges in understanding and moderating complex, c | ✓ |
| `arxiv-2407.11861` | What Makes a Meme a Meme? Identifying Memes for Memetics-Aware Dataset Creation | 2024 | AAAI (per arXiv comment) | Warning: This paper contains memes that may be offensive to some readers. | ✓ |
| `arxiv-2403.08882` | Cultural evolution in populations of Large Language Models | 2024 | arXiv preprint | Research in cultural evolution aims at providing causal explanations for the change of culture over time. | ✓ |
| `arxiv-2407.09638` | Cultural Transmission, Property Rights, and Treatment of the Elderly | 2024 | arXiv preprint | We examine how production and the development of property rights interact with cultural transmission to shape the treatment of the | ✓ |
| `appreddit-2022` | APPReddit: a Corpus of Reddit Posts Annotated for Appraisal | 2022 | arXiv 2205.15627 | appraisal-theory annotation scheme over Reddit posts (the training corpus candidate for the emotion modulation matrix) | ✓ |
| `acerbi-2021` | Cultural transmission regimes: copying versus convergent transmission cutoffs (as cited in theory.md section 9 | 2021 | bibliographic details to be completed; the cutoffs | copying: stepwise fidelity >= 0.75 in both halves of the run; convergent: first half <= 0.55 and the second-half mean rises by >=  | ✓ |
| `centola-2010` | The Spread of Behavior in an Online Social Network Experiment | 2010 | Science 329:1194-1197 | A complex contagion needs reinforcement from more than one neighbor. | ✓ |
| `nowak-2006` | Evolutionary Dynamics | 2006 | Harvard University Press | Replicator equation: dx_i/dt = x_i (f_i - phi). | ✓ |
| `bull-2005` | Quasispecies Made Simple | 2005 | PLoS Computational Biology 1(6):e61 | The error threshold is not an extinction threshold. Below it the master remains the most common type; above it the population is a | ✓ |
| `sperber-1996` | Explaining Culture | 1996 | Blackwell | Representations are transformed toward attractors. Copying fidelity is not the default. | ✓ |
| `hull-1988` | Science as a Process | 1988 | University of Chicago Press | A replicator passes on its structure in successive copies. An interactor is the cohesive thing that meets the environment. | ✓ |
| `boyd-richerson-1985` | Culture and the Evolutionary Process | 1985 | University of Chicago Press | Guided variation and biased transmission change the trait even when selection is flat. | ✓ |
| `cavalli-sforza-feldman-1981` | Cultural Transmission and Evolution: A Quantitative Approach | 1981 | Princeton University Press | Vertical, oblique, and horizontal transmission are different equations. | ✓ |
| `dawkins-1976` | The Selfish Gene | 1976 | Oxford University Press, chapter 11 | A replicator's fitness factors are longevity, fecundity, and copying fidelity. | ✓ |
| `eigen-1971` | Selforganization of matter and the evolution of biological macromolecules | 1971 | Naturwissenschaften 58:465-523 | A master sequence stays maintainable only when fidelity q and advantage sigma satisfy q^L * sigma > 1. Equivalently Lmax = ln(sigm | ✓ |

### knowledge_graphs_gnn (15 entries)

Relevance to Phoenix: GNN propagation / node splitting / hub mitigation / graph condensation and evolutionary hyperparameter search for the meme graph

| id | title | year | venue | one line | ✓ |
|---|---|---|---|---|---|
| `arxiv-2601.10358` | PLGC: Pseudo-Labeled Graph Condensation | 2026 | arXiv preprint | Large graph datasets make training graph neural networks (GNNs) computationally costly. | ★ |
| `arxiv-2601.02401` | Spiking Heterogeneous Graph Attention Networks | 2025 | AAAI (per arXiv comment) | Real-world graphs or networks are usually heterogeneous, involving multiple types of nodes and relationships. | ★ |
| `arxiv-2505.18171` | Robust Knowledge Graph Embedding via Denoising | 2025 | arXiv preprint | We focus on obtaining robust knowledge graph embedding under perturbation in the embedding space. | ★ |
| `arxiv-2110.07580` | Graph Condensation for Graph Neural Networks | 2021 | ICLR (per arXiv comment) | Given the prevalence of large-scale graphs in real-world applications, the storage and time for training neural models have raised | ★ |
| `arxiv-2005.00687` | Open Graph Benchmark: Datasets for Machine Learning on Graphs | 2020 | arXiv preprint | We present the Open Graph Benchmark (OGB), a diverse set of challenging and realistic benchmark datasets to facilitate scalable, r | ★ |
| `arxiv-1907.10903` | DropEdge: Towards Deep Graph Convolutional Networks on Node Classification | 2019 | arXiv preprint | \emph{Over-fitting} and \emph{over-smoothing} are two main obstacles of developing deep Graph Convolutional Networks (GCNs) for no | ★ |
| `arxiv-1806.03536` | Representation Learning on Graphs with Jumping Knowledge Networks | 2018 | ICML (per arXiv comment) | Recent deep learning approaches for representation learning on graphs follow a neighborhood aggregation procedure. | ★ |
| `arxiv-1706.02216` | Inductive Representation Learning on Large Graphs | 2017 | NeurIPS (per arXiv comment) | Low-dimensional embeddings of nodes in large graphs have proved extremely useful in a variety of prediction tasks, from content re | ★ |
| `arxiv-1710.10903` | Graph Attention Networks | 2017 | ICLR (per arXiv comment) | We present graph attention networks (GATs), novel neural network architectures that operate on graph-structured data, leveraging m | ★ |
| `arxiv-1609.02907` | Semi-Supervised Classification with Graph Convolutional Networks | 2016 | ICLR (per arXiv comment) | We present a scalable approach for semi-supervised learning on graph-structured data that is based on an efficient variant of conv | ★ |
| `arxiv-2502.12908` | Graph Neural Networks for Databases: A Survey | 2025 | arXiv preprint | Graph neural networks (GNNs) are powerful deep learning models for graph-structured data, demonstrating remarkable success across  | ✓ |
| `arxiv-2502.17614` | Scalable Graph Condensation with Evolving Capabilities | 2025 | Page 314-323, Proceedings of the 32nd ACM SIGKDD C | The rapid growth of graph data creates significant scalability challenges as most graph algorithms scale quadratically with size. | ✓ |
| `arxiv-2508.14330` | Multi-view Graph Condensation via Tensor Decomposition | 2025 | arXiv preprint | Graph Neural Networks (GNNs) have demonstrated remarkable results in various real-world applications, including drug discovery, ob | ✓ |
| `arxiv-2501.02565` | Efficient Graph Condensation via Gaussian Process | 2025 | arXiv preprint | Graph condensation reduces the size of large graphs while preserving performance, addressing the scalability challenges of Graph N | ✓ |
| `arxiv-2509.04178` | Comment on "A Note on Over-Smoothing for Graph Neural Networks" | 2025 | arXiv preprint | We comment on Cai and Wang (2020, arXiv:2006.13318), who analyze over-smoothing in GNNs via Dirichlet energy. | ✓ |

### retrieval_memory (18 entries)

Relevance to Phoenix: RAG variants, diversity (MMR), episodic memory and consolidation for Phoenix's hierarchical memory / long-run context

| id | title | year | venue | one line | ✓ |
|---|---|---|---|---|---|
| `arxiv-2607.24767` | The Effect of Text Chunk Size on Retrieval-Augmented Generation Performance | 2026 | arXiv preprint | Retrieval-Augmented Generation (RAG) systems have emerged as a powerful process for allowing large language models (LLMs) to retri | ★ |
| `arxiv-2610.35966` | EMMA: Structured Episodic Memory for Multi-Agent Workflow Synthesis | 2026 | arXiv preprint | Deploying LLM agents in specialized domains often require fine-grained task-specific procedures and knowledge a general model lack | ★ |
| `arxiv-2307.03172` | Lost in the Middle: How Language Models Use Long Contexts | 2023 | ACL (per arXiv comment) | While recent language models have the ability to take long contexts as input, relatively little is known about how well they use l | ★ |
| `arxiv-2304.03442` | Generative Agents: Interactive Simulacra of Human Behavior | 2023 | arXiv preprint | Believable proxies of human behavior can empower interactive applications ranging from immersive environments to rehearsal spaces  | ★ |
| `arxiv-2310.08560` | MemGPT: Towards LLMs as Operating Systems | 2023 | arXiv preprint | Large language models (LLMs) have revolutionized AI, but are constrained by limited context windows, hindering their utility in ta | ★ |
| `arxiv-2005.11401` | Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks | 2020 | NeurIPS (per arXiv comment) | Large pre-trained language models have been shown to store factual knowledge in their parameters, and achieve state-of-the-art res | ★ |
| `arxiv-2004.04906` | Dense Passage Retrieval for Open-Domain Question Answering | 2020 | EMNLP (per arXiv comment) | Open-domain question answering relies on efficient passage retrieval to select candidate contexts, where traditional sparse vector | ★ |
| `arxiv-2002.08909` | REALM: Retrieval-Augmented Language Model Pre-Training | 2020 | arXiv preprint | Language model pre-training has been shown to capture a surprising amount of world knowledge, crucial for NLP tasks such as questi | ★ |
| `arxiv-2007.01282` | Leveraging Passage Retrieval with Generative Models for Open Domain Question Answering | 2020 | arXiv preprint | Generative models for open domain question answering have proven to be competitive, without resorting to external knowledge. | ★ |
| `doi-10.1145-290941.291025` | The Use of MMR, Diversity-Based Reranking for Reordering Documents and Producing Summaries | 1998 | Proceedings of the 21st annual international ACM S | The Use of MMR, Diversity-Based Reranking for Reordering Documents and Producing Summaries | ★ |
| `arxiv-2607.01852` | Evaluating Chunking Strategies for Retrieval-Augmented Generation on Academic Texts | 2026 | arXiv preprint | Retrieval-Augmented Generation (RAG) systems use the question-answering capabilities of Large Language Models (LLMs) to access inf | ✓ |
| `arxiv-2605.27105` | Lost in the Evidence? Reproducing Document Position and Context Size Effects in RAG | 2026 | SIGIR (per arXiv comment) | Retrieval-Augmented Generation (RAG) systems rely on retrieved documents being concatenated into a model's input context, making b | ✓ |
| `arxiv-2602.06051` | CAST: Character-and-Scene Episodic Memory for Agents | 2026 | arXiv preprint | Episodic memory is a central component of human memory, which refers to the ability to recall coherent events grounded in who, whe | ✓ |
| `arxiv-2602.13530` | REMem: Reasoning with Episodic Memory in Language Agent | 2026 | ICLR (per arXiv comment) | Humans excel at remembering concrete experiences along spatiotemporal contexts and performing reasoning across those events, i.e., | ✓ |
| `arxiv-2601.16690` | EMemBench: Interactive Benchmarking of Episodic Memory for VLM Agents | 2026 | EMNLP (per arXiv comment) | We introduce EMemBench, a programmatic benchmark generator for evaluating long-term episodic memory of agents through interactive  | ✓ |
| `arxiv-2606.04492` | Episodic Memory Temporal Consistency for Cooperative Multi-Agent Reinforcement Learning | 2026 | arXiv preprint | Cooperative Multi-Agent Reinforcement Learning (MARL) frequently suffers from severe reward sparsity and exploration bottlenecks. | ✓ |
| `robertson-2004` | Understanding inverse document frequency: on theoretical arguments for IDF | 2004 | Journal of Documentation 60:503-520 | IDF is a probability weight, not an ad hoc penalty. | ✓ |
| `sparck-jones-1972` | A statistical interpretation of term specificity and its application in retrieval | 1972 | Journal of Documentation 28(1):11-21 | Specificity is collection frequency, not a hand-made stop list. Rare terms weigh more. | ✓ |

### evaluation_methodology (20 entries)

Relevance to Phoenix: small-sample statistics, power/MDE, paired tests and inter-rater reliability for the project's evaluation protocols

| id | title | year | venue | one line | ✓ |
|---|---|---|---|---|---|
| `arxiv-2512.24521` | Power Analysis is Essential: High-Powered Tests Suggest Minimal to No Effect of Rounded Shapes on Click-Throug | 2025 | Econ Journal Watch 23 (1): 139-172 (2026). https:/ | Underpowered studies (below 50% power) suffer from the winner's curse: A statistically significant positive estimate must exaggera | ★ |
| `arxiv-2105.11447` | True Few-Shot Learning with Language Models | 2021 | arXiv preprint | Pretrained language models (LMs) perform well on many tasks even when learning from a few examples, but prior work uses many held- | ★ |
| `arxiv-1909.03004` | Show Your Work: Improved Reporting of Experimental Results | 2019 | arXiv preprint | Research in natural language processing proceeds, in part, by demonstrating that new models achieve superior performance (e.g., ac | ★ |
| `arxiv-1806.08295` | How Many Random Seeds? Statistical Power Analysis in Deep Reinforcement Learning Experiments | 2018 | arXiv preprint | Consistently checking the statistical significance of experimental results is one of the mandatory methodological steps to address | ★ |
| `doi-10.1111-j.2517-6161.1995.tb02031.x` | Controlling the false discovery rate | 1995 | Journal of the Royal Statistical Society Series B: | Controlling the false discovery rate | ★ |
| `doi-10.1037-0033-2909.112.1.155` | A power primer | 1992 | Psychological Bulletin | A power primer | ★ |
| `doi-10.1007-bf01908075` | Comparing partitions | 1985 | Journal of Classification | Comparing partitions | ★ |
| `doi-10.1037-0033-2909.86.2.420` | Intraclass correlations: uses in assessing rater reliability | 1979 | Psychological Bulletin | Intraclass correlations: uses in assessing rater reliability | ★ |
| `doi-10.1177-001316446002000104` | A coefficient of agreement for nominal scales | 1960 | Educational and Psychological Measurement | A coefficient of agreement for nominal scales | ★ |
| `doi-10.1007-bf02295996` | Note on the sampling error of the difference between correlated proportions or percentages | 1947 | Psychometrika | Note on the sampling error of the difference between correlated proportions or percentages | ★ |
| `arxiv-2603.06865` | Counting on Consensus: Selecting the Right Inter-annotator Agreement Metric for NLP Annotation and Evaluation | 2026 | arXiv preprint | Human annotation remains the foundation of reliable and interpretable data in Natural Language Processing (NLP). | ✓ |
| `arxiv-2607.29456` | Analytical and Bootstrap Confidence Intervals for Double Machine Learning: Simulation Studies and an Applicati | 2026 | arXiv preprint | Double Machine Learning (DML) is a popular approach for treatment effect estimation in various settings, which allows a wide range | ✓ |
| `arxiv-2611.19302` | Does Lifestyle Information Improve Hypertension Prediction? A Leakage-Controlled Evaluation on NHANES | 2026 | arXiv preprint | Does readily available lifestyle information improve machine-learning prediction of hypertension beyond routine demographic and an | ✓ |
| `arxiv-2608.09519` | XFeat Revisited: Reproducibility and Evaluation of a Lightweight Image Matcher | 2026 | Transactions on Machine Learning Research, August  | We present a reproducibility study of XFeat, a lightweight local feature extractor and matcher designed to identify corresponding  | ✓ |
| `openbench-2025` | OpenBench: an open benchmark for generative-AI evaluation | 2025 | PyPI package | task suite for GenAI capability measurement | ✓ |
| `arxiv-2502.11919` | From Text to Trust: Empowering AI-assisted Decision Making with Adaptive LLM-powered Analysis | 2025 | arXiv preprint | AI-assisted decision making becomes increasingly prevalent, yet individuals often fail to utilize AI-based decision aids appropria | ✓ |
| `arxiv-2509.07989` | Residence-time theory applied to circulating-fuel reactors: zero-power analysis | 2025 | arXiv preprint | Circulating-fuel reactors (CFRs) lose reactivity when delayed-neutron precursors (DNPs) drift out of the core and may regain part  | ✓ |
| `arxiv-2508.14764` | Investigation of the Inter-Rater Reliability between Large Language Models and Human Raters in Qualitative Ana | 2025 | arXiv preprint | Qualitative analysis is typically limited to small datasets because it is time-intensive. | ✓ |
| `shannon-1948` | A Mathematical Theory of Communication | 1948 | Bell System Technical Journal 27:379-423 | The typical set is the set of sequences whose self-information is close to the entropy. | ✓ |
| `kendall-1938` | A New Measure of Rank Correlation | 1938 | Biometrika 30:81-93 | tau = (n_concordant - n_discordant) / (n_concordant + n_discordant), ties omitted. | ✓ |

### systems_long_run_reliability (12 entries)

Relevance to Phoenix: crash forensics / race detection without sanitizers / soak-test standards for the live long run

| id | title | year | venue | one line | ✓ |
|---|---|---|---|---|---|
| `arxiv-2602.02614` | Testing Storage-System Correctness: Challenges, Fuzzing Limitations, and AI-Augmented Opportunities | 2026 | arXiv preprint | Storage systems are fundamental to modern computing infrastructures, yet ensuring their correctness remains challenging in practic | ★ |
| `arxiv-2603.13411` | Human in the Loop for Fuzz Testing: Literature Review and the Road Ahead | 2026 | arXiv preprint | Fuzz testing is one of the most effective techniques for detecting bugs and vulnerabilities in software. | ★ |
| `arxiv-2609.13566` | Planning or Learning: Reliability and Cost in Multi-Asset Maintenance | 2026 | arXiv preprint | Industrial maintenance systems involve multiple interacting assets and shared resources, making it challenging to balance reliabil | ★ |
| `arxiv-2607.27021` | Dynamic Storage Operation Under Uncertainty and the Reliability Externality: Implications for Capacity Investm | 2026 | arXiv preprint | Energy storage is increasingly relied upon to meet short-term demand uncertainties from renewable variability and electrification. | ★ |
| `prefix-cache-retention-2025` | A Hit Rate Is a Retention Policy: Prefix-Cache Reuse in Agentic Coding Traces | 2025 | Zenodo | the cache hit rate is determined by the eviction/retention policy, not the workload alone | ★ |
| `unicache-2025` | UniCache: Unifying Prefix Cache Eviction for Heterogeneous LLM Serving Workloads | 2025 | ACM (dlnext) | workload-variant-aware cache eviction | ★ |
| `arxiv-2506.20127` | Dynamic Race Detection With O(1) Samples | 2025 | In Proceedings of the ACM on Programming Languages | Happens before-based dynamic analysis is the go-to technique for detecting data races in large scale software projects due to the  | ★ |
| `arxiv-2512.05555` | Instrumentation Optimization for Practical Dynamic Race Detection | 2025 | arXiv preprint | Dynamic data race detectors are successful at flagging concurrency bugs, but their high runtime overhead limits adoption. | ★ |
| `doi-10.1109-2.585157` | A survey of fault injection techniques and tools | 1997 | Computer | A survey of fault injection techniques and tools | ★ |
| `doi-10.1109-tse.1985.232179` | Software reliability growth modeling: models and applications | 1985 | IEEE Transactions on Software Engineering | Software reliability growth modeling: models and applications | ★ |
| `arxiv-2504.06688` | Efficient Timestamping for Sampling-based Race Detection | 2025 | arXiv preprint | Dynamic race detection based on the happens before (HB) partial order has now become the de facto approach to quickly identify dat | ✓ |
| `arxiv-2509.16939` | Deep Synthetic Cross-Project Approaches for Software Reliability Growth Modeling | 2025 | arXiv preprint | Software Reliability Growth Models (SRGMs) are widely used to predict software reliability based on defect discovery data collecte | ✓ |

### self_improving_systems (19 entries)

Relevance to Phoenix: program repair / architecture search / MCTS-over-code / quality-diversity for the self-modification and branch search loop

| id | title | year | venue | one line | ✓ |
|---|---|---|---|---|---|
| `arxiv-2604.00790` | RefineRL: Advancing Competitive Programming with Self-Refinement Reinforcement Learning | 2026 | arXiv preprint | While large language models (LLMs) have demonstrated strong performance on complex reasoning tasks such as competitive programming | ★ |
| `arxiv-2607.28576` | Sample More, Reflect Less: Self-Refine and Reflexion Lose to Repeated Sampling at Equal Token Cost, from 1.5B  | 2026 | arXiv preprint | Methods that make a language model plan, criticise and rewrite its own answer, reflect on mistakes, pick the best of several attem | ★ |
| `arxiv-2602.00129` | Monte Carlo Tree Search for Execution-Guided Program Repair with Large Language Models | 2026 | arXiv preprint | Automated program repair with large language models remains challenging at the repository level due to long-horizon reasoning requ | ★ |
| `arxiv-2303.17651` | Self-Refine: Iterative Refinement with Self-Feedback | 2023 | arXiv preprint | Like humans, large language models (LLMs) do not always generate the best output on their first try. | ★ |
| `arxiv-2303.11366` | Reflexion: Language Agents with Verbal Reinforcement Learning | 2023 | arXiv preprint | Large language models (LLMs) have been increasingly used to interact with external environments (e.g., games, compilers, APIs) as  | ★ |
| `arxiv-2303.05510` | Planning with Large Language Models for Code Generation | 2023 | ICLR (per arXiv comment) | Existing large language model-based code generation pipelines typically use beam search or sampling algorithms during the decoding | ★ |
| `arxiv-2305.10601` | Tree of Thoughts: Deliberate Problem Solving with Large Language Models | 2023 | NeurIPS (per arXiv comment) | Language models are increasingly being deployed for general problem solving across a wide range of tasks, but are still confined t | ★ |
| `arxiv-2203.07814` | Competition-Level Code Generation with AlphaCode | 2022 | arXiv preprint | Programming is a powerful and ubiquitous problem-solving tool. | ★ |
| `arxiv-2210.03629` | ReAct: Synergizing Reasoning and Acting in Language Models | 2022 | ICLR (per arXiv comment) | While large language models (LLMs) have demonstrated impressive capabilities across tasks in language understanding and interactiv | ★ |
| `arxiv-1611.01578` | Neural Architecture Search with Reinforcement Learning | 2016 | arXiv preprint | Neural networks are powerful and flexible models that work well for many difficult learning tasks in image, speech and natural lan | ★ |
| `arxiv-2603.16664` | Kestrel: Grounding Self-Refinement for LVLM Hallucination Mitigation | 2026 | arXiv preprint | Large vision-language models (LVLMs) have become increasingly strong but remain prone to hallucinations in multimodal tasks, which | ✓ |
| `arxiv-2602.16455` | Visual Self-Refine: A Pixel-Guided Paradigm for Accurate Chart Parsing | 2026 | arXiv preprint | While Large Vision-Language Models (LVLMs) have demonstrated remarkable capabilities for reasoning and self-correction at the text | ✓ |
| `arxiv-2608.21345` | Asymmetric Capacity Allocation in Self-Refinement Pipelines | 2026 | arXiv preprint | Self-refinement, typically structured as generation, critique, and revision, is a widely adopted paradigm for improving LLM genera | ✓ |
| `arxiv-2605.02163` | DocSync: Agentic Documentation Maintenance via Critic-Guided Reflexion | 2026 | arXiv preprint | Software documentation frequently drifts from executable logic as codebases evolve, creating technical debt that degrades maintain | ✓ |
| `arxiv-2601.18044` | RGFL: Reasoning Guided Fault Localization for Automated Program Repair Using Large Language Models | 2026 | arXiv preprint | Fault Localization (FL) is a critical step in Automated Program Repair (APR), and its importance has increased with the rise of La | ✓ |
| `moe-lpr-2025` | MoE-LPR: Multilingual extension of large language models through mixture-of-experts with low-rank projection | 2025 | (cited via Google Scholar) | MoE extension via low-rank projection (a fusion-adjacent technique) | ✓ |
| `darwinian-evolver-2025` | darwinian-evolver v1.0: evolutionary optimizer platform (Hermes agent PR #12719) | 2025 | GitHub PR | LLM-agent evolution with parallel candidates | ✓ |
| `mergeme-2025` | MergeME: Model Merging Techniques for Homogeneous and Heterogeneous MoEs | 2025 | arXiv 2502.00997 | expert merging across homogeneous and heterogeneous MoEs (dimension alignment) | ✓ |
| `model-fusion-review-2025` | Democratizing AI through model fusion: A comprehensive review and future directions | 2025 | ScienceDirect S295016012500049X | vocabulary and structural mismatch handling in model fusion | ✓ |

## Verification spot-checks (2026-11-21, web_fetch)

Bulk metadata came from the live arXiv Atom / Crossref REST APIs (per-entry `verification` block records the exact query + UTC time). Spot checks fetched the publisher/arXiv pages directly:

- https://arxiv.org/abs/2103.00020 (CLIP: title/authors/year match library entry `arxiv-2103.00020`)
- https://arxiv.org/abs/2006.11477 (wav2vec 2.0: title/authors/year match `arxiv-2006.11477`)
- https://arxiv.org/abs/1912.01603 (Dreamer: title/authors/year match `arxiv-1912.01603`)
- https://doi.org/10.1145/290941.291025 (MMR, SIGIR 1998: Crossref DOI resolves)

## Top-10 must-read per domain

**multimodal_representation_fusion**
- [Learning Transferable Visual Models From Natural Language Supervision](https://arxiv.org/abs/2103.00020) — 2021 (arXiv preprint)
- [Visual Instruction Tuning](https://arxiv.org/abs/2304.08485) — 2023 (NeurIPS (per arXiv comment))
- [Flamingo: a Visual Language Model for Few-Shot Learning](https://arxiv.org/abs/2204.14198) — 2022 (NeurIPS (per arXiv comment))
- [ImageBind: One Embedding Space To Bind Them All](https://arxiv.org/abs/2305.05665) — 2023 (CVPR (per arXiv comment))
- [BLIP-2: Bootstrapping Language-Image Pre-training with Frozen Image Encoders and Large Language Models](https://arxiv.org/abs/2301.12597) — 2023 (arXiv preprint)
- [BLIP: Bootstrapping Language-Image Pre-training for Unified Vision-Language Understanding and Generation](https://arxiv.org/abs/2201.12086) — 2022 (arXiv preprint)
- [Neural Discrete Representation Learning](https://arxiv.org/abs/1711.00937) — 2017 (arXiv preprint)
- [SoundStream: An End-to-End Neural Audio Codec](https://arxiv.org/abs/2107.03312) — 2021 (arXiv preprint)
- [AudioLM: a Language Modeling Approach to Audio Generation](https://arxiv.org/abs/2209.03143) — 2022 (arXiv preprint)
- [ViLBERT: Pretraining Task-Agnostic Visiolinguistic Representations for Vision-and-Language Tasks](https://arxiv.org/abs/1908.02265) — 2019 (arXiv preprint)

**audio_asr**
- [wav2vec 2.0: A Framework for Self-Supervised Learning of Speech Representations](https://arxiv.org/abs/2006.11477) — 2020 (arXiv preprint)
- [Robust Speech Recognition via Large-Scale Weak Supervision](https://arxiv.org/abs/2212.04356) — 2022 (arXiv preprint)
- [HuBERT: Self-Supervised Speech Representation Learning by Masked Prediction of Hidden Units](https://arxiv.org/abs/2106.07447) — 2021 (arXiv preprint)
- [WavLM: Large-Scale Self-Supervised Pre-Training for Full Stack Speech Processing](https://arxiv.org/abs/2110.13900) — 2021 (arXiv preprint)
- [Conformer: Convolution-augmented Transformer for Speech Recognition](https://arxiv.org/abs/2005.08100) — 2020 (Interspeech (per arXiv comment))
- [SpecAugment: A Simple Data Augmentation Method for Automatic Speech Recognition](https://arxiv.org/abs/1904.08779) — 2019 (Proc. Interspeech 2019, 2613-2617)
- [Paraformer: Fast and Accurate Parallel Transformer for Non-autoregressive End-to-End Speech Recognition](https://arxiv.org/abs/2206.08317) — 2022 (Interspeech (per arXiv comment))
- [wav2vec: Unsupervised Pre-training for Speech Recognition](https://arxiv.org/abs/1904.05862) — 2019 (arXiv preprint)
- [AST: Audio Spectrogram Transformer](https://arxiv.org/abs/2104.01778) — 2021 (Interspeech (per arXiv comment))
- [emotion2vec: Self-Supervised Pre-Training for Speech Emotion Representation](https://arxiv.org/abs/2312.15185) — 2023 (arXiv preprint)

**vision_encoders_video**
- [Deep Residual Learning for Image Recognition](https://arxiv.org/abs/1512.03385) — 2015 (arXiv preprint)
- [An Image is Worth 16x16 Words: Transformers for Image Recognition at Scale](https://arxiv.org/abs/2010.11929) — 2020 (ICLR (per arXiv comment))
- [Emerging Properties in Self-Supervised Vision Transformers](https://arxiv.org/abs/2104.14294) — 2021 (arXiv preprint)
- [Segment Anything](https://arxiv.org/abs/2304.02643) — 2023 (arXiv preprint)
- [Masked Autoencoders Are Scalable Vision Learners](https://arxiv.org/abs/2111.06377) — 2021 (arXiv preprint)
- [Bootstrap your own latent: A new approach to self-supervised Learning](https://arxiv.org/abs/2006.07733) — 2020 (arXiv preprint)
- [A Simple Framework for Contrastive Learning of Visual Representations](https://arxiv.org/abs/2002.05709) — 2020 (ICML (per arXiv comment))
- [Is Space-Time Attention All You Need for Video Understanding?](https://arxiv.org/abs/2102.05095) — 2021 (ICML (per arXiv comment))
- [ViViT: A Video Vision Transformer](https://arxiv.org/abs/2103.15691) — 2021 (ICCV (per arXiv comment))
- [SlowFast Networks for Video Recognition](https://arxiv.org/abs/1812.03982) — 2018 (arXiv preprint)

**world_models_model_based_rl**
- [Dream to Control: Learning Behaviors by Latent Imagination](https://arxiv.org/abs/1912.01603) — 2019 (arXiv preprint)
- [Mastering Atari with Discrete World Models](https://arxiv.org/abs/2010.02193) — 2020 (ICLR (per arXiv comment))
- [Mastering Diverse Domains through World Models](https://arxiv.org/abs/2301.04104) — 2023 (arXiv preprint)
- [World Models](https://arxiv.org/abs/1803.10122) — 2018 (arXiv preprint)
- [Mastering Atari, Go, Chess and Shogi by Planning with a Learned Model](https://arxiv.org/abs/1911.08265) — 2019 (arXiv preprint)
- [Learning Latent Dynamics for Planning from Pixels](https://arxiv.org/abs/1811.04551) — 2018 (arXiv preprint)
- [When to Trust Your Model: Model-Based Policy Optimization](https://arxiv.org/abs/1906.08253) — 2019 (NeurIPS (per arXiv comment))
- [Temporal Difference Learning for Model Predictive Control](https://arxiv.org/abs/2203.04955) — 2022 (arXiv preprint)
- [Grounded-Dreamer: Robot Learning from World Model Synthetic Data with Physical Grounding](https://arxiv.org/abs/2610.13164) — 2026 (arXiv preprint)
- [Dreamer-CDP: Improving Reconstruction-free World Models Via Continuous Deterministic Representation Prediction](https://arxiv.org/abs/2603.07083) — 2026 (arXiv preprint)

**memetics_cultural_evolution**
- [Memes in digital culture](https://doi.org/10.7551/mitpress/9429.001.0001) — 2013 (edited-book)
- [Darwinizing culture: the status of memetics as a science](https://doi.org/10.1093/acprof:oso/9780192632449.001.0001) — 2001 (monograph)
- [The revealed poverty of the gene-meme analogy – why memetics per se has failed to produce substantive results](http://cfpm.org/jom-emit/2005/vol9/edmonds_b.html) — 2005 (Journal of Memetics 9)
- [How Darwinian is cultural evolution?]() — 2014 (Philosophical Transactions of the Royal Society B 369:20130368)
- [Cultural transmission and the evolution of human behaviour: a general approach based on the Price equation]() — 2014 (Journal of Evolutionary Biology)
- [On Evolution, Search, Optimization, Genetic Algorithms and Martial Arts: Towards Memetic Algorithms]() — 1989 (Caltech Concurrent Computation Program report C3P-826)
- [The Impact of Micro-level User Interventions on Macro-level Misinformation Spread](https://arxiv.org/abs/2602.14023) — 2026 (arXiv preprint)
- [Selection and covariance]() — 1970 (Nature 227:520-521)
- [Memetic Trojans: Social Contagions as Carriers of Adversarial Payloads in Agent Networks](https://arxiv.org/abs/2610.00430) — 2026 (arXiv preprint)
- [Modelling cultural evolution](https://arxiv.org/abs/2601.00433) — 2026 (arXiv preprint)

**knowledge_graphs_gnn**
- [Semi-Supervised Classification with Graph Convolutional Networks](https://arxiv.org/abs/1609.02907) — 2016 (ICLR (per arXiv comment))
- [Inductive Representation Learning on Large Graphs](https://arxiv.org/abs/1706.02216) — 2017 (NeurIPS (per arXiv comment))
- [Graph Attention Networks](https://arxiv.org/abs/1710.10903) — 2017 (ICLR (per arXiv comment))
- [Representation Learning on Graphs with Jumping Knowledge Networks](https://arxiv.org/abs/1806.03536) — 2018 (ICML (per arXiv comment))
- [DropEdge: Towards Deep Graph Convolutional Networks on Node Classification](https://arxiv.org/abs/1907.10903) — 2019 (arXiv preprint)
- [Graph Condensation for Graph Neural Networks](https://arxiv.org/abs/2110.07580) — 2021 (ICLR (per arXiv comment))
- [Open Graph Benchmark: Datasets for Machine Learning on Graphs](https://arxiv.org/abs/2005.00687) — 2020 (arXiv preprint)
- [Spiking Heterogeneous Graph Attention Networks](https://arxiv.org/abs/2601.02401) — 2025 (AAAI (per arXiv comment))
- [PLGC: Pseudo-Labeled Graph Condensation](https://arxiv.org/abs/2601.10358) — 2026 (arXiv preprint)
- [Robust Knowledge Graph Embedding via Denoising](https://arxiv.org/abs/2505.18171) — 2025 (arXiv preprint)

**retrieval_memory**
- [Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks](https://arxiv.org/abs/2005.11401) — 2020 (NeurIPS (per arXiv comment))
- [Dense Passage Retrieval for Open-Domain Question Answering](https://arxiv.org/abs/2004.04906) — 2020 (EMNLP (per arXiv comment))
- [Lost in the Middle: How Language Models Use Long Contexts](https://arxiv.org/abs/2307.03172) — 2023 (ACL (per arXiv comment))
- [Generative Agents: Interactive Simulacra of Human Behavior](https://arxiv.org/abs/2304.03442) — 2023 (arXiv preprint)
- [MemGPT: Towards LLMs as Operating Systems](https://arxiv.org/abs/2310.08560) — 2023 (arXiv preprint)
- [REALM: Retrieval-Augmented Language Model Pre-Training](https://arxiv.org/abs/2002.08909) — 2020 (arXiv preprint)
- [Leveraging Passage Retrieval with Generative Models for Open Domain Question Answering](https://arxiv.org/abs/2007.01282) — 2020 (arXiv preprint)
- [The Use of MMR, Diversity-Based Reranking for Reordering Documents and Producing Summaries](https://doi.org/10.1145/290941.291025) — 1998 (Proceedings of the 21st annual international ACM SIGIR conference on Research and development in information retrieval)
- [The Effect of Text Chunk Size on Retrieval-Augmented Generation Performance](https://arxiv.org/abs/2607.24767) — 2026 (arXiv preprint)
- [EMMA: Structured Episodic Memory for Multi-Agent Workflow Synthesis](https://arxiv.org/abs/2610.35966) — 2026 (arXiv preprint)

**evaluation_methodology**
- [How Many Random Seeds? Statistical Power Analysis in Deep Reinforcement Learning Experiments](https://arxiv.org/abs/1806.08295) — 2018 (arXiv preprint)
- [Show Your Work: Improved Reporting of Experimental Results](https://arxiv.org/abs/1909.03004) — 2019 (arXiv preprint)
- [True Few-Shot Learning with Language Models](https://arxiv.org/abs/2105.11447) — 2021 (arXiv preprint)
- [A coefficient of agreement for nominal scales](https://doi.org/10.1177/001316446002000104) — 1960 (Educational and Psychological Measurement)
- [Comparing partitions](https://doi.org/10.1007/bf01908075) — 1985 (Journal of Classification)
- [A power primer](https://doi.org/10.1037/0033-2909.112.1.155) — 1992 (Psychological Bulletin)
- [Note on the sampling error of the difference between correlated proportions or percentages](https://doi.org/10.1007/bf02295996) — 1947 (Psychometrika)
- [Controlling the false discovery rate](https://doi.org/10.1111/j.2517-6161.1995.tb02031.x) — 1995 (Journal of the Royal Statistical Society Series B: Statistical Methodology)
- [Intraclass correlations: uses in assessing rater reliability](https://doi.org/10.1037/0033-2909.86.2.420) — 1979 (Psychological Bulletin)
- [Power Analysis is Essential: High-Powered Tests Suggest Minimal to No Effect of Rounded Shapes on Click-Through Rates](https://arxiv.org/abs/2512.24521) — 2025 (Econ Journal Watch 23 (1): 139-172 (2026). https://econjwatch.org/articles/power-analysis-is-essential)

**systems_long_run_reliability**
- [A survey of fault injection techniques and tools](https://doi.org/10.1109/2.585157) — 1997 (Computer)
- [Software reliability growth modeling: models and applications](https://doi.org/10.1109/tse.1985.232179) — 1985 (IEEE Transactions on Software Engineering)
- [Dynamic Race Detection With O(1) Samples](https://arxiv.org/abs/2506.20127) — 2025 (In Proceedings of the ACM on Programming Languages (PACMPL), Volume 7, Issue POPL, January 2023, Article 45, 28 pages. ACM)
- [Planning or Learning: Reliability and Cost in Multi-Asset Maintenance](https://arxiv.org/abs/2609.13566) — 2026 (arXiv preprint)
- [Testing Storage-System Correctness: Challenges, Fuzzing Limitations, and AI-Augmented Opportunities](https://arxiv.org/abs/2602.02614) — 2026 (arXiv preprint)
- [Instrumentation Optimization for Practical Dynamic Race Detection](https://arxiv.org/abs/2512.05555) — 2025 (arXiv preprint)
- [Human in the Loop for Fuzz Testing: Literature Review and the Road Ahead](https://arxiv.org/abs/2603.13411) — 2026 (arXiv preprint)
- [Dynamic Storage Operation Under Uncertainty and the Reliability Externality: Implications for Capacity Investments](https://arxiv.org/abs/2607.27021) — 2026 (arXiv preprint)
- [A Hit Rate Is a Retention Policy: Prefix-Cache Reuse in Agentic Coding Traces](https://zenodo.org/records/23519028/files/a-hit-rate-is-a-retention-policy.pdf) — 2025 (Zenodo)
- [UniCache: Unifying Prefix Cache Eviction for Heterogeneous LLM Serving Workloads](https://dlnext.acm.org/doi/pdf/10.1145/3801489.3806861) — 2025 (ACM (dlnext))

**self_improving_systems**
- [Self-Refine: Iterative Refinement with Self-Feedback](https://arxiv.org/abs/2303.17651) — 2023 (arXiv preprint)
- [Reflexion: Language Agents with Verbal Reinforcement Learning](https://arxiv.org/abs/2303.11366) — 2023 (arXiv preprint)
- [Planning with Large Language Models for Code Generation](https://arxiv.org/abs/2303.05510) — 2023 (ICLR (per arXiv comment))
- [Tree of Thoughts: Deliberate Problem Solving with Large Language Models](https://arxiv.org/abs/2305.10601) — 2023 (NeurIPS (per arXiv comment))
- [Competition-Level Code Generation with AlphaCode](https://arxiv.org/abs/2203.07814) — 2022 (arXiv preprint)
- [ReAct: Synergizing Reasoning and Acting in Language Models](https://arxiv.org/abs/2210.03629) — 2022 (ICLR (per arXiv comment))
- [Neural Architecture Search with Reinforcement Learning](https://arxiv.org/abs/1611.01578) — 2016 (arXiv preprint)
- [RefineRL: Advancing Competitive Programming with Self-Refinement Reinforcement Learning](https://arxiv.org/abs/2604.00790) — 2026 (arXiv preprint)
- [Sample More, Reflect Less: Self-Refine and Reflexion Lose to Repeated Sampling at Equal Token Cost, from 1.5B to 7B](https://arxiv.org/abs/2607.28576) — 2026 (arXiv preprint)
- [Monte Carlo Tree Search for Execution-Guided Program Repair with Large Language Models](https://arxiv.org/abs/2602.00129) — 2026 (arXiv preprint)
