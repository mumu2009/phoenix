---
title: "Phoenix 10.1.0: image-search cold start 49s -> 1.7s, and what it took"
tags: [performance, onnx, cpp, windows, multimodal]
status: draft-ready
---

# Phoenix 10.1.0: image-search cold start 49s -> 1.7s

We run a local, single-binary AI runtime (C++20, Windows) that serves image and audio concept search alongside an LLM stack. This release was mostly about removing two latency cliffs that made local multimodal search feel broken.

## The cliffs

**Image search.** Every call spawned a fresh Python process to run the ONNX encoder. A 50-image index build took **49 s** and a single query had a **p95 of 2,060 ms**.

**Image analysis.** Same cause: **838-953 ms** per call.

## The fix: a warm encoder seam

Instead of trying to tune the one-shot path, we moved the encoder into a resident process and added a small loopback HTTP client in the C++ product (`onnx_warm_client.hpp`):

- tensor in (base64), raw float32 out
- 10 s bounded timeout, 60 s transport circuit breaker
- **fail-open**: any error falls back to the shipped one-shot path, so a dead sidecar degrades latency instead of breaking search
- the service is started by the gateway wrapper at boot and inherited by the gateway and frontend children

Measured on the product path, 50 images:

| probe | before | after |
|---|---|---|
| cold index build | 47,733 ms | **2,272 ms** |
| query wall p95 | 2,059.9 ms | **75.5 ms** (server 48 ms) |
| `/vision/analyze` | 1,782 / 1,703 / 937 ms | **65 / 58 / 52 ms** |

Embeddings are bit-identical (`max|delta| = 0.0` in a 50-tensor golden test), and the fallback was exercised by killing the service: one call returned `ok=true, warm=false` in ~3 s, then the breaker skipped further attempts.

## Also in this release

- **Speech encoder swap**: a mel-CNN encoder replaced the legacy waveform encoder. On the same 8-bit product contract, 200-clip top-1 went **0.0375 -> 0.505** (offline, full 3,118-row split: **56.29%**, vs a 40% gate).
- **Security**: rotated a JWT secret that could be used to forge admin tokens, forced auth on the public proxy, disabled the local-token prefix trust, and added a short-lived internal token for ops probes.
- **Supervisor reliability**: our Windows Scheduled Task had a default 72-hour execution limit, which killed the supervisor silently. We fixed the task settings, added a trap with exit codes, a 5-second background heartbeat, and a phase-aware watchdog.

The interesting lesson for us was that the fastest fix was not a faster encoder - it was not paying process startup on every request.

Repo: Phoenix (local-first AI runtime, v10.1.0)
