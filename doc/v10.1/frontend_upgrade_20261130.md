# Frontend upgrade — client-side load reduction + customer UI (v10.3, 2026-11-30)

Status: **isolated build complete, measured and verified; production NOT restarted,
NOT rebuilt, NOT flipped.** The live gateway (`:5096`, pid 23536) and its
frontend child (`:5081`, pid 12788) were only read through (GET) during the
measurements; neither was stopped, restarted or reconfigured. `compile.bat`
was not run; no git commit. The backend API is unchanged (no route, payload,
header or config change).

This round restarts the interrupted 2026-11-27/28 attempt as a focused task:
finish a working isolated build, fix the remaining defects, measure before/after
on isolated frontend instances, and document activation/rollback. The bulk of
the v10.3 source was already present in the working tree from that attempt; this
round rebuilt it from source, fixed three defects found by headless testing,
added the measurement evidence, and wrote this document.

Round date: 2026-11-30 (+08:00). Build under test:
`main.b98eecc9.js` (93.31 kB gzip, 307 513 B raw, sha256
`56764cff7112cf1fb46101a32cc83ff5b0d9da527a90f88f30c65eda50df6bca`), CSS
`main.1a8ddd47.css` (7.86 kB gzip). Tests: **52/52 pass**
(`npm test -- --watchAll=false`).

---

## 1. TL;DR — the request reduction is 70–81 % (well above 20 %)

Same browser harness, same read-only backend, 60 s chat window then 45 s Mission
window, cache disabled for the measured navigation:

| Metric | Before (git HEAD build) | After (v10.3) | Change |
|---|---|---|---|
| Backend requests on Chat, 60 s | **10** | **3** (2–4) | **−70 %** |
| Backend requests on Mission, 45 s | **16** | **2** | **−87.5 %** |
| Backend requests, both windows (105 s) | **26** | **5** | **−80.8 %** |
| Chat payload bytes, 60 s | 13 615 B | 5 024 B | −63.1 % |
| Mission payload bytes, 45 s window | 3 029 971 B (healthy run) | 3 059 B | −99.9 % |
| First Mission visit, incl. one-time full payload | 4 549 470 B wire | 1 508 000 B wire | −67 % |
| Mission bytes per 5 min with the page open | ≈30.2 MB wire | ≈1.51 MB wire | −95 % |
| First contentful paint (FCP) | 190 ms median | 76 ms median (56–844) | −60 % (very noisy) |
| Composer ready (app interactive) | 222 ms median | 246 ms median | ≈ unchanged (+11 %, noise) |
| Main bundle | 91.41 kB gz / 326 260 B raw | 93.31 kB gz / 307 513 B raw | +1.9 kB gz / −5.8 % raw |
| CSS | 3.41 kB gz | 7.86 kB gz | +4.45 kB gz |

FCP is reported because it was requested, but it is **not** an app-ready win:
the after build paints a static boot splash before the JS parses, and one
after arm measured FCP 844 ms while the composer was already interactive at
246 ms (machine load). Use composer-ready for the honest comparison; it is
statistically unchanged (222 → 246 ms), as reported in §6.

**Explicit answer to the requested number: backend request count fell from 26
to 5 per 105 s (−80.8 %), and from 10 to 3 per 60 s on Chat (−70 %). It is
not below 20 %.**

---

## 2. What changed

The complete v10.3 UI is in the working tree. Files:

| File | Role |
|---|---|
| `src/lib/poll.js` | one scheduler + TTL cache + conditional GET + content hash; per-resource counters |
| `src/lib/resources.js` | the single, auditable list of background resources and their budgets |
| `src/lib/LiveData.jsx` | React entry point; subscribes once; derives series/rates/health |
| `src/lib/metrics.js` | pure math: deltas, EWMA, p50/p95, ring buffers, sparkline, health verdict |
| `src/lib/i18n.jsx` | zh/en dictionary (~150 keys) + provider + persisted toggle |
| `src/components/HealthOverview.jsx` | the “what is the system doing now” header |
| `src/components/ImagePanel.jsx` | image attach + visual-search results (thumbnails/scores/states) |
| `src/components/MissionPage.jsx` | mission overview/detail/control, all filtering local |
| `src/components/ChatView.jsx`, `Sidebar.jsx`, `StatusRail.jsx`, `ShortcutsDialog.jsx`, `ui.jsx` | page shell and small UI primitives |
| `src/App.js`, `App.css`, `index.js`, `index.css`, `public/index.html`, `public/manifest.json`, `App.test.js`, `api/client.js` | app shell, boot splash, theme, API primitives |

This round’s own edits on top of the interrupted attempt:

1. `src/lib/resources.js` — `MISSION_FULL` is no longer written to
   `localStorage`. On the 2026-11-30 production state the full mission payload
   is **15.9 MB decoded**; the write exceeded the quota after stringifying the
   whole object, so it bought nothing. The in-memory 5-minute TTL still dedupes
   repeat visits inside one SPA session.
2. `src/components/ImagePanel.jsx` — the backend returns `id` = file stem and
   `label` = parent folder; every tile showed the useless folder name
   (“gallery”). Tiles now prefer `id`, so they show e.g. `n01443537_101`.
3. `src/components/ImagePanel.jsx` + `src/lib/i18n.jsx` — a vision-disabled /
   no-gallery response (HTTP 400 or 403) is a configuration state, not a red
   “Bad Request” banner. It now renders the quiet hint
   “视觉检索不可用…” (“Visual search unavailable…”) with the server reason in
   the tooltip; only real 5xx/network failures keep the red banner.
4. `src/api/client.js` — the doc pointer in the `pollGet` comment now names
   this document.

`src/api/client.js` keeps the read-only GET helpers for every endpoint, but no
component polls `/api/mission/status` (full), `/api/cognition/autonomy/status`
or `/api/monitoring/stats` any more. `resources.js` is the complete list of
periodic requests the UI can make.

---

## 3. Implementation

### 3.1 Local cache + conditional refresh (status / mission)

`src/lib/poll.js` is a dependency-free `PollHub` singleton:

* **One timer** (`1 s` pump) for the whole app; components never own
  `setInterval`. A tab with no subscribers stops requesting immediately.
* **Per-resource TTL + jitter**: `/api/status/panel` and `/api/system/status`
  every 30 s (jitter ±10 %, backoff ceiling 180 s); `/api/safety/estop/status`
  every 60 s and only while the Mission page is mounted; the full
  `/api/mission/status` is **manual only** (`auto: false`) with a 5-minute
  in-memory TTL.
* **First paint from cache**: panel/system are persisted to `localStorage`
  (versioned keys) and restored on boot, so the first screen paints from the
  last-good payload while the background refresh runs. A stale badge says so.
* **Conditional GET**: `pollGet` sends `If-None-Match` / `If-Modified-Since`
  when a validator is cached and treats `304` as “no body”; the current
  Phoenix handlers do **not** emit `ETag`/`Last-Modified` (the endpoint probe
  recorded empty headers), so today this degrades to a plain GET plus the hash
  diff, with zero behavioural dependency on the header. Adding validators is a
  backend change and was intentionally not made.
* **Content hash, zero-render notifications**: FNV-1a over the JSON body; a
  subscriber is woken only on the first network check or when the hash
  changes. An unchanged payload costs one request and **zero React renders**
  (`savedRenders` counter). When it does change, React reconciles and only the
  changed DOM nodes are written.
* **Failure handling**: exponential backoff (2×, capped at 8× the interval),
  an `offline`/stale badge instead of a request storm, and an `online` event
  that refreshes due resources once, staggered.
* **Hidden tabs make zero requests**; returning to the tab refreshes due
  resources once, staggered.
* **Measurement hook**: `window.__PHOENIX_HUB__.stats` / `.totals()` exposes
  requests, 304s, bytes, errors, changed and skipped renders per resource; the
  header renders the same counters as “client-side load”.

Budget after the change (visible tab):

| Resource | Cadence | Measured in 60 s Chat | Measured in 45 s Mission |
|---|---|---|---|
| `/api/status/panel` | 30 s | 1–2 | 1 |
| `/api/system/status` | 30 s | 1–2 | 1 |
| `/api/safety/estop/status` | 60 s, Mission page only | 0 | 0 (1 on page entry) |
| `/api/mission/status` (full) | manual, 5 min TTL | 0 | 0 (1 on page entry) |
| `/context/hint` | one per assistant turn | 0 (no turn sent) | 0 |
| Mission deliverable | detail tab only | 0 | 0 |

### 3.2 Derived metrics computed in the browser

`src/lib/metrics.js` + `src/lib/LiveData.jsx` derive everything from the two
small aggregate payloads and from local samples:

* request rate from the gateway’s monotone controller counters (delta / dt,
  with counter-reset guard and EWMA smoothing),
* WAL growth per minute and pressure rate per minute from successive samples
  (minimum 15 s window so a checkpoint is not reported as a spike),
* rough **p50/p95** from the last 60 chat latencies recorded locally
  (`recordChatLatency`, `localStorage`), instead of calling any stats endpoint,
* estimated time-to-ceiling from pressure + pressure rate,
* bounded ring buffers (60 samples) for CPU, RSS, request rate, WAL rate and
  pressure; persisted so reloads paint the charts immediately,
* a transparent health verdict from gateway HTTP, llama liveness, S1 verdict,
  running missions and pressure (the same facts are visible as chips next to
  it).

No `/api/monitoring/stats`, `/api/cognition/autonomy/status` (270 kB) or
per-panel autonomy polling is issued by the UI.

### 3.3 Customer-facing UI

* **“系统正在做什么” header** (HealthOverview): health verdict + score,
  gateway/inference/missions/rows/stability chips, CPU/RSS/request-rate/chat-p95/
  WAL cards with sparklines, explicit `更新于` timestamps, a `详情` drawer, a
  “client-side load” footer (`requests · bytes · saved renders · paused while
  hidden`) and a stale-cache badge. Mission state and pressure are visible from
  any page; `rows` and the window-5 placement come from the same payload.
* **Image-search panel** (ImagePanel): attach/preview, index facts
  (`50 indexed · 128d · head ON`), ranked tiles with real thumbnails when the
  deployment exposes `/gallery/<file>` (or a thumb route), an accessible score
  bar and 3-decimal score per hit, a deterministic colour-tile fallback when
  thumbnails are unreachable, a quiet “visual search unavailable / disabled”
  state with the server reason in the tooltip, a “no matches” state, and a red
  banner only for genuine failures.
* **zh/en toggle**: sidebar footer and header, one click, persisted in
  `phoenix.lang`, zh default; every header, nav, mission, image and composer
  string is translated (screenshots in §5).
* Light/dark theme toggle, keyboard shortcuts (`1`–`5`, `?`), skip link,
  skeleton loaders and reduced-motion support are retained.

---

## 4. Measurement method

* Each arm runs its **own** `phoenix_main.exe --frontend-only=1` in its own
  working directory (own auth store, `runtime_store`, port), serving the
  requested `WEB_ROOT`. `/api/*` is proxied **read-only** to the production
  gateway `127.0.0.1:5096`; the probe never POSTs chat/mission mutations.
* Headless Microsoft Edge driven over the DevTools WebSocket by
  `build/tmp/ui1130/ui_probe2.mjs` (no npm dependencies): cold-cache measured
  navigation, `Performance.getEntriesByType('paint')`, Long Tasks, per-request
  status/bytes per path, CDP `Performance.getMetrics`, typing → React commit →
  paint latency, mission nav/filter latency, the hub’s own counters, full HTML
  and PNG screenshots.
* Window protocol: load, 2.5 s settle, screenshot, **60 s Chat window**, then
  click Mission, 6 s settle, screenshot, **45 s Mission window**, screenshot.
  All requests in each window are counted by CDP event index (no clock-domain
  conversion). Same protocol for every arm.
* **Before** = git `HEAD:079project_frontend`, rebuilt from a `git archive`
  into `build/tmp/ui1130/before-head-build` (main `6d975597`, 91.41 kB gz).
  The archived pre-round build `build/tmp/ui2711/before-build` has the same
  main hash and was also run; two arms: `before_1`, `before_2`.
* **After** = the working-tree source rebuilt five times as defects were fixed;
  the final build `main.b98eecc9.js` was measured in `after_final3` (the
  earlier `after_1`, `after_2`, `after_final`, `after_final2` runs agree on the
  2–4 requests/60 s range; only the vision-label/error branches changed).
* Ports: before 5120/5122, after 5121/5123/5125/5128/5130, UI states 5126,
  thumbnails 5127, disabled vision 5129/5131. Production `:5096`/`:5081` were
  never bound, stopped or restarted.
* The shared production backend is noisy (other supervisors/missions run on
  it). Before run 1 saw two `/api/mission/status` 504s, so its mission byte
  figure is low; the table uses the healthy run (run 2) for bytes and both runs
  for request counts. Requests are the robust metric.

Evidence root: `build/tmp/ui1130/evidence/` (one folder per arm, JSON + PNG +
HTML). Comparison images are copied to
`doc/v10.1/frontend_upgrade_20261130_assets/`.

---

## 5. Results

### 5.1 Requests per endpoint

| Page / window | Endpoint | Before | After | Change |
|---|---|---|---|---|
| Chat 60 s | `/api/system/status` | 7 | 1–2 | −71…−86 % |
| Chat 60 s | `/api/status/panel` | 3 | 1–2 | −33…−67 % |
| **Chat total** | | **10** | **2–4 (median 3)** | **−60…−80 %** |
| Mission 45 s | `/api/mission/status` (full) | 3 | 0 (1 manual on entry) | −100 % of the poll |
| Mission 45 s | `/api/cognition/autonomy/status` | 3 | 0 | −100 % |
| Mission 45 s | `/api/safety/estop/status` | 3 | 0 (1 on entry) | −100 % of the poll |
| Mission 45 s | `/api/system/status` | 5 | 1 | −80 % |
| Mission 45 s | `/api/status/panel` | 2 | 1 | −50 % |
| **Mission total** | | **16** | **2** | **−87.5 %** |

### 5.2 Payload bytes

| Window | Before | After | Change |
|---|---|---|---|
| Chat 60 s | 13 615 B | 5 024 B | −63.1 % |
| Mission 45 s window | 3 029 971 B | 3 059 B | −99.9 % |
| Mission entry (one-time 15.9 MB decoded payload) | 3 polls × 1.51 MB wire | 1 × 1.51 MB wire | −67 % on the first visit |
| Mission per 5 min open | ≈30.2 MB wire | ≈1.51 MB wire | −95 % |

The 15.9 MB decoded / 1.51 MB-wire full payload is fetched **once** per
Mission-page entry (5-minute in-memory TTL), because the goal text only exists
there. It is not a poll; it is the largest remaining one-time cost and is
called out in §6.

### 5.3 Load and interaction latency

| Metric | Before (median of 2) | After (median of 5) | Note |
|---|---|---|---|
| FCP | 190 ms (80–300) | 76 ms (56–844) | after paints the static boot splash; range dominated by machine load |
| Composer ready (`__READY__`) | 222 ms | 246 ms | app usability ≈ unchanged (+11 %, within noise) |
| TTI estimate | 190 ms | 276 ms | long-task estimate; noisier after |
| Typing → commit → paint | 13.4 ms | 23.3 ms (6–36) | single synthetic sample, high variance; all < 40 ms |
| Mission nav → paint | 11.8 ms | 2.1 ms | mission page was already code-split |
| Mission filter click → paint | n/a | 14.8 ms | filter stays local (no request) |
| JS script time (60 s Chat) | 16–19 ms | 32–38 ms | more components, still < 1 ms/s |
| JS task time (60 s Chat) | 54–60 ms | 108–134 ms | more UI work, still ~0.2 % duty |

### 5.4 Screenshots

Before (git HEAD build): flat `React App` shell, two independent status polls,
no health header, no hint/image panel, no language toggle.

![Before — chat](frontend_upgrade_20261130_assets/before_chat.png)

Before — Mission overview (polls mission/autonomy/estop every 8–15 s):

![Before — mission](frontend_upgrade_20261130_assets/before_mission.png)

After — “系统正在做什么” header (mission state, rows, health, CPU/RSS/rate/p95/
WAL, client-load savings) on the same backend:

![After — chat / system header](frontend_upgrade_20261130_assets/after_chat.png)

After — Mission overview (all filters local; no polling of the heavy payload):

![After — mission](frontend_upgrade_20261130_assets/after_mission.png)

After — English UI via the zh/en toggle (same page, one click):

![After — English](frontend_upgrade_20261130_assets/after_en.png)

After — light theme:

![After — light theme](frontend_upgrade_20261130_assets/after_theme.png)

After — image search with real thumbnails and scores. The served bundle
expects `/gallery/<file>`; this evidence arm mounts the shipped 50-image
gallery under a static path (the normal deployment must provide `/gallery/`
or a thumb route — see §6):

![After — image search](frontend_upgrade_20261130_assets/after_thumbnails.png)

After — image search unavailable (vision disabled / no gallery): quiet hint,
no red banner; the server reason is in the tooltip:

![After — image search unavailable](frontend_upgrade_20261130_assets/after_image_disabled.png)

### 5.5 Verification checklist

* Build: `Compiled successfully`, main `main.b98eecc9.js` 93.31 kB gzip
  (307 513 B raw, sha256 `56764cff…df6bca`), CSS 7.86 kB gzip.
* Tests: 10 suites / **52 tests passed** (poll hub, metrics, mission page,
  API client, app shell).
* Headless bundle load: `200` for `/`, `main.b98eecc9.js`, CSS, manifest;
  no console errors except the expected thumbnail 404s in the no-gallery arm
  and the expected 400 from the disabled-vision probe.
* `window.__PHOENIX_HUB__` totals on the final arm: 10 requests, 0 errors,
  1 mission-full fetch (15.9 MB decoded), the rest panel/system/estop.
* Production continuity: gateway pid 23536 and frontend child pid 12788 still
  own `:5096`/`:5081` at the end of the round; no restart, no config edit, no
  `compile.bat`, no git commit.

---

## 6. Honest limitations

1. **No HTTP validators from the backend.** `pollGet` supports
   `If-None-Match`/`If-Modified-Since` and handles `304`, but the current
   handlers emit neither header. The measured saving therefore comes from
   client TTL/interval + hash diff, not from 304s. Adding `ETag` (e.g. the
   content hash already computed server-side) would cut bytes further; that is
   a backend change and is out of scope here.
2. **The full mission payload is heavy and still fetched once.** On the
   2026-11-30 state, `/api/mission/status` is **15.9 MB decoded / 1.51 MB wire /
   ~3.7–5.3 s** for 66 missions (the code comment’s old “2.35 MB” is stale and
   was updated). The Mission page needs it for goal text; `?compact=1` is
   smaller (2.4 MB raw) but carries only `goalChars`, not the goal. It is
   fetched once per page entry with a 5-minute in-memory TTL, never polled.
   A future backend round should add goals (or field selection) to the compact
   endpoint; that would remove the last big client cost. Backend unchanged by
   design here.
3. **FCP is noisy and not app-ready.** The median FCP moved 190 → 76 ms, but
   the after range was 56–844 ms: the static boot splash’s paint timestamp is
   dominated by machine/CPU timing (in one arm the composer was ready at
   246 ms yet FCP was 844 ms). Composer-ready is ≈unchanged (222 → 246 ms).
   Do not quote FCP as a responsiveness win.
4. **Single-machine, shared-backend measurements.** The production gateway
   also serves supervisors/missions; mission byte figures can include 504s
   (before run 1). Requests are stable across runs; bytes vary with the
   payload. Sizes are one day’s state; re-measure after big mission growth.
5. **Thumbnails need a deployment mount.** The bundle requests
   `/gallery/<basename>`. The isolated evidence arm mounted the shipped gallery
   under a static path to prove the thumbnail path; in production either copy
   the gallery under the web root as `gallery/` or add a `/vision/thumb` route
   (backend change). Without it the panel correctly renders ranked colour tiles
   with scores, plus the one-line hint.
6. **Production activation was not executed** (forbidden by the task). The
   commands in §7 were exercised in isolation on ports 5120–5131; the
   production restart remains the operator’s step.

---

## 7. Activation and rollback

The frontend server reads `index.html` and the static files **from disk on
every request** (`frontend_server.cpp:5879–5927`), so a UI-only activation does
not strictly need a process restart. Two documented paths:

### 7.0 Preconditions

```
$repo = 'E:\079\v6.0Alixander\phoenix'
# 1) back up the served build (Oct 18 build) first
Copy-Item "$repo\079project_frontend\build" `
          "$repo\build\tmp\ui1130\rollback-served-build-20261130" -Recurse -Force
# 2) confirm which pid owns :5081 (currently 12788, child of 23536)
Get-NetTCPConnection -LocalPort 5081 -State Listen |
  Select-Object LocalPort, OwningProcess
```

### 7.1 Build into the served directory

```
cd "$repo\079project_frontend"
npm ci                      # node_modules already present; skip if offline
npm run build               # writes .\build (react-scripts empties it)
# verify
Select-String .\build\index.html -Pattern 'main\.'
npm test -- --watchAll=false --silent   # expect 10 suites / 52 tests
```

Do **not** run `compile.bat` — no C++ changed and the production binary must
stay as-is.

### 7.2 A. Lowest-risk activation (recommended for a UI-only change)

1. Replace `079project_frontend\build` with the new build (the `npm run build`
   above already did).
2. Hard-reload the browser (`Ctrl+F5`). The next `GET /` reads the new
   `index.html` from disk and loads the new hashed JS/CSS. No process restart,
   no dropped chat stream.
3. Verify: the page title is `079 Phoenix`, the header shows
   “系统正在做什么 / What the system is doing now”, and
   `window.__PHOENIX_HUB__.totals()` exists in the console.

### 7.3 B. Explicit frontend-child restart (if policy requires it)

Stop only the `--frontend-only=1` child and start a replacement with the same
environment the gateway uses. This does **not** touch the gateway or llama:

```
$c = Get-NetTCPConnection -LocalPort 5081 -State Listen
Stop-Process -Id $c.OwningProcess -Force
Start-Sleep 1
$env:FRONTEND_PORT = '5081'
$env:FRONTEND_HOST = '0.0.0.0'
$env:WEB_ROOT      = "$repo\079project_frontend\build"
$env:AI_API_BASE   = 'http://127.0.0.1:5096'
$env:AI_BASE_DIR   = "$repo\runtime_store"
$env:AI_FRONTEND_SUBPROCESS = '1'
$env:AI_FRONTEND_SPAWN_DEPTH = '1'
Start-Process "$repo\phoenix_main.exe" -ArgumentList '--frontend-only=1' `
  -WorkingDirectory $repo -WindowStyle Hidden
```

Caveat: a manually started child is not in the gateway’s job object. While it
owns `:5081` the gateway will not spawn a second one (it skips when the port is
already listening), and the child keeps serving across a gateway recycle; but
if it dies there is no automatic respawn until the gateway restarts. If that
ownership matters, use the gateway wrapper instead: write
`runtime_store\long_run\recycle.request` with `targetPid = 23536` and the
wrapper will recycle its own gateway child, respawning gateway **and** frontend
(a ~60 s gateway restart; check `runtime_store\long_run\port.txt`, the port may
rotate within 5096–5300). That is a larger action than a UI change needs.

### 7.4 Rollback (seconds, no rebuild)

```
# restore the pre-upgrade build directory
Remove-Item "$repo\079project_frontend\build" -Recurse -Force
Copy-Item "$repo\build\tmp\ui1130\rollback-served-build-20261130" `
          "$repo\079project_frontend\build" -Recurse -Force
# hard-reload the browser; if path B was used, repeat 7.3 once
```

No backend route, config key, database or binary is changed by this round, so
rollback is purely the static directory + a reload.

---

## 8. Evidence index

* Isolated builds: `build/tmp/ui1130/before-head-build/` (git HEAD baseline),
  `build/tmp/ui1130/after-build/` (final v10.3), `before-src/` (extracted HEAD
  source), `demo-thumb-build/` (evidence-only thumbnail mount).
* Build/test logs: `frontend_build_after.log`, `frontend_build_before.log`,
  `frontend_build_after2.log`, `frontend_build_after3.log`,
  `frontend_build_final.log`, `jest_final.log`.
* Measurement harness: `run_ui_iso.ps1`, `ui_probe2.mjs`.
* Arms (JSON + PNG + HTML + server logs):
  `evidence/iso_before_1`, `iso_before_2`, `iso_after_1`, `iso_after_2`,
  `iso_after_final`, `iso_after_final2`, `iso_after_final3`, `iso_after_ui`,
  `iso_after_ui2`, `iso_after_thumb2`, `iso_after_disabled2`.
* Comparison images: `doc/v10.1/frontend_upgrade_20261130_assets/`.
* Prior interrupted attempt: `build/tmp/ui2711/` (build logs `r1..r6`, earlier
  evidence); its `before-build` has the same main-bundle hash as the git HEAD
  baseline (`main.6d975597`).
