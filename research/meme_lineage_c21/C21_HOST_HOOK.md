# C21 — first feature-guarded, default-off, read-only host hook for new-artifact lineage carrier evidence (2026-12-19)

Status: **host-hook stage complete; feature-guarded, default-off, read-only**.
0 API/A-B calls, 0 synthetic data, 0 C19 use, 0 promotion. The human-verification
gate is unchanged (`required=true`, `verified=false`; promotion-eligible events
0). The production gateway was not restarted, stopped or reconfigured.

## 1. Lineage and workspace

- Production baseline and rollback point before C21:
  `64cde8b27d31dd2deca3c4a0c71f78d5db431bb0`
  (`research(c20): add production merge report`).
- New full physical copy (not a worktree, no alternates, local `.git`):
  `E:\phx_data\research\meme_ai_lineage_app_c21_20261219\repo`.
  It was created with `git clone --no-local --no-hardlinks --branch main` from
  `E:\079\v6.0Alixander\phoenix`; HEAD was `64cde8b` with a clean tracked
  worktree. Build inputs copied from production for the isolated full build:
  `outsides`, `poppler-25.12.0`, `Python314`, `config`, `build\conan_home`;
  `runtime_store` and `GGUF_models` were new empty directories.
- Production merge is local history only, **no push**:
  - code/test/config commit (code commit):
    `642412da73527d2f072f1bafd087a51e3efe96e2`;
  - this report is added by a follow-up report commit on top of the code
    commit.
- Rollback retained in production local git: branch
  `c21-rollback-64cde8b` at `64cde8b` (and the original commit is always
  reachable).

## 2. What C21 adds

C21 is the first **host-side** seam after C20. It is deliberately minimal:

| Path | Change |
|---|---|
| `meme_lineage_host_hook.hpp` | New header: `HostHookSettings`, `LineageHostHook`, `loadHostHookSettings()`; default-off contract. |
| `meme_lineage_host_hook.cpp` | New implementation: lazy config, read-only side-table load, strict new-artifact mirror check, separate carrier-evidence emitter, runtime_store output guard. Uses its own SHA-256; no store access. |
| `meme_producer.cpp` | After `appendArtifact` writes a **new** artifact line, calls the hook only when that line already has `lineage_binding` or `event_id`. The hook is not called for ordinary lineage-blind artifacts. |
| `compile.bat`, `compile_gtest.bat` | Add `meme_lineage_host_hook.cpp` to `COMMON_SOURCES` (full host build/test build lists). |
| `config/phoenix.example.json` | Add `io.lineageHostHook.*` with every switch off by default. |
| `research/meme_lineage_c21/` | Real-data test, C++ probe, evidence and this report. |

No `main.cpp`, `111_class_gatewayserver.inc`, `116_section_tail.inc`, HTTP route,
server default, `memetic_frame.*`, `memetic_generator.*`, `meme_producer.hpp`,
`replica_trace.hpp`, `memetic_existence.hpp`, sidecar or C20 verifier was
changed. Host startup is not changed: the hook configures itself lazily on the
first observed new artifact. With the flag off, that path does nothing.

## 3. Config gate (default off)

Tracked defaults in `config/phoenix.example.json`:

```json
"io": {
  "lineageHostHook": {
    "enabled": false,
    "sideTablePath": "",
    "outputDir": "",
    "observedInApplication": false,
    "allowRuntimeStoreWrites": false
  }
}
```

Code defaults are identical (`io.lineageHostHook.*` lookups all fall back to
false/empty). Environment overrides, if explicitly set:
`AI_LINEAGE_HOST_HOOK_ENABLED`, `AI_LINEAGE_HOST_HOOK_SIDE_TABLE`,
`AI_LINEAGE_HOST_HOOK_OUTPUT_DIR`,
`AI_LINEAGE_HOST_HOOK_OBSERVED_IN_APPLICATION`,
`AI_LINEAGE_HOST_HOOK_ALLOW_RUNTIME_STORE_WRITES`.
The production local `config/phoenix.json` was left untouched; its absent key
therefore resolves to `enabled=false`.

## 4. Hook behavior and invariants

When `io.lineageHostHook.enabled=false` (the default):

1. no side table is opened or loaded;
2. no output directory is created and no evidence line is written;
3. the hook API returns false/inert;
4. normal `MemeProducerService` artifacts are unchanged occurrences, because
   they do not carry a C18 lineage binding.

When explicitly enabled:

1. `sideTablePath` and `outputDir` must both be non-empty, otherwise the hook
   fails closed;
2. the C17/C20 side table is read-only; the header is checked
   (`application-lineage-side-table/1`, `key=event_id`, `read_only=true`) and
   entry count must match;
3. only a **new** artifact that already carries an explicit C18 binding
   (`event_id`, `parent_event_id`, `carrier_id`, `carrier_digest`,
   `lineage_identity`, `lineage_binding.new_artifact_only=true`,
   `retroactive_injection=false`) is considered;
4. the artifact's event/carrier/lineage fields must exactly mirror the
   side-table entry; label-only or unbound artifacts are refused, never joined
   by label;
5. the hook emits one separate `carrier-evidence/2` record per new artifact,
   with its own SHA-256 of the exact artifact record and whole-file SHA-256;
   the artifact file itself is **never modified**;
6. no `MemeHit`, `FrameMemeSet`, `ExtractorRegistry`, `fuseMemeSets`,
   generator, entropy ledger, `replica_trace` or `memetic_existence` field is
   added or changed;
7. no existing runtime artifact is scanned, rewritten, backfilled or
   retroactively injected;
8. evidence output is a new file under
   `<outputDir>/evidence/lineage_host_hook_carrier_evidence.jsonl`; an
   `outputDir` containing a `runtime_store` path component is refused unless
   `allowRuntimeStoreWrites=true` (default false);
9. evidence kind is `research_producer_artifact` (observed false) unless the
   artifact itself declares `lineage_binding.artifact_kind=application_artifact_observed`
   **and** `observedInApplication=true` is explicitly configured. The default
   therefore does not claim a production-observed transmission;
10. evidence is not identity and the promotion gate is untouched. No
    promotion field is produced or flipped.

The C20 side table, C18 artifacts and production runtime artifacts are
byte-unchanged by this stage.

## 5. Build and test

### 5.1 Full application build (isolated copy)

```text
cd E:\phx_data\research\meme_ai_lineage_app_c21_20261219\repo
set PHOENIX_KEEP_LLAMA=1
set PHOENIX_NEW_BUILD=1
compile_c21_isolated.bat
```

`compile_c21_isolated.bat` is the copy's `compile.bat` with only the three
`taskkill` lines replaced by no-op echo lines. The stock production `compile.bat`
taskkills `phoenix_main.exe`/`llama-server.exe` by image name; it was **not**
run in production or against the production runtime. `PHOENIX_KEEP_LLAMA=1`
skipped the unrelated llama-server rebuild. Full build result: **build OK
(exit 0); `phoenix_main.exe`, `bug_shooter.exe` and `phoenix_sql_cli.exe`
compiled successfully; 0 build errors**; the log has 126 warnings, all from
existing/third-party code (Python deprecation, OpenCV headers and similar) and
none from `meme_lineage_host_hook.*` or `meme_producer.cpp`. Log:
`build\tmp\c21\full_build.log` in the copy; binary `phoenix_main.exe`:
**50,234,338 bytes**, SHA-256
`d0b7442a359d1e289a6b91d8d669ce791f63d081f47b8b0fb3d5267bd8795645`
(PE hash can vary with build timestamp). The pre-existing non-fatal BitNet
smoke warning and headers-only outsides-adapter warning are build-host facts,
not C21 changes.

### 5.2 C20 real-data test (baseline, before C21 files were added)

`research/meme_lineage_c20/meme_lineage_c20_merge_test.py` on the untouched
`64cde8b` copy: **45/45 checks passed**, `ok=true`. Real result: 3 positive
C18 producer joins, 3 binding-verified, 3 full verified research-producer
artifacts, 0 fixture, 0 observed-application, 0 joined-but-binding-failed; fresh
producer byte-identical; side-table rebuild byte-identical; production runtime
scan still 0 carrier-evidence fields in 608 artifact lines / 4,434 hits.

After C21, the same unchanged test reports **43/45**: all real-data join,
negative-control, fresh-producer and C13 rebuild checks still pass; the two
intentionally stale assertions are `only_research_c20_files_changed_vs_a5a1036`
and `host_and_data_layer_unchanged`, because C21 deliberately adds the host hook
to `meme_producer.cpp` / build lists / config and adds a new research directory.
That is the expected boundary of this stage, not a real-data regression.

### 5.3 C21 real-data test

`research/meme_lineage_c21/meme_lineage_c21_host_hook_test.py`:
**22/22 checks passed (`ok=true`)**, run after the full application build. It
uses only real C13/C17/C18 data and covers:

| Check | Result |
|---|---|
| Config default: enabled false, empty paths, observed false, runtime-store writes false | pass |
| Lazy default path: no side-table load, no output, 0 emissions | pass |
| Explicit false + missing side table: inert, no load, no output | pass |
| Enabled on real C18 new artifacts: 3 evidence records emitted | pass |
| Separate evidence file, schema `carrier-evidence/2`, producer kind, observed false, fixture false | pass |
| C20 verifier accepts hook evidence: 3 joined, 3 binding-verified, 3 full verified producer artifacts, 0 observed, 0 fixture, 0 binding failures | pass |
| Unbound real label-only artifact refused (no inferred lineage) | pass |
| `outputDir` under `runtime_store` refused by default | pass |
| Production runtime artifacts still lineage-blind: 44 JSONL files, 608 artifact lines, 4,434 hits, 0 carrier fields | pass |
| MemeHit / FrameMemeSet / generator / replica_trace sources unchanged vs `64cde8b` | pass |
| Config example gates hook off | pass |

Committed evidence under `research/meme_lineage_c21/evidence/`.

After the production merge, the same C21 test was run against the merged
production tree (source/config checks on production; probe binary from the
identical copy build; output redirected to the C21 copy): **22/22 checks passed**
(`evidence/postmerge_c21_test_report.json`). This also verified the merged
production `C21_HOST_HOOK.md`-stage sources and config default.

## 6. Default-off proof (explicit)

1. **Code default**: all five settings default to false/empty in
   `loadHostHookSettings()`; no flag means no side-table load and no write.
2. **Config default**: `config/phoenix.example.json` has
   `io.lineageHostHook.enabled=false`; production local config has no key, so
   the same code default applies.
3. **Lazy path**: the probe runs the lazy hook with no explicit configure; it
   reports `enabled=false`, `side_table_loaded=false`, `evidence_emissions=0`
   and creates no output directory.
4. **Explicit false with missing side table**: no file is opened; no output; no
   error promoted to an active path.
5. **Normal host path**: the `appendArtifact` call site is skipped for ordinary
   runtime artifacts (no `lineage_binding`/`event_id`), so even an enabled
   configuration does not invent a binding.
6. **Production runtime**: read-only scan remains 44 JSONL files / 608 artifact
   lines / 4,434 hits / 0 carrier-evidence fields; no C21 evidence file is
   written into production runtime store.

## 7. Merge to production and 5096 health

- Production HEAD before merge: `64cde8b...`; working tree clean.
- Applied the C21 code/test/config patch and new research files; committed as
  `642412da73527d2f072f1bafd087a51e3efe96e2`, then this report as a follow-up
  commit. Local history only; **no push**.
- Pre-merge and post-merge `/api/health` on `http://127.0.0.1:5096`:
  HTTP 200 `{"ok":true,"service":"phoenix-gateway",...}`; the same gateway PID
  `111328` remained listening throughout. No restart, no stop, no rebuild of
  the production binary, no runtime_store write by the merge.
- The merge only changes tracked source/config/research files; the running
  production process keeps its already-loaded binary.

## 8. Rollback

- Local rollback branch `c21-rollback-64cde8b` points at `64cde8b`; no push.
- Safe code rollback: `git -C E:\079\v6.0Alixander\phoenix revert <code-commit>`
  and then revert this report commit; or reset a review branch to the rollback
  ref.
- No gateway restart is needed for rollback. The hook is default-off and the
  running process is unaffected by these offline source changes.

## 9. Remaining gaps (not closed by C21)

- Production-observed boundary remains open: C21 proves the host emission seam
  on real new artifacts that already carry an explicit C18 binding. It does not
  invent a binding for normal runtime `MemeHit` artifacts. No
  `application_artifact_observed` claim was produced.
- No host producer in C21 creates new C18-bound runtime artifacts yet; that is
  the next separate step. Normal runtime artifacts still lack event/carrier
  fields (production scan 0).
- Only the real C18 3-of-1,576 event projection was used; C21 does not expand
  coverage.
- The host hook does not itself reconstruct carrier bundles from git; it
  preserves/checks the explicit new-artifact binding and emits evidence. The
  C20 verifier remains the binding/join authority.
- No A/B, API, full RDK/gtest build, default flip, or promotion was performed.
  Human verification remains required and false.

## 10. Files

- `meme_lineage_host_hook.hpp` / `meme_lineage_host_hook.cpp`
- `meme_producer.cpp` (new-artifact call site only)
- `compile.bat` / `compile_gtest.bat` (add hook source)
- `config/phoenix.example.json` (default-off config)
- `research/meme_lineage_c21/meme_lineage_c21_host_hook_test.py`
- `research/meme_lineage_c21/c21_hook_probe.cpp`
- `research/meme_lineage_c21/C21_HOST_HOOK.md` (this report)
- `research/meme_lineage_c21/evidence/` (test report, default-off proof, hook
  evidence, C20 verification audit, baseline C20 report)
