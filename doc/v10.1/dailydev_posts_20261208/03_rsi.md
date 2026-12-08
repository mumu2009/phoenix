---
title: "RSI on a 2-hour-a-day rented GPU: the window protocol we ended up with"
tags: [rsi, gpu, scheduling, experimentation, operations]
status: draft-ready
---

# RSI on a 2-hour-a-day rented GPU

We are building a local-first AI runtime and, separately, an RSI (recursive self-improvement) loop that proposes changes, measures them against frozen gates, and keeps only what survives. The compute for the RSI trials is a rented RTX 5070 Laptop (8 GB VRAM) that its owner allows us to power on for **about two hours per day**.

That single constraint reshaped the design more than any algorithmic choice.

## What changed

- **No 48-hour soak.** The original plan was a 48 h unattended drill. We redefined it as **48 window-hours accumulated across >= 24 sessions**, with a hard per-window evidence contract. Every window records a window id, 30 s health/GPU samples, ledger rows, a TDR lookback, and a clean-stop summary; a window only counts if nothing restarted inside it.
- **Bounded runs.** One window is 110 minutes, with a hard stop at 115. The runner starts the 8B model (`-ngl 99`, ctx 2048, `--parallel 2`), starts the supervisor with `-MaxSeconds 6600`, samples, then stops through a sentinel and a bounded PID-tree kill. Checkpoints make the next day resume rather than restart.
- **A refuse-to-start guard.** Twice we found that a second supervisor would die on the named mutex while the window happily recorded a "valid" session that supervised nothing. The runner now refuses to start if a supervisor process already exists.
- **The rows confirmation moved off the box.** Our 288-run replication uses a CPU-units backend (`-ngl 0`), so it needs **0 MiB of VRAM**. It now runs locally; the 27 precious windows are reserved for the soak. That was a scheduling decision, not a modelling one.

## Why this is worth writing down

The temptation with scarce compute is to do one big heroic run. With a 2 h/day budget, the opposite wins: many small, resumable, independently verified windows. The statistics also improve - many windows give you between-session variance that a single long run hides.

The evidence contract is the part I would keep even with unlimited compute: every window has to prove it supervised something, with a heart-beat age bound, a pid that did not change, and zero restarts. Without it, a quiet failure records as a success.

Current state: the rental is being updated to the 10.1.0 runtime; the first window is a 110-minute smoke run with the verifier locked at 14/14 pins and the GPU guard configured for an 8 GB card with 1 GiB reserved for the owner.

If you run agentic experiments on borrowed hardware, design for the power switch, not for a data-centre assumption.
