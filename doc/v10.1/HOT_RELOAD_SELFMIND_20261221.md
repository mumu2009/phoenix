# Hot reload: selfMind/A5 diagnosis and fix (2026-12-21)

## What was actually verified

`research/hot_reload_mvp/evidence/stage_merge/proof.json` verifies same-PID
false→true→false toggles for `io.matrix.direct`,
`io.decomp.graphWindow` and `io.lineageHostHook.enabled`, plus invalid-JSON and
wrong-type rejection, with the production config untouched. It is a proof of
the watcher/atomic-snapshot mechanism, not a proof that every cached subsystem
reloads.

## Gaps found

1. `CognitionAutonomyManager::selfMind_` is configured in the constructor from
   `selfMind.*` and is replayed by `configureStudy`, but the gateway reload hook
   did not re-apply `selfMind.*`. Changing the config therefore had no effect
   until a restart.
2. `mission.outlineInPrompt` is read live by the mission prompt path, but was
   not in the hot-key validation schema, so an invalid type was not rejected by
   the validator and it did not appear in `changedHotKeys`.
3. The production config already has `main.configHotReload=true` and
   `main.configHotReloadOptIn=true`; the watcher is correctly gated by those two
   keys. The running gateway's config was not changed by the proof.

## Repairs

- `phoenix_config.hpp`: hot-key schema now includes `mission.outlineInPrompt`
  and `selfMind.{enabled,name,learningRate,corpusPath,learnFromLiveTurns,
  holdoutEvery}`.
- `main_hub_parts/111_class_gatewayserver.inc`: the accepted-reload hook now
  re-applies the same selfMind payload (`cognitionManager_.configureSelfMind`)
  and includes selfMind in its log line. C21 hook refresh and the existing
  AGI/subconscious/study/autonomyLoop reapply remain.
- Production opt-in remains true in the untracked local `config/phoenix.json`;
  no new gate was added. Activation needs the rebuilt binary and a controlled
  gateway restart; the 24h sampler is restarted from that point.

Verification target after rebuild: change `selfMind.name` (or
`learnFromLiveTurns`) in the live base/profile, observe
`[config] hot reload applied ... selfMind`, confirm the gateway PID is unchanged,
and confirm the value through the autonomy/selfMind status route. The A5
`mission.outlineInPrompt` toggle is read live and should appear in the change
list; no restart.

## Same-PID smoke result (new binary)

The rebuilt binary was first run in an isolated scratch root (port 5393, own
runtime/base-dir) using `smoke_selfmind_hotreload.ps1`. It passed:

- `/api/self/status` before change: `"name":"self"`;
- change `selfMind.name` on disk: after ~5s the same PID reported
  `self-hot-test-20261221`;
- restore on disk: after ~3s the same PID reported `self`;
- stdout: `[config] hot reload applied generation=2 ... changed=[selfMind.name:
  "self"->"self-hot-test-20261221"]` and generation=3 for the restore, followed
  by `[config] hot reload applied (agi/subconscious/study/selfMind/autonomyLoop/
  C21)`.

The isolated health and `/api/phoenix/self-call` checks also passed (401 without
token, 400 with missing text, 200 with a real nested self-call).

## Production overlay nuance (20:57 check)

The production gateway runs the base `config/phoenix.json` plus
`config/research/w5_production_armed.json`. A same-PID test that changed only
`selfMind.name` in the base was correctly shadowed by the profile's
`selfMind.name="self"`; the activation was not a failure. Editing the active
profile produced the same-PID transition `self` → `self-prod-profile-hotcheck-
20261221` → `self` on PID 113840, health stayed true, and the generation
advanced. Both files were restored byte-for-byte and health checked. Operational
rule: for production hot reload, edit the active overlay (the watcher tracks
both base and profile); a base value that the profile supplies will not take
effect.
