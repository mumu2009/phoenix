# RSI direction names and boundaries (2026-12-21)

The user clarified the three RSI implementations. Use these names and numbers
in progress reports:

- **A-B RSI-1** — A-B tests/rubric/evaluation; the side-1 A5 application line.
  Optimizes goal/test outcomes. It does not need C13/C17 events.
- **Supervisor RSI-2** — Phoenix supervisor/training loop; weights, train
  rounds, MMLU, supervisor state. It does not need C13/C17 events.
- **DeepSeek Harness RSI-3** — DSH subagents/lanes and harness self-edit. It
  does not need C13/C17 events.

Supporting directions, not RSI mechanisms:

- **C20/C21 lineage-4** — memetics provenance research. This is the only place
  that needs a real recorded C13/C17 event handoff, because C20/C21 must prove
  that an application artifact descends from an actual recorded event. Its
  `production observed = 0` is not a blocker for A-B/Supervisor/DSH RSI.
- **Gateway stability-5** — health, WER, RSS/λ, 24h observation.
- **GitHub sync-6** — commits and pushes.

## A5 decision

A5 was kept off after the old official v1 null and the v2 pilot. That was too
conservative: the user asked for actual-file verification. The actual v2 files
show A5-ON outputs materially more complete (mean deliverable words: ON r1
1371 vs OFF 259; ON r2 316 vs OFF 196; heading/coverage also higher; duplicate
headings 5 vs 7 and 5 vs 2, so A5-ON is not worse on that metric). The mission
stitching still contains duplicate Introductions in both arms; that is a
separate artifact-stitching issue.

At 23:23 the A5 feature was enabled in `config/research/w5_production_armed.json`:
`mission.plainTextOnly=false`, `mission.outlineInPrompt=true`,
`io.decomp.graphWindow=true`, `io.decomp.graphRadius=1`,
`io.memeProducer.enabled=true`. A4 `io.decomp.enabled` remains true and the
mission temperature remains 0.35; this is the A5 graph-window feature on top of
the production profile, not the full research temperature/A4-off profile. The
gateway was restarted; a fresh 24h run `post-a5-20261221` was started.

## Subagent automation

The DeepSeek Harness RSI autostart is now automated:

- DSH headless overlay `E:\phx_rsi_subagent_20261220\shared\rsi_flu.patch.yml`
  configures provider `flu`, model `deepseek-v4.1-flash-1214`;
- `rsi_autostart.ps1` resolves the stored `FLU_API_KEY` without printing it,
  checks for an active controller, and starts a DSH headless RSI controller;
- the controller prompt (`rsi_controller_prompt.md`) spawns one lane subagent
  per lane, with no human approval and no production edits;
- Windows task `PhoenixRsiHarnessAutostart` runs every 10 minutes; the first run
  at 23:26 launched controller PID 82816. The script skips if a controller is
  already active. The old lane agent sessions are not required for this path.
