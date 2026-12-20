# Phoenix hot-reload MVP — config / feature flags (v10.2)

Status: **config/feature-flag hot reload implemented and tested; true C++ code
hot swap is explicitly out of scope.** No feature is enabled by this work and
`config/phoenix.json` defaults are unchanged. Work was done in a full physical
copy of production, not in a git worktree.

## 1. Scope

The MVP makes feature flags that already exist in the runtime hot-reloadable
from `config/phoenix.json`, without restarting the gateway:

| Feature flag | Consumer | Default | Reload coverage |
|---|---|---|---|
| `io.matrix.direct` | `matrixDirectEnabled()` in `external_mixed_modal_io.cpp` | false | already resolved per packet; now gets fresh snapshot automatically |
| `io.decomp.graphWindow` (and `io.decomp.*` knobs) | `GatewayServer::buildMissionOutline` / A4 path in `main_hub_parts/116_section_tail.inc` | false | startup-cached helper changed to generation-aware `io::decomp::live()` |
| `io.lineageHostHook.enabled` (C21 host hook) | `LineageHostHook` / `meme_lineage_host_hook.cpp` | false | first-use configuration changed to refresh on config generation |
| `main.configHotReload` (legacy watcher switch) | gateway startup | true (existing) | existing default preserved |
| `main.configHotReloadOptIn` (deployment opt-in) | gateway startup | false (absent in production config) | watcher starts only when both this and the legacy switch are true |

The same mechanism also covers the immediate knobs validated in the hot-key
schema: `io.matrix.enabled`, `io.matrix.requireDelivery`, `io.decomp.enabled`,
`io.decomp.send128`, `io.decomp.unitQueryDim`, `io.decomp.maxHitsPerFrame`,
`io.decomp.minWeight`, `io.decomp.graphRadius`, `io.decomp.aliasTable`,
`io.decomp.audioEnv.*`, and the other `io.lineageHostHook.*` fields.

**Deployment opt-in:** the production merge keeps hot reload off. The gateway
installs the watcher only when `main.configHotReload` (legacy switch, default
true) **and** `main.configHotReloadOptIn` (default false, absent from the
production base config and profile) are both true. The opt-in is read at
gateway startup, so turning it on requires the deployment restart. No config
file is changed by the merge itself.

### Non-goals for this MVP

- **No true code hot swap.** Replacing compiled code, shared libraries or
  call sites while the process is running is out of scope. Config/feature flags
  are the supported hot-update surface.
- No feature is turned on. Production defaults and the production config file
  are not edited.
- No A/B runs, no production restart, no change to the human-verification
  gate, and no push.
- Authentication settings, model weights, thread counts and other
  startup-only values are not made hot in this MVP. They keep their current
  semantics.

## 2. Reload engine

`phoenix_config.hpp` is the single source of truth.

### 2.1 Atomic snapshot and readers

- The merged config is held in
  `std::atomic<std::shared_ptr<const nlohmann::json>>`.
- Every `cfg`, `cfgOr`, `resolveConfig`, `resolveConfigAsString` and the new
  `findJson` acquire the shared pointer for the lifetime of the read. A reload
  never mutates an object a reader is using.
- `findJson` returns an owning copy for callers that need a value after the
  call. The old raw `getJsonPtr` escape hatch was removed; `raw()` returns a
  copy. This closes a use-after-swap hole in the previous implementation.
- A monotonic `generation()` is bumped **after** each successful snapshot
  swap. Subsystems with startup caches snapshot their resolved values per
  thread/generation instead of polling the JSON tree.

### 2.2 `reloadNow()` and `reloadIfChanged()`

`reloadNow()` (serialized by a mutex):

1. Read the base file with a stability check (size and mtime before/after the
   read; up to 3 attempts with a short retry on a half-written/invalid JSON
   document).
2. Parse the JSON and require an object root.
3. Re-read the optional research profile the same way. A failed profile read
   logs a warning and keeps the previous profile; the base reload continues.
4. Deep-merge base → profile → feature-tab overlay.
5. Validate the hot-key schema (below).
6. Capture the previous snapshot, compute changed hot keys, and swap in the new
   snapshot only after all checks pass.

`reloadIfChanged()` is the watcher entry point:

- It compares a content fingerprint (exists/size/FNV-1a hash) of the base and
  profile files against the **last attempted** fingerprint, and drains the
  signal-safe reload request flag. Hashing a tens-of-KiB config every poll is
  intentional: it avoids missed edits when the filesystem timestamp tick is
  coarse or two writes happen in the same tick. The last-seen fingerprint is
  recorded from the exact bytes that were parsed, so a write landing between
  the read and the swap is picked up on the next poll instead of being
  swallowed. Failed attempts are not retried every polling interval; the next
  file write or an explicit reload/SIGHUP retries.
- When the snapshot is unchanged (for example a touch-only edit or a SIGHUP
  with no edit), the reload is still applied and logged with
  `contentChanged=false`.

### 2.3 Validation and last-good fallback

The reload validates the JSON type of every present hot key:

- bool: `main.configHotReload`, `main.configHotReloadOptIn`,
  `io.matrix.{enabled,direct,requireDelivery}`,
  `io.decomp.{enabled,graphWindow,send128}`,
  `io.decomp.audioEnv.enabled`, and the C21 boolean switches;
- integer/number/string: the immediate `io.decomp.*` and C21 path knobs listed
  in the schema.

A wrong type rejects the **whole** reload (not just that key). Any parse
failure, stat/open failure, root-type failure or schema failure leaves the
previous snapshot, generation and runtime flags untouched. The rejection is
logged and the reason is returned in `ReloadResult::error`. Unknown keys are
accepted for forward compatibility.

Log formats:

```
[config] hot reload applied generation=N contentChanged=true changed=[io.matrix.direct:false->true ...] path=...
[config] hot reload rejected: invalid type for io.matrix.direct (expected bool); keeping generation=N (last-good)
```

### 2.4 Watcher and SIGHUP

- `startConfigReloadWatcher(shouldStop, intervalMs=2000)` is the single watcher
  loop shared by the gateway and the probe/tests. The gateway's default 2 s
  cadence is unchanged. The gateway starts it only when
  `phoenix::configHotReloadOptedIn()` is true (both the legacy switch and the
  deployment opt-in key); the probe/unit tests can start it directly.
- The opt-in is read at gateway startup and is not itself hot-toggleable: use
  the deployment restart to opt in or out.
- On POSIX a SIGHUP handler only sets an atomic request flag
  (`requestReload()`); the watcher thread performs the file I/O, validation and
  hook application. On Windows there is no SIGHUP, so the file watcher is the
  trigger (an explicit `reloadNow()`/`requestReload()` is also available to
  code/tests).
- The watcher invokes the registered reload hook only after a successful swap.
  Hook exceptions are caught and logged; they cannot crash the gateway.

### 2.5 Environment precedence

`resolveConfig(path, fallback, ENV...)` still gives environment variables
highest priority. If a target environment variable is set, editing
`config/phoenix.json` cannot override it. The MVP does not change that policy;
the proof script clears the three relevant env vars and the probe reports that
they are absent.

## 3. Consumer integration

- **`io.matrix.direct`**: `matrixDirectEnabled()` already calls
  `resolveConfig` on every image/audio packet. No consumer code change is
  needed; the atomic snapshot swap makes it hot.
- **`io.decomp.*`**: `io_decomp_config.hpp` adds `live()`. It holds a
  thread-local `Config` plus the generation at which it was resolved, and
  re-resolves only when the global generation moves. The gateway's
  `ioDecompConfig()` helper now returns this live view. The existing
  `load()` remains the one-shot startup banner/test resolver.
- **C21 host hook**: `LineageHostHook` records the config generation and
  refreshes lazily from `loadHostHookSettings()` in
  `observe*()/enabled()/status()`; the gateway reload hook also calls
  `refreshFromConfig()`. Reconfiguration only happens when the effective
  settings differ, so an unrelated config reload does not reset C21 counters or
  reload its side table.

## 4. Concurrency argument

- Readers use an atomic `shared_ptr` load; the pointed-to JSON is immutable.
- All mutations of `base_`, `profile_`, last-seen file fingerprints and the
  snapshot happen under one reload mutex; `reloadNow()` and `reloadIfChanged()`
  cannot interleave.
- The signal handler only performs a lock-free atomic store.
- The reload hook is copied under its own mutex and invoked outside it.
- Consumer caches (`io::decomp::live()`) are thread-local and keyed by the
  snapshot generation, so no cross-thread mutable cache exists.
- The C21 hook's settings/caches are guarded by its existing mutex; refresh is
  performed under that mutex.

The unit tests exercise concurrent readers during repeated swaps. This is a
functional race check; a ThreadSanitizer run is not available in the Windows
MSYS2 build used here and is left as a CI follow-up.

## 5. Verification plan

- Build: focused probe + gtest build (no production binary restart, no
  `compile.bat` because it taskkills every `phoenix_main.exe`).
- Unit tests: `tests/gtest/unit/runtime/test_config_hot_reload.cpp`.
- Integration proof: `tools/hot_reload_mvp_proof.py` drives
  `tools/hot_reload_probe.cpp`; the probe runs the shared watcher and the real
  flag resolvers in one PID. The script writes a config change, checks the
  flags flip, writes invalid JSON and a wrong-typed flag (last-good remains),
  then rolls the flags back — all without a restart. Evidence is written to
  `research/hot_reload_mvp/evidence/`.

## 6. Rollback

Runtime rollback is just the inverse config write; the same watcher applies it
with no restart (the proof includes this step). Code rollback uses the local
git rollback branch/tag created at the baseline commit in the copy; no push is
performed. No production default or config value is changed by this work.
